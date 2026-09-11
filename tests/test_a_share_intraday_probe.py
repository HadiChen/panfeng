import pytest

from tools.a_share_intraday_probe import (
    _normalize_tencent_quote_time,
    _tencent_quote_window_end,
    parse_eastmoney_klines,
    parse_eastmoney_trends,
    parse_tencent_rows,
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
