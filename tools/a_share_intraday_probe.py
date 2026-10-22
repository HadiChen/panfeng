#!/usr/bin/env python3
"""Probe A-share intraday minute data from Tencent and AKShare.

This tool intentionally uses only stdlib modules so it can run inside Codex
automation without extra package installs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import ssl
import subprocess
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from numbers import Real
from typing import Any


TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Shanghai")

#: 批次 46：新低翻转合并的噪声带上限（bps）。与批次 44 实证的
#: snapshot 噪声上限同口径（panfeng.screening.minute_alignment.
#: NOISE_CEILING_BPS）—— 本工具刻意 stdlib-only，常量在此复制，
#: 由 tests 钉住两边一致。
NEW_LOW_MERGE_TOLERANCE_BPS = 30.0


def window_new_low_verdict(
    entries: Sequence[object],
    *,
    merge_tolerance_bps: float = NEW_LOW_MERGE_TOLERANCE_BPS,
) -> tuple[str, bool]:
    """15m/30m 新低字段的跨源判定（批次 46）。

    机制（batch 44 + 东财第三源实证 2026-10-20）：新浪 bar low = 分钟内
    最低价，腾讯快照 low = 分钟末价，快照型源天然漏分钟内极值。两源
    ``made_new_low`` 翻转时，若窗口 low 的相对差 ≤ ``merge_tolerance_bps``
    （tick 噪声带，与 batch 44 同口径），翻转可被取值粒度差解释 →
    合并取**或**（任一源见新低即报新低；等价于"极值以 bar 型源为准"，
    对下游是收紧方向，不是放宽）。差超带 → 真异常，照旧 conflict。

    返回 ``(field_status, merged)``：field_status ∈ {"available", "conflict"}；
    merged=True 表示本次判定由容忍合并得出。两源布尔一致 → available（与
    批次 46 之前语义相同，不需要窗口 low）；翻转时窗口 low 缺失或无法
    比较一律 ("conflict", False) —— fail-closed。
    """

    flags: list[bool] = []
    lows: list[float | None] = []
    for entry in entries:
        if not isinstance(entry, Mapping) or entry.get("available") is not True:
            return "conflict", False
        flag = entry.get("made_new_low")
        if not isinstance(flag, bool):
            return "conflict", False
        low = entry.get("low")
        if isinstance(low, bool) or not isinstance(low, Real):
            parsed_low = None
        else:
            number = float(low)
            parsed_low = number if math.isfinite(number) and number > 0 else None
        flags.append(flag)
        lows.append(parsed_low)
    if len(flags) != 2:
        return "conflict", False

    if flags[0] == flags[1]:
        return "available", False

    # 翻转：只有两源窗口 low 都可比较时，才能判断翻转是否可被粒度差解释。
    low_a, low_b = lows[0], lows[1]
    if low_a is None or low_b is None:
        return "conflict", False
    spread_bps = (max(low_a, low_b) / min(low_a, low_b) - 1.0) * 10_000.0
    if spread_bps <= merge_tolerance_bps:
        # 翻转可被粒度差解释：取或（保守），绝不取与（乐观）。
        return "available", True
    return "conflict", False


@dataclass
class MinutePoint:
    time: str
    price: float
    volume: int
    amount: float
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None


def _normalize_minute_time(value: Any) -> str:
    token = str(value).replace(":", "")
    if len(token) == 4 and token.isdigit():
        token += "00"
    if len(token) != 6 or not token.isdigit():
        raise ValueError("minute timestamp must be HHMM or HHMMSS")
    try:
        dt.datetime.strptime(token, "%H%M%S")
    except ValueError as exc:
        raise ValueError("minute timestamp is invalid") from exc
    return token


def normalize_code(raw: str) -> tuple[str, str, str]:
    token = raw.strip().upper()
    if "." in token:
        num, suffix = token.split(".", 1)
        if suffix not in {"SH", "SZ"}:
            raise ValueError(f"unsupported market suffix: {raw}")
        market = suffix.lower()
    elif token.startswith(("SH", "SZ")):
        market = token[:2].lower()
        num = token[2:]
    else:
        num = token
        market = "sh" if num.startswith(("5", "6", "9")) else "sz"

    if not (num.isdigit() and len(num) == 6):
        raise ValueError(f"invalid A-share code: {raw}")

    thscode = f"{num}.{'SH' if market == 'sh' else 'SZ'}"
    tencent = f"{market}{num}"
    eastmoney = f"{1 if market == 'sh' else 0}.{num}"
    return thscode, tencent, eastmoney


def _write_raw_response(path: str | Path, content: bytes) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if destination.read_bytes() != content:
            raise ValueError(
                f"raw response path already contains different content: {destination}"
            )
        return
    destination.write_bytes(content)


def http_json(
    url: str,
    timeout: float = 8.0,
    curl_fallback: bool = False,
    raw_path: str | Path | None = None,
) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 a-share-intraday-probe/1.0",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content = resp.read()
            if raw_path is not None:
                _write_raw_response(raw_path, content)
            return json.loads(content.decode("utf-8", errors="replace"))
    except Exception as exc:
        # Some local Python installs fail on enterprise/self-signed chains while
        # curl works. Retry with an unverified context for public quote endpoints.
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
            if curl_fallback:
                output = subprocess.check_output(
                    ["curl", "-sL", "--compressed", url],
                    timeout=timeout + 4,
                )
                if raw_path is not None:
                    _write_raw_response(raw_path, output)
                return json.loads(output.decode("utf-8", errors="replace"))
            raise
        context = ssl._create_unverified_context()
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
                content = resp.read()
                if raw_path is not None:
                    _write_raw_response(raw_path, content)
                return json.loads(content.decode("utf-8", errors="replace"))
        except Exception:
            if not curl_fallback:
                raise

    if curl_fallback:
        output = subprocess.check_output(
            ["curl", "-sL", "--compressed", url],
            timeout=timeout + 4,
        )
        if raw_path is not None:
            _write_raw_response(raw_path, output)
        return json.loads(output.decode("utf-8", errors="replace"))
    raise RuntimeError("request failed")


def parse_tencent_rows(rows: list[str]) -> list[MinutePoint]:
    points: list[MinutePoint] = []
    for row in rows:
        fields = row.split()
        if len(fields) < 4:
            continue
        points.append(
            MinutePoint(
                time=_normalize_minute_time(fields[0]),
                price=float(fields[1]),
                volume=int(float(fields[2])),
                amount=float(fields[3]),
            )
        )
    return points


def _normalize_tencent_quote_time(value: Any, trade_date: Any) -> str | None:
    if value is None or value == "":
        return None
    token = str(value)
    if len(token) != 14 or not token.isdigit():
        raise ValueError("Tencent quote timestamp must be YYYYMMDDHHMMSS")
    try:
        dt.datetime.strptime(token, "%Y%m%d%H%M%S")
    except ValueError as exc:
        raise ValueError("Tencent quote timestamp is invalid") from exc
    expected_date = str(trade_date)
    if token[:8] != expected_date:
        raise ValueError("Tencent quote timestamp date does not match quote date")
    return token[8:]


def _tencent_quote_window_end(quote_time: Any, latest_point_time: Any) -> str:
    quote_token = _normalize_minute_time(quote_time)
    point_token = _normalize_minute_time(latest_point_time)
    quote_value = dt.datetime.strptime(quote_token, "%H%M%S")
    point_value = dt.datetime.strptime(point_token, "%H%M%S")
    if point_token == "113000" and dt.time(11, 30) <= quote_value.time() < dt.time(
        13, 0
    ):
        return point_token
    if point_token == "150000" and quote_value.time() >= dt.time(15, 0):
        return point_token
    if abs((point_value - quote_value).total_seconds()) >= 60:
        raise ValueError("Tencent quote window end does not match quote timestamp")
    return point_token


def _exchange_session_points(points: list[MinutePoint]) -> list[MinutePoint]:
    result: list[MinutePoint] = []
    for point in points:
        clock = dt.datetime.strptime(point.time, "%H%M%S").time()
        if dt.time(9, 30) <= clock <= dt.time(11, 30) or dt.time(
            13, 0
        ) <= clock <= dt.time(15, 0):
            result.append(point)
    return result


def fetch_tencent(
    tencent_code: str, *, raw_path: str | Path | None = None
) -> dict[str, Any]:
    url = f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={tencent_code}"
    payload = http_json(url, curl_fallback=True, raw_path=raw_path)
    branch = payload.get("data", {}).get(tencent_code, {})
    rows = branch.get("data", {}).get("data") or []
    quote = branch.get("qt", {}).get(tencent_code) or []
    if not rows:
        raise RuntimeError("Tencent returned no minute rows")

    points = _exchange_session_points(parse_tencent_rows(rows))
    if not points:
        raise RuntimeError("Tencent returned no exchange-session minute rows")
    trade_date = branch.get("data", {}).get("date")
    provider_quote_time = _normalize_tencent_quote_time(
        quote[30] if len(quote) > 30 else None, trade_date
    )
    latest_quote_time = (
        _tencent_quote_window_end(provider_quote_time, points[-1].time)
        if provider_quote_time is not None
        else None
    )
    return {
        "source": "tencent",
        "date": trade_date,
        "quote_time": latest_quote_time,
        "points": points,
        "raw_count": len(rows),
        "last_price": float(quote[3])
        if len(quote) > 3 and quote[3]
        else points[-1].price,
        "prev_close": float(quote[4]) if len(quote) > 4 and quote[4] else None,
        "high": float(quote[33])
        if len(quote) > 33 and quote[33]
        else max(p.price for p in points),
        "low": float(quote[34])
        if len(quote) > 34 and quote[34]
        else min(p.price for p in points),
        "endpoint": url,
        "request": {"code": tencent_code},
    }


def parse_eastmoney_klines(klines: list[str]) -> list[MinutePoint]:
    points: list[MinutePoint] = []
    for row in klines:
        fields = row.split(",")
        if len(fields) < 7:
            continue
        timestamp = fields[0]
        time = _normalize_minute_time(timestamp[-5:])
        open_px = float(fields[1])
        close_px = float(fields[2])
        high_px = float(fields[3])
        low_px = float(fields[4])
        # Eastmoney volume unit is lots. Convert to shares so VWAP matches
        # Tencent/hithink turnover math.
        volume = int(float(fields[5]) * 100)
        amount = float(fields[6])
        points.append(
            MinutePoint(
                time=time,
                price=close_px,
                volume=volume,
                amount=amount,
                open=open_px,
                high=high_px,
                low=low_px,
                close=close_px,
            )
        )
    return points


def parse_eastmoney_trends(trends: list[str]) -> list[MinutePoint]:
    points: list[MinutePoint] = []
    for row in trends:
        fields = row.split(",")
        if len(fields) < 7:
            continue
        timestamp = fields[0]
        time = _normalize_minute_time(timestamp[-5:])
        open_px = float(fields[1])
        close_px = float(fields[2])
        high_px = float(fields[3])
        low_px = float(fields[4])
        # Eastmoney trends volume unit is lots. Convert to shares.
        volume = int(float(fields[5]) * 100)
        amount = float(fields[6])
        points.append(
            MinutePoint(
                time=time,
                price=close_px,
                volume=volume,
                amount=amount,
                open=open_px,
                high=high_px,
                low=low_px,
                close=close_px,
            )
        )
    return points


def _date_from_eastmoney_timestamp(value: str) -> str | None:
    token = value.strip().split(" ", 1)[0].replace("-", "")
    return token if len(token) == 8 and token.isdigit() else None


def fetch_eastmoney(
    eastmoney_code: str,
    trade_date: str,
    period: str,
    *,
    raw_path: str | Path | None = None,
) -> dict[str, Any]:
    if period == "1":
        trends_url = (
            "https://push2.eastmoney.com/api/qt/stock/trends2/get"
            f"?secid={eastmoney_code}"
            "&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58"
            "&iscr=0&iscca=0&ndays=1"
        )
        payload = http_json(trends_url, curl_fallback=True, raw_path=raw_path)
        data = payload.get("data") or {}
        trends = data.get("trends") or []
        if trends:
            points = _exchange_session_points(parse_eastmoney_trends(trends))
            if not points:
                raise RuntimeError("Eastmoney returned no exchange-session minute rows")
            actual_date = _date_from_eastmoney_timestamp(trends[0].split(",", 1)[0])
            return {
                "source": "eastmoney",
                "date": actual_date,
                "period": "trends-1m",
                "points": points,
                "raw_count": len(trends),
                "last_price": points[-1].price,
                "prev_close": data.get("preClose"),
                "high": max(
                    (p.high if p.high is not None else p.price) for p in points
                ),
                "low": min((p.low if p.low is not None else p.price) for p in points),
                "endpoint": trends_url,
                "request": {
                    "secid": eastmoney_code,
                    "period": period,
                    "trade_date": trade_date,
                },
            }

    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={eastmoney_code}"
        "&fields1=f1,f2,f3,f4,f5,f6"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
        f"&klt={period}&fqt=1&beg={trade_date}&end={trade_date}&lmt=600"
    )
    payload = http_json(url, raw_path=raw_path)
    data = payload.get("data") or {}
    klines = data.get("klines") or []
    if not klines:
        raise RuntimeError("Eastmoney returned no kline rows")
    points = _exchange_session_points(parse_eastmoney_klines(klines))
    if not points:
        raise RuntimeError("Eastmoney returned no exchange-session minute rows")
    actual_date = _date_from_eastmoney_timestamp(klines[0].split(",", 1)[0])
    return {
        "source": "eastmoney",
        "date": actual_date,
        "period": period,
        "points": points,
        "raw_count": len(klines),
        "last_price": points[-1].price,
        "prev_close": data.get("preKPrice"),
        "high": max((p.high if p.high is not None else p.price) for p in points),
        "low": min((p.low if p.low is not None else p.price) for p in points),
        "endpoint": url,
        "request": {
            "secid": eastmoney_code,
            "period": period,
            "trade_date": trade_date,
        },
    }


def fetch_akshare(
    symbol: str,
    trade_date: str,
    period: str,
    *,
    raw_path: str | Path | None = None,
) -> dict[str, Any]:
    """Fetch current-day minute bars through AKShare's Sina-backed adapter.

    `stock_zh_a_minute` is a current-day minute endpoint; it is not treated as
    a historical replay source. The serialized DataFrame is persisted as the
    raw provider response for audit and hashing.
    """

    if period not in {"1", "5", "15", "30", "60"}:
        raise ValueError("AKShare minute period is unsupported")
    try:
        import akshare as ak
    except ImportError as exc:
        raise RuntimeError("AKShare is not installed") from exc
    frame = ak.stock_zh_a_minute(symbol=symbol, period=period, adjust="")
    if frame is None or frame.empty:
        raise RuntimeError("AKShare stock_zh_a_minute returned no rows")
    required = {"day", "open", "high", "low", "close", "volume", "amount"}
    if not required.issubset(frame.columns):
        raise RuntimeError("AKShare minute response is missing required columns")
    all_records = (
        frame.loc[:, sorted(required)]
        .where(frame.notna(), None)
        .to_dict(orient="records")
    )
    records = [
        row
        for row in all_records
        if str(row["day"]).split(" ", 1)[0].replace("-", "") == trade_date
    ]
    if not records:
        raise RuntimeError(
            "AKShare minute response does not contain requested trade date"
        )
    raw_bytes = json.dumps(
        {
            "provider": "stock_zh_a_minute",
            "symbol": symbol,
            "period": period,
            "records": records,
        },
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    if raw_path is not None:
        _write_raw_response(raw_path, raw_bytes)
    points: list[MinutePoint] = []
    for row in records:
        timestamp = str(row["day"])
        actual_date, actual_time = timestamp.split(" ", 1)
        points.append(
            MinutePoint(
                time=_normalize_minute_time(actual_time),
                price=float(row["close"]),
                volume=int(float(row["volume"])),
                amount=float(row["amount"]),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
            )
        )
    points = _exchange_session_points(points)
    if not points:
        raise RuntimeError("AKShare returned no exchange-session minute rows")
    actual_date = actual_date.replace("-", "")
    endpoint = "akshare.stock_zh_a_minute"
    return {
        "source": "akshare",
        "date": actual_date,
        "period": f"akshare-{period}m",
        "points": points,
        "raw_count": len(points),
        "last_price": points[-1].price,
        "prev_close": None,
        "high": max(p.high if p.high is not None else p.price for p in points),
        "low": min(p.low if p.low is not None else p.price for p in points),
        "endpoint": endpoint,
        "request": {"symbol": symbol, "period": period, "trade_date": trade_date},
    }


def cumulative_to_delta(points: list[MinutePoint]) -> list[MinutePoint]:
    deltas: list[MinutePoint] = []
    prev_volume = 0
    prev_amount = 0.0
    for point in points:
        deltas.append(
            MinutePoint(
                time=point.time,
                price=point.price,
                volume=max(0, point.volume - prev_volume),
                amount=max(0.0, point.amount - prev_amount),
                open=point.open,
                high=point.high,
                low=point.low,
                close=point.close,
            )
        )
        prev_volume = point.volume
        prev_amount = point.amount
    return deltas


def vwap(points: list[MinutePoint], cumulative: bool) -> float | None:
    if not points:
        return None
    if cumulative:
        # Tencent minute endpoint returns cumulative lots, not shares.
        vol = points[-1].volume * 100
        amount = points[-1].amount
    else:
        vol = sum(p.volume for p in points)
        amount = sum(p.amount for p in points)
    if vol <= 0:
        return None
    return amount / vol


def window_minutes(
    points: list[MinutePoint], minutes: int, cumulative: bool
) -> dict[str, Any]:
    if len(points) < 2:
        return {"available": False, "reason": "not enough points"}
    window = points[-minutes:] if len(points) >= minutes else points[:]
    price_low = min(p.low if p.low is not None else p.price for p in window)
    price_high = max(p.high if p.high is not None else p.price for p in window)
    last_price = points[-1].price
    day_low = min(p.low if p.low is not None else p.price for p in points)
    day_high = max(p.high if p.high is not None else p.price for p in points)
    before = points[: -len(window)] if len(points) > len(window) else []
    prior_low = (
        min((p.low if p.low is not None else p.price) for p in before)
        if before
        else math.inf
    )
    made_new_low = price_low < prior_low

    if cumulative:
        delta_window = cumulative_to_delta(points)[-len(window) :]
        amount = sum(p.amount for p in delta_window)
        volume = sum(p.volume for p in delta_window) * 100
        window_vwap = amount / volume if volume else None
        window_volume = int(volume)
        day_volume = points[-1].volume * 100
    else:
        window_vwap = vwap(window, cumulative=False)
        window_volume = sum(p.volume for p in window)
        day_volume = sum(p.volume for p in points)

    # 尾盘抢筹证据（TODO 189）：窗口量能占全天比 + 现价距全天高点。
    # 量能此前只内部用于 vwap，摘要不携带——工件消费方无法判定放量。
    window_volume_share = (
        window_volume / day_volume
        if window_volume is not None and day_volume and day_volume > 0
        else None
    )
    last_vs_day_high_pct = (
        round((last_price / day_high - 1) * 100, 3) if day_high else None
    )

    return {
        "available": True,
        "points": len(window),
        "start_time": window[0].time,
        "end_time": window[-1].time,
        "low": round(price_low, 4),
        "high": round(price_high, 4),
        "made_new_low": made_new_low,
        "last_vs_window_low_pct": round((last_price / price_low - 1) * 100, 3)
        if price_low
        else None,
        "last_vs_day_low_pct": round((last_price / day_low - 1) * 100, 3)
        if day_low
        else None,
        "day_low": round(day_low, 4),
        "day_high": round(day_high, 4),
        "vwap": round(window_vwap, 4) if window_vwap else None,
        "last_above_window_vwap": bool(window_vwap and last_price >= window_vwap),
        "window_volume": window_volume,
        "day_volume": day_volume,
        "window_volume_share": (
            round(window_volume_share, 4) if window_volume_share is not None else None
        ),
        "last_vs_day_high_pct": last_vs_day_high_pct,
    }


def summarize_source(source: dict[str, Any], cumulative: bool) -> dict[str, Any]:
    points: list[MinutePoint] = source["points"]
    whole_vwap = vwap(points, cumulative=cumulative)
    last = points[-1].price
    path_low = min(p.low if p.low is not None else p.price for p in points)
    path_high = max(p.high if p.high is not None else p.price for p in points)
    low = float(source.get("low") or path_low)
    high = float(source.get("high") or path_high)
    low_point = min(points, key=lambda p: p.low if p.low is not None else p.price)
    high_point = max(points, key=lambda p: p.high if p.high is not None else p.price)
    low_time = low_point.time if abs(path_low - low) < 1e-9 else "quote"
    high_time = high_point.time if abs(path_high - high) < 1e-9 else "quote"

    return {
        "source": source["source"],
        "date": source.get("date"),
        "quote_time": source.get("quote_time"),
        "period": source.get("period", "minute"),
        "points": len(points),
        "last": round(last, 4),
        "prev_close": source.get("prev_close"),
        "high": round(high, 4),
        "high_time": high_time,
        "low": round(low, 4),
        "low_time": low_time,
        "vwap": round(whole_vwap, 4) if whole_vwap else None,
        "last_above_vwap": bool(whole_vwap and last >= whole_vwap),
        "last_vs_low_pct": round((last / low - 1) * 100, 3) if low else None,
        "windows": {
            "15m": window_minutes(points, 15, cumulative=cumulative),
            "30m": window_minutes(points, 30, cumulative=cumulative),
        },
    }


def _summarize_aligned_sources(
    sources: list[tuple[dict[str, Any], bool]],
) -> list[dict[str, Any]]:
    aligned = [(dict(source), cumulative) for source, cumulative in sources]
    if len(aligned) == 2:
        first_points = aligned[0][0].get("points")
        second_points = aligned[1][0].get("points")
        same_date = aligned[0][0].get("date") == aligned[1][0].get("date")
        if (
            same_date
            and isinstance(first_points, list)
            and first_points
            and isinstance(second_points, list)
            and second_points
        ):
            first_end = _normalize_minute_time(first_points[-1].time)
            second_end = _normalize_minute_time(second_points[-1].time)
            first_clock = dt.datetime.strptime(first_end, "%H%M%S")
            second_clock = dt.datetime.strptime(second_end, "%H%M%S")
            lag_seconds = abs((first_clock - second_clock).total_seconds())
            if lag_seconds <= 60:
                common_end = min(first_end, second_end)
                clipped: list[tuple[dict[str, Any], bool, list[MinutePoint]]] = []
                for source, cumulative in aligned:
                    points = [
                        point
                        for point in source["points"]
                        if _normalize_minute_time(point.time) <= common_end
                    ]
                    if not points:
                        clipped = []
                        break
                    clipped.append((source, cumulative, points))
                common_times: set[str] | None = None
                for _, _, points in clipped:
                    times = {_normalize_minute_time(point.time) for point in points}
                    common_times = (
                        times if common_times is None else common_times & times
                    )
                normalized: list[tuple[dict[str, Any], bool]] = []
                for source, cumulative, points in clipped:
                    if common_times is not None and len(common_times) >= 2:
                        shared_start = min(common_times)
                        selected = [
                            point
                            for point in points
                            if _normalize_minute_time(point.time) in common_times
                        ]
                        shared_points = selected
                        if cumulative:
                            anchor = next(
                                (
                                    point
                                    for point in reversed(points)
                                    if _normalize_minute_time(point.time) < shared_start
                                ),
                                None,
                            )
                            if anchor is not None:
                                selected.insert(0, anchor)
                        points = selected
                    else:
                        shared_points = points
                    if not points:
                        normalized = []
                        break
                    # 极值必须取自最终输出的那批点，否则 summary 里 points/vwap/
                    # windows 来自对齐序列、high/low 却可能来自序列之外的某根 K 线，
                    # 工件内部不自洽，而这两个极值正是下游跨源一致性判定的输入。
                    # 注意用 shared_points：累计 VWAP 的起算锚（anchor）属于计量基准，
                    # 落在共同窗口之外，不应参与极值。
                    extreme_points = shared_points or points
                    path_high = max(
                        point.high if point.high is not None else point.price
                        for point in extreme_points
                    )
                    path_low = min(
                        point.low if point.low is not None else point.price
                        for point in extreme_points
                    )
                    # 口径统一：fetch_tencent 的 high/low 来自 qt 快照官方高低点，
                    # 而腾讯分钟接口只有价格序列 —— 若在这里用「分钟收盘价最大值」
                    # 覆盖，双源比较就变成「腾讯代理口径 vs 东财官方 OHLC」，日内
                    # 极值发生在分钟内部时的口径差会被当成供应商分歧 fail-closed
                    # 拒掉（2026-10-21 600183.SH 实测：qt 官方与 akshare OHLC 分毫
                    # 不差，代理口径却差 0.26%）。官方极值只在快照恰好覆盖共同窗口
                    # （quote_time == common_end）且包含路径极值（官方 high >= 路径
                    # 最大价、官方 low <= 路径最小价，违反即快照陈旧）时保留；其余
                    # 情况回退上面的对齐点重算，不做半官方半代理的混合口径。
                    raw_official_high = source.get("high")
                    raw_official_low = source.get("low")
                    official_high = (
                        float(raw_official_high)
                        if isinstance(raw_official_high, Real)
                        and not isinstance(raw_official_high, bool)
                        else None
                    )
                    official_low = (
                        float(raw_official_low)
                        if isinstance(raw_official_low, Real)
                        and not isinstance(raw_official_low, bool)
                        else None
                    )
                    official_pair_usable = (
                        source.get("quote_time") == common_end
                        and official_high is not None
                        and official_low is not None
                        and official_high >= path_high
                        and official_low <= path_low
                    )
                    source["points"] = points
                    source["last_price"] = points[-1].price
                    if (
                        official_pair_usable
                        and official_high is not None
                        and official_low is not None
                    ):
                        source["high"] = official_high
                        source["low"] = official_low
                    else:
                        source["high"] = path_high
                        source["low"] = path_low
                    source["quote_time"] = common_end
                    normalized.append((source, cumulative))
                if normalized:
                    aligned = normalized
    return [
        summarize_source(source, cumulative=cumulative)
        for source, cumulative in aligned
    ]


def _summary_window_identity(
    summary: dict[str, Any],
) -> tuple[tuple[object, object, object], tuple[object, object, object]]:
    windows = summary.get("windows")
    if not isinstance(windows, dict):
        empty = (None, None, None)
        return (empty, empty)
    identities: list[tuple[object, object, object]] = []
    for key in ("15m", "30m"):
        window = windows.get(key)
        if isinstance(window, dict):
            identities.append(
                (
                    window.get("points"),
                    window.get("start_time"),
                    window.get("end_time"),
                )
            )
        else:
            identities.append((None, None, None))
    return (identities[0], identities[1])


LAST_DIFF_PCT_TOLERANCE = 0.05
EXTREME_DIFF_PCT_TOLERANCE = 0.15
VWAP_DIFF_PCT_TOLERANCE = 0.15


def _field_status(
    summaries: Sequence[Mapping[str, Any]],
    *,
    last_diff_pct: float,
    high_diff_pct: float,
    low_diff_pct: float,
) -> dict[str, Any]:
    """逐字段报告两源可比性，供下游按字段消费。

    返回 dict 除字段 label 外携带私有键 ``_merged_windows``（批次 46 新低
    翻转经容忍合并的窗口清单），由 cross_validate 上提后从 field_status
    中移除 —— 对外形状保持封闭的 字段→label 映射。

    为什么需要它：整体 status 是「每个字段都要过」的合取，而下游真正读的只有
    vwap / last_above_vwap / made_new_low。日内极值天然带供应商口径差异，
    用它一票否决整条 artifact，等于让一个从未被消费的字段去否决被消费的字段
    —— 这是粒度错误，不是阈值问题。本函数不做任何新判据，只是把同一个比较
    按字段拆开报告；阈值与 cross_validate 完全一致。
    """

    def label(ok: bool) -> str:
        return "available" if ok else "conflict"

    def numeric_agrees(key: str, tolerance: float) -> bool:
        values: list[float] = []
        for summary in summaries:
            value = summary.get(key)
            if isinstance(value, bool) or not isinstance(value, Real):
                return False
            number = float(value)
            if not math.isfinite(number) or number <= 0:
                return False
            values.append(number)
        if len(values) != 2:
            return False
        return (max(values) / min(values) - 1) * 100 <= tolerance

    def boolean_agrees(key: str) -> bool:
        values = [summary.get(key) for summary in summaries]
        return (
            len(values) == 2
            and all(isinstance(value, bool) for value in values)
            and values[0] == values[1]
        )

    def window_boolean_agrees(key: str) -> tuple[str, bool]:
        """批次 46：新低字段翻转在 tick 噪声带内合并取或（见 helper）。"""

        entries: list[object] = []
        for summary in summaries:
            windows = summary.get("windows")
            entry = windows.get(key) if isinstance(windows, Mapping) else None
            entries.append(entry)
        return window_new_low_verdict(entries)

    verdict_15m, merged_15m = window_boolean_agrees("15m")
    verdict_30m, merged_30m = window_boolean_agrees("30m")
    return {
        "last": label(last_diff_pct <= LAST_DIFF_PCT_TOLERANCE),
        "high": label(high_diff_pct <= EXTREME_DIFF_PCT_TOLERANCE),
        "low": label(low_diff_pct <= EXTREME_DIFF_PCT_TOLERANCE),
        "vwap": label(numeric_agrees("vwap", VWAP_DIFF_PCT_TOLERANCE)),
        "last_above_vwap": label(boolean_agrees("last_above_vwap")),
        "new_low_15m": verdict_15m,
        "new_low_30m": verdict_30m,
        "_merged_windows": [
            key for key, merged in (("15m", merged_15m), ("30m", merged_30m)) if merged
        ],
    }


def cross_validate(
    summaries: list[dict[str, Any]], expected_date: str | None = None
) -> dict[str, Any]:
    candidates = [s for s in summaries if "last" in s]
    usable = []
    for summary in candidates:
        try:
            values = [float(summary[key]) for key in ("last", "high", "low")]
        except (KeyError, TypeError, ValueError):
            continue
        if all(math.isfinite(value) for value in values) and (
            expected_date is None or summary.get("date")
        ):
            usable.append(summary)
    if expected_date and any(
        s.get("date") and str(s["date"]) != expected_date for s in usable
    ):
        return {
            "status": "stale",
            "allowed_for_signal": False,
            "usable_sources": len(usable),
            "note": "source returned a different trading date than requested",
        }
    if not usable:
        return {
            "status": "unavailable",
            "allowed_for_signal": False,
            "usable_sources": 0,
            "note": "no source available",
        }
    if len(usable) == 1:
        return {
            "status": "single_source",
            "allowed_for_signal": False,
            "usable_sources": len(usable),
            "note": "only one source available; path is useful but not cross-validated",
        }
    if len({_summary_window_identity(summary) for summary in usable}) != 1:
        return {
            "status": "conflict",
            "allowed_for_signal": False,
            "usable_sources": len(usable),
            "reason": "window_mismatch",
            "note": "source intraday windows are not aligned",
        }

    last_prices = [s["last"] for s in usable]
    highs = [s["high"] for s in usable]
    lows = [s["low"] for s in usable]
    last_diff_pct = (
        (max(last_prices) / min(last_prices) - 1) * 100
        if min(last_prices)
        else math.inf
    )
    high_diff_pct = (max(highs) / min(highs) - 1) * 100 if min(highs) else math.inf
    low_diff_pct = (max(lows) / min(lows) - 1) * 100 if min(lows) else math.inf

    ok = (
        last_diff_pct <= LAST_DIFF_PCT_TOLERANCE
        and high_diff_pct <= EXTREME_DIFF_PCT_TOLERANCE
        and low_diff_pct <= EXTREME_DIFF_PCT_TOLERANCE
    )
    field_status = _field_status(
        usable,
        last_diff_pct=last_diff_pct,
        high_diff_pct=high_diff_pct,
        low_diff_pct=low_diff_pct,
    )
    # 合并窗口清单上提为 validation 顶层键（snapshot 白名单内的可选键），
    # field_status 本身保持封闭的 字段→label 形状，消费端零改动。
    merged_windows = field_status.pop("_merged_windows")
    return {
        "status": "available" if ok else "conflict",
        "allowed_for_signal": ok,
        "usable_sources": len(usable),
        "last_diff_pct": round(last_diff_pct, 4),
        "high_diff_pct": round(high_diff_pct, 4),
        "low_diff_pct": round(low_diff_pct, 4),
        # 整体 status 仍按最严合取判；field_status 只回答「哪个字段两源可比」，
        # 让下游按自己真正消费的字段取用，而不是被无关字段连坐。
        "field_status": field_status,
        "new_low_merged_windows": merged_windows,
    }


def human_report(result: dict[str, Any]) -> str:
    lines = [
        f"标的: {result['thscode']}",
        f"交易日: {result['trade_date']}",
        f"校验: {result['validation']['status']} | 可用源: {result['validation']['usable_sources']}",
    ]
    for summary in result["sources"]:
        if "error" in summary:
            lines.append(f"{summary['source']}: 失败 - {summary['error']}")
            continue
        lines.append(
            f"{summary['source']}: last {summary['last']}, high {summary['high']}({summary['high_time']}), "
            f"low {summary['low']}({summary['low_time']}), VWAP {summary['vwap']}, "
            f"last>VWAP {summary['last_above_vwap']}, 离低点 {summary['last_vs_low_pct']}%"
        )
        for key in ("15m", "30m"):
            w = summary["windows"][key]
            if not w.get("available"):
                continue
            lines.append(
                f"  {key}: {w['start_time']}-{w['end_time']} 新低={w['made_new_low']} "
                f"低={w['low']} 高={w['high']} 离日低={w['last_vs_day_low_pct']}% "
                f"last>窗口VWAP={w['last_above_window_vwap']}"
            )
    return "\n".join(lines)


def _raw_provenance_entry(
    *,
    source: str,
    raw_path: Path | None,
    endpoint: str,
    request: dict[str, Any],
    collected_at: dt.datetime,
    error: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "source": source,
        "endpoint": endpoint,
        "request": request,
        "collected_at": collected_at.isoformat(),
    }
    if raw_path is not None and raw_path.is_file():
        entry["path"] = (
            f"raw/{raw_path.parent.name}/{raw_path.name}"
            if raw_path.parent.parent.name == "raw"
            else f"{raw_path.parent.name}/{raw_path.name}"
        )
        entry["sha256"] = "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest()
    if error is not None:
        entry["error"] = error
    return entry


def build_probe_artifact(
    result: dict[str, Any],
    *,
    generated_at: dt.datetime,
    raw_provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if (
        not isinstance(generated_at, dt.datetime)
        or generated_at.tzinfo is None
        or generated_at.utcoffset() is None
    ):
        raise ValueError("generated_at must be timezone-aware")
    artifact = dict(result)
    if raw_provenance is None:
        artifact["schema_version"] = 1
    else:
        artifact["schema_version"] = 2
        artifact["raw_provenance"] = raw_provenance
    artifact["artifact_type"] = "intraday_probe"
    artifact["generated_at"] = generated_at.isoformat()
    return artifact


def minute_bar_rows(
    *,
    thscode: str,
    trade_date_compact: str,
    source_results: list[tuple[dict[str, Any], bool] | dict[str, Any]],
) -> list[dict[str, Any]]:
    """把抓到的分钟点归一化成 ``minute_bars`` 行（累计量 → 逐分钟增量）。

    source 字符串直接用抓取方的规范名（tencent/akshare）——与 source_status
    的来源身份同一口径；逐行不伪造：缺时间戳/缺价格的点直接丢弃。
    """

    rows: list[dict[str, Any]] = []
    for item in source_results:
        if not isinstance(item, tuple):
            continue
        source, cumulative = item
        points = source.get("points")
        if not isinstance(points, list) or not points:
            continue
        source_name = source.get("source")
        if not isinstance(source_name, str) or not source_name:
            continue
        normalized = cumulative_to_delta(points) if cumulative else points
        date_text = str(source.get("date") or trade_date_compact).replace("-", "")
        try:
            session_date = dt.datetime.strptime(date_text, "%Y%m%d").date()
        except ValueError:
            continue
        for point in normalized:
            # 坏时间戳的点直接丢弃（抓取层噪声），不伪造分钟行。
            try:
                clock = _minute_timestamp(session_date, point.time)
            except ValueError:
                continue
            if clock is None:
                continue
            close = point.close if point.close is not None else point.price
            rows.append(
                {
                    "thscode": thscode,
                    # sidecar 是 JSON：datetime 序列化为 ISO 字符串，
                    # 入库方（心跳）负责还原为 TIMESTAMP。
                    "timestamp": clock.isoformat(),
                    "open": point.open,
                    "high": point.high,
                    "low": point.low,
                    "close": close,
                    # 腾讯累计量已折成逐分钟增量股数；东财本就是逐分钟量。
                    "volume": int(point.volume * 100) if cumulative else point.volume,
                    "turnover": point.amount,
                    "source": source_name,
                }
            )
    return rows


def _minute_timestamp(session_date: dt.date, raw_time: str) -> dt.datetime | None:
    normalized = _normalize_minute_time(raw_time)
    for pattern in ("%H%M%S", "%H%M"):
        try:
            clock = dt.datetime.strptime(normalized, pattern).time()
        except ValueError:
            continue
        return dt.datetime.combine(session_date, clock)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="A-share intraday minute probe")
    parser.add_argument(
        "code", help="A-share code, e.g. 002837, sz002837, or 002837.SZ"
    )
    parser.add_argument(
        "--date",
        default=dt.datetime.now(TZ).strftime("%Y%m%d"),
        help="trade date YYYYMMDD",
    )
    parser.add_argument(
        "--period",
        default="1",
        choices=["1", "5", "15", "30", "60"],
        help="minute period",
    )
    parser.add_argument(
        "--source",
        default="both",
        choices=["both", "tencent", "akshare"],
    )
    parser.add_argument(
        "--raw-dir",
        default=None,
        help="directory for immutable provider response bytes",
    )
    parser.add_argument(
        "--minute-bars-out",
        default=None,
        help=(
            "optional JSON sidecar path: normalized per-minute rows for the "
            "heartbeat to persist into minute_bars (probe never opens DuckDB)"
        ),
    )
    parser.add_argument(
        "--pretty", action="store_true", help="print human-readable summary"
    )
    args = parser.parse_args()

    thscode, tencent_code, eastmoney_code = normalize_code(args.code)
    source_results: list[tuple[dict[str, Any], bool] | dict[str, Any]] = []
    raw_provenance: dict[str, Any] | None = {} if args.raw_dir else None
    raw_dir = Path(args.raw_dir).resolve() if args.raw_dir else None
    collected_at = dt.datetime.now(dt.timezone.utc)

    def raw_path_for(source: str) -> Path | None:
        if raw_dir is None:
            return None
        return raw_dir / f"{source}.response.json"

    if args.source in ("both", "tencent"):
        raw_path = raw_path_for("tencent")
        try:
            source = fetch_tencent(tencent_code, raw_path=raw_path)
            source_results.append((source, True))
            if raw_provenance is not None:
                raw_provenance["tencent"] = _raw_provenance_entry(
                    source="tencent",
                    raw_path=raw_path,
                    endpoint=str(source["endpoint"]),
                    request=dict(source["request"]),
                    collected_at=collected_at,
                )
        except Exception as exc:  # noqa: BLE001 - command-line diagnostic tool
            source_results.append({"source": "tencent", "error": str(exc)})
            if raw_provenance is not None:
                raw_provenance["tencent"] = _raw_provenance_entry(
                    source="tencent",
                    raw_path=raw_path,
                    endpoint=f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={tencent_code}",
                    request={"code": tencent_code},
                    collected_at=collected_at,
                    error=str(exc),
                )

    if args.source in ("both", "akshare"):
        raw_path = raw_path_for("akshare")
        try:
            source = fetch_akshare(
                tencent_code,
                args.date,
                args.period,
                raw_path=raw_path,
            )
            source_results.append((source, False))
            if raw_provenance is not None:
                raw_provenance["akshare"] = _raw_provenance_entry(
                    source="akshare",
                    raw_path=raw_path,
                    endpoint=str(source["endpoint"]),
                    request=dict(source["request"]),
                    collected_at=collected_at,
                )
        except Exception as exc:  # noqa: BLE001 - command-line diagnostic tool
            source_results.append({"source": "akshare", "error": str(exc)})
            if raw_provenance is not None:
                raw_provenance["akshare"] = _raw_provenance_entry(
                    source="akshare",
                    raw_path=raw_path,
                    endpoint="akshare.stock_zh_a_minute",
                    request={
                        "symbol": tencent_code,
                        "period": args.period,
                        "trade_date": args.date,
                    },
                    collected_at=collected_at,
                    error=str(exc),
                )

    aligned_summaries = iter(
        _summarize_aligned_sources(
            [item for item in source_results if isinstance(item, tuple)]
        )
    )
    summaries = [
        next(aligned_summaries) if isinstance(item, tuple) else item
        for item in source_results
    ]
    result = {
        "ok": any("error" not in s for s in summaries),
        "thscode": thscode,
        "tencent_code": tencent_code,
        "eastmoney_code": eastmoney_code,
        "trade_date": args.date,
        "validation": cross_validate(
            [s for s in summaries if "error" not in s], expected_date=args.date
        ),
        "sources": summaries,
    }
    result["signal_ready"] = bool(result["validation"].get("allowed_for_signal"))
    artifact = build_probe_artifact(
        result,
        generated_at=dt.datetime.now(dt.timezone.utc),
        raw_provenance=raw_provenance,
    )

    if args.minute_bars_out:
        # 分钟线落库暂存（TODO 189 数据基建）：归一化的逐分钟行交给心跳统一
        # 写 minute_bars（probe 子进程不直接开 DuckDB——单写者约束归心跳）。
        rows = minute_bar_rows(
            thscode=thscode,
            trade_date_compact=args.date,
            source_results=source_results,
        )
        if rows:
            sidecar = Path(args.minute_bars_out)
            sidecar.parent.mkdir(parents=True, exist_ok=True)
            sidecar.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "thscode": thscode,
                        "trade_date": args.date,
                        "rows": rows,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                encoding="utf-8",
            )

    if args.pretty:
        print(human_report(result))
    else:
        print(json.dumps(artifact, ensure_ascii=False, separators=(",", ":")))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
