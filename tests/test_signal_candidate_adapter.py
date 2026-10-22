"""P0-3 批次②：signal-scan 候选的声明式只读视图（词表单点化）。

键级消费点（heartbeat probe 选择、snapshot pool 构建、reports/daily、
reports/review）此前各自手解 dict、各抄一份 classification 词表；本视图
是唯一解析点。review 维持自身 fail-closed 逐键校验、只复用词表。
"""

from panfeng.reports.signal_candidate import (
    NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS,
    SIGNAL_ACTION_TYPES,
    SIGNAL_CLASSIFICATIONS,
    SignalScanCandidate,
)


def test_view_parses_the_shared_vocabulary_fields():
    view = SignalScanCandidate.from_mapping(
        {
            "code": "600000.SH",
            "classification": "tomorrow_confirm",
            "reason_codes": ["intraday_confirmation_missing", "x"],
            "source_status": {"intraday": {"allowed": False}},
        }
    )
    assert view.code == "600000.SH"
    assert view.classification == "tomorrow_confirm"
    assert view.reason_codes == ("intraday_confirmation_missing", "x")
    assert view.intraday_allowed is False


def test_missing_evidence_degrades_to_unknown_not_assumptions():
    view = SignalScanCandidate.from_mapping({"code": "600000.SH"})
    assert view.classification == ""
    assert view.reason_codes == ()
    # source_status 缺失 = 未知（None），既不伪装成允许也不伪装成禁止。
    assert view.intraday_allowed is None

    # 形状异常同样降级为 unknown，绝不抛错。
    broken = SignalScanCandidate.from_mapping(
        {
            "code": 123,
            "classification": None,
            "reason_codes": "not-a-list",
            "source_status": {"intraday": "not-a-mapping"},
        }
    )
    assert broken.code == ""
    assert broken.classification == ""
    assert broken.reason_codes == ()
    assert broken.intraday_allowed is None


def test_vocabulary_is_defined_once_and_closed():
    assert SIGNAL_CLASSIFICATIONS == frozenset(
        {"today_actionable", "tomorrow_confirm", "watch_only", "reject"}
    )
    assert NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS == frozenset(
        {"tomorrow_confirm", "watch_only", "reject"}
    )
    assert SIGNAL_ACTION_TYPES == {
        "today_actionable": "actionable",
        "tomorrow_confirm": "confirm",
        "watch_only": "watch",
    }
    # 词表内部一致性：动作映射与非行动集合都是闭合词表的子集。
    assert set(SIGNAL_ACTION_TYPES) < SIGNAL_CLASSIFICATIONS
    assert NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS < SIGNAL_CLASSIFICATIONS


def test_heartbeat_probe_selection_reads_through_the_view():
    """端到端：probe 选择语义与逐键手解完全一致（延后/优先/上限）。"""

    from panfeng.automation.heartbeat import select_probe_candidates

    scan = {
        "candidates": [
            {
                "code": "600000.SH",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
                "source_status": {"intraday": {"allowed": True}},
            },
            {
                "code": "000426.SZ",
                "classification": "watch_only",
                "source_status": {"intraday": {"allowed": False}},
            },
            {
                # source_status 缺失：未知不延后，也不优先。
                "code": "600360.SH",
                "classification": "watch_only",
            },
        ]
    }
    # 600000 优先（primary），000426 因显式禁止被延后但仍在 cap 内入选，
    # 600360 未入选（无 primary 且未知不延后——与逐键手解行为一致）。
    assert select_probe_candidates(scan, cap=2) == ["600000.SH", "000426.SZ"]


def test_intraday_gate_presence_distinguishes_blocked_from_absent():
    """heartbeat 语义：gate 存在但未放行 → 延后；gate 缺失 → 未知不延后。"""

    blocked = SignalScanCandidate.from_mapping(
        {"code": "600000.SH", "source_status": {"intraday": {}}}
    )
    assert blocked.intraday_gate_present is True
    assert blocked.intraday_allowed is None

    absent = SignalScanCandidate.from_mapping(
        {"code": "600000.SH", "source_status": "not-a-mapping"}
    )
    assert absent.intraday_gate_present is False
    assert absent.intraday_allowed is None
