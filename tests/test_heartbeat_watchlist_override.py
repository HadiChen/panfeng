"""PT-0 模式1：标的池可切换（heartbeat --watchlist）。

钉住什么
--------
模拟盘要按"我希望的持仓"交易，就得能换池。管道其实早就通了 —— ``tools/build_signal_input.py``
已经带 ``--watchlist``，``run_heartbeat`` 也一路把路径传下去；真正缺的是两处：

1. ``tools/heartbeat.py`` 把池子**写死**成 ``configs/watchlist.yaml``，没有任何参数可换。
2. ``_point_in_time_universe_manifest`` 把 ``watchlist.path`` **也写死**成同一个字面量。
   内容摘要（``watchlist.version``）是按内容算的，换池会变；但 ``path`` 恒不变 —— 换池后
   这份冻结工件就会登记一个**假来源**，与 lifecycle 那边"独立 manifest 不得指向
   configs/watchlist.yaml"的口径正好相反。

为什么拒绝工程外的池子
----------------------
冻结工件要能换台机器复现，``path`` 只能登记**工程内相对路径**。池子放在工程外时，
唯一诚实的写法是绝对路径，那等于把本机目录布局烧进工件 —— 所以直接 fail-closed 拒绝，
不猜、不降级成"记个文件名凑合"。

验收口径（paper-trading-landing-plan.md PT-0 模式1）
-------------------------------------------------
- 传外部 watchlist 时，universe manifest 与所传文件一致；
- 不传时行为与改动前逐字节一致（本文件第一条测试钉死）。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from panfeng.automation.heartbeat import build_refresh_commands, make_heartbeat_result
from panfeng.automation.signal_input import _point_in_time_universe_manifest
from panfeng.symbols import normalize_thscode
from tools import heartbeat as heartbeat_cli

TRADE_DATE = "2026-10-16"
GENERATED_AT = "2026-10-16T09:32:40+00:00"


def _run_id(session: str) -> str:
    stamp = datetime(2026, 10, 16, 9, 32, 40, tzinfo=timezone.utc)
    return f"{TRADE_DATE}-{session}-{stamp:%Y%m%dT%H%M%S%f}Z"


# --------------------------------------------------------------------------- #
# CLI 层
# --------------------------------------------------------------------------- #


def _run(
    tmp_path,
    monkeypatch,
    capsys,
    *,
    root=None,
    extra_args: tuple[str, ...] = (),
):
    """跑 heartbeat CLI，捕获透传给 ``run_heartbeat`` 的参数。

    用 ``offline`` 会话：它回放冻结输入、不碰实时行情，交易日历守卫天然豁免，
    测试就不必去补日历源。
    """

    project_root = root or tmp_path
    captured: dict[str, object] = {}
    called = {"pipeline": 0}

    def counting_pipeline(**kwargs):
        called["pipeline"] += 1
        captured.update(kwargs)
        return make_heartbeat_result(
            trade_date=kwargs["trade_date"],
            session=kwargs["session"],
            run_id=kwargs["run_dir"].name,
            generated_at=kwargs["generated_at"],
            status="completed",
            decision_status="ready",
        )

    monkeypatch.setattr(heartbeat_cli, "run_heartbeat", counting_pipeline)
    monkeypatch.setattr(
        heartbeat_cli, "write_heartbeat_artifacts", lambda *_a, **_k: None
    )
    monkeypatch.setattr(
        heartbeat_cli,
        "load_config",
        lambda value: SimpleNamespace(
            storage=SimpleNamespace(database=Path(project_root) / "panfeng.duckdb"),
            akshare_adjust="qfq",
        ),
    )
    monkeypatch.setattr(heartbeat_cli, "load_watchlist", lambda **_kw: {})
    monkeypatch.setattr(
        heartbeat_cli,
        "load_automation_config",
        lambda *_a, **_kw: SimpleNamespace(
            output_directory=Path(project_root) / "reports",
            max_probe_candidates=0,
            history_lookback_calendar_days=30,
            portfolio=None,
        ),
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "heartbeat.py",
            "--date",
            TRADE_DATE,
            "--session",
            "offline",
            "--refresh",
            "none",
            "--generated-at",
            GENERATED_AT,
            "--root",
            str(project_root),
            "--format",
            "json",
            *extra_args,
        ],
    )
    returncode = heartbeat_cli.main()
    out = capsys.readouterr()
    return returncode, captured, out, called


def test_default_pool_is_untouched(tmp_path, monkeypatch, capsys):
    """不传 --watchlist：行为必须与改动前逐字节一致（发布基线池）。"""

    returncode, captured, _out, called = _run(tmp_path, monkeypatch, capsys)

    assert returncode == 0
    assert called["pipeline"] == 1
    assert captured["watchlist"] == tmp_path / "configs" / "watchlist.yaml"


def test_relative_pool_path_resolves_against_the_project_root(
    tmp_path, monkeypatch, capsys
):
    pool = tmp_path / "pools" / "paper.yaml"
    pool.parent.mkdir(parents=True)
    pool.write_text("metals:\n  - 000603.SZ\n", encoding="utf-8")

    returncode, captured, _out, _called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        extra_args=("--watchlist", "pools/paper.yaml"),
    )

    assert returncode == 0
    assert captured["watchlist"] == pool


def test_absolute_pool_path_is_honoured(tmp_path, monkeypatch, capsys):
    pool = tmp_path / "configs" / "watchlist.paper.yaml"
    pool.parent.mkdir(parents=True, exist_ok=True)
    pool.write_text("metals:\n  - 000426.SZ\n", encoding="utf-8")

    returncode, captured, _out, _called = _run(
        tmp_path, monkeypatch, capsys, extra_args=("--watchlist", str(pool))
    )

    assert returncode == 0
    assert captured["watchlist"] == pool


def test_pool_outside_the_project_root_is_refused(tmp_path, monkeypatch, capsys):
    """工程外的池子只能登记成绝对路径 —— 不如直接拒绝。"""

    project_root = tmp_path / "proj"
    project_root.mkdir()
    outside = tmp_path / "outside.yaml"
    outside.write_text("metals:\n  - 000603.SZ\n", encoding="utf-8")

    returncode, captured, out, called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        root=project_root,
        extra_args=("--watchlist", str(outside)),
    )

    assert returncode == 2
    assert called["pipeline"] == 0
    assert captured == {}
    assert "watchlist must live inside the project root" in out.err


def test_relative_path_escaping_the_root_is_refused(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "proj"
    project_root.mkdir()

    returncode, _captured, out, called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        root=project_root,
        extra_args=("--watchlist", "../outside.yaml"),
    )

    assert returncode == 2
    assert called["pipeline"] == 0
    assert "watchlist must live inside the project root" in out.err


def test_refresh_commands_carry_the_selected_pool(tmp_path):
    """换池必须连抓数一起换，否则抓的还是老池子的行情。"""

    pool = tmp_path / "pools" / "paper.yaml"

    commands = build_refresh_commands(
        trade_date=TRADE_DATE,
        refresh="primary",
        root=tmp_path,
        watchlist=pool,
        history_lookback_calendar_days=30,
    )

    carriers = [argv for argv in commands if "--watchlist" in argv]
    assert carriers, "抓数命令必须显式带 watchlist"
    for argv in carriers:
        assert argv[argv.index("--watchlist") + 1] == str(pool)


# --------------------------------------------------------------------------- #
# 证据层：universe manifest 必须登记真实池子
# --------------------------------------------------------------------------- #


def _pool_watchlist(symbol: str = "000603.SZ") -> dict[str, list[str]]:
    return {"metals": [symbol]}


def _required_facts(symbol: str = "000603.SZ") -> dict[str, tuple]:
    return {symbol: (normalize_thscode(symbol, "stock"), "hithink", "qfq")}


def _manifest(*, watchlist, watchlist_path=None, project_root, symbol="000603.SZ"):
    return _point_in_time_universe_manifest(
        run_id="universe:2026-10-16:fixture",
        requested_date=date(2026, 10, 16),
        watchlist=watchlist,
        required_facts=_required_facts(symbol),
        watchlist_path=watchlist_path,
        project_root=project_root,
    )


def test_manifest_records_the_default_pool_when_none_is_selected(tmp_path):
    """回归：不换池时，登记的就是发布基线，字面量与改动前一致。"""

    manifest = _manifest(watchlist=_pool_watchlist(), project_root=tmp_path)

    assert manifest.payload["watchlist"]["path"] == "configs/watchlist.yaml"


def test_manifest_records_the_selected_pool_relative_to_the_root(tmp_path):
    pool = tmp_path / "pools" / "paper.yaml"
    pool.parent.mkdir(parents=True)
    pool.write_text("metals:\n  - 000603.SZ\n", encoding="utf-8")

    manifest = _manifest(
        watchlist=_pool_watchlist(), watchlist_path=pool, project_root=tmp_path
    )

    recorded = manifest.payload["watchlist"]["path"]
    assert recorded == "pools/paper.yaml"
    assert recorded != "configs/watchlist.yaml"


def test_manifest_refuses_a_pool_outside_the_root(tmp_path):
    """登记不了诚实的相对路径就拒绝，不许悄悄写死成默认池。"""

    outside = tmp_path / "outside.yaml"

    with pytest.raises(ValueError, match="watchlist must live inside the project root"):
        _manifest(
            watchlist=_pool_watchlist(),
            watchlist_path=outside,
            project_root=tmp_path / "proj",
        )


def test_manifest_version_is_bound_to_pool_content_not_to_its_path(tmp_path):
    """冻结验收靠内容摘要：换池必变 digest，只挪位置不变。"""

    first = tmp_path / "pools" / "paper.yaml"
    first.parent.mkdir(parents=True)
    first.write_text("metals:\n  - 000603.SZ\n", encoding="utf-8")
    moved = tmp_path / "pools" / "renamed.yaml"
    moved.write_bytes(first.read_bytes())
    other = tmp_path / "pools" / "other.yaml"
    other.write_text("metals:\n  - 000426.SZ\n", encoding="utf-8")

    baseline = _manifest(
        watchlist=_pool_watchlist(), watchlist_path=first, project_root=tmp_path
    )
    relocated = _manifest(
        watchlist=_pool_watchlist(), watchlist_path=moved, project_root=tmp_path
    )
    different = _manifest(
        watchlist=_pool_watchlist("000426.SZ"),
        watchlist_path=other,
        project_root=tmp_path,
        symbol="000426.SZ",
    )

    assert (
        baseline.payload["watchlist"]["version"]
        == relocated.payload["watchlist"]["version"]
    )
    assert baseline.run_id == relocated.run_id
    assert (
        different.payload["watchlist"]["version"]
        != baseline.payload["watchlist"]["version"]
    )
    assert different.run_id != baseline.run_id


def test_manifest_members_follow_the_selected_pool(tmp_path):
    """验收口径：manifest 的 universe 必须与所传文件一致。"""

    pool = tmp_path / "pools" / "two.yaml"
    pool.parent.mkdir(parents=True)
    pool.write_text(
        "metals:\n  - 000603.SZ\ntechnology_holdings:\n  - 002185.SZ\n",
        encoding="utf-8",
    )
    watchlist = {"metals": ["000603.SZ"], "technology_holdings": ["002185.SZ"]}
    required = {
        "000603.SZ": (normalize_thscode("000603.SZ", "stock"), "hithink", "qfq"),
        "002185.SZ": (normalize_thscode("002185.SZ", "stock"), "hithink", "qfq"),
    }

    manifest = _point_in_time_universe_manifest(
        run_id="universe:2026-10-16:fixture",
        requested_date=date(2026, 10, 16),
        watchlist=watchlist,
        required_facts=required,
        watchlist_path=pool,
        project_root=tmp_path,
    )

    members = {member["thscode"] for member in manifest.payload["members"]}
    assert members == {"000603.SZ", "002185.SZ"}
    # 冻结后序列会变成元组 —— 比空列表更严格，但意图是"没有被排除的成员"。
    assert list(manifest.payload["excluded"]) == []
    # 工件可 JSON 序列化 —— 冻结证据的基本盘。
    json.dumps(manifest.to_dict(), ensure_ascii=False, allow_nan=False)
