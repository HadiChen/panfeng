from datetime import date
from panfeng.validation.universe import UniverseMember, point_in_time_universe


def test_point_in_time_universe_excludes_future_delisted_and_non_stock_assets():
    members = (
        UniverseMember("000001.SZ", "stock", date(2020, 1, 1)),
        UniverseMember("000002.SZ", "stock", date(2027, 1, 1)),
        UniverseMember("000003.SZ", "stock", date(2020, 1, 1), date(2025, 1, 1)),
        UniverseMember("000004.SZ", "index", date(2020, 1, 1)),
        UniverseMember("159652.SZ", "etf", date(2020, 1, 1)),
    )
    assert point_in_time_universe(members, date(2026, 9, 4)) == ("000001.SZ",)
