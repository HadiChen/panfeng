"""Minimal fail-closed v2 application pipeline.

This first vertical slice deliberately publishes only blocked or no-action
decisions. Candidate-to-action processing is added by later batches.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import re
from typing import Any
import hashlib
import json

from panfeng.contracts import (
    CANONICAL_OBJECT_TYPES,
    ActionPlan,
    ActionType,
    CandidateClassification,
    Classification,
    ConflictClassification,
    DecisionStatus,
    EvidenceStatus,
    RiskAssessment,
    RiskDecisionStatus,
    RiskOverlay,
    Session,
    SetupType,
    SourceGate,
    StructureStage,
)
from panfeng.data.facts import (
    ASSET_TYPES,
    DailyBarFact,
    FrozenRunInputManifest,
    FrozenV2FactInput,
    daily_bar_fact_from_dict,
    daily_bar_fact_to_dict,
    validate_daily_bar_facts,
)
from panfeng.data.fact_provenance import validate_daily_bar_fact_raw
from panfeng.data.source_status import SourceObservation, source_observation_from_dict
from panfeng.data.time_context import TimeContext, TradingCalendar
from panfeng.automation.evidence import build_signal_evidence
from panfeng.automation.review_lifecycle import (
    build_review_lifecycle,
    review_hook_object,
)
from panfeng.automation.position_add import build_position_add_items
from panfeng.automation.profit_reduce import build_profit_reduce_items
from panfeng.automation.stop_exit import build_stop_exit_items, build_stop_reduce_items
from panfeng.automation.swing_t import build_swing_t_items
from panfeng.indicators.volatility import NOISE_FLOOR_ATR
from panfeng.portfolio.execution_constraints import assess_execution_risk, ticker_of
from panfeng.strategies.setup_evaluator import SETUP_SPECS
from panfeng.portfolio.t1 import (
    MarketSession,
    NextDayScenarios,
    TActionPlan,
    TRejection,
    build_next_day_scenarios,
    build_t1_position,
    build_t_action_plan,
)
from panfeng.portfolio.budget import (
    MAX_STOP_DISTANCE_RATIO,
    BudgetContext,
    BudgetDecision,
    BudgetPolicy,
    BudgetRequest,
    allocate_budget,
)
from panfeng.portfolio.ledger import (
    PortfolioSnapshot,
    Position,
    canonical_position_role,
)
from panfeng.portfolio.position_gate import gate_position_action
from panfeng.portfolio.position_state import TEMPORARY_EXIT
from panfeng.portfolio.regime_gate import apply_regime_cap_to_candidate
from panfeng.portfolio.tradability import (
    TradabilityEvidence,
    refuse_untradable,
)
from panfeng.reports.decision_bundle import (
    DecisionBundle,
    build_decision_bundle,
    write_decision_bundle,
)
from panfeng.reports.execution_plan import ExecutionPlan, project_execution_plan
from panfeng.risk.action_plan import build_action_plan
from panfeng.risk.levels import compute_risk_levels
from panfeng.risk.conflicts import (
    ConflictDecision,
    ProposedAction,
    resolve_conflicts,
)
from panfeng.risk.overlay import apply_risk_overlay
from panfeng.regime.structure import classify_structure
from panfeng.research import behavioral_reminders
from panfeng.strategies.definitions import default_registry
from panfeng.strategies.registry import StrategyRegistry
from panfeng.strategies.setup_evaluator import (
    evaluate_setup,
    evaluate_starter_confirmation,
    route_setup,
)


_MODES = frozenset(Session)  # P0-2: was a literal copy of the session vocabulary
_PULLBACK_REPAIR_STARTER_SETUPS = frozenset(
    {
        SetupType.RANGE_PULLBACK,
        SetupType.MA_PULLBACK_CONFIRM,
        SetupType.MA20_SUPPORT_RECLAIM,
    }
)
_SOURCE_STATUS_PRIORITY = {
    EvidenceStatus.AVAILABLE: 0,
    EvidenceStatus.SINGLE_SOURCE: 1,
    EvidenceStatus.UNKNOWN: 2,
    EvidenceStatus.STALE: 3,
    EvidenceStatus.UNAVAILABLE: 4,
    EvidenceStatus.DIVERGED: 5,
    EvidenceStatus.CONFLICT: 6,
}


@dataclass(frozen=True)
class MinimalV2PipelineResult:
    stage: str
    bundle: DecisionBundle
    json_path: Path
    markdown_path: Path
    report_sha256: str
    markdown_sha256: str


def build_v2_candidates_from_signal_input(
    payload: Mapping[str, object],
    *,
    mode: str | None = None,
    t1_context: Mapping[str, object] | None = None,
    sector_by_symbol: Mapping[str, str] | None = None,
    correlation_by_symbol: Mapping[str, str] | None = None,
    registry: StrategyRegistry | None = None,
    generated_at: datetime | None = None,
    source_gate: SourceGate | None = None,
) -> tuple[dict[str, object], ...]:
    """Project frozen signal-input rows into structure/setup candidates.

    ``sector_by_symbol`` comes from the portfolio binding.  Without it a
    candidate cannot say which sector it belongs to, and the sector cap has
    nothing to compare against - it is left unset rather than guessed, so the
    budget layer falls back to its own "unknown".

    ``registry`` overrides the strategy states in force for this projection.
    Defaulting to the built-in registry keeps production deterministic, while
    letting a test (or a replay) pin another set of lifecycle states without
    mutating global registration.

    ``mode`` is the caller's run session when known (``v2_decision`` always
    knows it).  The final signal-input artifact does not persist run context;
    reading only ``payload["mode"]`` made a real close run look like a
    missing-mode run and degrade confirmed entries to ``tomorrow_confirm``.
    An explicit argument wins; payload mode remains the direct-call fallback.

    ``generated_at`` pins the candidate projection time (P2-1c: canonical
    ``StrategyCandidate`` requires it).  When omitted it falls back to the
    row's own ``generated_at`` and finally to the trade date's UTC midnight -
    deterministic, so replays stay byte-stable; callers with a real run clock
    (``v2_decision``) pass theirs through.
    """

    active_registry = registry if registry is not None else _REGISTRY

    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("signal input rows are missing")
    candidates: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("signal input row is invalid")
        if "ma5_slope_pct_5d" not in row or "ma_convergence_score" not in row:
            # Older signal-input artifacts remain valid but do not claim the
            # batch-4 structure/setup capability.
            continue
        previous_stage = row.get("previous_structure_stage")
        # P2-1 参数管道：结构口径随行留痕（signal_input 解析配置后冻结进行），
        # 重投影从行读回同一套阈值——持久化快照与报告的阶段永不漂移；
        # 无留痕的旧行走注册表默认口径。
        row_thresholds = row.get("structure_thresholds")
        decision = classify_structure(
            row,
            previous_stage=(
                previous_stage
                if isinstance(previous_stage, str) and previous_stage != "unknown"
                else None
            ),
            previous_transition=row.get("previous_structure_transition"),
            previous_trade_date=row.get("previous_structure_trade_date"),
            thresholds=(
                dict(row_thresholds) if isinstance(row_thresholds, Mapping) else None
            ),
        )
        stage = decision.stage.value
        candidate_evidence = _candidate_evidence_refs(row)
        # P2-1c: canonical StrategyCandidate requires non-empty evidence_refs.
        # A row without provenance refs still names its own signal-input fact,
        # so the candidate never carries an empty evidence set.
        if candidate_evidence:
            candidate_evidence_refs: tuple[str, ...] = candidate_evidence
        else:
            row_code = row.get("code")
            code_text = (
                row_code.strip()
                if isinstance(row_code, str) and row_code.strip()
                else "unknown"
            )
            row_trade_date_text = row.get("trade_date")
            trade_date_text = (
                row_trade_date_text
                if isinstance(row_trade_date_text, str) and row_trade_date_text.strip()
                else "unknown"
            )
            candidate_evidence_refs = (
                f"fact:signal_input:{trade_date_text}:{code_text}",
            )
        features = dict(row)
        features["structure_stage"] = stage
        features["evidence_refs"] = candidate_evidence_refs
        features["trigger_price"] = row.get("structure_trigger_price")
        features["market_context_direction"] = _market_context_direction(
            row.get("market_regime")
        )
        routed_setup = _setup_for_stage(stage, features)
        setup, suppressed_setup = _apply_strategy_gate(routed_setup, active_registry)
        evaluation = evaluate_setup(
            setup, features, t1_context=t1_context or {"sellable_quantity": 0}
        )
        reason_codes = list(evaluation.reason_codes)
        if suppressed_setup is not None:
            # The routed strategy is registered but not eligible (candidate,
            # downgraded, paused or retired).  Record that instead of quietly
            # evaluating a strategy that is not allowed to act.
            reason_codes.append(f"strategy_not_eligible:{suppressed_setup}")

        effective_mode = mode if mode is not None else payload.get("mode")
        early_window = (
            isinstance(effective_mode, str)
            and effective_mode == "intraday"
            and _probe_window_is_early(row.get("probe_window_end"))
        )
        starter_setup = setup is SetupType.REVERSAL_STARTER
        confirmed_starter = False
        starter_confirmation: dict[str, object] | None = None
        if (
            evaluation.status == "signal"
            and starter_setup
            and decision.transition == "stage_confirmed"
        ):
            # TODO 226 反转加仓: a confirmed stage may upgrade the starter to a
            # confirmed entry only through the explicit confirmation gate -
            # trigger held, MA5 not turned back down, sector confirming.
            confirmation = evaluate_starter_confirmation(
                features, t1_context=t1_context or {"sellable_quantity": 0}
            )
            starter_confirmation = confirmation.to_dict()
            if confirmation.status == "signal":
                confirmed_starter = True
                reason_codes.append("starter_confirmation_confirmed")
            else:
                reason_codes.extend(confirmation.reason_codes)

        levels = compute_risk_levels(row, setup=setup.value)
        # 2026-11-05 口径修正（补 11-11 可达性修复）：超延展不再一票否决。
        # 真实行情里超延展最常表现为 close > trigger*1.03，评估层会打
        # ``price_extended_no_chase`` 并把 status 判成 reject/watch，这会让
        # 原先要求 ``status == signal`` 的 chase probe 分支在真实数据上不可达。
        # 只放行「评估层 reason 全为超延展自身」且 setup 成立的行；
        # veto:* / condition_failed:* / t1_context_missing / 缺证据 / 缺 setup
        # 一律不救，保持 fail-closed。
        extension_only_reasons = frozenset({"no_chase", "price_extended_no_chase"})
        extension_only = (
            evaluation.status != "signal"
            and bool(evaluation.reason_codes)
            and all(code in extension_only_reasons for code in evaluation.reason_codes)
            and setup is not SetupType.WATCH_OR_REJECT
        )
        effective_signal = evaluation.status == "signal" or extension_only
        classification = (
            "starter_only"
            if effective_signal and starter_setup and not confirmed_starter
            else "confirmed_entry"
            if effective_signal and not early_window
            else "starter_only"
            if effective_signal
            else "watch_only"
        )
        if effective_signal and early_window:
            # TODO 225: an early session window has not accumulated enough
            # intraday evidence for a confirmed entry - only a starter above
            # an explicit trigger may act, anything else stays a watch.
            close_number = _plain_number(row.get("close"))
            trigger_number = _plain_number(row.get("structure_trigger_price"))
            if (
                close_number is None
                or trigger_number is None
                or close_number <= trigger_number
            ):
                classification = "watch_only"
                reason_codes.append("early_window_no_trigger_above")
        # 2026-11-05 口径修正（老大拍板）：超延展（no_chase）不再一票否决。
        # 评估层全过（signal）且仅超延展的行降级为追高试错仓（chase probe）：
        # starter 1/3 风险 + 名义上限（10% 跌停打满 = 一个 risk_budget），
        # 失效位收紧到 MA5×0.99（复用 levels.py 既有 0.99 下乘数），进场带
        # (MA5, close]。其余 gate（VWAP/板块同步/市场风向/早窗证据）原样生效；
        # 早窗证据不足（watch_only）不试探错 —— 缺证据不许当成已通过。
        chase_probe = False
        probe_invalidation: float | None = None
        if effective_signal and levels["no_chase"] is True:
            _probe_close = _plain_number(row.get("close"))
            _probe_ma5 = _plain_number(row.get("ma5"))
            if (
                _probe_close is not None
                and _probe_ma5 is not None
                and _probe_ma5 < _probe_close
            ):
                chase_probe = True
                probe_invalidation = round(_probe_ma5 * 0.99, 4)
        probe_applied = chase_probe and classification in {
            "confirmed_entry",
            "starter_only",
        }
        if probe_applied:
            classification = "starter_only"
            reason_codes.append("chase_probe_starter")
        sector_repair_starter = (
            effective_signal
            and row.get("sector_stage") == "repair_watch"
            and setup in _PULLBACK_REPAIR_STARTER_SETUPS
            and classification in {"confirmed_entry", "starter_only"}
        )
        if sector_repair_starter:
            classification = "starter_only"
            if "sector_repair_watch_starter" not in reason_codes:
                reason_codes.append("sector_repair_watch_starter")
        # Hard invalidation (or a breached one) is an explicit reject regardless
        # of the account-action classification above.
        hard_invalidation = bool(row.get("hard_invalidation")) or bool(
            row.get("invalidation_breached")
        )
        # Time-validity is a separate dimension from the account-action
        # ``classification``.  It is what lets the preopen gate live inside the
        # main chain: an actionable setup in a non-today mode degrades to
        # ``tomorrow_confirm`` rather than being mislabeled actionable.
        candidate_classification = _candidate_time_validity(
            account_classification=classification,
            hard_invalidation=hard_invalidation,
            mode=effective_mode,
        )
        candidate: dict[str, object] = {
            "candidate_id": f"{row.get('code', 'unknown')}:{row.get('trade_date', 'unknown')}:{setup.value}",
            "code": row.get("code"),
            "name": row.get("name"),
            "structure_stage": stage,
            "structure_transition": decision.transition,
            "structure_rule": decision.winning_rule,
            "trigger_price": row.get("structure_trigger_price"),
            "invalidation_price": (
                probe_invalidation if probe_applied else row.get("invalidation_price")
            ),
            # Volatility, carried through so sizing can tell a stop inside the
            # noise band from one that has real room (P1-2).  Absent when the
            # data layer could not produce it; sizing then says so rather than
            # guessing a value.
            "atr": row.get("atr"),
            "atr_pct": row.get("atr_pct"),
            # MA5 travels with the candidate so the position state machine can
            # tell "price is under the short average" without re-deriving it
            # from a series it does not have (P1-3).
            "ma5": row.get("ma5"),
            # The indicator/state layer's verdict travels with the candidate so
            # downstream readers (and the bundle's market_state / sector_state
            # sections) see the same regime the strategy ran against, not a
            # recomputed guess (P0-1 gap 1).
            "market_regime": row.get("market_regime"),
            "sector_stage": row.get("sector_stage"),
            "setup_type": setup.value,
            "setup_status": evaluation.status,
            "setup_evaluation": evaluation.to_dict(),
            "classification": classification,
            # Time-validity dimension, distinct from ``classification`` above
            # (TODO.md:79).  ``today_actionable`` only when a real same-day mode
            # admits execution; otherwise ``tomorrow_confirm`` / ``watch_only``.
            "candidate_classification": candidate_classification,
            # P0-6: a starter probe locks under T+1 the moment it fills, so the
            # overnight invalidation plan travels with the candidate instead of
            # being reconstructed after the fact.  Early-window starters are
            # held to the same rule (TODO 225).
            "t1_overnight_plan": (
                {
                    "rule": "exit_on_invalidation_breach",
                    "invalidation_price": (
                        probe_invalidation
                        if probe_applied
                        else row.get("invalidation_price")
                    ),
                    "scope": "starter_only",
                }
                if evaluation.status == "signal"
                and (
                    starter_setup
                    or early_window
                    or probe_applied
                    or sector_repair_starter
                )
                else None
            ),
            # Present only when a confirmed stage actually ran the add-on gate;
            # absent (not null-faked) when it never applied.
            "starter_confirmation": starter_confirmation,
            "reason_codes": reason_codes,
            "evidence_refs": list(candidate_evidence_refs),
            # What the budget request reads.  A new opportunity is always a
            # trading lot: core is a long-held account-side claim, not
            # something one signal can assert.
            #
            # strategy_id names the strategy this signal came from.  The setup
            # *is* the strategy identity and every setup is registered, so the
            # registry decides whether it may claim anything: a setup that is
            # not eligible is downgraded to watch_or_reject above and can never
            # reach this field.  It decides which strategy's exposure this
            # action belongs to.  It deliberately does NOT decide how much of
            # an existing position is sellable: see _cover_and_resolve_
            # candidates for why that is read per symbol instead.
            "current_price": row.get("close"),
            "strategy_id": setup.value,
            # Set only when the routed strategy was suppressed as ineligible;
            # kept so a review can see why a stage produced nothing tradable.
            "suppressed_setup": suppressed_setup,
            "role": "trading",
        }
        for field in _RISK_INPUT_FIELDS:
            if field in row:
                candidate[field] = row[field]
        # Entry levels are *derived* from the row rather than read out of it.
        # The row carries every input (close, ma5, ma20, low_20, high_20,
        # prior_high_20, the distances, rsi14) but no band, and nothing else in
        # the v2 chain computed one - so the buy side reached ActionPlan with
        # no levels at all and was refused with
        # ``required_action_levels_missing`` every single run.
        # levels 已在评估前计算（探针判定需要 no_chase）；此处只做挂载。
        candidate["entry_band"] = levels["entry_band"]
        candidate["no_chase"] = levels["no_chase"]
        candidate["chase_forbidden_above"] = levels["chase_forbidden_above"]
        candidate["missed_low_risk_entry"] = levels["missed_low_risk_entry"]
        if probe_applied:
            # 追高试错仓：band 纪律被显式替换为有界风险。进场带锚在
            # (MA5, close]，执行层 worst case 就是现价；chase_forbidden_above
            # 保留展示超延展事实，但不再进 no_chase 否决（理由码留痕）。
            # probe_applied 蕴含 close/ma5 均为有限数且 ma5 < close（探针判定）。
            _probe_ma5 = _plain_number(row.get("ma5"))
            _probe_close = _plain_number(row.get("close"))
            if _probe_ma5 is None or _probe_close is None:
                raise ValueError("chase probe applied without measurable close/ma5")
            candidate["entry_band"] = {
                "low": round(_probe_ma5, 4),
                "high": round(_probe_close, 4),
            }
            candidate["no_chase"] = False
            candidate["chase_probe"] = True
            candidate["position_scale"] = "chase_probe_third"
        elif sector_repair_starter:
            candidate["position_scale"] = "sector_repair_watch_third"
        # An explicit level in the row wins over a derived one: the row is what
        # the risk layer actually assessed, and second-guessing it here would
        # make the report disagree with the assessment that produced it.
        candidate["pressure"] = (
            row["pressure"] if row.get("pressure") is not None else levels["pressure"]
        )
        candidate["invalidation"] = (
            probe_invalidation
            if probe_applied
            else (
                row["invalidation_price"]
                if row.get("invalidation_price") is not None
                else levels["invalidation"]
            )
        )
        code = row.get("code")
        if sector_by_symbol and isinstance(code, str):
            mapped = sector_by_symbol.get(code)
            if mapped:
                candidate["sector_id"] = mapped
        # 相关性桶（2026-10-12 口径决策；2026-12-30 修订：取消板块兜底）。
        # 只有显式 correlation_groups 声明过的标的才带 correlation_id 并受相关性
        # 帽约束；其余标的该档为空，预算阶梯跳过它。与 resolution._exposures 同链
        # ——敞口侧同样只聚合显式分组。
        if isinstance(code, str) and correlation_by_symbol:
            bucket = correlation_by_symbol.get(code)
            if bucket:
                candidate["correlation_id"] = bucket
        # P2-1c (TODO.md:107): carry the canonical StrategyCandidate required
        # keys on the projected dict.  Consumers keep reading the original
        # keys; ``setup`` stays the account-action string here (the
        # preregistration binding compares it against lifecycle_scope) - its
        # mapping normalization is the remaining wiring step, as is moving the
        # risk-input fields into ``risk_snapshot``.
        code_value = row.get("code")
        symbol = (
            code_value.strip()
            if isinstance(code_value, str) and code_value.strip()
            else "unknown"
        )
        row_trade_date = row.get("trade_date")
        if not isinstance(row_trade_date, str) or not row_trade_date.strip():
            # Rows carry no per-row trade_date in real signal inputs; the
            # frozen payload's top-level trade_date is the row's date.
            payload_trade_date = payload.get("trade_date")
            if isinstance(payload_trade_date, str) and payload_trade_date.strip():
                row_trade_date = payload_trade_date
            else:
                raise ValueError(
                    "candidate trade_date is required for canonical identity"
                )
        candidate_generated_at = (
            generated_at
            if generated_at is not None
            else datetime.combine(
                date.fromisoformat(row_trade_date),
                datetime.min.time(),
                tzinfo=timezone.utc,
            )
        )
        try:
            candidate_strategy_version = active_registry.latest(
                setup.value
            ).strategy_version
        except ValueError:
            # Degraded sentinel setups (e.g. watch_or_reject) are routing
            # outcomes, not registered strategies - they carry no version.
            # The canonical DTO only requires a non-empty string, and the
            # suppressed original stays visible in ``suppressed_setup``.
            candidate_strategy_version = "0.0.0"
        candidate["object_type"] = CANONICAL_OBJECT_TYPES["strategy_candidate"]
        candidate["symbol"] = symbol
        candidate["strategy_version"] = candidate_strategy_version
        candidate["signal_stage"] = stage
        candidate["trade_date"] = row_trade_date
        # P2-1c batch 2: canonical ``setup`` mapping (the registered-scope
        # comparison in the bundle reads ``setup_type`` out of it).  The flat
        # ``setup_type`` / ``setup_status`` / ``setup_evaluation`` keys stay for
        # consumers that have not migrated yet.
        candidate["setup"] = {
            "setup_type": setup.value,
            "setup_status": evaluation.status,
            "setup_evaluation": evaluation.to_dict(),
        }
        candidate["structure_snapshot"] = {
            "structure_transition": decision.transition,
            "structure_rule": decision.winning_rule,
            "trigger_price": row.get("structure_trigger_price"),
        }
        # The risk-input fields the risk layer actually assessed, carried as a
        # canonical snapshot; the flat keys stay for the same reason.
        candidate["risk_snapshot"] = {
            field: candidate[field]
            for field in _RISK_INPUT_FIELDS
            if field in candidate
        }
        # P3-3：辅助指标随候选展示（ATR/VCP/锚定 VWAP/筹码/布林状态）。
        # 只从行里摊平已计算并验证的值；缺失即缺席，不补值、不改置信度。
        candidate["auxiliary_evidence"] = {
            field: row[field] for field in _AUXILIARY_EVIDENCE_FIELDS if field in row
        }
        candidate["transition_history"] = [
            {
                "stage": stage,
                "transition": decision.transition,
                "rule": decision.winning_rule,
            }
        ]
        # No production signal strength exists yet; carried explicitly as None
        # (never faked) until a source is wired (TODO.md:109).
        candidate["action_strength"] = None
        if source_gate is not None:
            candidate["source_gate"] = source_gate.to_dict()
        # P0-3: canonical SignalEvidence projected from the row's real
        # observations (EvidenceKind vocabulary); as_of = projection time (the
        # frozen row carries no per-row clock), keeping replays deterministic.
        candidate["evidence"] = [
            item.to_dict()
            for item in build_signal_evidence(
                row,
                evaluation=evaluation,
                as_of=candidate_generated_at,
                generated_at=candidate_generated_at,
                trade_date=row_trade_date,
            )
        ]
        # ISO text, not a datetime object: the candidate dict is a JSON payload
        # (_candidate_payload json.dumps it) and StrategyCandidate coerces the
        # ISO string back to an aware timestamp.
        candidate["generated_at"] = candidate_generated_at.isoformat()
        candidates.append(candidate)
    return tuple(candidates)


_RISK_INPUT_FIELDS = (
    "action_type",
    "has_position",
    "source_conflict",
    "intraday_diverged",
    "hard_invalidation",
    "invalidation_breached",
    "failed_breakout",
    "high_position",
    "ma20_break",
    "ma20_reclaim_failure",
    "platform_neckline_break",
    "platform_reclaim_failure",
    "structure_damage",
    "momentum_failure",
    "bearish_divergence",
    "divergence_grade",
    # 顶部结构（P0-3 证据词表统一）：producer 早已产出（高位 + 弱收盘 + 放量
    # 三条件），此前是"有生产无消费"的空证据。只降级不否决，同 momentum 族。
    "top_structure",
    "volume_price_failure",
    "high_volume_stalling",
    "vwap_lost",
    "vwap_reclaim_failed",
    "closed_below_vwap",
    "intraday_weakness",
    "sector_retreat",
    "relative_sector_weakness",
    "confirmed_intraday_escape",
    "confirmed_swing_escape",
    "capital_escape_state",
    "suspected_capital_escape",
    "loss_driven_averaging",
    # Positive intraday evidence: price back above the session VWAP.  Carried
    # so the position state machine has something to re-enter on instead of a
    # branch it can never reach (P1-3).
    "last_above_vwap",
    # Independent acceleration grade (P0-5): never a veto, only a downgrade
    # that makes chasing expensive positions smaller.
    "acceleration_risk",
    # 绝对 5 日均量（股数）：流动性参与率上限（T 交易 max_liquidity_shares）
    # 的证据输入；此前行内只有量比，绝对量被丢弃。
    "volume_ma5",
)

#: P3-3 产品输出：随候选展示的辅助证据字段。这些字段**只进报告**，绝不进入
#: _RISK_INPUT_FIELDS（风险层不读它们），因此展示多少都不改变硬动作。
_AUXILIARY_EVIDENCE_FIELDS = (
    # 波动率归一化（批次 15）
    "atr",
    "atr_pct",
    # VCP 五线索（P2-4）
    "vcp_clues_met",
    "vcp_ma_convergence",
    "vcp_bollinger_squeeze",
    "vcp_range_contraction",
    "vcp_volume_contraction",
    "vcp_breakout_moderate_volume",
    # 锚定 VWAP（P2-4）
    "anchored_vwap",
    "anchored_vwap_kind",
    "anchored_vwap_date",
    "anchored_vwap_distance_pct",
    # 日内 VWAP（TODO 552）：绑定真实分钟线的当日/窗口 VWAP、是否离开低点、
    # 尾盘修复。只展示 —— 这些读数是单源分钟线，未过 probe 的两源交叉校验，
    # 因此绝不能进 _RISK_INPUT_FIELDS；决策链上的 vwap_lost /
    # last_above_vwap 仍只认交叉校验过的 probe 读数。
    "minute_vwap_day",
    "minute_vwap_window",
    "minute_vwap_basis",
    "minute_vwap_left_low",
    "minute_vwap_tail_repaired",
    "minute_vwap_last_above",
    "minute_vwap_bars",
    "minute_vwap_source",
    "minute_vwap_status",
    # 筹码密集区（P2-3，algorithmic_estimate）
    "chip_status",
    "chip_dense_zone_low",
    "chip_dense_zone_high",
    "chip_dense_zone_share",
    "chip_price_vs_dense_zone",
    # 布林带宽状态与沿上轨事实（P2-4，无判空结论）
    "bollinger_bandwidth_state",
    "bollinger_ride_upper_days",
    "bollinger_outside_band",
    # 量价状态（P2-4 形态）
    "volume_price_state",
    # 板块/核心股同步明细（P0-6 TODO:235）：状态、原因码与 probe 证据引用
    # 随候选进工件，使"setup 为什么没过"可追溯到同步证据本身。只展示：
    # 决策语义由 setup required 条件 sector_sync 承担（读行内真值），
    # 明细不进 _RISK_INPUT_FIELDS，展示多少都不改硬动作。
    "sector_sync_status",
    "sector_sync_reason_codes",
    "sector_sync_evidence_refs",
    # 日内支撑分层（P0-5 TODO:191）：五层三态 + 证据族，随候选展示使
    # "支撑到底成立没有"可追溯。只展示：决策语义由 setup 必需条件与风险
    # 覆盖层承担（批次 4 边界：盘中走弱进风险覆盖/持仓动作层）。
    "intraday_support",
)


def _market_context_direction(regime: object) -> str:
    """Map a market regime to its directional context for setup evaluation.

    2026-11-27 修正：这里此前是二值 ``"tailwind" if regime == "trend" else
    "headwind"``，把 ``range`` 与 ``weak`` 折叠成同一个值。后果是报告里无法
    区分"因为大盘空头排列被拦"和"因为大盘只是震荡被拦"，而 ``rules`` 层对
    这两档的处置本来就不同（``range`` 有 ``range_pullback`` 出口）。

    三值化只修正记录口径，**不放宽判定**：``market_tailwind`` 仍是 required
    条件且仍只接受 ``tailwind``，所以 ``neutral`` 与 ``headwind`` 在该 gate 上
    同样不通过；区别在于现在能看出是被哪一档拦下的。
    """

    if regime == "trend":
        return "tailwind"
    if regime == "range":
        return "neutral"
    # weak / unknown / unavailable 一律按逆风处理：缺证据时维持既有的
    # fail-closed 行为，不能因为口径细化而把未知当成中性放行。
    return "headwind"


def _setup_for_stage(stage: str, features: Mapping[str, object]) -> SetupType:
    # Routing lives with the setup specs so declared applicability and actual
    # routing share one table (P0-4: the registry is not allowed to drift).
    # Context overrides read frozen row values only, so the choice stays
    # deterministic on a frozen input.
    return route_setup(stage, features)


#: A probe window ending before this minute-of-day has not covered two full
#: 30-minute bars since the 09:30 open - the early session window (TODO 225).
_EARLY_WINDOW_CUTOFF_MINUTES = 11 * 60


def _probe_window_is_early(value: object) -> bool:
    """True when the probe window ends in the early session (before 11:00).

    An unknown window end also reads as early: without knowing how far the
    intraday evidence reaches, the chain must not hand out confirmed entries.
    """

    minutes = _window_end_minutes(value)
    return True if minutes is None else minutes < _EARLY_WINDOW_CUTOFF_MINUTES


def _window_end_minutes(value: object) -> int | None:
    if isinstance(value, str):
        text = value.strip()
        clock = re.search(r"(\d{1,2}):(\d{2})", text)
        if clock:
            return int(clock.group(1)) * 60 + int(clock.group(2))
        if re.fullmatch(r"\d{4}|\d{6}", text):
            return int(text[:2]) * 60 + int(text[2:4])
        return None
    hour = getattr(value, "hour", None)
    minute = getattr(value, "minute", None)
    if isinstance(hour, int) and isinstance(minute, int):
        return hour * 60 + minute
    return None


def _plain_number(value: object) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


#: The production registry.  Built once at import so every decision sees the
#: same set of strategy states.
_REGISTRY = default_registry()


def _apply_strategy_gate(
    setup: SetupType, registry: StrategyRegistry
) -> tuple[SetupType, str | None]:
    """Return ``(effective_setup, suppressed_setup_id)`` for one routed setup.

    A strategy that is registered but not ``active`` (still a candidate,
    downgraded, paused or retired) may not claim anything downstream: it is
    evaluated as ``watch_or_reject`` instead, and the reason code carries the
    suppressed id so the record still explains itself.

    ``watch_or_reject`` is itself eligible on purpose -- "no tradable setup
    today" is a legitimate outcome, and turning it into an error would pressure
    the pipeline into inventing action to stay busy.
    """
    if setup is SetupType.WATCH_OR_REJECT:
        return setup, None
    if registry.is_eligible(setup.value):
        return setup, None
    return SetupType.WATCH_OR_REJECT, setup.value


#: Run modes that by definition cannot output a live "trade today" candidate.
#: ``preopen`` has no same-day intraday evidence yet; ``offline`` and ``review``
#: are research/analysis modes.  In any of them an otherwise actionable setup
#: may only be scheduled for tomorrow, never marked ``today_actionable``.
_NON_TODAY_MODES = frozenset({"preopen", "offline", "review"})


def _candidate_time_validity(
    *,
    account_classification: str,
    hard_invalidation: bool,
    mode: object,
) -> str:
    """Classify a candidate's time validity (TODO.md:79 / closure gap 6).

    This is a *separate dimension* from the account-action ``classification``
    (starter_only / confirmed_entry / ...).  A candidate is ``today_actionable``
    only when it is an actionable account action, carries no hard invalidation,
    and the run mode admits same-day execution.  Otherwise it degrades to
    ``tomorrow_confirm`` or ``watch_only`` so the preopen gate can be expressed
    inside the main chain rather than guessed at by the reader.
    """

    if hard_invalidation:
        return CandidateClassification.REJECT.value
    if account_classification in (
        Classification.WATCH_ONLY.value,
        Classification.REJECT.value,
    ):
        return CandidateClassification.WATCH_ONLY.value
    if not isinstance(mode, str) or mode in _NON_TODAY_MODES:
        return CandidateClassification.TOMORROW_CONFIRM.value
    return CandidateClassification.TODAY_ACTIONABLE.value


def _candidate_evidence_refs(row: Mapping[str, object]) -> tuple[str, ...]:
    values: list[str] = []
    for field in ("structure_provenance", "intraday_provenance"):
        refs = row.get(field)
        if not isinstance(refs, list):
            continue
        for ref in refs:
            if isinstance(ref, str) and ref and ref not in values:
                values.append(ref)
    return tuple(values)


def freeze_v2_fact_input(
    *,
    run_id: str,
    trade_date: str,
    time_context: TimeContext,
    universe_manifest: FrozenRunInputManifest,
    facts: Sequence[DailyBarFact],
    history_slices: Mapping[str, object] | None = None,
    source_gate: SourceGate | None = None,
    source_observations: Sequence[Mapping[str, object]] | None = None,
    project_root: str | Path,
    mode: str = "close",
) -> FrozenV2FactInput:
    """Validate and freeze the only market facts a v2 run may consume."""

    identity = _identifier(run_id, "run_id")
    data_date = _iso_date(trade_date)
    if not isinstance(time_context, TimeContext):
        raise ValueError("time_context must be a TimeContext")
    if time_context.trade_date.isoformat() != data_date:
        raise ValueError("time_context trade_date does not match frozen trade_date")
    if not isinstance(universe_manifest, FrozenRunInputManifest):
        raise ValueError("universe_manifest must be a FrozenRunInputManifest")
    if mode not in _MODES:
        raise ValueError("mode must be offline, preopen, intraday, close, or review")
    frozen_facts = tuple(facts)
    if not frozen_facts:
        raise ValueError("frozen fact input requires at least one fact")
    if any(not isinstance(fact, DailyBarFact) for fact in frozen_facts):
        raise ValueError("facts must contain DailyBarFact items")

    expected_members = _active_universe_members(
        universe_manifest=universe_manifest,
        trade_date=data_date,
    )
    _validate_fact_membership(facts=frozen_facts, expected_members=expected_members)
    normalized_history_slices = _validated_history_slices(
        history_slices,
        facts=frozen_facts,
        expected_members=expected_members,
    )
    issues = validate_daily_bar_facts(frozen_facts, time_context=time_context)
    if issues:
        codes = tuple(issue.code for issue in issues)
        if any(
            code in {"future_requested_at", "future_checked_at", "future_as_of"}
            for code in codes
        ):
            raise ValueError("fact exceeds the point-in-time audit cutoff")
        raise ValueError(
            f"frozen fact completeness validation failed: {', '.join(codes)}"
        )
    raw_requests = _validate_raw_provenance(
        facts=frozen_facts,
        project_root=project_root,
    )

    base_evidence_refs = _frozen_fact_evidence_refs(
        facts=frozen_facts,
        input_manifest=None,
        universe_manifest=universe_manifest,
    )
    serialized_observations = [dict(item) for item in source_observations or ()]
    derived_gate = (
        source_gate_from_fact_observations(
            facts=frozen_facts,
            observations=serialized_observations,
            trade_date=data_date,
            mode=mode,
            checked_at=time_context.checked_at,
        )
        if serialized_observations
        else _source_gate_from_facts(
            facts=frozen_facts,
            trade_date=data_date,
            mode=mode,
            input_manifest=None,
            universe_manifest=universe_manifest,
        )
    )
    if (
        source_gate is not None
        and serialized_observations
        and not _same_gate_semantics(source_gate, derived_gate)
    ):
        raise ValueError("source gate does not match frozen source observations")
    base_gate = _source_gate_with_evidence(
        source_gate
        if source_gate is not None and not serialized_observations
        else derived_gate,
        base_evidence_refs,
    )
    input_payload = {
        "schema_version": 1,
        "artifact_type": "v2_frozen_fact_input",
        "run_id": identity,
        "trade_date": data_date,
        "mode": mode,
        "time_context": _time_context_to_dict(time_context),
        "universe_manifest": universe_manifest.to_dict(),
        "facts": [daily_bar_fact_to_dict(fact) for fact in frozen_facts],
        "history_slices": normalized_history_slices,
        "raw_requests": raw_requests,
        "source_observations": serialized_observations,
        "source_gate": base_gate.to_dict(),
    }
    input_manifest = FrozenRunInputManifest.freeze(
        run_id=f"{identity}:fact-input",
        payload=input_payload,
    )
    resolved_source_gate = _source_gate_with_evidence(
        base_gate,
        (f"fact-input-manifest:{input_manifest.digest}",),
    )
    evidence_refs = _frozen_fact_evidence_refs(
        facts=frozen_facts,
        input_manifest=input_manifest,
        universe_manifest=universe_manifest,
    )
    return FrozenV2FactInput(
        run_id=identity,
        trade_date=data_date,
        mode=mode,
        time_context=time_context,
        universe_manifest=universe_manifest,
        facts=frozen_facts,
        input_manifest=input_manifest,
        source_gate=resolved_source_gate,
        evidence_refs=evidence_refs,
        source_observations=tuple(serialized_observations),
    )


def frozen_v2_fact_input_from_payload(
    payload: Mapping[str, object],
    *,
    project_root: str | Path,
    mode: str,
) -> FrozenV2FactInput:
    """Rebuild a frozen fact input from persisted JSON and revalidate its raw data."""

    if not isinstance(payload, Mapping):
        raise ValueError("frozen fact input payload must be a mapping")
    serialized = payload.get("fact_input", payload)
    if not isinstance(serialized, Mapping):
        raise ValueError("fact_input must be a mapping")
    declared_manifest = FrozenRunInputManifest.from_dict(serialized)
    candidate = declared_manifest.payload
    if (
        candidate.get("schema_version") != 1
        or candidate.get("artifact_type") != "v2_frozen_fact_input"
    ):
        raise ValueError("frozen fact input identity mismatch")
    payload_mode = candidate.get("mode")
    if not isinstance(payload_mode, str) or not payload_mode:
        raise ValueError("frozen fact input mode is missing or invalid")
    # Offline/review are replay modes: the frozen input legitimately originates
    # from a different (original) session, so its declared mode need not equal the
    # runtime replay mode.  Replay it under its original mode so the decision is
    # faithfully reproduced and the manifest integrity check below still holds.
    if payload_mode != mode and mode not in {"offline", "review"}:
        raise ValueError("frozen fact input mode does not match runtime mode")
    raw_time_context = candidate.get("time_context")
    raw_universe = candidate.get("universe_manifest")
    raw_facts = candidate.get("facts")
    raw_history_slices = candidate.get("history_slices")
    raw_source_observations = candidate.get("source_observations")
    raw_source_gate = candidate.get("source_gate")
    if not isinstance(raw_time_context, Mapping):
        raise ValueError("frozen fact input time_context is missing")
    if not isinstance(raw_universe, Mapping):
        raise ValueError("frozen fact input universe_manifest is missing")
    if not isinstance(raw_facts, (list, tuple)):
        raise ValueError("frozen fact input facts are missing")
    if not isinstance(raw_history_slices, Mapping):
        raise ValueError("frozen fact input history_slices are missing")
    if not isinstance(raw_source_observations, (list, tuple)):
        raise ValueError("frozen fact input source_observations are missing")
    if not isinstance(raw_source_gate, Mapping):
        raise ValueError("frozen fact input source_gate is missing")
    rebuilt = freeze_v2_fact_input(
        run_id=_identifier(candidate.get("run_id"), "run_id"),
        trade_date=_iso_date(candidate.get("trade_date")),
        time_context=_time_context_from_dict(raw_time_context),
        universe_manifest=FrozenRunInputManifest.from_dict(raw_universe),
        facts=tuple(
            daily_bar_fact_from_dict(item)
            if isinstance(item, Mapping)
            else _raise_invalid_fact_payload()
            for item in raw_facts
        ),
        history_slices=raw_history_slices,
        source_gate=_canonical_source_gate_from_dict(raw_source_gate),
        source_observations=tuple(
            item
            if isinstance(item, Mapping)
            else _raise_invalid_source_observation_payload()
            for item in raw_source_observations
        ),
        project_root=project_root,
        mode=payload_mode,
    )
    if rebuilt.input_manifest.to_dict() != declared_manifest.to_dict():
        raise ValueError("frozen fact input manifest mismatch")
    return rebuilt


def run_frozen_v2_pipeline(
    *,
    frozen_input: FrozenV2FactInput,
    generated_at: datetime,
    output_dir: str | Path,
    candidate_provider: Callable[[], Sequence[object]],
    portfolio_snapshot: PortfolioSnapshot | None = None,
    budget_context: BudgetContext | None = None,
    budget_policy: BudgetPolicy | None = None,
    risk_budget: Decimal | None = None,
    previous_position_states: Mapping[str, str] | None = None,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
    market_state: Mapping[str, object] | None = None,
    sector_state: Mapping[str, object] | None = None,
    stop_rulings: Mapping[str, Mapping[str, Any]] | None = None,
    allow_position_add_execution: bool = False,
    allow_swing_t_execution: bool = False,
) -> MinimalV2PipelineResult:
    """Run the existing v2 slice using only a validated frozen fact input."""

    if not isinstance(frozen_input, FrozenV2FactInput):
        raise ValueError("frozen_input must be a FrozenV2FactInput")
    facts_integrity = frozen_input.facts_integrity_dict()
    items = facts_integrity.get("items")
    if not isinstance(items, list) or len(items) != len(frozen_input.facts):
        raise ValueError("frozen fact integrity projection is invalid")
    for item, fact in zip(items, frozen_input.facts, strict=True):
        if not isinstance(item, dict):
            raise ValueError("frozen fact integrity item is invalid")
        item["raw_metadata"] = validate_daily_bar_fact_raw(fact)
    return run_minimal_v2_pipeline(
        run_id=frozen_input.run_id,
        trade_date=frozen_input.trade_date,
        generated_at=generated_at,
        input_manifest_hash=frozen_input.input_manifest.digest,
        source_gate=frozen_input.source_gate,
        output_dir=output_dir,
        candidate_provider=candidate_provider,
        mode=frozen_input.mode,
        facts_integrity=facts_integrity,
        additional_evidence_refs=frozen_input.evidence_refs,
        portfolio_snapshot=portfolio_snapshot,
        budget_context=budget_context,
        budget_policy=budget_policy,
        risk_budget=risk_budget,
        previous_position_states=previous_position_states,
        market_state=market_state,
        sector_state=sector_state,
        stop_rulings=stop_rulings,
    )


def source_gate_from_signal_input(
    path: str | Path,
    *,
    trade_date: str,
    mode: str,
) -> SourceGate:
    data_date = _iso_date(trade_date)
    if mode not in _MODES:
        raise ValueError("mode must be offline, preopen, intraday, close, or review")
    source_path = Path(path)
    try:
        raw = source_path.read_bytes()
        payload = json.loads(
            raw.decode("utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError(f"non-finite JSON value: {value}")
            ),
        )
        if not isinstance(payload, Mapping):
            raise ValueError("signal input must be an object")
        if (
            payload.get("schema_version") != 1
            or payload.get("artifact_type") != "signal_input"
            or payload.get("trade_date") != data_date
        ):
            raise ValueError("signal input identity mismatch")
        rows = payload.get("rows")
        if not isinstance(rows, list) or not rows:
            raise ValueError("signal input rows are missing")
        required_gates = ("daily", "intraday") if mode == "intraday" else ("daily",)
        statuses: list[EvidenceStatus] = []
        references: list[str] = []
        source_identities: list[str] = []
        success_times: list[datetime] = []
        adjustment_modes: list[str] = []
        error_refs: list[str] = []
        source_identity_incomplete = False
        supplemental_source_stale = False
        future_source_date = False
        digest = hashlib.sha256(raw).hexdigest()
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError("signal input row is invalid")
            code = _identifier(row.get("code"), "signal input code")
            gates = row.get("gates")
            if not isinstance(gates, Mapping):
                raise ValueError("signal input gates are missing")
            for gate_name in required_gates:
                gate = gates.get(gate_name)
                if not isinstance(gate, Mapping):
                    raise ValueError("required signal input gate is missing")
                status = EvidenceStatus(str(gate.get("status")))
                allowed = gate.get("allowed")
                if not isinstance(allowed, bool):
                    raise ValueError("signal input gate allowed flag is invalid")
                if status is EvidenceStatus.AVAILABLE and not allowed:
                    status = EvidenceStatus.UNAVAILABLE
                statuses.append(status)
                references.append(f"signal-input:{digest}:{code}:{gate_name}")
                observations = gate.get("observations", [])
                if not isinstance(observations, list):
                    raise ValueError("signal input gate observations are invalid")
                current_observation_seen = False
                for index, observation in enumerate(observations):
                    if not isinstance(observation, Mapping):
                        raise ValueError("signal input gate observation is invalid")
                    source = observation.get("source")
                    provider = observation.get("provider")
                    adjustment = observation.get("effective_adjust")
                    observation_date = observation.get("data_date")
                    last_success = observation.get("last_success_at")
                    complete_identity = all(
                        isinstance(item, str) and item.strip()
                        for item in (
                            source,
                            provider,
                            adjustment,
                            observation_date,
                            last_success,
                        )
                    )
                    if complete_identity:
                        normalized_date = _iso_date(str(observation_date))
                        if normalized_date < data_date:
                            supplemental_source_stale = True
                        elif normalized_date > data_date:
                            future_source_date = True
                        else:
                            current_observation_seen = True
                            identity = f"{source}:{provider}:{adjustment}"
                            if identity not in source_identities:
                                source_identities.append(identity)
                            adjustment_text = str(adjustment)
                            if adjustment_text not in adjustment_modes:
                                adjustment_modes.append(adjustment_text)
                            parsed_success = datetime.fromisoformat(
                                str(last_success).replace("Z", "+00:00")
                            )
                            if (
                                parsed_success.tzinfo is None
                                or parsed_success.utcoffset() is None
                            ):
                                raise ValueError(
                                    "source success timestamp is not timezone-aware"
                                )
                            success_times.append(parsed_success)
                    elif status is EvidenceStatus.AVAILABLE:
                        source_identity_incomplete = True
                    if observation.get("error") not in (None, ""):
                        error_refs.append(
                            f"signal-input-error:{digest}:{code}:{gate_name}:{index}"
                        )
                if status is EvidenceStatus.AVAILABLE and not current_observation_seen:
                    source_identity_incomplete = True
        resolved = max(statuses, key=_SOURCE_STATUS_PRIORITY.__getitem__)
        identity_reason_codes: list[str] = []
        if source_identity_incomplete:
            resolved = EvidenceStatus.CONFLICT
            identity_reason_codes.append("source_identity_incomplete")
        if future_source_date:
            resolved = EvidenceStatus.CONFLICT
            identity_reason_codes.append("source_date_conflict")
        if len(adjustment_modes) > 1:
            resolved = EvidenceStatus.CONFLICT
            identity_reason_codes.append("adjustment_mode_conflict")
        if supplemental_source_stale:
            identity_reason_codes.append("supplemental_source_stale")
        return SourceGate(
            gate_id=f"v2-core-source:{data_date}:{mode}",
            status=resolved,
            reason=(
                "required frozen source gates are available"
                if resolved is EvidenceStatus.AVAILABLE
                else f"required frozen source gate status is {resolved.value}"
            ),
            evidence_refs=tuple(references),
            reason_codes=tuple(
                identity_reason_codes
                or (
                    []
                    if resolved is EvidenceStatus.AVAILABLE
                    else [f"source_gate_{resolved.value}"]
                )
            ),
            source_identity=tuple(source_identities),
            last_success_at=max(success_times) if success_times else None,
            data_date=data_date if source_identities else None,
            adjustment_mode=(
                adjustment_modes[0] if len(adjustment_modes) == 1 else None
            ),
            error_refs=tuple(error_refs),
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return SourceGate(
            gate_id=f"v2-core-source:{data_date}:{mode}",
            status=EvidenceStatus.UNAVAILABLE,
            reason="frozen signal input is missing or invalid",
            evidence_refs=(f"signal-input-unavailable:{data_date}:{mode}",),
        )


def run_minimal_v2_pipeline(
    *,
    run_id: str,
    trade_date: str,
    generated_at: datetime,
    input_manifest_hash: str,
    source_gate: SourceGate,
    output_dir: str | Path,
    candidate_provider: Callable[[], Sequence[object]],
    mode: str = "close",
    facts_integrity: Mapping[str, object] | None = None,
    additional_evidence_refs: Sequence[str] = (),
    portfolio_snapshot: PortfolioSnapshot | None = None,
    budget_context: BudgetContext | None = None,
    budget_policy: BudgetPolicy | None = None,
    risk_budget: Decimal | None = None,
    previous_position_states: Mapping[str, str] | None = None,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
    market_state: Mapping[str, object] | None = None,
    sector_state: Mapping[str, object] | None = None,
    stop_rulings: Mapping[str, Mapping[str, Any]] | None = None,
    allow_position_add_execution: bool = False,
    allow_swing_t_execution: bool = False,
) -> MinimalV2PipelineResult:
    identity = _identifier(run_id, "run_id")
    data_date = _iso_date(trade_date)
    timestamp = _aware_timestamp(generated_at)
    manifest_hash = _manifest_hash(input_manifest_hash)
    if not isinstance(source_gate, SourceGate):
        raise ValueError("source_gate must be a SourceGate")
    if not callable(candidate_provider):
        raise ValueError("candidate_provider must be callable")
    if mode not in _MODES:
        raise ValueError("mode must be offline, preopen, intraday, close, or review")
    if facts_integrity is not None and not isinstance(facts_integrity, Mapping):
        raise ValueError("facts_integrity must be a mapping")
    portfolio_inputs = (portfolio_snapshot, budget_context, budget_policy)
    if any(item is not None for item in portfolio_inputs) and not all(
        item is not None for item in portfolio_inputs
    ):
        raise ValueError(
            "portfolio_snapshot, budget_context and budget_policy must be provided together"
        )
    if portfolio_snapshot is not None and not isinstance(
        portfolio_snapshot, PortfolioSnapshot
    ):
        raise ValueError("portfolio_snapshot must be a PortfolioSnapshot")
    if budget_context is not None and not isinstance(budget_context, BudgetContext):
        raise ValueError("budget_context must be a BudgetContext")
    if budget_policy is not None and not isinstance(budget_policy, BudgetPolicy):
        raise ValueError("budget_policy must be a BudgetPolicy")
    if (
        portfolio_snapshot is not None
        and budget_context is not None
        and portfolio_snapshot.cash_balance != budget_context.available_cash
    ):
        raise ValueError("budget context cash does not match portfolio snapshot")

    transitions: list[dict[str, str]] = []
    stage = "created"
    stage = _advance(transitions, stage, "data_checked", timestamp)
    candidates: list[dict[str, Any]] = []
    conflict_resolutions: list[dict[str, object]] = []
    position_actions: list[dict[str, object]] = []
    execution_plans: list[dict[str, Any]] = []
    recorded_states: list[dict[str, object]] = []
    account_constraints: dict[str, object] | None = None
    reason_codes: tuple[str, ...] = ()
    # TODO.md:77 asks for the failure position to be kept, not just implied by
    # the stage the run happened to stop at.  ``pipeline_stage`` says where the
    # chain stopped; this says which stage actually failed, which is different
    # when a later stage degrades an earlier run.
    failed_stage: str | None = None
    selected_stage = StructureStage.UNKNOWN
    selected_setup = SetupType.UNKNOWN

    if source_gate.status is not EvidenceStatus.AVAILABLE:
        status = DecisionStatus.BLOCKED
        reason_codes = (f"source_gate_{source_gate.status.value}",)
        failed_stage = "data_checked"
    else:
        status = DecisionStatus.READY
        stage = _advance(transitions, stage, "features_ready", timestamp)
        try:
            candidates = [_candidate_payload(item) for item in candidate_provider()]
        except Exception:
            status = DecisionStatus.PARTIAL
            reason_codes = ("candidate_stage_failed",)
            failed_stage = "candidates_generated"
        else:
            stage = _advance(transitions, stage, "candidates_generated", timestamp)
            # 自动止损退出不依赖候选生成：即使当日候选池为空，只要存在
            # exit_available 的持仓裁决，也要进入风险解析合成退出计划。
            if candidates or stop_rulings:
                try:
                    (
                        candidates,
                        position_actions,
                        execution_plans,
                        conflict_resolutions,
                        account_constraints,
                        recorded_states,
                    ) = _cover_and_resolve_candidates(
                        candidates=candidates,
                        source_gate=source_gate,
                        generated_at=timestamp,
                        run_id=identity,
                        trade_date=data_date,
                        portfolio_snapshot=portfolio_snapshot,
                        budget_context=budget_context,
                        budget_policy=budget_policy,
                        risk_budget=risk_budget,
                        previous_position_states=previous_position_states,
                        tradability=tradability,
                        stop_rulings=stop_rulings,
                        allow_position_add_execution=allow_position_add_execution,
                        allow_swing_t_execution=allow_swing_t_execution,
                    )
                except Exception:
                    # TODO.md:77: a stage failure must keep the failure
                    # position, the reason code, the input references and every
                    # fact already produced.  Catching only TypeError/ValueError
                    # let an AttributeError or ArithmeticError escape, which
                    # threw away the whole run instead of degrading it to
                    # partial -- so a bad sizing input could silently cost the
                    # day's candidates, evidence refs and transition history.
                    status = DecisionStatus.PARTIAL
                    reason_codes = ("risk_resolution_failed",)
                    failed_stage = "risk_coverage"
                else:
                    stage = _advance(transitions, stage, "risk_covered", timestamp)
                    stages_after_risk = _stages_after_risk(
                        portfolio_snapshot is not None
                    )
                    for target in stages_after_risk:
                        stage = _advance(transitions, stage, target, timestamp)
            else:
                for target in ("risk_covered",) + _stages_after_risk(
                    portfolio_snapshot is not None
                ):
                    stage = _advance(transitions, stage, target, timestamp)

    if not position_actions:
        fallback_action = build_action_plan(
            action_plan_id=f"{identity}:no-action",
            candidate_id=None,
            action="no_action",
            classification=(
                Classification.WATCH_ONLY.value
                if status is DecisionStatus.READY
                else Classification.REJECT.value
            ),
            decision_status=status,
            structure_stage=selected_stage,
            setup_type=selected_setup,
            risk_overlay=(
                RiskOverlay.NONE
                if status is DecisionStatus.READY
                else RiskOverlay.RISK_VETO
                if status is DecisionStatus.BLOCKED
                else RiskOverlay.UNKNOWN
            ),
            evidence_status=source_gate.status,
            generated_at=timestamp,
            as_of=timestamp,
            source="v2_minimal_pipeline",
            data_date=data_date,
            confidence=1.0 if status is DecisionStatus.READY else 0.0,
            is_hard_constraint=status is DecisionStatus.BLOCKED,
            entry_band=None,
            no_chase=False,
            pressure=None,
            invalidation=None,
            position_precondition="none",
            sellable_quantity=0,
            locked_quantity=0,
            evidence_refs=source_gate.evidence_refs,
            blocking_reasons=reason_codes,
            source_gate=source_gate,
        )
        position_actions = [fallback_action.to_dict()]
    payload = _payload(
        run_id=identity,
        trade_date=data_date,
        mode=mode,
        status=status,
        stage=stage,
        source_gate=source_gate,
        candidates=candidates,
        position_actions=position_actions,
        execution_plans=execution_plans,
        conflict_resolutions=conflict_resolutions,
        transitions=transitions,
        reason_codes=reason_codes,
        facts_integrity=facts_integrity,
        additional_evidence_refs=additional_evidence_refs,
        account_constraints=account_constraints,
        failed_stage=failed_stage,
        position_states=recorded_states,
        market_state=market_state,
        sector_state=sector_state,
    )
    bundle = build_decision_bundle(
        report_id=identity,
        input_manifest_hash=manifest_hash,
        status=status.value,
        payload=payload,
    )
    try:
        written = write_decision_bundle(output_dir, bundle)
    except Exception:
        # TODO.md:85 / :77 — a report/publish-stage failure must degrade to a
        # PARTIAL artifact with the failure position recorded, not discard the
        # whole run.  Crashing here would throw away the candidate, evidence and
        # transition history already produced and hand the caller a bare exception
        # instead of a diagnosable partial decision.
        failed_stage = failed_stage or stage
        status = DecisionStatus.PARTIAL
        reason_codes = (*reason_codes, "report_stage_failed")
        payload = _payload(
            run_id=identity,
            trade_date=data_date,
            mode=mode,
            status=status,
            stage=stage,
            source_gate=source_gate,
            candidates=candidates,
            position_actions=position_actions,
            execution_plans=execution_plans,
            conflict_resolutions=conflict_resolutions,
            transitions=transitions,
            reason_codes=reason_codes,
            facts_integrity=facts_integrity,
            additional_evidence_refs=additional_evidence_refs,
            account_constraints=account_constraints,
            failed_stage=failed_stage,
            position_states=recorded_states,
            market_state=market_state,
            sector_state=sector_state,
        )
        bundle = build_decision_bundle(
            report_id=identity,
            input_manifest_hash=manifest_hash,
            status=status.value,
            payload=payload,
        )
        written = write_decision_bundle(output_dir, bundle)
    # Persist the on-disk content hash as an external integrity reference so the
    # read-only dashboard can reject a silently tampered ``report.json`` (P3-3 /
    # 781, 794). The sidecar is additive and never changes the artifact itself;
    # it is written once (immutable artifacts) and skipped on a re-run.
    report_path = _path(written["report_path"])
    sidecar_path = report_path.with_name(f"{report_path.name}.sha256")
    if not sidecar_path.exists():
        sidecar_path.write_text(f"{written['report_sha256']}\n", encoding="utf-8")
    return MinimalV2PipelineResult(
        stage=stage,
        bundle=bundle,
        json_path=_path(written["report_path"]),
        markdown_path=_path(written["markdown_path"]),
        report_sha256=str(written["report_sha256"]),
        markdown_sha256=str(written["markdown_sha256"]),
    )


def _held_strategy(position: Position, *, default: str) -> str:
    """The strategy a held position was bought under.

    A position can hold lots from more than one strategy; this takes the first
    lot's strategy, which is a simplification and is named as one.  It is only
    used to state which strategy's exposure an action against existing lots
    belongs to.
    """
    for lot in position.lots:
        value = getattr(lot, "strategy_id", None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return default


def _size_candidate(
    candidate: dict[str, Any],
    *,
    risk_budget: Decimal | None,
    available_cash: Decimal,
    buy_fee_rate: Decimal = Decimal("0"),
    buy_fee_minimum: Decimal = Decimal("0"),
    slippage_rate: Decimal = Decimal("0"),
) -> None:
    """Size a desired quantity by per-share risk, then cap it by the cash on hand.

    The position is ``risk_budget / |price - invalidation|``: the further the
    invalidation sits, the smaller the lot.  Two things deliberately leave the
    candidate unsized - no invalidation price, and no risk budget - because
    both mean there is no risk per share to divide by.  Leaving it unset keeps
    the budget request rejected rather than producing a number nobody can
    justify.  Anything under one round lot is also left out.
    """
    if risk_budget is None or risk_budget <= 0:
        return
    price = candidate.get("current_price")
    invalidation = candidate.get("invalidation_price")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
        return
    if isinstance(invalidation, bool) or not isinstance(invalidation, (int, float)):
        return
    per_share_risk = abs(Decimal(str(price)) - Decimal(str(invalidation)))
    if per_share_risk <= 0:
        return
    # 2026-12-25 止损上限：结构止损距离超过成本 10% 的候选直接拒绝开仓
    # （止损不截断、不硬塞进 10%：距离本身就是"这笔交易需要亏多少才能
    # 证明看错"，超过上限说明这笔交易不该用这个风险单位做）。ATR 噪音下限
    # 仍在下面把过窄的止损折算成更小的仓位。
    stop_distance_ratio = per_share_risk / Decimal(str(price))
    if stop_distance_ratio > MAX_STOP_DISTANCE_RATIO:
        candidate["stop_distance_rejected"] = True
        candidate["stop_distance_ratio"] = float(stop_distance_ratio)
        candidate["risk_sizing_rejection"] = "stop_distance_exceeds_limit"
        return

    effective_risk = _volatility_floor(candidate, per_share_risk=per_share_risk)
    by_risk = risk_budget / effective_risk
    starter_only = candidate.get("classification") == "starter_only"
    if starter_only:
        # P0-6: a first structural probe (starter_only) may never exceed one
        # third of the planned risk position.  Confirmation is a separate
        # gate; the starter exists to be wrong cheaply, not to front-run the
        # confirmed size.
        by_risk = by_risk / Decimal(3)
        if candidate.get("chase_probe") is True:
            # 2026-11-05 口径：追高试错仓名义上限 = risk_budget × 10，
            # 即 10% 跌停打满也只亏一个单笔风险预算。紧止损把按风险算出
            # 的股数放大，名义上限把"试错"的钱袋住 —— 风险和名义双有界。
            by_notional = (risk_budget * Decimal(10)) / Decimal(str(price))
            if by_notional < by_risk:
                by_risk = by_notional
    elif candidate.get("setup_type") == "trend_reclaim_vwap":
        # TODO 218: a trend-reclaim follow sizes strictly below a pullback
        # confirm - the reclaim has one fewer piece of structure behind it.
        by_risk = by_risk / Decimal(2)
        candidate["position_scale"] = "trend_reclaim_half"
    elif candidate.get("setup_type") == "breakout_follow":
        # TODO 224: a breakout follow is a probe into extension, not a
        # pullback with structure beneath it -- it sizes at half the planned
        # risk position, the same "wrong cheaply" discipline as the reclaim.
        by_risk = by_risk / Decimal(2)
        candidate["position_scale"] = "breakout_follow_half"
    # range_pullback 刻意不做减半：v1 的震荡回踩是 MA5 支撑处的常规入场，
    # 不是 extension probe，无"买贵了"的额外风险。恢复能力不附带新约束。
    # 含费可负担（与预算层同一费率口径，见 BudgetPolicy/buy_cost）：
    # 现金先扣最低门槛，再按费率+滑点价折算。默认零时与裸价公式逐字节一致。
    effective_price = Decimal(str(price)) * (1 + buy_fee_rate + slippage_rate)
    cash_basis = available_cash - buy_fee_minimum
    by_cash = cash_basis / effective_price if effective_price > 0 else Decimal("0")
    shares = int(min(by_risk, by_cash) // 100) * 100
    if shares >= 100:
        candidate["desired_quantity"] = shares
        if starter_only:
            candidate["starter_position_cap"] = "planned_risk_position_third"

    # Assessed after sizing on purpose: budget consumption is a property of the
    # position, not of one share, so the quantity has to exist first.  This
    # records rather than resizes - shrinking every main-board position by a
    # full limit move would be a far bigger change than the problem reported.
    _record_execution_risk(candidate, risk_budget=risk_budget, quantity=shares)


def _liquidity_cap(
    candidate: Mapping[str, Any], budget_policy: BudgetPolicy | None
) -> int | None:
    """T 交易的流动性上限：近 5 日均量 × 参与率（BudgetPolicy 口径）。

    参与率未配置（0）或候选未携带 ``volume_ma5`` 时不设上限——缺失证据
    不得伪装成"流动性充足"，也不得伪造一个上限。
    """

    if budget_policy is None or budget_policy.liquidity_participation_rate <= 0:
        return None
    volume_ma5 = candidate.get("volume_ma5")
    if isinstance(volume_ma5, bool) or not isinstance(volume_ma5, (int, float)):
        return None
    if volume_ma5 <= 0:
        return None
    cap = int(float(volume_ma5) * float(budget_policy.liquidity_participation_rate))
    return cap if cap > 0 else None


def _record_execution_risk(
    candidate: dict[str, Any],
    *,
    risk_budget: Decimal,
    quantity: int,
) -> None:
    """Attach the limit-move / T+1 assessment to the candidate.

    ``t1_locked`` is passed as ``True`` because this runs while *planning* a
    buy: under T+1 the lot bought today cannot be sold today, so the first day
    of every new position is unhedgeable by construction.  That is not an
    assumption about this particular name, it is the rule.

    Failures are swallowed: an assessment is evidence, and evidence that cannot
    be produced must not take a run down.  The candidate simply carries no
    ``execution_risk`` key, which downstream reads as unknown.
    """
    code = candidate.get("code")
    price = candidate.get("current_price")
    invalidation = candidate.get("invalidation_price")
    if not isinstance(code, str) or not code.strip():
        return
    if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
        return
    if isinstance(invalidation, bool) or not isinstance(invalidation, (int, float)):
        return
    if quantity <= 0:
        return
    try:
        risk = assess_execution_risk(
            ticker=ticker_of(code),
            entry=Decimal(str(price)),
            invalidation=Decimal(str(invalidation)),
            risk_budget=risk_budget,
            quantity=quantity,
            t1_locked=True,
        )
    except ValueError:
        return
    candidate["execution_risk"] = risk.to_dict()


def _strategy_conditions_for(plan: object) -> dict[str, tuple[str, ...]] | None:
    """Project the setup's own condition names (SETUP_SPECS, single source of
    truth) into the execution plan.  Names only: thresholds live in the
    evaluator, and copying them here would create a second source that drifts.
    An unknown setup returns None -- the projection blocks open/add on that,
    it does not invent conditions."""

    setup_type = getattr(plan, "setup_type", None)
    if setup_type is None:
        return None
    spec = SETUP_SPECS.get(setup_type)
    if spec is None:
        return None
    return {
        "required": spec.required,
        "supporting": spec.supporting,
        "veto": spec.veto,
    }


def _execution_constraints_for(candidate: object) -> dict[str, object] | None:
    """Carry the candidate-level ExecutionRisk report into the plan block,
    report-only."""

    if not isinstance(candidate, dict):
        return None
    risk = candidate.get("execution_risk")
    return risk if isinstance(risk, dict) else None


def _volatility_floor(
    candidate: dict[str, Any],
    *,
    per_share_risk: Decimal,
) -> Decimal:
    """Widen the risk denominator when the stop sits inside ordinary noise.

    A stop closer than one ATR gets hit by movement that says nothing about the
    trade being wrong.  Measured on the real watchlist, the same 3% stop is 1.0
    ATR on the calmest name and 0.40 ATR on the most volatile one - so a fixed
    notional sizes the volatile name *larger* on the trade that is most likely
    to be stopped out for no reason.

    Substituting one ATR as the risk per share when the actual stop is tighter
    than that makes the position smaller.  It never makes it larger: a stop
    wider than an ATR keeps its own distance, because widening it further would
    be inventing risk rather than measuring it.

    Without an ATR the calculation falls back to the actual stop distance and
    records that it did, so a missing input degrades to the previous behaviour
    instead of silently normalising on a guess.
    """
    atr_value = candidate.get("atr")
    if (
        isinstance(atr_value, bool)
        or not isinstance(atr_value, (int, float))
        or atr_value <= 0
    ):
        candidate["volatility_normalised"] = False
        candidate["volatility_normalisation_reason"] = "atr_unknown"
        return per_share_risk

    floor = Decimal(str(atr_value)) * NOISE_FLOOR_ATR
    if per_share_risk < floor:
        candidate["volatility_normalised"] = True
        candidate["volatility_normalisation_reason"] = "stop_inside_one_atr"
        candidate["effective_risk_per_share"] = float(floor)
        return floor

    candidate["volatility_normalised"] = False
    candidate["volatility_normalisation_reason"] = "stop_wider_than_one_atr"
    return per_share_risk


def _cover_and_resolve_candidates(
    *,
    candidates: list[dict[str, Any]],
    source_gate: SourceGate,
    generated_at: datetime,
    run_id: str,
    trade_date: str,
    portfolio_snapshot: PortfolioSnapshot | None,
    budget_context: BudgetContext | None,
    budget_policy: BudgetPolicy | None,
    risk_budget: Decimal | None = None,
    previous_position_states: Mapping[str, str] | None = None,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
    stop_rulings: Mapping[str, Mapping[str, Any]] | None = None,
    allow_position_add_execution: bool = False,
    allow_swing_t_execution: bool = False,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, object]],
    list[dict[str, Any]],
    list[dict[str, object]],
    dict[str, object] | None,
    list[dict[str, object]],
]:
    processed: list[dict[str, Any]] = []
    recorded_states: list[dict[str, object]] = []
    proposals_by_symbol: dict[str, list[ProposedAction]] = {}
    proposal_context: dict[int, tuple[dict[str, Any], RiskAssessment]] = {}
    for candidate in sorted(
        candidates, key=lambda item: str(item.get("candidate_id", ""))
    ):
        symbol = _candidate_symbol(candidate)
        assessment = apply_risk_overlay(
            candidate,
            source_gate=source_gate,
            generated_at=generated_at,
        )
        classification = _resolved_classification(candidate, assessment)
        action = assessment.action_after or ActionType.NO_ACTION
        conflict_classification = _conflict_classification(
            assessment=assessment,
            action=action,
            classification=classification,
        )
        reasons = tuple(
            dict.fromkeys(
                (
                    *_candidate_strings(candidate.get("reason_codes")),
                    *assessment.reason_codes,
                )
            )
        )
        evidence_refs = tuple(
            dict.fromkeys(
                (
                    *_candidate_strings(candidate.get("evidence_refs")),
                    *assessment.evidence_refs,
                )
            )
        )
        proposal = ProposedAction(
            symbol=symbol,
            action=action,
            classification=conflict_classification,
            reason_codes=reasons,
            evidence_refs=evidence_refs,
        )
        normalized = dict(candidate)
        normalized["risk_overlay"] = assessment.to_dict()
        normalized["resolved_action_type"] = action.value
        normalized["resolved_classification"] = classification.value
        processed.append(normalized)
        proposals_by_symbol.setdefault(symbol, []).append(proposal)
        proposal_context[id(proposal)] = (normalized, assessment)

    resolved_items: list[dict[str, Any]] = []
    for symbol in sorted(proposals_by_symbol):
        decision = resolve_conflicts(tuple(proposals_by_symbol[symbol]))
        winner_candidate, assessment = proposal_context[id(decision.action)]
        classification = _resolved_classification(winner_candidate, assessment)
        action = decision.action.canonical_action
        base_blocking_reasons = tuple(dict.fromkeys((*assessment.reason_codes,)))
        # ``missed_low_risk_entry`` is deliberately NOT added to the blocking
        # reasons.  It is a label, not a refusal: the product requirement is to
        # *show* that the low-risk entry is gone and refuse to widen the band,
        # not to veto the trade.  Whether the trade is refused is decided by
        # ``chase_forbidden_above``, which asks the precise question — is the
        # price inside the band the plan allows?
        #
        # Adding it here would over-block: the veto only bites in the one case
        # where the band *is* valid, e.g. MA5=10 / MA20=11 / price 10.8 — eight
        # percent above MA5 yet still under MA20, which is a recovering
        # pullback, not an extended chase.
        role = canonical_position_role(
            _candidate_text(winner_candidate, "role", default="trading")
        )
        strategy_id = _candidate_text(
            winner_candidate, "strategy_id", default="unassigned"
        )
        position = (
            None if portfolio_snapshot is None else portfolio_snapshot.position(symbol)
        )
        # Touching an existing position means declaring *that position's*
        # strategy: selling reduces the exposure of the strategy that bought
        # it, it does not move the lot into today's signal's strategy.  Only a
        # fresh entry - no position yet - belongs to the candidate's own
        # strategy.  Mixing the two up makes every lot bought under another
        # strategy read as zero sellable, which looks like a constraint but is
        # only a mismatch.
        if position is None:
            strategy_id = _candidate_text(
                winner_candidate, "strategy_id", default="unassigned"
            )
        else:
            strategy_id = _held_strategy(position, default=strategy_id)
        sellable_quantity = (
            0
            if position is None
            else position.sellable_quantity_for(
                role=role,
                strategy_id=strategy_id,
            )
        )
        locked_quantity = (
            0
            if position is None
            else position.locked_quantity_for(
                role=role,
                strategy_id=strategy_id,
            )
        )
        # The position state machine governs what may be done to an *existing*
        # position.  It only runs when there is one, never proposes an action of
        # its own, and can only tighten what setup/risk/conflict decided.  The
        # gate owns the evidence mapping; see panfeng/portfolio/position_gate.py.
        position_state: str | None = None
        plan_source = "v2_risk_conflict_pipeline"
        plan_candidate_classification = winner_candidate.get("candidate_classification")
        if position is not None:
            # The previous state is whatever the last run recorded, when the
            # caller supplied any history.  Without it the machine starts from
            # ``established`` and says so, rather than presenting a constant as
            # a record - and ``reentry``, which needs a damaged prior state,
            # stays out of reach.
            prior = (previous_position_states or {}).get(symbol)
            gated = gate_position_action(
                action=action,
                position=position,
                candidate=winner_candidate,
                assessment=assessment,
                trade_date=trade_date,
                fallback_role=role,
                previous_state=prior,
            )
            position_state = gated.state
            action = gated.action
            # ``ActionPlan`` enforces that action and classification agree, so a
            # tightened action has to carry a classification that allows it.
            if gated.classification is not None:
                classification = Classification(gated.classification)
            # The action plan is a pinned contract and does not carry the state;
            # it rides on the candidate, which is what the report projects.  The
            # reason codes above are what make the tightening auditable.
            winner_candidate["position_state"] = gated.state
            winner_candidate["position_state_previous"] = gated.transition.previous
            winner_candidate["position_state_previous_known"] = (
                gated.previous_state_known
            )
            recorded_states.append(
                {
                    "symbol": symbol,
                    "state": gated.state,
                    "previous_state": gated.transition.previous,
                    "previous_state_known": gated.previous_state_known,
                    "trade_date": gated.transition.trade_date,
                    "trigger_facts": list(gated.transition.trigger_facts),
                    "lot_references": list(gated.transition.lot_references),
                }
            )
            if gated.state == TEMPORARY_EXIT and action is ActionType.REDUCE:
                trading_lots = [
                    lot for lot in position.lots if lot.role == "trading_position"
                ]
                trading_groups = sorted(
                    {(lot.role, lot.strategy_id) for lot in trading_lots}
                )
                if len(trading_groups) == 1:
                    t_role, t_strategy = trading_groups[0]
                    t_sellable = position.sellable_quantity_for(
                        role=t_role, strategy_id=t_strategy
                    )
                    t_locked = position.locked_quantity_for(
                        role=t_role, strategy_id=t_strategy
                    )
                    reduce_qty = (t_sellable // 100) * 100
                    if reduce_qty >= 100:
                        role = t_role
                        strategy_id = t_strategy
                        sellable_quantity = t_sellable
                        locked_quantity = t_locked
                        winner_candidate["role"] = t_role
                        winner_candidate["strategy_id"] = t_strategy
                        winner_candidate["desired_quantity"] = reduce_qty
                        winner_candidate["action_source"] = (
                            "position_state_temporary_exit"
                        )
                        winner_candidate["reduce_sizing"] = {
                            "mode": "temporary_exit_full_trading",
                            "sellable_quantity": t_sellable,
                            "quantity": reduce_qty,
                        }
                        existing_reasons = winner_candidate.get("reason_codes")
                        reason_list = (
                            list(existing_reasons)
                            if isinstance(existing_reasons, (list, tuple))
                            else []
                        )
                        for code in (
                            *base_blocking_reasons,
                            "position_state_temporary_exit",
                        ):
                            if code not in reason_list:
                                reason_list.append(code)
                        winner_candidate["reason_codes"] = reason_list
                        plan_source = "position_state_temporary_exit"
                        if source_gate.status is EvidenceStatus.AVAILABLE:
                            plan_candidate_classification = (
                                CandidateClassification.TODAY_ACTIONABLE.value
                            )
                            # 风险叠加原因（如 ma20_reclaim_failure）正是触发暂离减仓的依据，
                            # 已保留在 candidate.reason_codes 中供审计，不得反过来阻断卖出。
                            base_blocking_reasons = ()
                    else:
                        base_blocking_reasons = tuple(
                            dict.fromkeys((*base_blocking_reasons, *gated.reason_codes))
                        )
                elif len(trading_groups) > 1:
                    base_blocking_reasons = tuple(
                        dict.fromkeys(
                            (*base_blocking_reasons, "mixed_role_strategy_position")
                        )
                    )
                else:
                    base_blocking_reasons = tuple(
                        dict.fromkeys(
                            (
                                *base_blocking_reasons,
                                "temporary_exit_core_only_no_auto_reduce",
                            )
                        )
                    )
            else:
                base_blocking_reasons = tuple(
                    dict.fromkeys((*base_blocking_reasons, *gated.reason_codes))
                )
        # Tradability is a prior question to both gates: a halted name or one
        # sealed at the limit cannot be filled, so no risk verdict downstream
        # can rescue it.  Unknown evidence refuses nothing and is recorded, not
        # assumed clear.
        evidence = (tradability or {}).get(symbol)
        if evidence is not None:
            winner_candidate["tradability"] = evidence.to_dict()
        untradable = refuse_untradable(action, evidence)
        if untradable:
            base_blocking_reasons = tuple(
                dict.fromkeys((*base_blocking_reasons, *untradable))
            )
        # The three openings are derived once here: a T needs them to plan its
        # legs, and the execution-plan projection needs them to say whether the
        # plan is executable.  Deriving them twice would let the two disagree.
        scenarios: NextDayScenarios | None = None
        t_plan: TActionPlan | TRejection | None = None
        try:
            scenarios = _scenarios_for_action(action, winner_candidate)
        except (ArithmeticError, ValueError):
            scenarios = None
        # A T is only a T when it can be grounded against the real account: a
        # sellable, non-core base to trade against, and cash that can fund the
        # buy leg before the sell leg settles.  The two-leg state machine plans
        # both legs here, so a T that cannot be grounded fails closed with a
        # specific reason instead of reaching the budget and being waved off
        # with a generic "T needs legs".
        if action in {ActionType.POSITIVE_T, ActionType.INVERSE_T}:
            desired = winner_candidate.get("desired_quantity")
            price = winner_candidate.get("current_price")
            # A price is checked here rather than left to default to zero: with
            # a zero price the two-leg machine cannot fund any buy leg and
            # reports ``insufficient_cash``, which sends whoever reads the
            # report chasing cash when what is actually missing is the quote.
            price_usable = (
                not isinstance(price, bool)
                and isinstance(price, (int, float))
                and price > 0
            )
            if (
                portfolio_snapshot is None
                or isinstance(desired, bool)
                or not isinstance(desired, int)
                or desired < 1
                or not price_usable
            ):
                base_blocking_reasons = tuple(
                    dict.fromkeys(
                        (
                            *base_blocking_reasons,
                            "t_action_requires_accounted_base"
                            if price_usable
                            else "t_current_price_missing",
                        )
                    )
                )
            else:
                t_plan = build_t_action_plan(
                    kind=action.value,
                    state=build_t1_position(portfolio_snapshot, symbol),
                    market=MarketSession(
                        symbol=symbol,
                        as_of=generated_at,
                        last_price=Decimal(str(price)),
                        # 费率同源：T 腿可负担量与预算层用同一张费率表，
                        # 卖出侧单独带卖出费率（印花税在卖侧）。
                        fee_rate=(
                            budget_policy.buy_fee_rate
                            if budget_policy is not None
                            else Decimal("0")
                        ),
                        sell_fee_rate=(
                            budget_policy.sell_fee_rate
                            if budget_policy is not None
                            else None
                        ),
                        slippage_rate=(
                            budget_policy.slippage_rate
                            if budget_policy is not None
                            else Decimal("0")
                        ),
                        max_liquidity_shares=_liquidity_cap(candidate, budget_policy),
                    ),
                    desired_quantity=desired,
                    # A T may trade against any sellable lot except a core one,
                    # so the core share of the sellable base is carved out
                    # before the legs are matched.
                    sellable_core=(
                        0
                        if position is None
                        else position.sellable_quantity_for(role="core_position")
                    ),
                    entry_band=_decimal_band(winner_candidate.get("entry_band")),
                    pressure=_decimal_level(winner_candidate.get("pressure")),
                    invalidation=_decimal_level(
                        winner_candidate.get(
                            "invalidation", winner_candidate.get("invalidation_price")
                        )
                    ),
                    next_day_scenarios=scenarios,
                )
                if isinstance(t_plan, TRejection):
                    base_blocking_reasons = tuple(
                        dict.fromkeys((*base_blocking_reasons, *t_plan.reason_codes))
                    )
                else:
                    # The buy leg is what draws cash; the budget confirms the
                    # funding against it rather than re-deriving the plan.
                    buy_leg = (
                        t_plan.first_leg
                        if action is ActionType.POSITIVE_T
                        else t_plan.second_leg
                    )
                    winner_candidate["t_buy_leg_quantity"] = buy_leg.quantity
                    winner_candidate["t_legs"] = (
                        {
                            "side": t_plan.first_leg.side,
                            "quantity": t_plan.first_leg.quantity,
                            "cash_impact": str(t_plan.first_leg.cash_impact),
                            "exposure_impact": str(t_plan.first_leg.exposure_impact),
                        },
                        {
                            "side": t_plan.second_leg.side,
                            "quantity": t_plan.second_leg.quantity,
                            "cash_impact": str(t_plan.second_leg.cash_impact),
                            "exposure_impact": str(t_plan.second_leg.exposure_impact),
                        },
                    )
        plan_arguments = {
            "action_plan_id": f"{run_id}:{symbol}:risk-resolved",
            "candidate_id": _optional_text(winner_candidate.get("candidate_id")),
            "action": action.value,
            "classification": classification.value,
            "decision_status": DecisionStatus.READY,
            "structure_stage": _structure_stage(winner_candidate),
            "setup_type": _setup_type(winner_candidate),
            "risk_overlay": assessment.overlay,
            "evidence_status": source_gate.status,
            "generated_at": generated_at,
            "as_of": generated_at,
            "source": plan_source,
            "data_date": trade_date,
            # Time-validity rides into the action plan so the executable gate can
            # refuse a "today" action the mode does not permit (preopen / offline
            # / review).  Absent on the legacy no-action path, which is already
            # non-executable.
            "candidate_classification": plan_candidate_classification,
            "confidence": 1.0,
            "is_hard_constraint": assessment.hard_veto,
            "entry_band": _entry_band(winner_candidate.get("entry_band")),
            "no_chase": winner_candidate.get("no_chase") is True,
            "current_price": _optional_number(winner_candidate.get("current_price")),
            "chase_forbidden_above": _optional_number(
                winner_candidate.get("chase_forbidden_above")
            ),
            "pressure": _optional_number(winner_candidate.get("pressure")),
            "invalidation": _optional_number(
                winner_candidate.get(
                    "invalidation", winner_candidate.get("invalidation_price")
                )
            ),
            "position_precondition": (
                "existing_position"
                if winner_candidate.get("has_position") is True
                else "flat_or_budget_confirmed"
            ),
            "sellable_quantity": sellable_quantity,
            "locked_quantity": locked_quantity,
            "evidence_refs": decision.winner_evidence_refs,
            # TODO.md:114：动作计划携带其来源闸门与 T+1 计划（与 bundle 的
            # t1_plan 分区同形状），数据源即本层的闸门对象与三段式次日场景。
            "source_gate": source_gate,
            "t1_plan": (
                None
                if scenarios is None or not scenarios.as_tuple()
                else {
                    scenario.kind: {
                        "trigger": scenario.trigger,
                        "wait": scenario.wait,
                        "cancel": scenario.cancel,
                        "invalidation": scenario.invalidation,
                        "becomes_sellable": scenario.becomes_sellable,
                    }
                    for scenario in scenarios.as_tuple()
                }
            ),
        }
        resolved_items.append(
            {
                "symbol": symbol,
                "candidate": winner_candidate,
                "position_state": position_state,
                "decision": decision,
                "assessment": assessment,
                "action": action,
                "role": role,
                "strategy_id": strategy_id,
                "position": position,
                "sellable_quantity": sellable_quantity,
                "locked_quantity": locked_quantity,
                "plan_arguments": plan_arguments,
                "base_blocking_reasons": base_blocking_reasons,
                "scenarios": scenarios,
                "t_plan": t_plan,
            }
        )

    # 自动止损（2026-12-25）：心跳把持仓止损状态机的 exit_available 裁决
    # 传进来，在这里合成 EXIT 动作并走同一套预算/执行计划链，让 paper_round
    # 次日/当轮就能出自动卖单。同一 symbol 有常规候选时以退出为准（退出优先，
    # 避免卖单与买单同时挂在一个标的上）。
    if stop_rulings and portfolio_snapshot is not None:
        stop_items, stop_candidates = build_stop_exit_items(
            stop_rulings=stop_rulings,
            portfolio_snapshot=portfolio_snapshot,
            source_gate=source_gate,
            generated_at=generated_at,
            run_id=run_id,
            trade_date=trade_date,
        )
        exit_symbols = {str(item["symbol"]) for item in stop_items}
        remaining_rulings = {
            sym: ruling
            for sym, ruling in stop_rulings.items()
            if sym not in exit_symbols
        }
        reduce_items, reduce_candidates = build_stop_reduce_items(
            stop_rulings=remaining_rulings,
            portfolio_snapshot=portfolio_snapshot,
            source_gate=source_gate,
            generated_at=generated_at,
            run_id=run_id,
            trade_date=trade_date,
            risk_budget=risk_budget,
        )
        combined_stop_items = stop_items + reduce_items
        combined_stop_candidates = stop_candidates + reduce_candidates
        if combined_stop_items:
            stop_symbols = {str(item["symbol"]) for item in combined_stop_items}
            resolved_items = combined_stop_items + [
                item
                for item in resolved_items
                if str(item["symbol"]) not in stop_symbols
            ]
            # 订单层按 strategy_candidates 首个同代码候选取 role/strategy_id/
            # holding_horizon；合成候选必须替换原候选并排在前面，否则卖单会
            # 落到错误 (role, strategy_id) 组导致账本无法减仓。
            processed = combined_stop_candidates + [
                item
                for item in processed
                if _candidate_symbol(item) not in stop_symbols
            ]

    # 高位走弱兑现减仓（2026-12-29，G2b）：优先级低于止损 EXIT/REDUCE 与暂离减仓，
    # 高于常规持有/加仓候选；仅动单一机动仓组，按独立走弱证据族动态计算整手数量。
    if portfolio_snapshot is not None:
        profit_items, profit_candidates = build_profit_reduce_items(
            resolved_items=resolved_items,
            portfolio_snapshot=portfolio_snapshot,
            source_gate=source_gate,
            generated_at=generated_at,
            run_id=run_id,
            trade_date=trade_date,
            tradability=tradability,
        )
        if profit_items:
            profit_symbols = {str(item["symbol"]) for item in profit_items}
            resolved_items = profit_items + [
                item
                for item in resolved_items
                if str(item["symbol"]) not in profit_symbols
            ]
            processed = profit_candidates + [
                item
                for item in processed
                if _candidate_symbol(item) not in profit_symbols
            ]

    # 浮盈回踩加仓（2026-12-29，G4）：默认仅观察计数（allow_position_add_execution=False），
    # 走既有预算分支记录风险/敞口帽；优先级低于 EXIT/REDUCE。
    if portfolio_snapshot is not None:
        add_items, add_candidates = build_position_add_items(
            resolved_items=resolved_items,
            portfolio_snapshot=portfolio_snapshot,
            source_gate=source_gate,
            generated_at=generated_at,
            run_id=run_id,
            trade_date=trade_date,
            stop_rulings=stop_rulings,
            tradability=tradability,
            allow_live_execution=allow_position_add_execution,
        )
        if add_items:
            add_symbols = {str(item["symbol"]) for item in add_items}
            resolved_items = [
                item
                for item in resolved_items
                if str(item["symbol"]) not in add_symbols
            ] + add_items
            processed = [
                item for item in processed if _candidate_symbol(item) not in add_symbols
            ] + add_candidates

    # 波段正 T / 反 T（2026-12-29，G3）：默认仅观察计数（allow_swing_t_execution=False），
    # 优先级低于 EXIT/REDUCE/ADD；仅动单一机动仓可卖底仓，反 T 强制携带 buyback_commitment。
    if portfolio_snapshot is not None:
        swing_t_items, swing_t_candidates = build_swing_t_items(
            resolved_items=resolved_items,
            portfolio_snapshot=portfolio_snapshot,
            source_gate=source_gate,
            generated_at=generated_at,
            run_id=run_id,
            trade_date=trade_date,
            budget_policy=budget_policy,
            stop_rulings=stop_rulings,
            tradability=tradability,
            allow_live_execution=allow_swing_t_execution,
        )
        if swing_t_items:
            t_symbols = {str(item["symbol"]) for item in swing_t_items}
            resolved_items = [
                item for item in resolved_items if str(item["symbol"]) not in t_symbols
            ] + swing_t_items
            processed = [
                item for item in processed if _candidate_symbol(item) not in t_symbols
            ] + swing_t_candidates

    decisions_by_index: dict[int, BudgetDecision] = {}
    allocatable: list[tuple[int, BudgetRequest]] = []
    if (
        portfolio_snapshot is not None
        and budget_context is not None
        and budget_policy is not None
    ):
        for index, item in enumerate(resolved_items):
            # watch_or_reject 只可能产出 no_action（预算层也拒绝无预算腿）：
            # sizing 对它是死数字——挪到 setup 语义之后，只给真正可能下单的
            # 候选定仓。REDUCE/EXIT 由持仓/止损层定仓，绝不被买入定仓覆写。
            if (
                item["action"]
                not in {
                    ActionType.REDUCE,
                    ActionType.EXIT,
                    ActionType.POSITIVE_T,
                    ActionType.INVERSE_T,
                }
                and _setup_type(item["candidate"]) is not SetupType.WATCH_OR_REJECT
            ):
                _size_candidate(
                    item["candidate"],
                    risk_budget=risk_budget,
                    available_cash=budget_context.available_cash,
                    buy_fee_rate=budget_policy.buy_fee_rate,
                    buy_fee_minimum=budget_policy.buy_fee_minimum,
                    slippage_rate=budget_policy.slippage_rate,
                )
                # 批次 60：大盘择时作为组合层仓位总闸（唯一正贡献因子）。
                # 只收紧已算好的 desired_quantity，不产动作、不放宽任何 gate；
                # 已有仓位的减仓/平仓不动（new_exposure_only）。缺 regime
                # fail-closed 到 0 —— 大胆的假设小心地求证，绝不默认 trend。
                apply_regime_cap_to_candidate(item["candidate"], new_exposure_only=True)
            provisional_plan = build_action_plan(
                **item["plan_arguments"],
                blocking_reasons=item["base_blocking_reasons"],
            )
            budget_value = _budget_request_or_decision(
                candidate=item["candidate"],
                symbol=item["symbol"],
                role=item["role"],
                strategy_id=item["strategy_id"],
                action_plan=provisional_plan,
                position=item["position"],
            )
            if isinstance(budget_value, BudgetRequest):
                allocatable.append((index, budget_value))
            else:
                decisions_by_index[index] = budget_value
        allocated = allocate_budget(
            tuple(request for _, request in allocatable),
            budget_context,
            budget_policy,
        )
        for (index, _), budget_decision in zip(allocatable, allocated, strict=True):
            decisions_by_index[index] = budget_decision

    position_actions: list[dict[str, object]] = []
    execution_plans: list[dict[str, object]] = []
    conflict_resolutions: list[dict[str, object]] = []
    budget_decisions: list[dict[str, object]] = []
    position_constraints: list[dict[str, object]] = []
    for index, item in enumerate(resolved_items):
        action = item["action"]
        blocking_reasons = item["base_blocking_reasons"]
        if (
            portfolio_snapshot is None
            or budget_context is None
            or budget_policy is None
        ):
            if action is not ActionType.NO_ACTION:
                blocking_reasons = tuple(
                    dict.fromkeys((*blocking_reasons, "portfolio_resolution_pending"))
                )
        else:
            budget_decision = decisions_by_index[index]
            budget_decisions.append(
                _budget_decision_payload(run_id, item["symbol"], budget_decision)
            )
            position_constraints.append(
                {
                    "symbol": item["symbol"],
                    "role": item["role"],
                    "strategy_id": item["strategy_id"],
                    # The lots behind the aggregates, so a report's quantities
                    # can be traced to the exact records that produced them.
                    "lot_ids": (
                        []
                        if item["position"] is None
                        else [lot.lot_id for lot in item["position"].lots]
                    ),
                    "total_quantity": (
                        0
                        if item["position"] is None
                        else item["position"].quantity_for(
                            role=item["role"],
                            strategy_id=item["strategy_id"],
                        )
                    ),
                    "sellable_quantity": item["sellable_quantity"],
                    "locked_quantity": item["locked_quantity"],
                }
            )
            blocking_reasons = tuple(
                dict.fromkeys(
                    (
                        *item["base_blocking_reasons"],
                        *(
                            ("execution_plan_pending",)
                            if budget_decision.status == "proposed"
                            else tuple(
                                f"budget_{reason}"
                                for reason in budget_decision.reason_codes
                            )
                            or ("budget_rejected",)
                        ),
                    )
                )
            )
        plan = build_action_plan(
            **item["plan_arguments"],
            blocking_reasons=blocking_reasons,
        )
        position_actions.append(plan.to_dict())
        # The per-symbol execution plan is projected from the *same* ActionPlan
        # that was just serialized, through the pinned ``project_execution_plan``
        # contract.  Until this existed the report's execution-plan block was
        # rebuilt by hand from the serialized dict one level up - a second,
        # lossy producer that carried no validation and dropped the pressure,
        # invalidation, size and quantity fields the contract defines.  Two
        # producers for one plan is how they drift apart.
        #
        # ``next_day_plan`` labels the base case of the three scenarios, not a
        # forecast: flat open is the middle case, and the report carries all
        # three regardless.  Executability never depends on this label.
        sized_budget = decisions_by_index.get(index)
        size = 0 if sized_budget is None else sized_budget.proposed_quantity
        cand = item["candidate"]
        action_source = _optional_text(cand.get("action_source"))
        raw_sizing = cand.get("reduce_sizing")
        raw_add_detail = cand.get("add_detail")
        raw_t_detail = cand.get("t_detail")
        trailing_raised = bool(cand.get("trailing_stop_raised"))
        action_source_detail: dict[str, Any] | None = None
        if isinstance(raw_sizing, Mapping):
            action_source_detail = dict(raw_sizing)
            if trailing_raised:
                action_source_detail["trailing_stop_raised"] = True
        elif isinstance(raw_add_detail, Mapping):
            action_source_detail = dict(raw_add_detail)
        elif isinstance(raw_t_detail, Mapping):
            action_source_detail = dict(raw_t_detail)
        elif action_source == "position_stop_exit":
            action_source_detail = {"stop_state": cand.get("position_stop_state")}
            if trailing_raised:
                action_source_detail["trailing_stop_raised"] = True
        elif trailing_raised:
            action_source_detail = {"trailing_stop_raised": True}
        execution = project_execution_plan(
            plan,
            portfolio_snapshot,
            size=size,
            sellable_quantity=item["sellable_quantity"],
            locked_quantity=item["locked_quantity"],
            intraday_evidence_status=plan.evidence_status.value,
            next_day_plan="flat_open",
            next_day_scenarios=item["scenarios"],
            t_action=(
                item["t_plan"] if isinstance(item["t_plan"], TActionPlan) else None
            ),
            # Batch 43 (TODO:425): the plan now carries the strategy's own
            # condition names (SETUP_SPECS, names only) and the candidate's
            # ExecutionRisk report.  An unknown setup yields None, which the
            # projection turns into a blocking reason for open/add.
            strategy_conditions=_strategy_conditions_for(plan),
            execution_constraints=_execution_constraints_for(cand),
            action_source=action_source,
            action_source_detail=action_source_detail,
        )
        execution_plans.append({"symbol": item["symbol"], "plan": execution})
        conflict_resolutions.append(_conflict_payload(item["symbol"], item["decision"]))
    account_constraints: dict[str, object] | None = None
    if (
        portfolio_snapshot is not None
        and budget_context is not None
        and budget_policy is not None
    ):
        account_constraints = {
            "cash_available": str(portfolio_snapshot.cash_balance),
            "cash_reserved": str(budget_policy.hard_risk_cash_reserve),
            # Recorded so a sized quantity can be traced back to the risk it
            # was sized from, instead of a number that appears out of nowhere.
            "risk_budget": str(risk_budget or Decimal("0")),
            "positions": position_constraints,
            "budget_decisions": budget_decisions,
        }
    return (
        processed,
        position_actions,
        execution_plans,
        conflict_resolutions,
        account_constraints,
        recorded_states,
    )


def _decimal_band(value: object) -> tuple[Decimal, Decimal] | None:
    """The candidate's band as Decimals, or ``None`` when it is not a pair."""
    band = _entry_band(value)
    if band is None:
        return None
    return Decimal(str(band[0])), Decimal(str(band[1]))


def _decimal_level(value: object) -> Decimal | None:
    level = _optional_number(value)
    return None if level is None else Decimal(str(level))


def _scenarios_for_action(
    action: ActionType, candidate: Mapping[str, object]
) -> NextDayScenarios | None:
    """The three openings this action owes, from the candidate's own levels.

    Only actions that create or lock a lot owe a next-day plan; projecting one
    for a sell would describe a lot that does not exist.  Missing levels mean
    the plan cannot honestly describe tomorrow either, so that is ``None`` too
    and the contract records ``next_day_scenarios_missing``.
    """
    if action not in {
        ActionType.OPEN,
        ActionType.ADD,
        ActionType.POSITIVE_T,
        ActionType.INVERSE_T,
    }:
        return None
    band = _entry_band(candidate.get("entry_band"))
    pressure = _optional_number(candidate.get("pressure"))
    invalidation = _optional_number(
        candidate.get("invalidation", candidate.get("invalidation_price"))
    )
    if band is None or pressure is None or invalidation is None:
        return None
    return build_next_day_scenarios(
        entry_band=(Decimal(str(band[0])), Decimal(str(band[1]))),
        pressure=Decimal(str(pressure)),
        invalidation=Decimal(str(invalidation)),
    )


def _resolved_classification(
    candidate: Mapping[str, object],
    assessment: RiskAssessment,
) -> Classification:
    original = Classification(str(candidate.get("classification", "watch_only")))
    action = assessment.action_after or ActionType.NO_ACTION
    if assessment.status is RiskDecisionStatus.VETO:
        return (
            Classification.TEMPORARY_EXIT_WATCH
            if action
            in {
                ActionType.TEMPORARY_EXIT_WATCH,
                ActionType.REDUCE,
                ActionType.EXIT,
            }
            else Classification.REJECT
        )
    if assessment.status is RiskDecisionStatus.DOWNGRADE:
        if candidate.get("has_position") is True:
            return (
                Classification.TEMPORARY_EXIT_WATCH
                if action is ActionType.TEMPORARY_EXIT_WATCH
                else Classification.HOLD_MANAGE
            )
        if action is ActionType.NO_ACTION:
            return Classification.WATCH_ONLY
        if original is Classification.CONFIRMED_ENTRY:
            return Classification.STARTER_ONLY
    return original


def _conflict_classification(
    *,
    assessment: RiskAssessment,
    action: ActionType,
    classification: Classification,
) -> ConflictClassification:
    reasons = set(assessment.reason_codes)
    if reasons.intersection({"source_conflict", "intraday_diverged"}):
        return ConflictClassification.DATA_INTEGRITY
    if reasons.intersection(
        {
            "hard_invalidation",
            "confirmed_swing_escape",
            "volume_ma20_reclaim_failure",
            "platform_neckline_invalidated",
            "high_position_failed_breakout",
        }
    ):
        return ConflictClassification.HARD_INVALIDATION
    if action in {
        ActionType.EXIT,
        ActionType.REDUCE,
        ActionType.TEMPORARY_EXIT_WATCH,
    }:
        return ConflictClassification.EXIT
    if assessment.status is RiskDecisionStatus.VETO:
        return ConflictClassification.RISK_VETO
    return {
        Classification.HOLD_MANAGE: ConflictClassification.HOLD_MANAGE,
        Classification.CONFIRMED_ENTRY: ConflictClassification.CONFIRMED_ENTRY,
        Classification.STARTER_ONLY: ConflictClassification.STARTER_ONLY,
        Classification.TEMPORARY_EXIT_WATCH: ConflictClassification.EXIT,
        Classification.REJECT: ConflictClassification.RISK_VETO,
        Classification.WATCH_ONLY: ConflictClassification.WATCH_ONLY,
    }[classification]


def _conflict_payload(symbol: str, decision: ConflictDecision) -> dict[str, object]:
    winner = decision.action
    rejected = decision.rejected
    return {
        "symbol": symbol,
        "winner": _proposed_action_payload(winner),
        "suppressed": [_proposed_action_payload(item) for item in rejected],
        "resolution_rule": decision.resolution_rule,
        "reconfirmation_conditions": list(decision.reconfirmation_conditions),
    }


def _proposed_action_payload(action: ProposedAction) -> dict[str, object]:
    return {
        "action_type": action.canonical_action.value,
        "classification": action.canonical_classification.value,
        "evidence_refs": list(action.evidence_refs),
        "reason_codes": list(dict.fromkeys(action.reason_codes)),
    }


def _candidate_symbol(candidate: Mapping[str, object]) -> str:
    value = candidate.get("code", candidate.get("symbol"))
    if not isinstance(value, str) or not value.strip():
        raise ValueError("candidate symbol is required for conflict resolution")
    return value.strip().upper()


def _candidate_strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item.strip())


def _structure_stage(candidate: Mapping[str, object]) -> StructureStage:
    try:
        return StructureStage(str(candidate.get("structure_stage", "unknown")))
    except ValueError:
        return StructureStage.UNKNOWN


def _setup_type(candidate: Mapping[str, object]) -> SetupType:
    try:
        return SetupType(str(candidate.get("setup_type", "unknown")))
    except ValueError:
        return SetupType.UNKNOWN


def _entry_band(value: object) -> tuple[float, float] | None:
    """Normalise a candidate entry band to a ``(low, high)`` float pair.

    The candidate producer (``build_v2_candidates_from_signal_input`` /
    ``compute_risk_levels``) emits the band as ``{"low": x, "high": y}``; older
    callers and the contract layer carry a bare ``[low, high]`` pair.  Both must
    parse: reading only the sequence form silently dropped every real candidate's
    band to ``None``, so every open action failed ``required_action_levels_missing``
    and the paper account could never fill.  Accept either shape.
    """
    if isinstance(value, Mapping):
        low = value.get("low")
        high = value.get("high")
        if (
            isinstance(low, bool)
            or isinstance(high, bool)
            or not isinstance(low, (int, float))
            or not isinstance(high, (int, float))
        ):
            return None
        return float(low), float(high)
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or any(
            isinstance(item, bool) or not isinstance(item, (int, float))
            for item in value
        )
    ):
        return None
    return float(value[0]), float(value[1])


def _optional_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _optional_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _candidate_text(
    candidate: Mapping[str, object],
    field: str,
    *,
    default: str,
) -> str:
    value = candidate.get(field, default)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"candidate {field} must be a non-empty string")
    return value.strip()


def _optional_candidate_text(candidate: Mapping[str, object], field: str) -> str | None:
    """可选文本：缺省为 None（如未进任何显式相关性分组的标的）。"""

    value = candidate.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"candidate {field} must be a non-empty string when present")
    return value.strip()


def _budget_request_or_decision(
    *,
    candidate: Mapping[str, object],
    symbol: str,
    role: str,
    strategy_id: str,
    action_plan: ActionPlan,
    position: Position | None,
) -> BudgetRequest | BudgetDecision:
    if action_plan.action_type in {
        ActionType.HOLD,
        ActionType.NO_ACTION,
        ActionType.TEMPORARY_EXIT_WATCH,
    }:
        return BudgetDecision(
            "rejected",
            0,
            reason_codes=("action_has_no_budget_leg",),
        )
    desired_quantity = candidate.get("desired_quantity")
    if (
        isinstance(desired_quantity, bool)
        or not isinstance(desired_quantity, int)
        or desired_quantity < 1
    ):
        sizing_rejection = candidate.get("risk_sizing_rejection")
        return BudgetDecision(
            "rejected",
            0,
            reason_codes=(
                sizing_rejection
                if isinstance(sizing_rejection, str) and sizing_rejection
                else "desired_quantity_missing",
            ),
        )
    price_value = candidate.get("current_price")
    if (
        isinstance(price_value, bool)
        or not isinstance(price_value, (int, float))
        or price_value <= 0
    ):
        return BudgetDecision(
            "rejected",
            0,
            reason_codes=("current_price_missing",),
        )
    return BudgetRequest(
        symbol=symbol,
        action_plan=action_plan,
        desired_quantity=desired_quantity,
        price=Decimal(str(price_value)),
        role=role,
        strategy_id=strategy_id,
        sector_id=_candidate_text(candidate, "sector_id", default="unknown"),
        correlation_id=_optional_candidate_text(candidate, "correlation_id"),
        has_fresh_setup=candidate.get("has_fresh_setup") is True,
        core_maintenance=candidate.get("core_maintenance") is True,
        position=position,
        t_buy_leg_quantity=(
            leg
            if isinstance(leg := candidate.get("t_buy_leg_quantity"), int)
            and not isinstance(leg, bool)
            else None
        ),
    )


def _citable_budget_decisions(
    account_constraints: Mapping[str, object] | None,
) -> list[Mapping[str, object]]:
    """Budget decisions that carry a stable id and may therefore be cited."""
    if not isinstance(account_constraints, Mapping):
        return []
    decisions = account_constraints.get("budget_decisions", [])
    if not isinstance(decisions, list):
        return []
    return [
        decision
        for decision in decisions
        if isinstance(decision, Mapping) and decision.get("decision_id")
    ]


def _canonical_object_entries(
    candidates: Sequence[Mapping[str, Any]], object_type: str
) -> list[dict[str, object]]:
    """Registry entries for the candidates a run produced."""
    entries: list[dict[str, object]] = []
    for candidate in candidates:
        candidate_id = candidate.get("candidate_id")
        if isinstance(candidate_id, str) and candidate_id:
            entries.append(
                {"object_type": object_type, "object_id": candidate_id, "version": 2}
            )
    return entries


def _budget_decision_payload(
    run_id: str, symbol: str, decision: BudgetDecision
) -> dict[str, object]:
    return {
        # Stable within the run and unique per symbol, so a budget refusal can
        # be cited the way an action plan is.
        "decision_id": f"{run_id}:{symbol}:budget",
        "symbol": symbol,
        "status": decision.status,
        "proposed_quantity": decision.proposed_quantity,
        "binding_cap": decision.binding_cap,
        "reason_codes": list(decision.reason_codes),
        "cash_delta": str(decision.cash_delta),
        "exposure_delta": str(decision.exposure_delta),
        "level_headrooms": [
            {"level": level, "headroom": None if value is None else str(value)}
            for level, value in decision.level_headrooms
        ],
    }


def _first_actionable(
    position_actions: Sequence[Mapping[str, object]],
) -> Mapping[str, object] | None:
    for action in position_actions:
        if not isinstance(action, Mapping):
            continue
        if action.get("action_type", "no_action") != "no_action":
            return action
    return None


def _execution_blocks(
    position_actions: Sequence[Mapping[str, object]],
    execution_plans: Sequence[Mapping[str, Any]],
    *,
    status: DecisionStatus,
    stage: str,
    reason_codes: tuple[str, ...],
) -> tuple[dict[str, object], dict[str, object]]:
    """Build the envelope execution plan and the three next-day scenarios.

    The per-symbol plans are projected once, through the pinned
    ``project_execution_plan`` contract, in the risk-resolution step.  This
    block only picks which of them the envelope reports - it no longer rebuilds
    a plan by hand from the serialized action dict, which was a second lossy
    producer that dropped the pressure, invalidation, size and quantity fields
    the contract defines and carried none of its validation.

    The placeholder still stands when nothing was projected: a run with no
    actionable candidate has no basis for claiming a scenario.
    """

    placeholder_execution: dict[str, object] = {
        "action_type": "no_action",
        "entry_band": None,
        "executable": False,
        "reason_codes": list(
            reason_codes
            or (
                ("portfolio_resolution_pending",)
                if stage == "risk_covered"
                else ("no_candidate",)
            )
        ),
        "research_only": True,
    }
    placeholder_t1: dict[str, object] = {
        "high_open": "no_action",
        "flat_open": "no_action",
        "low_open": "no_action",
    }

    actionable = _first_actionable_plan(execution_plans)
    if actionable is None:
        return placeholder_execution, placeholder_t1

    envelope = actionable.to_dict()
    # The envelope reports the run's headline, not one symbol's bookkeeping:
    # executable only once the whole decision is READY, which is what the
    # previous hand-rolled version keyed off too.
    envelope["executable"] = (
        status is DecisionStatus.READY and actionable.executable is True
    )
    if actionable.next_day_scenarios is None:
        return envelope, placeholder_t1
    t1_plan: dict[str, object] = {
        item.kind: {
            "trigger": item.trigger,
            "wait": item.wait,
            "cancel": item.cancel,
            "invalidation": item.invalidation,
            "becomes_sellable": item.becomes_sellable,
        }
        for item in actionable.next_day_scenarios.as_tuple()
    }
    return envelope, t1_plan


def _first_actionable_plan(
    execution_plans: Sequence[Mapping[str, Any]],
) -> ExecutionPlan | None:
    """The first projected plan that is not a no-action, executable ones first."""
    fallback: ExecutionPlan | None = None
    for entry in execution_plans:
        plan = entry.get("plan")
        if not isinstance(plan, ExecutionPlan):
            continue
        if plan.action_type == "no_action":
            continue
        if plan.executable is True:
            return plan
        if fallback is None:
            fallback = plan
    return fallback


def _payload(
    *,
    run_id: str,
    trade_date: str,
    mode: str,
    status: DecisionStatus,
    stage: str,
    source_gate: SourceGate,
    candidates: list[dict[str, Any]],
    position_actions: list[dict[str, object]],
    execution_plans: Sequence[Mapping[str, Any]],
    conflict_resolutions: list[dict[str, object]],
    transitions: list[dict[str, str]],
    reason_codes: tuple[str, ...],
    facts_integrity: Mapping[str, object] | None = None,
    additional_evidence_refs: Sequence[str] = (),
    account_constraints: Mapping[str, object] | None = None,
    failed_stage: str | None = None,
    position_states: Sequence[Mapping[str, object]] = (),
    market_state: Mapping[str, object] | None = None,
    sector_state: Mapping[str, object] | None = None,
) -> dict[str, object]:
    evidence_refs = _unique_strings(
        (*source_gate.evidence_refs, *additional_evidence_refs),
        field_name="additional_evidence_refs",
    )
    data_integrity: dict[str, object] = {
        "status": status.value,
        "reason_codes": list(reason_codes),
        "source_gates": {source_gate.gate_id: source_gate.to_dict()},
    }
    if facts_integrity is not None:
        data_integrity["facts"] = dict(facts_integrity)
    if failed_stage is not None:
        data_integrity["failed_stage"] = failed_stage
    execution_plan_block, t1_plan_block = _execution_blocks(
        position_actions,
        execution_plans,
        status=status,
        stage=stage,
        reason_codes=reason_codes,
    )
    # The budget decisions worth citing, narrowed once so the registry below
    # does not have to re-derive their type from an untyped mapping.
    citable_budget_decisions = _citable_budget_decisions(account_constraints)
    # P2-5 行为风险提醒：从既有决策产物确定性触发，只要求展示（证据/反证/
    # 失效位/次日计划四件套），绝不改变动作、评分或门禁。
    behavioral = behavioral_reminders(
        position_actions=position_actions,
        candidates=candidates,
        conflict_resolutions=conflict_resolutions,
    )
    return {
        "run_id": run_id,
        "mode": mode,
        "pipeline_stage": stage,
        "data_integrity": data_integrity,
        # The indicator/state layer's verdict.  Fail-closed: when the runner did
        # not supply a computed state it stays ``unknown`` rather than a guessed
        # regime (P0-1 gap 1).  ``run_v2_decision`` aggregates these from the
        # frozen signal input; direct ``run_minimal_v2_pipeline`` callers that
        # omit them (e.g. unit tests) leave them unknown on purpose.
        "market_state": (
            dict(market_state)
            if market_state is not None
            else {"status": "unknown", "trade_date": trade_date}
        ),
        "sector_state": (
            dict(sector_state)
            if sector_state is not None
            else {"status": "unknown", "trade_date": trade_date}
        ),
        "strategy_candidates": candidates,
        "position_actions": position_actions,
        # One execution plan per held-or-considered symbol, projected through
        # the pinned contract.  The envelope above reports the run's headline;
        # this is where the per-symbol detail lives - every plan carries its
        # order side, size, quantities and full level set, so a reader no longer
        # has to infer them from the action dict.
        "execution_plans": [
            {"symbol": item["symbol"], "plan": item["plan"].to_dict()}
            for item in execution_plans
        ],
        # The state each held position reached, with the previous state it came
        # from and whether that previous state was actually known.  Emitted so
        # the caller can persist it: without a written-down state, the next run
        # is back to guessing.  ``previous_state_known`` is carried because a
        # transition whose "from" is an assumption must not be stored as history.
        "position_states": [dict(item) for item in position_states],
        "conflict_resolutions": conflict_resolutions,
        "execution_plan": execution_plan_block,
        "t1_plan": t1_plan_block,
        # The review/lifecycle layer (ninth pipeline layer, TODO.md:70): the
        # orchestrator delegates the pending review scaffolding to it instead of
        # hand-rolling an anonymous dict, so the main chain owns the lifecycle
        # rather than leaving it to a separate, unreferenced CLI.
        "review_hooks": build_review_lifecycle(run_id, status, reason_codes),
        "behavioral_reminders": [dict(item) for item in behavioral],
        # One registry entry per object a reader may want to cite, each with a
        # stable id and the version of the contract that produced it.  Evidence
        # is cited by digest in ``evidence_refs`` rather than registered here -
        # a digest is already a stable id, and duplicating it would just give
        # the same fact two names.
        "canonical_objects": [
            *[entry for entry in _canonical_object_entries(candidates, "candidate")],
            *[
                {
                    "object_type": "budget_decision",
                    "object_id": decision.get("decision_id"),
                    "version": 2,
                }
                for decision in citable_budget_decisions
                if decision.get("decision_id")
            ],
            *[
                {
                    "object_type": "action_plan",
                    "object_id": action["action_plan_id"],
                    "version": 2,
                }
                for action in position_actions
                if action.get("action_plan_id")
            ],
            review_hook_object(run_id),
        ],
        "source_dates": {"facts": trade_date, "signal": trade_date},
        "evidence_refs": list(evidence_refs),
        "transition_history": transitions,
        "account_constraints": (
            dict(account_constraints)
            if account_constraints is not None
            else {
                "cash_available": 0,
                "sellable_quantity": 0,
                "locked_quantity": 0,
            }
        ),
    }


def _stages_after_risk(portfolio_bound: bool) -> tuple[str, ...]:
    """The stages that legitimately follow ``risk_covered``.

    ``portfolio_resolved`` claims the portfolio layer produced an answer.  With
    no snapshot bound there is nothing to resolve, so claiming it would forge
    work that never happened -- it is skipped rather than fast-forwarded.

    ``plan_published`` and ``review_pending`` always follow: the execution plan,
    the T+1 plan and the review hooks are produced unconditionally once risk is
    covered.  Leaving this implicit used to make ``plan_published`` and
    ``review_pending`` unreachable whenever an account *was* bound -- i.e. in
    every real run -- while an unbound run was fast-forwarded past stages it
    had not completed.
    """
    if portfolio_bound:
        return ("portfolio_resolved", "plan_published", "review_pending")
    return ("plan_published", "review_pending")


def _advance(
    transitions: list[dict[str, str]],
    current: str,
    target: str,
    at: datetime,
) -> str:
    transitions.append({"from": current, "to": target, "at": at.isoformat()})
    return target


def _candidate_payload(value: object) -> dict[str, Any]:
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        converted = to_dict()
    else:
        converted = value
    if not isinstance(converted, Mapping):
        raise ValueError("candidate must be a mapping or provide to_dict")
    result = dict(converted)
    json.dumps(result, allow_nan=False)
    return result


def _identifier(value: object, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or "/" in value
        or "\\" in value
    ):
        raise ValueError(f"{field} must be a safe non-empty string")
    return value


def _iso_date(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("trade_date must be an ISO date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("trade_date must be an ISO date")
    return value


def _aware_timestamp(value: object) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError("generated_at must be timezone-aware")
    return value


def _manifest_hash(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.startswith("sha256:")
        or len(value) != 71
        or any(character not in "0123456789abcdef" for character in value[7:])
    ):
        raise ValueError("input_manifest_hash must be sha256:<64 lowercase hex>")
    return value


def _path(value: object) -> Path:
    if not isinstance(value, Path):
        raise ValueError("decision artifact path is invalid")
    return value


def _active_universe_members(
    *,
    universe_manifest: FrozenRunInputManifest,
    trade_date: str,
) -> dict[str, str]:
    payload = universe_manifest.payload
    if (
        payload.get("schema_version") != 1
        or payload.get("artifact_type") != "point_in_time_universe"
        or payload.get("as_of") != trade_date
    ):
        raise ValueError("point-in-time universe manifest identity mismatch")
    watchlist = payload.get("watchlist")
    if not isinstance(watchlist, Mapping):
        raise ValueError("point-in-time universe manifest watchlist is missing")
    if not isinstance(watchlist.get("version"), str) or not isinstance(
        watchlist.get("path"), str
    ):
        raise ValueError("point-in-time universe manifest watchlist is invalid")
    members = payload.get("members")
    if not isinstance(members, (list, tuple)):
        raise ValueError("point-in-time universe manifest members are missing")

    target_date = date.fromisoformat(trade_date)
    active: dict[str, str] = {}
    all_symbols: set[str] = set()
    for member in members:
        if not isinstance(member, Mapping):
            raise ValueError("point-in-time universe member is invalid")
        symbol = _universe_symbol(member.get("thscode"))
        if symbol in all_symbols:
            raise ValueError("point-in-time universe contains duplicate members")
        all_symbols.add(symbol)
        asset_type = member.get("asset_type")
        if asset_type not in ASSET_TYPES:
            raise ValueError("point-in-time universe member asset type is invalid")
        listed = member.get("listed")
        if not isinstance(listed, bool):
            raise ValueError("point-in-time universe member listed flag is invalid")
        valid_from = _universe_date(member.get("valid_from"), "valid_from")
        valid_to_value = member.get("valid_to")
        valid_to = (
            None
            if valid_to_value is None
            else _universe_date(valid_to_value, "valid_to")
        )
        if valid_to is not None and valid_to < valid_from:
            raise ValueError("point-in-time universe member validity range is invalid")
        if (
            listed
            and valid_from <= target_date
            and (valid_to is None or target_date <= valid_to)
        ):
            active[symbol] = str(asset_type)
    if not active:
        raise ValueError("point-in-time universe has no active members")
    return active


def _validate_fact_membership(
    *,
    facts: Sequence[DailyBarFact],
    expected_members: Mapping[str, str],
) -> None:
    represented: set[str] = set()
    for fact in facts:
        expected_asset_type = expected_members.get(fact.thscode)
        if expected_asset_type is None:
            raise ValueError("fact is not a point-in-time universe member")
        if fact.asset_type != expected_asset_type:
            raise ValueError("fact asset type does not match point-in-time universe")
        represented.add(fact.thscode)
    missing = sorted(set(expected_members).difference(represented))
    if missing:
        raise ValueError(
            "frozen facts are missing point-in-time universe members: "
            + ", ".join(missing)
        )


def _validated_history_slices(
    value: Mapping[str, object] | None,
    *,
    facts: Sequence[DailyBarFact],
    expected_members: Mapping[str, str],
) -> dict[str, object]:
    if value is None:
        generated: dict[str, object] = {}
        for fact in facts:
            row = daily_bar_fact_to_dict(fact)
            canonical = json.dumps(
                row,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            generated[fact.thscode] = {
                "row_count": 1,
                "start": fact.data_date,
                "end": fact.data_date,
                "source": fact.source,
                "adjust": fact.effective_adjust,
                "sha256": "sha256:" + hashlib.sha256(canonical).hexdigest(),
            }
        return generated
    normalized = {str(key).upper(): item for key, item in value.items()}
    if set(normalized) != set(expected_members):
        raise ValueError("history slices do not match point-in-time universe")
    for symbol, item in normalized.items():
        if not isinstance(item, Mapping):
            raise ValueError("history slice must be a mapping")
        if (
            not isinstance(item.get("row_count"), int)
            or int(item["row_count"]) <= 0
            or not isinstance(item.get("sha256"), str)
            or not str(item["sha256"]).startswith("sha256:")
            or item.get("end") is None
        ):
            raise ValueError(f"history slice is invalid for {symbol}")
    return normalized


def _validate_raw_provenance(
    *,
    facts: Sequence[DailyBarFact],
    project_root: str | Path,
) -> list[dict[str, object]]:
    root = Path(project_root).resolve()
    if not root.is_dir():
        raise ValueError("project_root must be an existing directory")
    requests: list[dict[str, object]] = []
    for fact in facts:
        if fact.raw_path is None or fact.raw_content_hash is None:
            raise ValueError("fact raw provenance is missing")
        raw_path = Path(fact.raw_path)
        resolved = (
            raw_path.resolve()
            if raw_path.is_absolute()
            else (root / raw_path).resolve()
        )
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError("fact raw path must remain within project_root") from exc
        if not resolved.is_file():
            raise ValueError("fact raw path does not exist")
        actual_hash = "sha256:" + hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual_hash != fact.raw_content_hash:
            raise ValueError("fact raw content hash does not match raw file")
        metadata = validate_daily_bar_fact_raw(fact, raw_path=resolved)
        requests.append({"fact_key": fact.fact_key, **metadata})
    return requests


def _source_gate_from_facts(
    *,
    facts: Sequence[DailyBarFact],
    trade_date: str,
    mode: str,
    input_manifest: FrozenRunInputManifest | None,
    universe_manifest: FrozenRunInputManifest,
) -> SourceGate:
    source_identity = tuple(
        sorted({f"{fact.source}:{fact.data_kind}" for fact in facts})
    )
    adjustment_modes = {
        fact.effective_adjust for fact in facts if fact.effective_adjust is not None
    }
    success_times = [fact.checked_at for fact in facts if fact.checked_at is not None]
    evidence_refs = _frozen_fact_evidence_refs(
        facts=facts,
        input_manifest=input_manifest,
        universe_manifest=universe_manifest,
    )
    return SourceGate(
        gate_id=f"v2-frozen-facts:{trade_date}:{mode}",
        status=EvidenceStatus.AVAILABLE,
        reason="frozen facts and raw provenance are complete",
        evidence_refs=evidence_refs,
        source_identity=source_identity,
        last_success_at=max(success_times) if success_times else None,
        data_date=trade_date,
        adjustment_mode=(
            next(iter(adjustment_modes)) if len(adjustment_modes) == 1 else None
        ),
    )


def source_gate_from_fact_observations(
    *,
    facts: Sequence[DailyBarFact],
    observations: Sequence[Mapping[str, object]],
    trade_date: str,
    mode: str,
    checked_at: datetime | None = None,
) -> SourceGate:
    priority = {
        EvidenceStatus.AVAILABLE: 0,
        EvidenceStatus.SINGLE_SOURCE: 1,
        EvidenceStatus.UNKNOWN: 2,
        EvidenceStatus.STALE: 3,
        EvidenceStatus.UNAVAILABLE: 4,
        EvidenceStatus.DIVERGED: 5,
        EvidenceStatus.CONFLICT: 6,
    }
    indexed: dict[tuple[str, str, str], object] = {}
    for row in observations:
        symbol = _identifier(row.get("thscode"), "source observation thscode").upper()
        data_kind = _identifier(row.get("data_kind"), "source observation data_kind")
        parsed = source_observation_from_dict(row)
        if checked_at is not None and (
            parsed.checked_at > checked_at
            or (
                parsed.last_success_at is not None
                and parsed.last_success_at > checked_at
            )
            or (parsed.data_date is not None and parsed.data_date > trade_date)
        ):
            raise ValueError("source observation exceeds point-in-time cutoff")
        key = (symbol, data_kind, parsed.source)
        if key in indexed:
            raise ValueError("duplicate frozen source observation")
        indexed[key] = parsed

    statuses: list[EvidenceStatus] = []
    identities: set[str] = set()
    evidence_refs: list[str] = []
    error_refs: list[str] = []
    success_times: list[datetime] = []
    adjustment_modes: set[str] = set()
    reason_codes: list[str] = []
    for fact in facts:
        raw_observation = indexed.get((fact.thscode, fact.data_kind, fact.source))
        observation = (
            raw_observation if isinstance(raw_observation, SourceObservation) else None
        )
        if observation is None:
            status = EvidenceStatus.UNAVAILABLE
            provider = "unknown"
            success_at = None
            checked_at = None
            reason_codes.append("source_history_missing")
        else:
            status = EvidenceStatus(observation.status)
            provider = observation.provider or "unknown"
            success_at = observation.last_success_at
            checked_at = observation.checked_at
            if status is EvidenceStatus.AVAILABLE and (
                not observation.provider
                or observation.data_date != fact.data_date
                or observation.effective_adjust != fact.effective_adjust
                or (
                    observation.content_hash is not None
                    and observation.content_hash != fact.raw_content_hash
                )
            ):
                status = EvidenceStatus.CONFLICT
                reason_codes.append("source_fact_identity_conflict")
            if observation.error_message:
                error_refs.append(
                    f"source-error:{fact.thscode}:{fact.source}:{observation.checked_at.isoformat()}"
                )
        statuses.append(status)
        identities.add(f"{fact.source}:{provider}:{fact.effective_adjust or 'unknown'}")
        if success_at is not None:
            success_times.append(success_at)
        if fact.effective_adjust is not None:
            adjustment_modes.add(fact.effective_adjust)
        observation_suffix = (
            checked_at.isoformat() if checked_at is not None else "missing"
        )
        evidence_refs.append(
            f"source-history:{fact.thscode}:{fact.source}:{observation_suffix}"
        )
    resolved = max(statuses, key=priority.__getitem__)
    if resolved is not EvidenceStatus.AVAILABLE:
        reason_codes.append(f"source_gate_{resolved.value}")
    return SourceGate(
        gate_id=f"v2-point-in-time-source:{trade_date}:{mode}",
        status=resolved,
        reason=(
            "point-in-time source observations and facts are available"
            if resolved is EvidenceStatus.AVAILABLE
            else f"point-in-time source status is {resolved.value}"
        ),
        evidence_refs=tuple(evidence_refs),
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        source_identity=tuple(sorted(identities)),
        last_success_at=max(success_times) if success_times else None,
        data_date=trade_date,
        adjustment_mode=(
            next(iter(adjustment_modes)) if len(adjustment_modes) == 1 else None
        ),
        error_refs=tuple(error_refs),
    )


def _source_gate_with_evidence(
    gate: SourceGate,
    evidence_refs: Sequence[str],
) -> SourceGate:
    if not isinstance(gate, SourceGate):
        raise ValueError("source_gate must be a SourceGate")
    return SourceGate(
        gate_id=gate.gate_id,
        status=gate.status,
        reason=gate.reason,
        evidence_refs=_unique_strings(
            (*gate.evidence_refs, *evidence_refs),
            field_name="source gate evidence refs",
        ),
        reason_codes=gate.reason_codes,
        source_identity=gate.source_identity,
        last_success_at=gate.last_success_at,
        data_date=gate.data_date,
        adjustment_mode=gate.adjustment_mode,
        error_refs=gate.error_refs,
    )


def _same_gate_semantics(left: SourceGate, right: SourceGate) -> bool:
    return (
        left.gate_id == right.gate_id
        and left.status == right.status
        and left.reason == right.reason
        and left.reason_codes == right.reason_codes
        and left.source_identity == right.source_identity
        and left.last_success_at == right.last_success_at
        and left.data_date == right.data_date
        and left.adjustment_mode == right.adjustment_mode
        and left.error_refs == right.error_refs
    )


def _canonical_source_gate_from_dict(value: Mapping[str, object]) -> SourceGate:
    status = value.get("status")
    try:
        evidence_status = EvidenceStatus(str(status))
    except ValueError as exc:
        raise ValueError("frozen fact input source gate status is invalid") from exc
    last_success_at = value.get("last_success_at")
    return SourceGate(
        gate_id=_identifier(value.get("gate_id"), "gate_id"),
        status=evidence_status,
        reason=_identifier(value.get("reason"), "reason"),
        evidence_refs=_string_sequence(value.get("evidence_refs"), "evidence_refs"),
        reason_codes=_string_sequence(value.get("reason_codes"), "reason_codes"),
        source_identity=_string_sequence(
            value.get("source_identity"), "source_identity"
        ),
        last_success_at=(
            None
            if last_success_at is None
            else _json_timestamp(last_success_at, "last_success_at")
        ),
        data_date=(
            None
            if value.get("data_date") is None
            else _iso_date(value.get("data_date"))
        ),
        adjustment_mode=(
            None
            if value.get("adjustment_mode") is None
            else _identifier(value.get("adjustment_mode"), "adjustment_mode")
        ),
        error_refs=_string_sequence(value.get("error_refs"), "error_refs"),
    )


def _string_sequence(value: object, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a list")
    return _unique_strings(tuple(value), field_name=field_name)


def _frozen_fact_evidence_refs(
    *,
    facts: Sequence[DailyBarFact],
    input_manifest: FrozenRunInputManifest | None,
    universe_manifest: FrozenRunInputManifest,
) -> tuple[str, ...]:
    refs: list[str] = [f"universe-manifest:{universe_manifest.digest}"]
    if input_manifest is not None:
        refs.append(f"fact-input-manifest:{input_manifest.digest}")
    for fact in facts:
        refs.append(f"fact:{fact.fact_key}")
        if fact.raw_content_hash is None:
            raise AssertionError("fact raw_content_hash is None")
        refs.append(f"raw:{fact.raw_content_hash}")
    return _unique_strings(refs, field_name="frozen fact evidence refs")


def _time_context_to_dict(time_context: TimeContext) -> dict[str, object]:
    return {
        "trade_date": time_context.trade_date.isoformat(),
        "session": time_context.session,
        "as_of": time_context.as_of.isoformat(),
        "checked_at": time_context.checked_at.isoformat(),
        "timezone": time_context.timezone,
        "calendar": {
            key: list(value)
            for key, value in sorted(time_context.calendar.sessions_by_date.items())
        },
    }


def _time_context_from_dict(value: Mapping[str, object]) -> TimeContext:
    raw_calendar = value.get("calendar")
    if not isinstance(raw_calendar, Mapping):
        raise ValueError("frozen fact input calendar is missing")
    calendar: dict[str, Sequence[str]] = {}
    for raw_date, sessions in raw_calendar.items():
        if not isinstance(raw_date, str) or not isinstance(sessions, (list, tuple)):
            raise ValueError("frozen fact input calendar is invalid")
        if any(not isinstance(session, str) for session in sessions):
            raise ValueError("frozen fact input calendar is invalid")
        calendar[raw_date] = tuple(sessions)
    timezone = value.get("timezone")
    if timezone != "Asia/Shanghai":
        raise ValueError("frozen fact input timezone must be Asia/Shanghai")
    return TimeContext(
        trade_date=date.fromisoformat(_iso_date(value.get("trade_date"))),
        session=_identifier(value.get("session"), "session"),
        as_of=_json_timestamp(value.get("as_of"), "as_of"),
        checked_at=_json_timestamp(value.get("checked_at"), "checked_at"),
        calendar=TradingCalendar(calendar),
        timezone="Asia/Shanghai",
    )


def _json_timestamp(value: object, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO timestamp") from exc
    return _aware_timestamp(parsed)


def _universe_date(value: object, field_name: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"point-in-time universe {field_name} is invalid")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"point-in-time universe {field_name} is invalid") from exc


def _universe_symbol(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("point-in-time universe member thscode is invalid")
    return value.strip().upper()


def _unique_strings(values: Sequence[str], *, field_name: str) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must contain non-empty strings")
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def _raise_invalid_fact_payload() -> DailyBarFact:
    raise ValueError("frozen fact input item is invalid")


def _raise_invalid_source_observation_payload() -> Mapping[str, object]:
    raise ValueError("frozen source observation item is invalid")


__all__ = [
    "build_v2_candidates_from_signal_input",
    "freeze_v2_fact_input",
    "frozen_v2_fact_input_from_payload",
    "MinimalV2PipelineResult",
    "run_frozen_v2_pipeline",
    "run_minimal_v2_pipeline",
    "source_gate_from_signal_input",
]
