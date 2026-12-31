"""Stable API DTOs for the v2 read-only research-family projection.

批次 57（UI 优化批次 C-1）：因子截面 / 行业轮动 / 止损五基线回放 /
walk-forward 分段 / ML 就绪与观察期 / 事件日内门 / 归因。

纪律：字段全部来自冻结工件，缺失就是 ``None``（不填默认值、不重算、不插值）。
``extra="allow"`` 继承而来，工件新增字段自动透传，DTO 不会因为工件演进失效。
"""

from __future__ import annotations

from typing import Any

from panfeng.dashboard.schemas import DashboardModel


class FactorRankingRow(DashboardModel):
    thscode: str
    factor_values: dict[str, float | None] = {}
    factor_percentiles: dict[str, float | None] = {}
    evidence_status: str | None = None


class FactorRankingResponse(DashboardModel):
    as_of_date: str | None = None
    family: str | None = None
    schema_version: int | str | None = None
    status: str | None = None
    blocked_reason: str | None = None
    rejected_counts: dict[str, Any] = {}
    # 财报快照源与法定披露 as-of 口径说明（工件如实披露，前端照抄展示）。
    fundamentals_source: str | None = None
    fundamentals_asof_note: str | None = None
    factor_names: list[str] = []
    # 工件原始行数（过滤/截断前的分母）。
    total_rows: int = 0
    returned_rows: int = 0
    # 未返回全部工件行（截断或过滤），前端必须显式提示而不是假装看完了。
    truncated: bool = False
    sort_by: str | None = None
    sort_direction: str = "desc"
    rows: list[FactorRankingRow] = []


class RotationRankingRow(DashboardModel):
    thscode: str
    name: str | None = None
    rank: int | None = None
    tier: str | None = None
    dimension_values: dict[str, float | None] = {}
    dimension_percentiles: dict[str, float | None] = {}
    reason_codes: list[str] = []
    evidence_status: str | None = None


class RotationReplaySummary(DashboardModel):
    total_return: float | None = None
    max_drawdown: float | None = None
    rebalance_count: int | None = None
    turnover: float | None = None
    trade_count: int | None = None
    # 等距抽样（只挑点，不插值）；``equity_curve_sampled`` 标明已被抽样。
    equity_curve: list[list[Any]] = []
    equity_curve_sampled: bool = False
    equity_curve_total_points: int = 0
    scope_note: str | None = None
    skipped_count: int | None = None


class RotationRankingResponse(DashboardModel):
    as_of_date: str | None = None
    run_id: str | None = None
    family: str | None = None
    schema_version: int | str | None = None
    status: str | None = None
    blocked_reason: str | None = None
    research_only: bool | None = None
    offline: bool | None = None
    # v2.1 设计：没有 composite score，None 逐字直显，不做任何美化。
    composite_score: float | None = None
    composite_note: str | None = None
    scope_note: str | None = None
    coverage: dict[str, Any] = {}
    tier_counts: dict[str, int] = {}
    total_rows: int = 0
    returned_rows: int = 0
    truncated: bool = False
    rows: list[RotationRankingRow] = []
    replay: RotationReplaySummary | None = None


class BaselineSummary(DashboardModel):
    key: str
    positions: int | None = None
    exit_signals: int | None = None
    horizon_exits: int | None = None
    net_pnl: float | None = None
    wrong_exit_count: int | None = None
    wrong_exit_fraction: float | None = None
    sold_too_early_count: int | None = None
    sold_too_early_fraction: float | None = None
    avg_extra_loss_vs_fixed2_bps: float | None = None
    execution_failures: int | None = None


class StopBaselinePosition(DashboardModel):
    baseline: str
    segment: str | None = None
    symbol: str | None = None
    entry_date: str | None = None
    entry_price: float | None = None
    size: int | None = None
    entry_regime: str | None = None
    group: str | None = None
    exit_date: str | None = None
    exit_price: float | None = None
    exit_reason: str | None = None
    net_pnl: float | None = None
    wrong_exit: bool | None = None
    sold_too_early: bool | None = None
    post_exit_min_low_10d: float | None = None


class StopBaselineReplayResponse(DashboardModel):
    experiment_id: str | None = None
    entries_replayed: int | None = None
    symbols: list[str] = []
    date_range: list[str] = []
    market_regime: str | None = None
    baseline_keys: list[str] = []
    baselines: list[BaselineSummary] = []
    # 只有显式 ``include_positions=true`` 才有值；否则 None（不是空列表）。
    positions: list[StopBaselinePosition] | None = None


class WalkForwardSegment(DashboardModel):
    label: str | None = None
    start: str | None = None
    end: str | None = None
    trade_count: int | None = None
    win_rate_pct: float | None = None
    total_return_pct: float | None = None
    max_drawdown_pct: float | None = None
    net_pnl: float | None = None
    profit_factor: float | None = None
    strategy_params: dict[str, Any] = {}
    data_limitations: list[str] = []


class WalkForwardResponse(DashboardModel):
    strategy: str | None = None
    strategy_version: str | None = None
    benchmark_symbol: str | None = None
    mode: str | None = None
    research_only: bool | None = None
    schema_version: int | str | None = None
    tradable_symbols: list[str] = []
    groups_by_symbol: dict[str, str] = {}
    selection: dict[str, Any] = {}
    aggregate: dict[str, Any] = {}
    segments: list[WalkForwardSegment] = []


class MlFold(DashboardModel):
    fold: int | None = None
    train_start: str | None = None
    train_end: str | None = None
    test_start: str | None = None
    test_end: str | None = None
    n_train: int | None = None
    n_train_positives: int | None = None
    n_test: int | None = None
    n_test_positives: int | None = None
    purge_days: int | None = None
    embargo_days: int | None = None


class MlDiscrimination(DashboardModel):
    auc_mean: float | None = None
    auc_min: float | None = None
    aucs: list[float] = []
    lift_mean: float | None = None
    lift_min: float | None = None
    top_quantile_lift: list[float] = []
    permutation_verdict: str | None = None
    failed_checks: list[str] = []
    passed: bool | None = None
    verdict: str | None = None


class MlReadinessResponse(DashboardModel):
    as_of_date: str | None = None
    run_id: str | None = None
    generated_at: str | None = None
    schema_version: int | str | None = None
    research_only: bool | None = None
    offline: bool | None = None
    ready: bool | None = None
    failed_gates: list[str] = []
    feature_mode: str | None = None
    features: list[str] = []
    # 模型未过 OOS 门、research-only 永不 eligible 是事实，只直显不推断。
    model_status: str | None = None
    discrimination: MlDiscrimination | None = None
    folds: list[MlFold] = []
    label_definition: dict[str, Any] = {}
    future_leakage: dict[str, Any] = {}
    overfit: dict[str, Any] = {}
    constraint_boundaries: dict[str, Any] = {}


class MlObservationThresholds(DashboardModel):
    candidate_rows: int
    trade_days: int
    regimes: int


class MlObservationResponse(DashboardModel):
    """观察期影子账本聚合（只读 ml_shadow_ledger，不推断、不重算）。

    ``mode`` / ``participates_in_decisions`` 是系统定位的显式声明：ML 处于
    观察期，只记录打分与样本，不参与任何决策。``available`` 为 false 表示
    账本表尚不存在或未配置数据库（空态），不伪造计数。
    """

    mode: str = "observation"
    participates_in_decisions: bool = False
    available: bool = False
    model_version: str | None = None
    first_trade_date: str | None = None
    last_trade_date: str | None = None
    trade_days: int = 0
    candidate_rows: int = 0
    scored_rows: int = 0
    unscored_rows: int = 0
    executable_rows: int = 0
    blocked_rows: int = 0
    pending_outcome_rows: int = 0
    regimes: int = 0
    thresholds: MlObservationThresholds
    thresholds_met: bool = False


class EventCapability(DashboardModel):
    id: str
    command: str | None = None
    window: str | None = None
    paging: str | None = None


class EventTaskGate(DashboardModel):
    task: str
    label: str | None = None
    status: str = "unknown"
    required_data: list[str] = []


class EventTaskGateStatus(DashboardModel):
    # 事件日内族没有日更工件落盘，门状态不可知 —— 恒 unknown，绝不猜"已开/未开"。
    status: str = "unknown"
    tasks: list[EventTaskGate] = []
    missing_artifact_note: str = ""


class EventTask0Decision(DashboardModel):
    decision: str | None = None
    decided_on: str | None = None
    note: str | None = None


class EventAuctionProgress(DashboardModel):
    accumulated_days: int
    required_days: int | None = None
    remaining_days: int | None = None
    time_gate_passed: bool | None = None
    first_date: str | None = None
    last_date: str | None = None
    total_rows: int | None = None
    latest_day_rows: int | None = None
    universe_size: int | None = None
    coverage_ratio: float | None = None
    null_rates: dict[str, float | None] = {}
    history_backfill_days: int | None = None


class EventLimitUpObservation(DashboardModel):
    trade_date: str
    limit_up_count: int
    consecutive_board_distribution: dict[str, int] = {}
    seal_money_null_rate: float | None = None
    limit_up_time_null_rate: float | None = None


class EventGateStatusArtifact(DashboardModel):
    as_of_date: str
    generated_at: str | None = None
    schema_version: int | str | None = None
    research_only: bool | None = None
    offline: bool | None = None
    task0: EventTask0Decision | None = None
    auction_progress: EventAuctionProgress | None = None
    limit_up_observation: EventLimitUpObservation | None = None
    execution_binding: str | None = None


class EventGatesResponse(DashboardModel):
    source: str
    capability_count: int = 0
    capabilities: list[EventCapability] = []
    task_gate_status: EventTaskGateStatus
    gate_status: EventGateStatusArtifact | None = None
    note: str | None = None


class AttributionResponse(DashboardModel):
    kind: str
    source: str
    artifact_dir: str
    # 三类归因工件结构不同（rejection 有 summary/candidate_records、
    # trend-regime 是 purpose/segments、silence-window 是 market_anchor/
    # live_observation），所以顶层非列表键值一律原样透传，不猜键名。
    summary: dict[str, Any] = {}
    record_count: int = 0
    # 明细来源键名；工件没有逐条明细数组时为 None。
    records_key: str | None = None
    # 明细只在显式 ``records=true`` 时返回；否则 None。
    records: list[dict[str, Any]] | None = None


__all__ = [
    "AttributionResponse",
    "BaselineSummary",
    "EventAuctionProgress",
    "EventCapability",
    "EventGateStatusArtifact",
    "EventGatesResponse",
    "EventLimitUpObservation",
    "EventTask0Decision",
    "EventTaskGate",
    "EventTaskGateStatus",
    "FactorRankingResponse",
    "FactorRankingRow",
    "MlDiscrimination",
    "MlFold",
    "MlObservationResponse",
    "MlObservationThresholds",
    "MlReadinessResponse",
    "RotationRankingResponse",
    "RotationRankingRow",
    "RotationReplaySummary",
    "StopBaselinePosition",
    "StopBaselineReplayResponse",
    "WalkForwardResponse",
    "WalkForwardSegment",
]
