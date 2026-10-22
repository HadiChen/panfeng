"""休市日 heartbeat 守卫：市场会话在休市日必须原地拒绝，不许跑出一份"今天"的决策。

钉住什么
--------
``tools/fetch_hithink.py`` 已有交易日历闸门（休市日抓取会把上一交易日的 OHLCV 复制成"当天"
的占位行，2026-09-12、2026-09-25 各污染过一批）。但 heartbeat 有两条绕过抓取的路径：

1. ``--refresh none`` —— 根本不抓数，直接跑决策。休市日库里没有当天 bar，决策链会在
   ``signal_input`` 层失败，报出来是"point-in-time fact provenance is missing"之类的
   下游错误，看不出真正原因，还会留下一个假的 run_dir。
2. ``run_heartbeat`` 被别的入口直接调用时，抓取闸门根本不参与。

所以 heartbeat 自己也要问一次日历，并且**在任何配置加载、子进程、落盘之前**就停下来，
给出一个能一眼看懂的失败层：``failed_layer == "trading_calendar"``。

为什么 offline / review 豁免
----------------------------
这两个会话回放的是**已冻结**的 signal input，不抓实时行情、不写新 bar，不存在制造假交易日的
风险；而 P0-1 的三入口一致性验收正是靠 offline 回放跑的。把它们也拦掉等于废掉研究通路。

日历源在测试里被替换成固定集合 —— 生产永远走 akshare，测试不联网。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from panfeng.automation.heartbeat import make_heartbeat_result
from panfeng.data import trading_calendar
from tools import heartbeat as heartbeat_cli

HOLIDAY = "2026-09-25"  # 中秋
WEEKEND = "2026-09-12"  # 周六
TRADING_DAY = "2026-10-09"

# 固定日历：09-12 / 09-25 不在其中，且两侧都有邻居可供报错引用。
_FIXED_DAYS = (
    date(2026, 9, 11),
    date(2026, 9, 24),
    date(2026, 9, 28),
    date(2026, 10, 9),
    date(2026, 10, 12),
)

MARKET_SESSIONS = ("preopen", "intraday", "close")


@pytest.fixture(autouse=True)
def _fixed_calendar():
    trading_calendar.set_calendar_source(lambda: list(_FIXED_DAYS))
    yield
    trading_calendar.set_calendar_source(None)


class _PipelineMustNotRun:
    """休市日跑主链 = 守卫失效。让它炸，而不是安静地返回点什么。"""

    def __call__(self, **_kwargs):
        raise AssertionError("休市日不应该进入 heartbeat 主链")


class _ExplodingConfig:
    def __call__(self, *_args, **_kwargs):
        raise AssertionError("守卫应该在加载任何配置之前就拒绝")


def _fake_config(root):
    return SimpleNamespace(
        storage=SimpleNamespace(database=root / "panfeng.duckdb"),
        akshare_adjust="qfq",
    )


def _run_id(trade_date: str, session: str) -> str:
    stamp = datetime(2026, 9, 25, 9, 30, tzinfo=timezone.utc)
    return f"{trade_date}-{session}-{stamp:%Y%m%dT%H%M%S%f}Z"


def _generated_at() -> str:
    return "2026-09-25T09:30:00+00:00"


def _run(
    tmp_path,
    monkeypatch,
    capsys,
    *,
    trade_date: str,
    session: str = "close",
    extra_args: tuple[str, ...] = (),
    fmt: str = "json",
    pipeline=None,
):
    """跑 CLI main()，并记录主链/落盘有没有被调用。

    ``pipeline`` 为 ``None`` 表示"这一跑应该被拒绝"：此时配置加载器也换成炸药 —— 守卫
    必须早到连配置都没加载就返回。给 ``pipeline`` 表示"这一跑应该放行"，那就得把配置
    桩配齐，让它真的走到主链。
    """
    called = {"pipeline": 0, "artifacts": 0}
    runner = pipeline if pipeline is not None else _PipelineMustNotRun()

    def counting_pipeline(**kwargs):
        called["pipeline"] += 1
        return runner(**kwargs)

    def counting_artifacts(run_dir, result, **_kwargs):
        called["artifacts"] += 1

    monkeypatch.setattr(heartbeat_cli, "run_heartbeat", counting_pipeline)
    monkeypatch.setattr(heartbeat_cli, "write_heartbeat_artifacts", counting_artifacts)
    if pipeline is None:
        monkeypatch.setattr(heartbeat_cli, "load_config", _ExplodingConfig())
        monkeypatch.setattr(heartbeat_cli, "load_watchlist", _ExplodingConfig())
        monkeypatch.setattr(heartbeat_cli, "load_automation_config", _ExplodingConfig())
    else:
        monkeypatch.setattr(heartbeat_cli, "load_config", _fake_config)
        monkeypatch.setattr(heartbeat_cli, "load_watchlist", lambda **_kw: {})
        monkeypatch.setattr(
            heartbeat_cli,
            "load_automation_config",
            lambda *_a, **_kw: SimpleNamespace(
                output_directory=tmp_path / "reports",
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
            trade_date,
            "--session",
            session,
            "--refresh",
            "none",
            "--generated-at",
            _generated_at(),
            "--run-id",
            _run_id(trade_date, session),
            "--root",
            str(tmp_path),
            "--format",
            fmt,
            *extra_args,
        ],
    )
    returncode = heartbeat_cli.main()
    out = capsys.readouterr().out.strip()
    payload = json.loads(out) if fmt == "json" and out else {}
    return returncode, payload, out, called


def _completed_pipeline():
    """交易日那条路径要真的走到主链；这里返回一个合法信封，证明守卫没把它也拦掉。"""

    def build(**kwargs):
        return make_heartbeat_result(
            trade_date=kwargs["trade_date"],
            session=kwargs["session"],
            run_id=kwargs["run_dir"].name,
            generated_at=kwargs["generated_at"],
            status="completed",
            decision_status="ready",
        )

    return build


@pytest.mark.parametrize("session", MARKET_SESSIONS)
@pytest.mark.parametrize("trade_date", [HOLIDAY, WEEKEND])
def test_market_session_on_a_non_trading_day_is_refused(
    tmp_path, monkeypatch, capsys, session, trade_date
):
    returncode, payload, _out, called = _run(
        tmp_path, monkeypatch, capsys, trade_date=trade_date, session=session
    )

    assert returncode == 1
    assert payload["status"] == "failed"
    assert payload["failed_layer"] == "trading_calendar"
    assert payload["decision_status"] == "unavailable"
    assert payload["final_actions"] == []
    assert payload["trade_date"] == trade_date
    assert payload["session"] == session
    # 守卫必须早于一切：主链没跑、工件没写、配置没加载（加载器本身就是炸药）。
    assert called["pipeline"] == 0
    assert called["artifacts"] == 0


def test_refusal_message_names_the_neighbouring_trading_days(
    tmp_path, monkeypatch, capsys
):
    _rc, payload, _out, _called = _run(
        tmp_path, monkeypatch, capsys, trade_date=HOLIDAY, session="close"
    )

    message = payload["errors"][0]
    assert "2026-09-25 is not a trading day" in message
    assert "2026-09-24" in message
    assert "2026-09-28" in message


def test_a_real_trading_day_still_runs(tmp_path, monkeypatch, capsys):
    returncode, payload, _out, called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        trade_date=TRADING_DAY,
        session="close",
        pipeline=_completed_pipeline(),
    )

    assert returncode == 0
    assert payload["status"] == "completed"
    assert payload["failed_layer"] is None
    assert called["pipeline"] == 1


@pytest.mark.parametrize("session", ("offline", "review"))
def test_offline_and_review_replays_are_exempt(tmp_path, monkeypatch, capsys, session):
    """offline / review 回放冻结输入，不碰实时行情，休市日也不该被拦。"""

    returncode, payload, _out, called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        trade_date=HOLIDAY,
        session=session,
        pipeline=_completed_pipeline(),
    )

    assert returncode == 0
    assert payload["failed_layer"] is None
    assert called["pipeline"] == 1


def test_allow_flag_overrides_the_guard(tmp_path, monkeypatch, capsys):
    returncode, payload, _out, called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        trade_date=HOLIDAY,
        session="close",
        extra_args=("--allow-non-trading-day",),
        pipeline=_completed_pipeline(),
    )

    assert returncode == 0
    assert payload["failed_layer"] is None
    assert called["pipeline"] == 1


def test_unreachable_calendar_refuses_even_with_the_allow_flag(
    tmp_path, monkeypatch, capsys
):
    """拿不到日历 = 不知道这天能不能跑。放行开关不是"闭眼跑"的许可证。"""

    def broken():
        raise RuntimeError("network is down")

    trading_calendar.set_calendar_source(broken)
    returncode, payload, _out, called = _run(
        tmp_path,
        monkeypatch,
        capsys,
        trade_date=TRADING_DAY,
        session="close",
        extra_args=("--allow-non-trading-day",),
        pipeline=_completed_pipeline(),
    )

    assert returncode == 1
    assert payload["failed_layer"] == "trading_calendar"
    assert "trading calendar unavailable" in payload["errors"][0]
    assert called["pipeline"] == 0


def test_text_format_renders_the_same_failure(tmp_path, monkeypatch, capsys):
    returncode, _payload, out, _called = _run(
        tmp_path, monkeypatch, capsys, trade_date=HOLIDAY, session="close", fmt="text"
    )

    assert returncode == 1
    assert "trading_calendar" in out
    assert "status=failed" in out


def test_refusal_envelope_is_a_valid_heartbeat_result(tmp_path, monkeypatch, capsys):
    """拒绝也要走同一套信封校验 —— 否则 --format json 的消费者会拿到畸形输出。"""

    _rc, payload, _out, _called = _run(
        tmp_path, monkeypatch, capsys, trade_date=HOLIDAY, session="close"
    )

    assert payload["schema_version"] == 1
    assert payload["automation_type"] == "heartbeat_daily_report"
    assert payload["research_only"] is True
    assert payload["run_id"] == _run_id(HOLIDAY, "close")
    assert payload["steps"] == []


def test_run_dir_is_not_created_on_refusal(tmp_path, monkeypatch, capsys):
    _rc, _payload, _out, _called = _run(
        tmp_path, monkeypatch, capsys, trade_date=HOLIDAY, session="close"
    )

    assert list(tmp_path.iterdir()) == []


def test_guard_uses_the_shared_calendar_module():
    """日历判断只能有一个真源，不许在 heartbeat 里另写一份周末/假日推断。"""

    assert heartbeat_cli.MARKET_SESSIONS == frozenset(MARKET_SESSIONS)
    assert heartbeat_cli._trading_day_refusal(
        date(2026, 9, 25), "close", allow_non_trading_day=False
    )
    assert (
        heartbeat_cli._trading_day_refusal(
            date(2026, 10, 9), "close", allow_non_trading_day=False
        )
        is None
    )
