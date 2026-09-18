import pytest
import pandas as pd
import json
import sys

from tools.a_share_intraday_probe import (
    MinutePoint,
    _normalize_tencent_quote_time,
    _summarize_aligned_sources,
    _tencent_quote_window_end,
    cross_validate,
    parse_eastmoney_klines,
    parse_eastmoney_trends,
    parse_tencent_rows,
    fetch_akshare,
)


def test_tencent_quote_time_splits_matching_date_prefix():
    assert _normalize_tencent_quote_time("20260828104439", "20260828") == "104439"


def test_tencent_quote_time_rejects_mismatched_date_prefix():
    with pytest.raises(ValueError, match="date"):
        _normalize_tencent_quote_time("20260827104439", "20260828")


@pytest.mark.parametrize("value", ["104439", "10:44:39", "broken"])
def test_tencent_quote_time_rejects_non_provider_timestamp(value):
    with pytest.raises(ValueError, match="timestamp"):
        _normalize_tencent_quote_time(value, "20260828")


def test_tencent_minute_rows_normalize_hhmm_to_hhmmss():
    assert parse_tencent_rows(["1049 1.1 100 110"])[0].time == "104900"


def test_eastmoney_minute_rows_normalize_hhmm_to_hhmmss():
    row = "2026-08-28 10:49,1.0,1.1,1.2,0.9,100,110"

    assert parse_eastmoney_klines([row])[0].time == "104900"


def test_eastmoney_trend_rows_normalize_hhmm_to_hhmmss():
    row = "2026-08-28 10:49,1.0,1.1,1.2,0.9,100,110"

    assert parse_eastmoney_trends([row])[0].time == "104900"


def test_tencent_quote_window_uses_the_matching_minute_endpoint():
    assert _tencent_quote_window_end("105315", "105400") == "105400"


def test_tencent_quote_window_rejects_a_distant_minute_endpoint():
    with pytest.raises(ValueError, match="window"):
        _tencent_quote_window_end("105315", "105500")


def test_20260831_tencent_160054_quote_rejects_153000_minute_endpoint():
    with pytest.raises(ValueError, match="window end"):
        _tencent_quote_window_end("160054", "153000")


def test_tencent_lunch_quote_accepts_morning_close_minute_endpoint():
    assert _tencent_quote_window_end("120500", "113000") == "113000"


def test_tencent_post_close_quote_accepts_exchange_close_minute_endpoint():
    assert _tencent_quote_window_end("151200", "150000") == "150000"


def test_akshare_minute_adapter_persists_raw_records(monkeypatch, tmp_path):
    class FakeAkshare:
        @staticmethod
        def stock_zh_a_minute(**_kwargs):
            return pd.DataFrame(
                [
                    {
                        "day": "2026-09-13 10:00",
                        "open": 20.0,
                        "high": 20.2,
                        "low": 19.9,
                        "close": 20.1,
                        "volume": 1000,
                        "amount": 20100.0,
                    },
                    {
                        "day": "2026-09-14 10:00",
                        "open": 10.0,
                        "high": 10.2,
                        "low": 9.9,
                        "close": 10.1,
                        "volume": 1000,
                        "amount": 10100.0,
                    },
                ]
            )

    monkeypatch.setitem(__import__("sys").modules, "akshare", FakeAkshare)
    raw_path = tmp_path / "akshare.response.json"

    result = fetch_akshare(
        "sz002185",
        "20260914",
        "1",
        raw_path=raw_path,
    )

    assert result["source"] == "akshare"
    assert result["date"] == "20260914"
    assert result["points"][0].time == "100000"
    assert len(result["points"]) == 1
    assert raw_path.is_file()


def test_default_both_source_uses_tencent_and_akshare_only(
    monkeypatch, tmp_path, capsys
):
    calls = []

    def fake_tencent(code, *, raw_path=None):
        calls.append("tencent")
        return {
            "source": "tencent",
            "date": "20260914",
            "points": [
                __import__(
                    "tools.a_share_intraday_probe", fromlist=["MinutePoint"]
                ).MinutePoint("100000", 10.0, 100, 1000.0)
            ],
            "last_price": 10.0,
            "prev_close": 9.8,
            "high": 10.0,
            "low": 10.0,
            "endpoint": "tencent://minute",
            "request": {"code": code},
        }

    def fake_akshare(symbol, trade_date, period, *, raw_path=None):
        calls.append("akshare")
        return {
            "source": "akshare",
            "date": trade_date,
            "period": f"akshare-{period}m",
            "points": [
                __import__(
                    "tools.a_share_intraday_probe", fromlist=["MinutePoint"]
                ).MinutePoint("100000", 10.0, 100, 1000.0, 10.0, 10.0, 10.0, 10.0)
            ],
            "last_price": 10.0,
            "prev_close": 9.8,
            "high": 10.0,
            "low": 10.0,
            "endpoint": "akshare.stock_zh_a_minute",
            "request": {"symbol": symbol, "period": period, "trade_date": trade_date},
        }

    import tools.a_share_intraday_probe as module

    monkeypatch.setattr(module, "fetch_tencent", fake_tencent)
    monkeypatch.setattr(module, "fetch_akshare", fake_akshare)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "a_share_intraday_probe.py",
            "002185.SZ",
            "--date",
            "20260914",
            "--raw-dir",
            str(tmp_path),
        ],
    )

    assert module.main() == 0
    payload = json.loads(capsys.readouterr().out)
    assert calls == ["tencent", "akshare"]
    assert {item["source"] for item in payload["sources"]} == {"tencent", "akshare"}
    assert payload["validation"]["status"] == "available"


def test_dual_source_summaries_align_one_minute_provider_lag():
    def points(end: int) -> list[MinutePoint]:
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=(minute - 9) * 100 if end == 45 else 100,
                amount=(minute - 9) * 100000.0 if end == 45 else 100000.0,
                open=10.0,
                high=10.0,
                low=10.0,
                close=10.0,
            )
            for minute in range(10, end + 1)
        ]

    summaries = _summarize_aligned_sources(
        [
            (
                {
                    "source": "tencent",
                    "date": "20260915",
                    "points": points(45),
                    "high": 10.0,
                    "low": 10.0,
                },
                True,
            ),
            (
                {
                    "source": "akshare",
                    "date": "20260915",
                    "points": points(44),
                    "high": 10.0,
                    "low": 10.0,
                },
                False,
            ),
        ]
    )

    assert {summary["windows"]["15m"]["end_time"] for summary in summaries} == {
        "104400"
    }
    assert {summary["windows"]["30m"]["end_time"] for summary in summaries} == {
        "104400"
    }
    assert cross_validate(summaries, expected_date="20260915")["status"] == "available"


def test_dual_source_summaries_align_to_shared_timestamps_when_start_points_differ():
    def points(minutes: list[int]) -> list[MinutePoint]:
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=100,
                amount=100000.0,
                open=10.0,
                high=10.0,
                low=10.0,
                close=10.0,
            )
            for minute in minutes
        ]

    summaries = _summarize_aligned_sources(
        [
            (
                {
                    "source": "tencent",
                    "date": "20260915",
                    "points": points(list(range(10, 46))),
                    "high": 10.0,
                    "low": 10.0,
                },
                True,
            ),
            (
                {
                    "source": "akshare",
                    "date": "20260915",
                    "points": points([*range(10, 44), 45]),
                    "high": 10.0,
                    "low": 10.0,
                },
                False,
            ),
        ]
    )

    assert {
        (summary["windows"]["15m"]["start_time"], summary["windows"]["15m"]["end_time"])
        for summary in summaries
    } == {("103000", "104500")}
    assert {
        (summary["windows"]["30m"]["start_time"], summary["windows"]["30m"]["end_time"])
        for summary in summaries
    } == {("101500", "104500")}
    assert cross_validate(summaries, expected_date="20260915")["status"] == "available"


def test_cross_validation_rejects_unaligned_intraday_windows():
    summaries = [
        {
            "source": "tencent",
            "date": "20260915",
            "last": 10.0,
            "high": 10.1,
            "low": 9.9,
            "windows": {
                "15m": {"end_time": "104500"},
                "30m": {"end_time": "104500"},
            },
        },
        {
            "source": "akshare",
            "date": "20260915",
            "last": 10.0,
            "high": 10.1,
            "low": 9.9,
            "windows": {
                "15m": {"end_time": "104400"},
                "30m": {"end_time": "104400"},
            },
        },
    ]

    result = cross_validate(summaries, expected_date="20260915")

    assert result["status"] == "conflict"
    assert result["allowed_for_signal"] is False
    assert result["reason"] == "window_mismatch"
