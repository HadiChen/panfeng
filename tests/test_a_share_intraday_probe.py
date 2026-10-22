import pytest
import pandas as pd
import json
import sys

from tools.a_share_intraday_probe import (
    MinutePoint,
    NEW_LOW_MERGE_TOLERANCE_BPS,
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


def test_summary_extremes_come_from_the_aligned_point_series():
    """钉住什么：summary 的 high/low 必须与它自己报出的 points 序列自洽。

    为什么：_summarize_aligned_sources 在把 source["points"] 覆盖成对齐后的
    交集之前，先用未裁剪的全集算了 full_high/full_low。于是 vwap/windows 来自
    对齐后的序列，high/low 却可能来自一根根本不在该序列里的 K 线 —— 工件内部
    不自洽（报 points=238，极值却取自第 239 根）。极值是给下游做跨源一致性判据
    的，取自非对齐集合等于拿没对齐的数据判定对齐结果。

    本用例里腾讯独有的 10:25（价格 99.0）既在 common_end 之内、又在共同起点之后
    （所以不会被 cumulative 的锚点逻辑补回），恰好落入「参与了极值计算却不在
    输出序列里」的那批点 —— 若极值取自未裁剪集合，high=99.0 会污染判定。
    """

    def points(minutes: list[int], *, outlier: int | None = None):
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=99.0 if minute == outlier else 10.0,
                volume=100,
                amount=100000.0,
                open=99.0 if minute == outlier else 10.0,
                high=99.0 if minute == outlier else 10.0,
                low=99.0 if minute == outlier else 10.0,
                close=99.0 if minute == outlier else 10.0,
            )
            for minute in minutes
        ]

    summaries = _summarize_aligned_sources(
        [
            (
                {
                    "source": "tencent",
                    "date": "20260915",
                    # 10:25 腾讯独有：akshare 缺这一根
                    "points": points(list(range(0, 46)), outlier=25),
                    "high": 99.0,
                    "low": 10.0,
                },
                True,
            ),
            (
                {
                    "source": "akshare",
                    "date": "20260915",
                    "points": points([m for m in range(0, 45) if m != 25]),
                    "high": 10.0,
                    "low": 10.0,
                },
                False,
            ),
        ]
    )

    by_source = {item["source"]: item for item in summaries}
    tencent = by_source["tencent"]

    # tencent 报出的极值必须落在它自己报出的那批点之内
    expected = len([m for m in range(0, 45) if m != 25])
    assert tencent["points"] == expected
    assert tencent["high"] == 10.0
    assert tencent["low"] == 10.0

    # 自洽之后，两源才具备可比性：不应再因对齐范围之外的点被判冲突
    assert cross_validate(summaries, expected_date="20260915")["status"] == "available"


def test_aligned_extremes_keep_official_quote_values_when_window_matches():
    """钉住什么：qt 快照恰好覆盖共同窗口时，腾讯侧官方极值必须保留。

    为什么：fetch_tencent 填的 high/low 来自 qt 快照官方高低点（quote[33]/[34]），
    但 _summarize_aligned_sources 此后无条件用对齐点的 price 序列重算覆盖。
    腾讯分钟接口只有价格没有 OHLC，「分钟收盘价最大值」系统性低估真实日内极值
    （极值常发生在分钟内部），于是双源比较变成「腾讯代理口径 vs 东财官方口径」
    —— 口径差被当成供应商分歧 fail-closed 拒掉（2026-10-21 600183.SH 实测：
    qt 官方 high=124.18 与 akshare OHLC high=124.18 分毫不差，代理口径 123.86
    却差 0.2584% 触发 conflict）。

    修正语义：官方极值只在 quote_time == common_end（快照恰好覆盖共同窗口）
    且官方极值包含路径极值（high >= 路径最大价、low <= 路径最小价，否则说明
    快照陈旧）时保留；其余情况回退 f113d16 的对齐点重算。本用例的两源官方
    极值一致、但路径代理不同 —— 修正后必须 available。
    """

    def tencent_points(minutes: list[int]) -> list[MinutePoint]:
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=100,
                amount=100000.0,
            )
            for minute in minutes
        ]

    def akshare_points(minutes: list[int]) -> list[MinutePoint]:
        # 东财分钟 K 自带真 OHLC：日内极值发生在分钟内部（10.5 / 9.8），
        # 不落在任何分钟收盘价上
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=100,
                amount=100000.0,
                open=10.0,
                high=10.5,
                low=9.8,
                close=10.0,
            )
            for minute in minutes
        ]

    minutes = list(range(0, 46))
    summaries = _summarize_aligned_sources(
        [
            (
                {
                    "source": "tencent",
                    "date": "20260915",
                    "quote_time": "104500",
                    "points": tencent_points(minutes),
                    "high": 10.5,
                    "low": 9.8,
                },
                True,
            ),
            (
                {
                    "source": "akshare",
                    "date": "20260915",
                    "points": akshare_points(minutes),
                    "high": 10.5,
                    "low": 9.8,
                },
                False,
            ),
        ]
    )

    by_source = {item["source"]: item for item in summaries}
    tencent = by_source["tencent"]
    akshare = by_source["akshare"]

    # 腾讯侧保留 qt 官方极值，而不是被降级成分钟收盘价代理
    assert tencent["high"] == 10.5
    assert tencent["low"] == 9.8
    # 官方极值不在分钟边界上 → 无分钟时间戳可报，只能报 quote
    assert tencent["high_time"] == "quote"
    assert tencent["low_time"] == "quote"
    # akshare 侧本就是分钟 OHLC 汇总，行为不变
    assert akshare["high"] == 10.5
    assert akshare["low"] == 9.8

    validation = cross_validate(summaries, expected_date="20260915")
    assert validation["status"] == "available"
    assert validation["allowed_for_signal"] is True
    assert validation["high_diff_pct"] == 0.0
    assert validation["low_diff_pct"] == 0.0


def test_aligned_extremes_fall_back_when_official_quote_stale():
    """钉住什么：qt 官方极值必须包含路径极值，违反即快照陈旧，回退路径重算。

    qt high < 分钟价最大值在物理上不可能（当日最高价不可能低于已成交的分钟
    收盘价）—— 出现即说明 qt 快照滞后于分钟序列，此时官方值不可信，按
    f113d16 的自洁语义从对齐点重算，fail-closed 不猜。
    """

    def points(minutes: list[int]) -> list[MinutePoint]:
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=100,
                amount=100000.0,
            )
            for minute in minutes
        ]

    summaries = _summarize_aligned_sources(
        [
            (
                {
                    "source": "tencent",
                    "date": "20260915",
                    "quote_time": "104500",
                    "points": points(list(range(0, 46))),
                    # 官方 high 9.9 < 路径最大价 10.0：快照陈旧
                    "high": 9.9,
                    "low": 9.8,
                },
                True,
            ),
            (
                {
                    "source": "akshare",
                    "date": "20260915",
                    "points": points(list(range(0, 46))),
                    "high": 10.0,
                    "low": 9.8,
                },
                False,
            ),
        ]
    )

    by_source = {item["source"]: item for item in summaries}
    tencent = by_source["tencent"]
    # 快照陈旧 → 整体回退（不做半官方半代理的混合口径）
    assert tencent["high"] == 10.0
    assert tencent["low"] == 10.0


def test_aligned_extremes_fall_back_when_quote_snapshot_exceeds_common_window():
    """钉住什么：qt 快照时刻晚于共同窗口（对端源滞后）时不得使用官方极值。

    qt 快照的高低点覆盖到 quote_time 为止；common_end 是两源共同窗口的终点。
    快照范围超出共同窗口时（例如 akshare 慢一分钟），官方极值可能包含对端
    窗口之外的行情，直接比较等于拿不对齐的数据判定对齐结果 —— 回退路径重算。
    """

    def tencent_points(minutes: list[int]) -> list[MinutePoint]:
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=100,
                amount=100000.0,
            )
            for minute in minutes
        ]

    def akshare_points(minutes: list[int]) -> list[MinutePoint]:
        return [
            MinutePoint(
                time=f"10{minute:02d}00",
                price=10.0,
                volume=100,
                amount=100000.0,
                open=10.0,
                high=10.5,
                low=9.8,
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
                    # 腾讯快照到 10:46，akshare 只到 10:45
                    "quote_time": "104600",
                    "points": tencent_points(list(range(0, 47))),
                    "high": 10.5,
                    "low": 9.8,
                },
                True,
            ),
            (
                {
                    "source": "akshare",
                    "date": "20260915",
                    "points": akshare_points(list(range(0, 46))),
                    "high": 10.5,
                    "low": 9.8,
                },
                False,
            ),
        ]
    )

    by_source = {item["source"]: item for item in summaries}
    tencent = by_source["tencent"]
    # 共同窗口只到 10:45，qt 快照覆盖 10:46 —— 官方值超窗，回退路径重算
    assert tencent["high"] == 10.0
    assert tencent["low"] == 10.0


def _aligned_two_source_summaries(
    *,
    tencent_last: float = 10.0,
    akshare_last: float = 10.0,
    tencent_high: float = 10.1,
    akshare_high: float = 10.1,
    tencent_low: float = 9.9,
    akshare_low: float = 9.9,
    tencent_vwap: object = 10.0,
    akshare_vwap: object = 10.0,
    tencent_above: object = True,
    akshare_above: object = True,
    tencent_new_low_15m: object = False,
    akshare_new_low_15m: object = False,
    tencent_new_low_30m: object = False,
    akshare_new_low_30m: object = False,
    tencent_window_end: str = "150000",
    akshare_window_end: str = "150000",
    tencent_window_low: object = None,
    akshare_window_low: object = None,
) -> list[dict[str, object]]:
    """两条已对齐的 source summary，只填 cross_validate 真正读到的键。"""

    def window(end_time: str, made_new_low: object, low: object) -> dict[str, object]:
        entry: dict[str, object] = {
            "available": True,
            "points": 15,
            "start_time": "143100",
            "end_time": end_time,
            "made_new_low": made_new_low,
        }
        if low is not None:
            # 真实工件由 window_minutes 生产 low（窗口 price_low）；fixture
            # 缺省不带 —— 翻转判定在缺 low 时按 fail-closed 报 conflict。
            entry["low"] = low
        return entry

    return [
        {
            "source": "tencent",
            "date": "20260915",
            "last": tencent_last,
            "high": tencent_high,
            "low": tencent_low,
            "vwap": tencent_vwap,
            "last_above_vwap": tencent_above,
            "windows": {
                "15m": window(
                    tencent_window_end, tencent_new_low_15m, tencent_window_low
                ),
                "30m": window(
                    tencent_window_end, tencent_new_low_30m, tencent_window_low
                ),
            },
        },
        {
            "source": "akshare",
            "date": "20260915",
            "last": akshare_last,
            "high": akshare_high,
            "low": akshare_low,
            "vwap": akshare_vwap,
            "last_above_vwap": akshare_above,
            "windows": {
                "15m": window(
                    akshare_window_end, akshare_new_low_15m, akshare_window_low
                ),
                "30m": window(
                    akshare_window_end, akshare_new_low_30m, akshare_window_low
                ),
            },
        },
    ]


def test_cross_validate_exposes_field_level_status_without_relaxing_the_top_gate():
    """钉住什么：日内极值分歧不得连坐「被消费字段」的可用性，但整体门禁一个字不许放松。

    为什么：cross_validate 用 high/low 0.15% 一刀切把整条 artifact 判成 conflict，
    而下游 _intraday_features_from_artifacts 只消费 vwap / last_above_vwap /
    made_new_low，这三类字段两源完全一致时仍被 continue 掉 —— 是门禁**粒度**错了，
    不是阈值错了。本用例同时钉住两件事：字段级白名单出现，且顶层 status 与
    allowed_for_signal 维持原判（防止有人把 conflict 直接改成 available 蒙混过关）。
    """
    summaries = _aligned_two_source_summaries(akshare_high=10.12, akshare_low=9.88)

    result = cross_validate(summaries, expected_date="20260915")

    assert result["status"] == "conflict"
    assert result["allowed_for_signal"] is False
    assert result["field_status"] == {
        "last": "available",
        "high": "conflict",
        "low": "conflict",
        "vwap": "available",
        "last_above_vwap": "available",
        "new_low_15m": "available",
        "new_low_30m": "available",
    }


def test_cross_validate_marks_a_genuinely_divergent_consumed_field_as_conflict():
    """字段级白名单不是万金油：被消费字段自己分歧时必须照样报 conflict。

    注意整体 status 仍是 available —— 它只合取 last/high/low（既有语义，不扩大）。
    vwap 这类被消费字段的分歧由 field_status 承担，下游据此逐字段取用。
    """
    summaries = _aligned_two_source_summaries(akshare_vwap=10.02)

    result = cross_validate(summaries, expected_date="20260915")

    assert result["field_status"]["vwap"] == "conflict"
    assert result["field_status"]["high"] == "available"
    assert result["status"] == "available"


def test_cross_validate_marks_a_consumed_boolean_field_disagreement_as_conflict():
    """布尔字段两源不一致默认 conflict。

    批次 46 后翻转仅在「两源窗口 low 齐备且差 ≤ 30bps」时合并取或；
    本 fixture 的窗口不带 low —— 无法解释的翻转照旧 fail-closed。
    """
    summaries = _aligned_two_source_summaries(akshare_new_low_15m=True)

    result = cross_validate(summaries, expected_date="20260915")

    assert result["field_status"]["new_low_15m"] == "conflict"
    assert result["field_status"]["new_low_30m"] == "available"
    assert result["new_low_merged_windows"] == []


def test_cross_validate_merges_a_flipped_new_low_within_tick_tolerance():
    """批次 46：翻转 + 两源窗口 low 差在 tick 噪声带内 → 合并取或。

    真实机制（batch 44 + 东财第三源实证）：新浪 bar low = 分钟内最低，
    腾讯快照 = 分钟末价，快照型源天然漏分钟内极值。翻转时一源"见到"的
    新低是真的，取或 = 保守（new_low 更容易 True → 风控更严），不是放宽。
    """
    summaries = _aligned_two_source_summaries(
        akshare_new_low_15m=True,
        # 39.01 vs 39.03（300418 2026-10-19 实测）：约 5bps。
        tencent_window_low=39.03,
        akshare_window_low=39.01,
    )

    result = cross_validate(summaries, expected_date="20260915")

    assert result["field_status"]["new_low_15m"] == "available"
    assert result["new_low_merged_windows"] == ["15m"]
    # 顶层合取一个字不动。
    assert result["status"] == "available"
    assert result["allowed_for_signal"] is True


def test_cross_validate_keeps_a_flipped_new_low_beyond_tolerance_as_conflict():
    """翻转 + 窗口 low 差超噪声带 → 真异常，照旧 conflict，不吞。"""
    summaries = _aligned_two_source_summaries(
        akshare_new_low_15m=True,
        tencent_window_low=39.03,
        akshare_window_low=38.60,  # ~1.1% —— 不是取值粒度能解释的
    )

    result = cross_validate(summaries, expected_date="20260915")

    assert result["field_status"]["new_low_15m"] == "conflict"
    assert result["new_low_merged_windows"] == []


def test_cross_validate_reports_no_merged_windows_when_sources_agree():
    result = cross_validate(
        _aligned_two_source_summaries(tencent_window_low=9.9, akshare_window_low=9.9),
        expected_date="20260915",
    )

    assert result["field_status"]["new_low_15m"] == "available"
    assert result["new_low_merged_windows"] == []


def test_new_low_merge_tolerance_matches_batch44_noise_ceiling():
    """批次 46 常量一致性：探针工具刻意 stdlib-only，容差常量在此复制，
    必须与 batch 44 实证的噪声上限（minute_alignment.NOISE_CEILING_BPS）
    钉在同一口径 —— 两边漂移等于合并判据失真。"""

    from panfeng.screening.minute_alignment import NOISE_CEILING_BPS

    assert NEW_LOW_MERGE_TOLERANCE_BPS == NOISE_CEILING_BPS


def test_cross_validate_keeps_every_field_available_when_sources_agree():
    result = cross_validate(_aligned_two_source_summaries(), expected_date="20260915")

    assert result["status"] == "available"
    assert set(result["field_status"].values()) == {"available"}


def test_cross_validate_omits_field_status_when_windows_are_not_aligned():
    """窗口没对齐就没有「字段级可比」这回事，整条拒绝且不给白名单。"""
    summaries = _aligned_two_source_summaries(akshare_window_end="150100")

    result = cross_validate(summaries, expected_date="20260915")

    assert result["status"] == "conflict"
    assert result["reason"] == "window_mismatch"
    assert "field_status" not in result


def test_cross_validate_omits_field_status_outside_a_two_source_agreement():
    """单源 / 无源 / 日期不符都不产生字段级白名单 —— 缺输入时 fail-closed。"""
    single = [_aligned_two_source_summaries()[0]]
    stale = _aligned_two_source_summaries(akshare_last=10.0)
    stale[1]["date"] = "20260914"

    assert "field_status" not in cross_validate([], expected_date="20260915")
    assert "field_status" not in cross_validate(single, expected_date="20260915")
    assert "field_status" not in cross_validate(stale, expected_date="20260915")


def test_window_summary_carries_volume_evidence_for_tail_chasing():
    """TODO 189：窗口量能摘要（占比 + 距全天高点）进工件，供 acceleration 判定。"""

    from tools.a_share_intraday_probe import MinutePoint, window_minutes

    points = [
        MinutePoint(time="093000", price=10.0, volume=100, amount=1000.0),
        MinutePoint(time="140000", price=10.0, volume=100, amount=1000.0),
        MinutePoint(time="145000", price=10.4, volume=200, amount=2080.0),
        MinutePoint(time="150000", price=10.5, volume=300, amount=3150.0),
    ]
    summary = window_minutes(points, minutes=2, cumulative=False)
    assert summary["available"] is True
    # 尾窗（最后 2 分钟）量 500 / 全天 700。
    assert summary["window_volume"] == 500
    assert summary["day_volume"] == 700
    assert summary["window_volume_share"] == pytest.approx(500 / 700, abs=1e-4)
    # 现价 10.5 / 全天高点 10.5 → 0%。
    assert summary["last_vs_day_high_pct"] == pytest.approx(0.0, abs=1e-6)


def test_minute_bar_rows_normalize_cumulative_and_drop_unusable_points():
    """Q4 分钟线落库：腾讯累计量折逐分钟增量股数，坏点直接丢弃不伪造。"""

    from tools.a_share_intraday_probe import minute_bar_rows

    tencent = {
        "source": "tencent",
        "date": "20261012",
        "points": [
            MinutePoint(time="093000", price=10.0, volume=100, amount=100000.0),
            MinutePoint(time="093100", price=10.1, volume=150, amount=151500.0),
            MinutePoint(time="bad", price=10.1, volume=150, amount=151500.0),
        ],
    }
    akshare = {
        "source": "akshare",
        "date": "2026-10-12",
        "points": [
            MinutePoint(time="093000", price=10.0, volume=10000, amount=100000.0),
        ],
    }
    rows = minute_bar_rows(
        thscode="000426.SZ",
        trade_date_compact="20261012",
        source_results=[(tencent, True), (akshare, False), {"source": "error"}],
    )
    assert len(rows) == 3
    # 累计量 → 逐分钟增量股数：第二行 50 lots × 100 = 5000 股。
    assert rows[1]["volume"] == 5000
    assert rows[1]["timestamp"].startswith("2026-10-12T09:31")
    # 非累计源：量原样、ISO 日期同样可解析。
    assert rows[2]["volume"] == 10000
    assert rows[2]["source"] == "akshare"
    # 坏时间戳的行被丢弃，且错误源（非 tuple）被跳过。
    assert all(row["timestamp"] is not None for row in rows)


def test_minute_bar_rows_sidecar_is_json_serializable():
    """回归：sidecar 走 json.dumps，datetime 必须已序列化为 ISO 字符串。"""

    import json

    from tools.a_share_intraday_probe import minute_bar_rows

    tencent = {
        "source": "tencent",
        "date": "20261012",
        "points": [
            MinutePoint(time="093000", price=10.0, volume=100, amount=100000.0),
        ],
    }
    rows = minute_bar_rows(
        thscode="000426.SZ",
        trade_date_compact="20261012",
        source_results=[(tencent, True)],
    )
    # 修复前这里 TypeError: datetime not JSON serializable。
    payload = json.dumps({"schema_version": 1, "rows": rows})
    assert "2026-10-12T09:30:00" in payload
