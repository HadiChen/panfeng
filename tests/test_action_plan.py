from panfeng.risk.action_plan import build_action_plan


def test_legacy_builder_without_provenance_is_never_executable():
    plan = build_action_plan(
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("e1",),
    )

    assert plan.executable is False
    assert "action_plan_provenance_missing" in plan.reason_codes


def test_blocking_gate_prevents_executable_action():
    plan = build_action_plan(
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("e1",),
        blocking_reasons=("source_conflict",),
    )
    assert plan.executable is False
    assert plan.research_only is True


def test_invalid_entry_band_fails_closed():
    plan = build_action_plan(
        action="open",
        classification="starter_only",
        entry_band=(11.0, 10.0),
        no_chase=False,
        pressure=12.0,
        invalidation=9.0,
        position_precondition="flat",
        evidence_refs=("e1",),
    )
    assert plan.executable is False
    assert "invalid_entry_band" in plan.reason_codes


def test_open_plan_with_missing_pressure_or_invalidation_is_not_executable():
    plan = build_action_plan(
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="flat",
        evidence_refs=("e1",),
    )
    assert plan.executable is False
    assert "required_action_levels_missing" in plan.reason_codes
