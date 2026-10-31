"""批次 58：复盘组响应 DTO（anomalies 透传 + MFE/MAE 聚合）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AnomaliesResponse(BaseModel):
    date: str
    artifact: dict[str, Any]


class MfeMaeWindow(BaseModel):
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None

    model_config = {"populate_by_name": True}


class MfeMaeGroup(BaseModel):
    classification: str
    signal_count: int
    mfe_samples: int
    mfe_mean: float | None
    mfe_median: float | None
    mae_samples: int
    mae_mean: float | None
    mae_median: float | None
    outcome_samples: int
    win_count: int
    win_rate_pct: float | None
    gap_samples: int
    gap_mean: float | None
    gap_median: float | None
    incomplete_window_count: int


class MfeMaeResponse(BaseModel):
    window: MfeMaeWindow
    artifact_count: int
    signal_count: int
    skipped_counts: dict[str, int]
    review_result_dist: dict[str, int]
    groups: list[MfeMaeGroup]
