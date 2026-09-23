import pytest

from panfeng.contracts import SetupType
from panfeng.strategies.definitions import (
    SETUP_DEFINITIONS,
    V1_DEFINITIONS,
    V2_DEFINITIONS,
    default_registry,
)
from panfeng.strategies.registry import (
    LifecycleStatus,
    StrategyDefinition,
    StrategyRegistry,
)
from panfeng.strategies.setup_evaluator import SETUP_SPECS, structures_for_setup


def test_default_registry_is_explicit_and_versioned_without_default_strategy():
    registry = default_registry()
    keys = {(item.strategy_id, item.strategy_version) for item in registry.all()}
    assert len(keys) == len(registry.all())
    assert len(V1_DEFINITIONS) == 3
    assert len(V2_DEFINITIONS) >= 1
    assert all(item.output_contract.research_only for item in registry.all())
    with pytest.raises(KeyError):
        registry.get("default", "latest")


def test_registry_rejects_duplicate_and_tracks_ineligible_status():
    """A strategy outside ``active`` is loaded but never eligible.

    The point of P0-4 is exactly this: registration and permission are
    different things, and only ``active`` grants permission.
    """

    item = V1_DEFINITIONS[0]
    registry = default_registry()
    with pytest.raises(ValueError, match="duplicate"):
        registry.register(item)
    paused = StrategyDefinition(
        item.strategy_id + "-paused",
        item.strategy_version,
        item.family,
        item.applicable_market_regimes,
        item.input_requirements,
        item.output_contract,
        lifecycle_status=LifecycleStatus.PAUSED.value,
    )
    registry.register(paused)
    assert paused in registry.all()
    assert paused not in registry.eligible()
    assert paused.strategy_id not in registry.eligible_ids()


def test_all_five_lifecycle_states_are_representable():
    states = {item.value for item in LifecycleStatus}
    assert states == {"candidate", "active", "downgraded", "paused", "retired"}

    registry = StrategyRegistry()
    base = V1_DEFINITIONS[0]
    for state in sorted(states):
        moved = StrategyDefinition(
            f"{base.strategy_id}-{state}",
            base.strategy_version,
            base.family,
            base.applicable_market_regimes,
            base.input_requirements,
            base.output_contract,
            lifecycle_status=state,
        )
        registry.register(moved)
    assert len(registry.all()) == 5
    assert {item.strategy_id for item in registry.eligible()} == {
        f"{base.strategy_id}-active"
    }


def test_retired_is_terminal_and_only_active_may_reach_decisions():
    active = V1_DEFINITIONS[0].transition_to("active")
    for target in ("downgraded", "paused", "retired"):
        assert active.transition_to(target).lifecycle_status == target

    retired = active.transition_to("retired")
    with pytest.raises(ValueError, match="illegal lifecycle transition"):
        retired.transition_to("active")
    # Retired cannot even go back to itself through a "transition".
    assert retired.transition_to("retired") is retired


def test_unclaimed_strategy_defaults_to_candidate_not_active():
    """P0-4: an unvalidated strategy must default to disabled/research-only.

    If the default were ``active``, registering a half-finished strategy would
    silently start emitting signals.
    """

    base = V1_DEFINITIONS[0]
    tacit = StrategyDefinition(
        "never-claimed",
        base.strategy_version,
        base.family,
        base.applicable_market_regimes,
        base.input_requirements,
        base.output_contract,
    )
    assert tacit.lifecycle_status == LifecycleStatus.CANDIDATE.value
    assert tacit.validation_status == "unvalidated"
    assert tacit.is_eligible is False


def test_setup_definitions_derive_from_specs_instead_of_duplicating_them():
    """Registration must not restate what SETUP_SPECS already knows.

    These could drift: someone edits a spec, the registry keeps the old list,
    and candidates start being evaluated against requirements nobody sees.
    """

    for definition in SETUP_DEFINITIONS:
        spec = SETUP_SPECS[SetupType(definition.strategy_id)]
        assert tuple(sorted(item.name for item in definition.input_requirements)) == (
            tuple(sorted(spec.required + spec.supporting + spec.veto))
        )
        roles = {item.name: item.role for item in definition.input_requirements}
        for name in spec.veto:
            assert roles[name] == "veto"
        for name in spec.supporting:
            assert roles[name] == "supporting"
        for name in spec.required:
            assert roles[name] == "required"


def test_setup_applicable_structures_follow_the_router():
    """Declared applicability == actual routing, or the claim is a lie."""

    for definition in SETUP_DEFINITIONS:
        routed = structures_for_setup(SetupType(definition.strategy_id))
        assert definition.applicable_structures == routed


def test_unrouted_setups_stay_candidates():
    """A setup nothing routes to must not advertise itself as active.

    These three have complete specs and evaluation code, so they look like live
    strategies in review. They cannot be selected by any structure stage.
    """

    unrouted = {
        item.strategy_id
        for item in SETUP_DEFINITIONS
        if not structures_for_setup(SetupType(item.strategy_id))
    }
    assert unrouted == {
        "ma_pullback_confirm",
        "ma20_support_reclaim",
        "temporary_exit_watch",
    }
    registry = default_registry()
    for strategy_id in unrouted:
        assert registry.latest(strategy_id).is_eligible is False


def test_every_claim_declares_its_scope_limits_and_invalidation():
    for definition in default_registry().all():
        assert definition.capital_role in {"trading", "reserve"}
        assert definition.max_actions_per_session >= 0
        assert definition.family.strip()
        assert definition.applicable_market_regimes


def test_registry_replays_identically_regardless_of_registration_order():
    """P0-4 acceptance: same inputs, same result, order-independent."""

    forward = StrategyRegistry(V1_DEFINITIONS + V2_DEFINITIONS + SETUP_DEFINITIONS)
    backward = StrategyRegistry(
        tuple(reversed(V1_DEFINITIONS + V2_DEFINITIONS + SETUP_DEFINITIONS))
    )
    assert forward.eligible_ids() == backward.eligible_ids()
    assert {item.identity for item in forward.all()} == {
        item.identity for item in backward.all()
    }
    mapping = forward.as_mapping()
    assert mapping.keys() == backward.as_mapping().keys()
    for key in mapping:
        assert (
            mapping[key].lifecycle_status == backward.as_mapping()[key].lifecycle_status
        )
