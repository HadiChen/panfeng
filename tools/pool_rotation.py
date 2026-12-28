"""Batch 61.3 / 61.4: watchlist rotation diff and versioned apply.

Consumes the frozen ``tools/pool_screener.py --out`` JSON and produces a
reviewable diff before touching any config.  Applying a rotation requires
``--apply --confirm``; dry-run (default) never modifies configs.

Boundaries (fail-closed):
- ``sector_by_symbol`` is regenerated from the screener's authoritative
  ``sector_code``; ``industry_by_symbol`` only loses rows for symbols that
  left the pool (the config loader rejects labels for non-watchlist symbols;
  labels of remaining/new symbols are curated content and never guessed);
  ``core_symbols_by_sector`` is left untouched (automation.local.yaml owns it).
- On apply, original configs are copied to ``--backup-dir`` first.
- Held positions hitting the rule cut are locked in the pool as extra rows
  (they do not consume the per-sector quota); held symbols come from
  ``--held`` or the read-only ``position_lots`` table, fail-closed otherwise.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import (  # noqa: E402
    load_watchlist_change_log,
    load_watchlist_entries,
    load_watchlist_version,
)

RESERVED_GROUPS = frozenset({"indices", "etfs", "sector_indices"})
REQUIRED_SCREENER_KEYS = frozenset(
    {"as_of", "rules", "picked", "dropped_from_watchlist"}
)


class RotationConfirmationError(RuntimeError):
    """Raised when --apply is requested without explicit --confirm."""


class HeldSymbolsUnavailableError(RuntimeError):
    """Raised when held positions cannot be determined (fail-closed)."""


@dataclass(frozen=True)
class RotationDiff:
    as_of: str
    rules: dict[str, Any]
    entries_in: list[dict[str, Any]]
    entries_out: list[dict[str, Any]]
    entries_kept: list[dict[str, Any]]
    entries_held_locked: list[dict[str, Any]]
    new_industry_unlabelled: list[str]


def _require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping")
    return value


def build_diff(
    screener: dict[str, Any],
    watchlist_path: Path,
    automation_path: Path,
    *,
    held_symbols: frozenset[str] = frozenset(),
) -> RotationDiff:
    missing = REQUIRED_SCREENER_KEYS - set(screener)
    if missing:
        raise ValueError(f"screener payload missing required keys: {sorted(missing)}")
    as_of = screener["as_of"]
    if not isinstance(as_of, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
        raise ValueError("screener as_of must be an ISO date")
    rules = _require_mapping(screener["rules"], "screener rules")
    picked_raw = screener["picked"]
    dropped_raw = screener["dropped_from_watchlist"]
    if not isinstance(picked_raw, list) or not isinstance(dropped_raw, list):
        raise ValueError("screener picked / dropped_from_watchlist must be lists")

    picked_by_symbol: dict[str, dict[str, Any]] = {}
    for row in picked_raw:
        item = _require_mapping(row, "picked row")
        symbol = item.get("symbol")
        sector = item.get("sector") or item.get("sector_code")
        if not isinstance(symbol, str) or not isinstance(sector, str):
            raise ValueError("picked row must carry symbol and sector strings")
        picked_by_symbol[symbol] = {**item, "sector": sector}

    dropped_reasons = {
        row["symbol"]: row.get("reason", "not_in_new_pool")
        for row in dropped_raw
        if isinstance(row, dict) and isinstance(row.get("symbol"), str)
    }

    current = {
        symbol: entry
        for symbol, entry in load_watchlist_entries(watchlist_path).items()
        if entry.group not in RESERVED_GROUPS
    }
    automation = _require_mapping(
        yaml.safe_load(automation_path.read_text(encoding="utf-8")) or {},
        "automation config",
    )
    industry_labels = automation.get("industry_by_symbol", {})
    if not isinstance(industry_labels, dict):
        industry_labels = {}
    sector_by_symbol = automation.get("sector_by_symbol", {})
    if not isinstance(sector_by_symbol, dict):
        sector_by_symbol = {}

    entries_in: list[dict[str, Any]] = []
    entries_kept: list[dict[str, Any]] = []
    for symbol in sorted(picked_by_symbol):
        item = picked_by_symbol[symbol]
        row = {
            "symbol": symbol,
            "sector": item["sector"],
            "r60_excess": item.get("r60_excess"),
            "r20": item.get("r20"),
            "avg_turnover_60d": item.get("avg_turnover_60d"),
            "reason": item.get("reason")
            or "三层规则通过（60日均额≥2亿、R60≥板块、R20超额≤25%，板块内前4）",
        }
        if symbol in current:
            entries_kept.append(row)
        else:
            entries_in.append(row)

    entries_out: list[dict[str, Any]] = []
    entries_held_locked: list[dict[str, Any]] = []
    for symbol in sorted(set(current) - set(picked_by_symbol)):
        reason = dropped_reasons.get(symbol, "not_in_new_pool")
        if symbol in held_symbols:
            sector = current[symbol].sector or sector_by_symbol.get(symbol)
            if not isinstance(sector, str) or not sector:
                raise ValueError(
                    f"held symbol {symbol} has no sector mapping; fail-closed"
                )
            entries_held_locked.append(
                {
                    "symbol": symbol,
                    "sector": sector,
                    "reason": reason,
                    "in_positions": True,
                }
            )
        else:
            entries_out.append({"symbol": symbol, "reason": reason})
    unlabelled = [
        row["symbol"] for row in entries_in if row["symbol"] not in industry_labels
    ]
    return RotationDiff(
        as_of=as_of,
        rules=dict(rules),
        entries_in=entries_in,
        entries_out=entries_out,
        entries_kept=entries_kept,
        entries_held_locked=entries_held_locked,
        new_industry_unlabelled=unlabelled,
    )


def render_diff_markdown(diff: RotationDiff) -> str:
    lines = [
        f"# watchlist 换血 diff（as-of {diff.as_of}）",
        "",
        "默认 dry-run，仅提名不改配置；确认后才执行换血。",
        "",
        f"## 建议入池（{len(diff.entries_in)}）",
        "",
        "| 代码 | 板块 | R60 超额 | R20 | 60日均额 | 依据 |",
        "|---|---|---|---|---|---|",
    ]
    for row in diff.entries_in:
        lines.append(
            f"| {row['symbol']} | {row['sector']} | {row['r60_excess']} | "
            f"{row['r20']} | {row['avg_turnover_60d']} | {row['reason']} |"
        )
    lines += [
        "",
        f"## 建议淘汰（{len(diff.entries_out)}）",
        "",
        "| 代码 | 依据 |",
        "|---|---|",
    ]
    for row in diff.entries_out:
        lines.append(f"| {row['symbol']} | {row['reason']} |")
    if diff.entries_held_locked:
        lines += [
            "",
            f"## 持仓锁定保留（{len(diff.entries_held_locked)}）",
            "",
            "命中规则淘汰但当前持仓，额外保留、不占板块前4名额。",
            "",
            "| 代码 | 板块 | 规则淘汰依据 |",
            "|---|---|---|",
        ]
        for row in diff.entries_held_locked:
            lines.append(f"| {row['symbol']} | {row['sector']} | {row['reason']} |")
    lines += [
        "",
        f"## 保留（{len(diff.entries_kept)}）",
        "",
        "| 代码 | 板块 |",
        "|---|---|",
    ]
    for row in diff.entries_kept:
        lines.append(f"| {row['symbol']} | {row['sector']} |")
    if diff.new_industry_unlabelled:
        lines += [
            "",
            "## 待人工补粗行业标注（不猜默认）",
            "",
            "、".join(diff.new_industry_unlabelled),
        ]
    lines.append("")
    return "\n".join(lines)


def _replace_yaml_section(text: str, key: str, mapping: dict[str, str]) -> str:
    """Replace one top-level mapping in place, preserving all other comments."""
    lines = text.splitlines(keepends=True)
    start: int | None = None
    end = len(lines)
    for idx, line in enumerate(lines):
        if re.match(rf"^{re.escape(key)}:", line):
            start = idx
            for following in range(idx + 1, len(lines)):
                candidate = lines[following]
                if candidate.strip() and not candidate[0].isspace():
                    end = following
                    break
            break
    if start is None:
        raise ValueError(f"automation config has no {key} section")
    new_lines = [f"{key}:\n"]
    for symbol, sector in sorted(mapping.items()):
        new_lines.append(f"  {symbol}: {sector}\n")
    return "".join(lines[:start] + new_lines + lines[end:])


def apply_rotation(
    diff: RotationDiff,
    watchlist_path: Path,
    automation_path: Path,
    *,
    backup_dir: Path,
    rule_snapshot: str | None = None,
) -> None:
    stamp = diff.as_of
    new_version = (load_watchlist_version(watchlist_path) or 0) + 1
    backup_root = backup_dir / f"pool-rotation-{stamp}"
    if backup_root.exists() and any(backup_root.iterdir()):
        candidate = backup_dir / f"pool-rotation-{stamp}-v{new_version}"
        counter = 2
        while candidate.exists() and any(candidate.iterdir()):
            candidate = backup_dir / f"pool-rotation-{stamp}-v{new_version}-{counter}"
            counter += 1
        backup_root = candidate
    backup_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(watchlist_path, backup_root / watchlist_path.name)
    shutil.copy2(automation_path, backup_root / automation_path.name)

    old_watchlist = yaml.safe_load(watchlist_path.read_text(encoding="utf-8")) or {}
    old_entries = load_watchlist_entries(watchlist_path)
    new_groups: dict[str, list[dict[str, str]]] = {}
    for group in RESERVED_GROUPS:
        if group in old_watchlist:
            new_groups[group] = list(old_watchlist[group])

    held_locked_symbols = {row["symbol"] for row in diff.entries_held_locked}
    picked = sorted(
        diff.entries_kept + diff.entries_in + diff.entries_held_locked,
        key=lambda row: (row["sector"], row["symbol"]),
    )
    for row in picked:
        symbol = row["symbol"]
        previous = old_entries.get(symbol)
        if symbol in held_locked_symbols:
            reason = f"持仓锁定保留（原淘汰依据：{row.get('reason') or '未进新池'}）"
        else:
            reason = (
                previous.reason
                if previous and previous.reason
                else str(row.get("reason") or "规则入选")
            )
        item: dict[str, str] = {
            "symbol": symbol,
            "added_on": (
                previous.added_on if previous and previous.added_on else diff.as_of
            ),
            "reason": reason,
            "sector": row["sector"],
        }
        snapshot = rule_snapshot or (previous.rule_snapshot if previous else None)
        if snapshot:
            item["rule_snapshot"] = snapshot
        new_groups.setdefault(row["sector"], []).append(item)

    change_log = [
        *load_watchlist_change_log(watchlist_path),
        {
            "version": new_version,
            "as_of": diff.as_of,
            "rule_snapshot": rule_snapshot,
            "entries_in": [row["symbol"] for row in diff.entries_in],
            "entries_out": [row["symbol"] for row in diff.entries_out],
            "entries_held_locked": [row["symbol"] for row in diff.entries_held_locked],
        },
    ]
    header = (
        f"# 由 tools/pool_rotation.py 生成（as-of {diff.as_of}）；"
        f"原配置备份于 {backup_root}\n"
    )
    watchlist_path.write_text(
        header
        + yaml.safe_dump(
            {"version": new_version, "change_log": change_log, **new_groups},
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    sector_mapping = {row["symbol"]: row["sector"] for row in picked}
    automation_text = automation_path.read_text(encoding="utf-8")
    automation_text = _prune_yaml_mapping_entries(
        automation_text, "industry_by_symbol", set(sector_mapping)
    )
    automation_path.write_text(
        _replace_yaml_section(automation_text, "sector_by_symbol", sector_mapping),
        encoding="utf-8",
    )


def _prune_yaml_mapping_entries(text: str, key: str, keep: set[str]) -> str:
    """Drop symbol rows absent from ``keep`` from one top-level YAML mapping.

    Only symbol-keyed entry lines are removed; comments and every other row
    stay byte-identical. Used for ``industry_by_symbol`` because the config
    loader fails closed when a label points to a symbol that left watchlist.
    """
    lines = text.splitlines(keepends=True)
    start: int | None = None
    end = len(lines)
    for idx, line in enumerate(lines):
        if re.match(rf"^{re.escape(key)}:", line):
            start = idx
            for following in range(idx + 1, len(lines)):
                candidate = lines[following]
                if candidate.strip() and not candidate[0].isspace():
                    end = following
                    break
            break
    if start is None:
        return text
    entry = re.compile(r"""^\s+['"]?([0-9]{6}\.(?:SH|SZ|BJ))['"]?:""")
    kept: list[str] = list(lines[: start + 1])
    for line in lines[start + 1 : end]:
        match = entry.match(line)
        if match and match.group(1) not in keep:
            continue
        kept.append(line)
    kept.extend(lines[end:])
    return "".join(kept)


def _resolve_held_symbols(held_arg: str, db_path: Path) -> frozenset[str]:
    """Resolve current held positions; fail-closed when the source is unknown."""
    explicit = frozenset(code.strip() for code in held_arg.split(",") if code.strip())
    if explicit:
        return explicit
    if not db_path.is_file():
        raise HeldSymbolsUnavailableError(
            f"cannot determine held positions: db missing at {db_path}; "
            "pass explicit --held"
        )
    import duckdb

    try:
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            rows = con.execute(
                "SELECT DISTINCT symbol FROM position_lots "
                "WHERE remaining_quantity > 0 AND status = 'open'"
            ).fetchall()
        finally:
            con.close()
    except Exception as exc:
        raise HeldSymbolsUnavailableError(
            f"cannot read held positions from {db_path}: {exc}; pass explicit --held"
        ) from exc
    return frozenset(str(row[0]) for row in rows if row[0])


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screener", required=True, type=Path)
    parser.add_argument("--watchlist", required=True, type=Path)
    parser.add_argument("--automation", required=True, type=Path)
    parser.add_argument("--out-diff", type=Path, default=None)
    parser.add_argument("--out-md", type=Path, default=None)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--backup-dir", type=Path, default=Path("data/backups"))
    parser.add_argument("--rule-snapshot", default=None)
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("data/panfeng.duckdb"),
        help="持仓来源库（只读 position_lots）；--held 显式传入时优先",
    )
    parser.add_argument(
        "--held",
        default="",
        help="逗号分隔的当前持仓代码；省略时从 --db 的 position_lots 读取，"
        "两者都不可用则 fail-closed",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and not args.confirm:
        raise RotationConfirmationError("--apply requires --confirm")
    payload = json.loads(args.screener.read_text(encoding="utf-8"))
    held = _resolve_held_symbols(args.held, args.db)
    diff = build_diff(payload, args.watchlist, args.automation, held_symbols=held)
    if args.out_diff:
        args.out_diff.parent.mkdir(parents=True, exist_ok=True)
        args.out_diff.write_text(
            json.dumps(
                {
                    "as_of": diff.as_of,
                    "screener": str(args.screener),
                    "rules": diff.rules,
                    "entries_in": diff.entries_in,
                    "entries_out": diff.entries_out,
                    "entries_kept": diff.entries_kept,
                    "entries_held_locked": diff.entries_held_locked,
                    "new_industry_unlabelled": diff.new_industry_unlabelled,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_diff_markdown(diff), encoding="utf-8")
    if args.apply:
        apply_rotation(
            diff,
            args.watchlist,
            args.automation,
            backup_dir=args.backup_dir,
            rule_snapshot=args.rule_snapshot,
        )
    print(
        f"rotation diff {diff.as_of}: in={len(diff.entries_in)} "
        f"out={len(diff.entries_out)} kept={len(diff.entries_kept)} "
        f"held_locked={len(diff.entries_held_locked)} applied={args.apply}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
