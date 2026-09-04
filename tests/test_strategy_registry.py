import pytest

from panfeng.strategies.definitions import (
    V1_DEFINITIONS,
    V2_DEFINITIONS,
    default_registry,
)
from panfeng.strategies.registry import StrategyDefinition


def test_default_registry_is_explicit_and_versioned_without_default_strategy():
    registry = default_registry()
    keys = {(item.strategy_id, item.strategy_version) for item in registry.all()}
    assert len(keys) == len(registry.all())
    assert len(V1_DEFINITIONS) == 3
    assert len(V2_DEFINITIONS) >= 1
    assert all(item.output_contract.research_only for item in registry.all())
    with pytest.raises(KeyError):
        registry.get("default", "latest")


def test_registry_rejects_duplicate_and_tracks_paused_status():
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
        status="paused",
    )
    registry.register(paused)
    assert paused in registry.all()
    assert paused not in registry.enabled()
