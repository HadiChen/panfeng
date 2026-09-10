"""Automation package public surface."""

from panfeng.automation.signal_input import AutomationConfig, load_automation_config

from panfeng.automation.v2_pipeline import (
    MinimalV2PipelineResult,
    run_minimal_v2_pipeline,
)

__all__ = [
    "AutomationConfig",
    "load_automation_config",
    "MinimalV2PipelineResult",
    "run_minimal_v2_pipeline",
]
