#!/usr/bin/env python3
"""Probe A-share intraday minute data from Tencent and Eastmoney.

This tool intentionally uses only stdlib modules so it can run inside Codex
automation without extra package installs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import ssl
import subprocess
import urllib.request
from dataclasses import dataclass
from typing import Any


TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Shanghai")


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


def http_json(url: str, timeout: float = 8.0, curl_fallback: bool = False) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 a-share-intraday-probe/1.0",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        # Some local Python installs fail on enterprise/self-signed chains while
        # curl works. Retry with an unverified context for public quote endpoints.
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
            if curl_fallback:
                output = subprocess.check_output(
                    ["curl", "-sL", "--compressed", url],
                    text=True,
                    timeout=timeout + 4,
                )
                return json.loads(output)
            raise
        context = ssl._create_unverified_context()
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            if not curl_fallback:
                raise

    if curl_fallback:
        output = subprocess.check_output(
            ["curl", "-sL", "--compressed", url],
            text=True,
            timeout=timeout + 4,
        )
        return json.loads(output)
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
    if abs((point_value - quote_value).total_seconds()) >= 60:
        raise ValueError("Tencent quote window end does not match quote timestamp")
    return point_token


def fetch_tencent(tencent_code: str) -> dict[str, Any]:
    url = f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={tencent_code}"
    payload = http_json(url, curl_fallback=True)
    branch = payload.get("data", {}).get(tencent_code, {})
    rows = branch.get("data", {}).get("data") or []
    quote = branch.get("qt", {}).get(tencent_code) or []
    if not rows:
        raise RuntimeError("Tencent returned no minute rows")

    points = parse_tencent_rows(rows)
    trade_date = branch.get("data", {}).get("date")
    provider_quote_time = _normalize_tencent_quote_time(quote[30] if len(quote) > 30 else None, trade_date)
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
        "last_price": float(quote[3]) if len(quote) > 3 and quote[3] else points[-1].price,
        "prev_close": float(quote[4]) if len(quote) > 4 and quote[4] else None,
        "high": float(quote[33]) if len(quote) > 33 and quote[33] else max(p.price for p in points),
        "low": float(quote[34]) if len(quote) > 34 and quote[34] else min(p.price for p in points),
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


def fetch_eastmoney(eastmoney_code: str, trade_date: str, period: str) -> dict[str, Any]:
    if period == "1":
        trends_url = (
            "https://push2.eastmoney.com/api/qt/stock/trends2/get"
            f"?secid={eastmoney_code}"
            "&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58"
            "&iscr=0&iscca=0&ndays=1"
        )
        payload = http_json(trends_url, curl_fallback=True)
        data = payload.get("data") or {}
        trends = data.get("trends") or []
        if trends:
            points = parse_eastmoney_trends(trends)
            actual_date = _date_from_eastmoney_timestamp(trends[0].split(",", 1)[0])
            return {
                "source": "eastmoney",
                "date": actual_date,
                "period": "trends-1m",
                "points": points,
                "raw_count": len(trends),
                "last_price": points[-1].price,
                "prev_close": data.get("preClose"),
                "high": max((p.high if p.high is not None else p.price) for p in points),
                "low": min((p.low if p.low is not None else p.price) for p in points),
            }

    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={eastmoney_code}"
        "&fields1=f1,f2,f3,f4,f5,f6"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
        f"&klt={period}&fqt=1&beg={trade_date}&end={trade_date}&lmt=600"
    )
    payload = http_json(url)
    data = payload.get("data") or {}
    klines = data.get("klines") or []
    if not klines:
        raise RuntimeError("Eastmoney returned no kline rows")
    points = parse_eastmoney_klines(klines)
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


def window_minutes(points: list[MinutePoint], minutes: int, cumulative: bool) -> dict[str, Any]:
    if len(points) < 2:
        return {"available": False, "reason": "not enough points"}
    window = points[-minutes:] if len(points) >= minutes else points[:]
    price_low = min(p.low if p.low is not None else p.price for p in window)
    price_high = max(p.high if p.high is not None else p.price for p in window)
    last_price = points[-1].price
    day_low = min(p.low if p.low is not None else p.price for p in points)
    day_high = max(p.high if p.high is not None else p.price for p in points)
    before = points[:-len(window)] if len(points) > len(window) else []
    prior_low = min((p.low if p.low is not None else p.price) for p in before) if before else math.inf
    made_new_low = price_low < prior_low

    if cumulative:
        delta_window = cumulative_to_delta(points)[-len(window):]
        amount = sum(p.amount for p in delta_window)
        volume = sum(p.volume for p in delta_window) * 100
        window_vwap = amount / volume if volume else None
    else:
        window_vwap = vwap(window, cumulative=False)

    return {
        "available": True,
        "points": len(window),
        "start_time": window[0].time,
        "end_time": window[-1].time,
        "low": round(price_low, 4),
        "high": round(price_high, 4),
        "made_new_low": made_new_low,
        "last_vs_window_low_pct": round((last_price / price_low - 1) * 100, 3) if price_low else None,
        "last_vs_day_low_pct": round((last_price / day_low - 1) * 100, 3) if day_low else None,
        "day_low": round(day_low, 4),
        "day_high": round(day_high, 4),
        "vwap": round(window_vwap, 4) if window_vwap else None,
        "last_above_window_vwap": bool(window_vwap and last_price >= window_vwap),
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


def cross_validate(summaries: list[dict[str, Any]], expected_date: str | None = None) -> dict[str, Any]:
    candidates = [s for s in summaries if "last" in s]
    usable = []
    for summary in candidates:
        try:
            values = [float(summary[key]) for key in ("last", "high", "low")]
        except (KeyError, TypeError, ValueError):
            continue
        if all(math.isfinite(value) for value in values) and (expected_date is None or summary.get("date")):
            usable.append(summary)
    if expected_date and any(s.get("date") and str(s["date"]) != expected_date for s in usable):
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

    last_prices = [s["last"] for s in usable]
    highs = [s["high"] for s in usable]
    lows = [s["low"] for s in usable]
    last_diff_pct = (max(last_prices) / min(last_prices) - 1) * 100 if min(last_prices) else math.inf
    high_diff_pct = (max(highs) / min(highs) - 1) * 100 if min(highs) else math.inf
    low_diff_pct = (max(lows) / min(lows) - 1) * 100 if min(lows) else math.inf

    ok = last_diff_pct <= 0.05 and high_diff_pct <= 0.15 and low_diff_pct <= 0.15
    return {
        "status": "available" if ok else "conflict",
        "allowed_for_signal": ok,
        "usable_sources": len(usable),
        "last_diff_pct": round(last_diff_pct, 4),
        "high_diff_pct": round(high_diff_pct, 4),
        "low_diff_pct": round(low_diff_pct, 4),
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


def build_probe_artifact(result: dict[str, Any], *, generated_at: dt.datetime) -> dict[str, Any]:
    if not isinstance(generated_at, dt.datetime) or generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("generated_at must be timezone-aware")
    artifact = dict(result)
    artifact["schema_version"] = 1
    artifact["artifact_type"] = "intraday_probe"
    artifact["generated_at"] = generated_at.isoformat()
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description="A-share intraday minute probe")
    parser.add_argument("code", help="A-share code, e.g. 002837, sz002837, or 002837.SZ")
    parser.add_argument("--date", default=dt.datetime.now(TZ).strftime("%Y%m%d"), help="trade date YYYYMMDD")
    parser.add_argument("--period", default="1", choices=["1", "5", "15", "30", "60"], help="Eastmoney kline period")
    parser.add_argument("--source", default="both", choices=["both", "tencent", "eastmoney"])
    parser.add_argument("--pretty", action="store_true", help="print human-readable summary")
    args = parser.parse_args()

    thscode, tencent_code, eastmoney_code = normalize_code(args.code)
    summaries: list[dict[str, Any]] = []

    if args.source in ("both", "tencent"):
        try:
            summaries.append(summarize_source(fetch_tencent(tencent_code), cumulative=True))
        except Exception as exc:  # noqa: BLE001 - command-line diagnostic tool
            summaries.append({"source": "tencent", "error": str(exc)})

    if args.source in ("both", "eastmoney"):
        try:
            summaries.append(summarize_source(fetch_eastmoney(eastmoney_code, args.date, args.period), cumulative=False))
        except Exception as exc:  # noqa: BLE001 - command-line diagnostic tool
            summaries.append({"source": "eastmoney", "error": str(exc)})

    result = {
        "ok": any("error" not in s for s in summaries),
        "thscode": thscode,
        "tencent_code": tencent_code,
        "eastmoney_code": eastmoney_code,
        "trade_date": args.date,
        "validation": cross_validate([s for s in summaries if "error" not in s], expected_date=args.date),
        "sources": summaries,
    }
    result["signal_ready"] = bool(result["validation"].get("allowed_for_signal"))
    artifact = build_probe_artifact(result, generated_at=dt.datetime.now(dt.timezone.utc))

    if args.pretty:
        print(human_report(result))
    else:
        print(json.dumps(artifact, ensure_ascii=False, separators=(",", ":")))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
