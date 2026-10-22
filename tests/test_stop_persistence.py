"""批次 48：stop_state_history（migration 019）append-only 持久化与恢复。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from panfeng.stop.persistence import latest_record, record_transition
from panfeng.storage.duckdb_store import DuckDBStore

TZ = timezone.utc
ACCOUNT = "paper-account-001"
SYMBOL = "002185.SZ"


def test_migration_019_applied_on_open(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        row = store.connection.execute(
            "SELECT 1 FROM schema_migrations WHERE name LIKE '019%'"
        ).fetchone()
        assert row is not None
        cols = store.connection.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'stop_state_history'"
        ).fetchall()
        names = {c[0] for c in cols}
        assert {
            "record_id",
            "position_role",
            "stop_policy_id",
            "state",
            "first_triggered_at",
            "trigger_evidence",
        } <= names


def test_record_and_read_back_latest(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        first = datetime(2026, 10, 21, 1, 35, tzinfo=TZ)
        rid = record_transition(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
            state="suspected_breakdown",
            previous_state="warning",
            confidence="high",
            first_triggered_at=first,
            trigger_evidence="break_structural@window=3",
            human_review_required=False,
            recorded_at=first,
        )
        latest = latest_record(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
        )
        assert latest is not None
        assert latest["record_id"] == rid
        assert latest["state"] == "suspected_breakdown"
        assert latest["previous_state"] == "warning"


def test_first_trigger_time_carried_forward_not_rewritten(tmp_path) -> None:
    """§7.3/§14：首次触发时间跨转移保留，不被后续转移重猜。"""
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        first = datetime(2026, 10, 21, 1, 35, tzinfo=TZ)
        later = first + timedelta(minutes=35)
        record_transition(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
            state="suspected_breakdown",
            previous_state="normal",
            confidence="high",
            first_triggered_at=first,
            trigger_evidence="break_structural",
            human_review_required=False,
            recorded_at=first,
        )
        record_transition(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
            state="confirmed_breakdown",
            previous_state="suspected_breakdown",
            confidence="high",
            first_triggered_at=first,  # 原样携带
            trigger_evidence="确认窗口超时未收回",
            human_review_required=False,
            recorded_at=later,
        )
        latest = latest_record(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
        )
        assert latest is not None
        assert latest["state"] == "confirmed_breakdown"
        # 存储层把 timestamptz 归一到本会话时区；断言"同一时刻"而非字面 UTC。
        from datetime import datetime as _dt

        rendered = str(latest["first_triggered_at"])
        parsed = _dt.fromisoformat(rendered)
        assert parsed == first or parsed.astimezone(TZ) == first


def test_roles_persist_independently(tmp_path) -> None:
    """§2.1：同一标的两个角色的止损状态各自独立。"""
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        now = datetime(2026, 10, 21, 2, 0, tzinfo=TZ)
        record_transition(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
            state="confirmed_breakdown",
            previous_state="suspected_breakdown",
            confidence="high",
            first_triggered_at=now,
            trigger_evidence="x",
            human_review_required=False,
            recorded_at=now,
        )
        record_transition(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="core_position",
            stop_policy_id="sp-c",
            state="normal",
            previous_state="normal",
            confidence="high",
            first_triggered_at=None,
            trigger_evidence="init",
            human_review_required=False,
            recorded_at=now,
        )
        trading = latest_record(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="trading_position",
            stop_policy_id="sp-t",
        )
        core = latest_record(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            position_role="core_position",
            stop_policy_id="sp-c",
        )
        assert trading is not None and core is not None
        assert trading["state"] == "confirmed_breakdown"
        assert core["state"] == "normal"


def test_blank_evidence_rejected(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        with pytest.raises(ValueError):
            record_transition(
                store.connection,
                account_id=ACCOUNT,
                symbol=SYMBOL,
                position_role="trading_position",
                stop_policy_id="sp-t",
                state="warning",
                previous_state="normal",
                confidence=None,
                first_triggered_at=None,
                trigger_evidence="   ",
                human_review_required=False,
                recorded_at=datetime.now(TZ),
            )
