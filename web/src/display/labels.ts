/**
 * 展示层术语表：后端枚举值 / 字段名 / 理由码 → 中文。
 *
 * 权威来源：panfeng/contracts.py（14 个 StrEnum）、panfeng/dashboard/schemas.py、
 * panfeng/reports/review.py、panfeng/factors/compute.py、panfeng/stop/report.py、
 * web/src/api/schema.d.ts（OpenAPI 投影）。
 *
 * 纪律：
 *  - 只做「值 → 展示文本」的纯映射，不加工数值、不推断、不补默认值；
 *  - 未命中的键一律原样返回，保证新增枚举不会静默丢失；
 *  - **不翻译**技术术语与标识：MA5/MA20/VWAP/ATR/MACD/K线、股票代码、thscode、
 *    gate key / 闸门 id、工件内 JSON 指针（`#/...`，审计校验要用原文）、以及
 *    「原始 DTO」调试视图里的原始 JSON（那是刻意保留的证据快照）。
 *    内容寻址组合 id（candidate_id、预算 / 风险处置 / 复盘 id、证据引用）
 *    按 ID_RULES 拆解固定格式段做可读化，sha256 指纹完整保留。
 */

import { formatDateTime } from "./datetime";

/** 枚举值、状态词、理由码、因子名、策略标识。 */
export const VALUE_LABELS: Record<string, string> = {
  // 时段 / 通用状态
  preopen: "盘前",
  intraday: "盘中",
  close: "收盘",
  offline: "离线",
  review: "复盘",
  ready: "就绪",
  partial: "部分可用",
  blocked: "阻断",
  complete: "完整",
  insufficient: "不足",
  ok: "正常",
  unknown: "未判定",
  available: "可用",
  unavailable: "不可用",
  stale: "过期",
  conflict: "冲突",
  diverged: "分歧",
  single_source: "单源",
  completed: "已完成",
  degraded: "降级",
  failed: "失败",
  pending: "待评价",
  approved: "已批准",
  rejected: "已驳回",
  passed: "通过",
  missing: "缺失",
  none: "无",
  suspect: "存疑",

  // 市场环境 / 板块阶段
  trend: "趋势",
  range: "震荡",
  weak: "弱势",
  mixed: "基准分叉",
  risk_on: "风险偏好",
  risk_off: "风险规避",
  neutral: "中性",
  retreat: "退潮",
  breakdown: "破位",
  rotation: "轮动",
  pre_launch: "启动前",
  right_side_confirmed: "右侧确认",
  acceleration_climax: "加速高潮",
  repair_watch: "修复观察",
  unclassified: "未分类",

  // StructureStage
  downtrend: "下降趋势",
  base_building: "底部构筑",
  compression_turn: "压缩转折",
  prelaunch_turn: "启动转折",
  trend_reclaim: "趋势收复",
  trend_pullback: "趋势回踩",
  trend_extension: "趋势延展",

  // SetupType
  reversal_starter: "反转试仓",
  ma_pullback_confirm: "MA 回踩确认",
  ma20_support_reclaim: "MA20 支撑收复",
  trend_reclaim_vwap: "趋势收复 VWAP",
  breakout_follow: "突破跟随",
  range_pullback: "区间回踩",
  temporary_exit_watch: "临时离场观察",
  watch_or_reject: "观察或剔除",

  // RiskOverlay / RiskDecisionStatus
  acceleration_risk: "加速风险",
  high_volume_stalling: "高量滞涨",
  bearish_divergence: "顶背离",
  top_structure: "顶部结构",
  volume_price: "量价",
  divergence_warning: "背离预警",
  distribution_warning: "派发预警",
  risk_veto: "风险否决",
  downgrade: "降级",
  veto: "否决",

  // ActionType / Side
  open: "开仓",
  add: "加仓",
  hold: "持有",
  reduce: "减仓",
  positive_t: "正 T",
  inverse_t: "反 T",
  exit: "离场",
  no_action: "不操作",
  buy: "买入",
  sell: "卖出",

  // Classification / CandidateClassification / ConflictClassification
  starter_only: "仅试仓",
  confirmed_entry: "确认进场",
  hold_manage: "持仓管理",
  reject: "剔除",
  watch_only: "仅观察",
  today_actionable: "今日可执行",
  tomorrow_confirm: "次日确认",
  data_integrity: "数据完整性",
  hard_invalidation: "硬性失效",

  // EvidenceKind / EvidenceStatus（与时段 intraday 同译「盘中」）
  market: "市场",
  sector: "板块",
  structure: "结构",
  momentum: "动量",
  divergence: "背离",
  chip: "筹码",
  volatility: "波动",

  // ReviewResult
  confirmed: "已确认",
  missed: "遗漏",
  not_missed: "未遗漏",
  false_positive: "误报",
  ambiguous: "有歧义",
  review_blocked: "复盘阻断",

  // 因子名（factors/compute.py）
  momentum_20d: "20 日动量",
  volatility_20d: "20 日波动率",
  liquidity_20d: "20 日流动性",
  relative_strength_20d: "20 日相对强度",
  momentum_60d: "60 日动量",
  momentum_120d: "120 日动量",
  pe_ttm: "市盈率(TTM)",
  pb_mrq: "市净率(MRQ)",
  ps_ttm: "市销率(TTM)",
  roe_weighted: "加权净资产收益率",
  net_profit_yoy: "净利润同比",
  revenue_yoy: "营收同比",

  // 分层 / 信号阶段 / 动作强度
  lead: "领涨",
  mid: "中游",
  middle: "中游",
  lag: "落后",
  actionable: "可执行",
  small_watch: "小仓观察",
  delete: "剔除",
  no_chase: "不追高",
  chase_forbidden: "禁止追高",
  holding: "持仓中",
  established: "已建仓",
  temporary_exit: "暂离",
  existing_position: "已有持仓",
  watch: "观察",
  signal: "信号",
  next_trading_day: "下一交易日",

  // 流水线 / 停损状态（对齐 panfeng/stop/report.py 的既有译法）
  review_pending: "待复盘",
  candidate: "候选",
  setup_confirmed: "形态确认",
  normal: "正常",
  warning: "预警",
  suspected_breakdown: "疑似破位",
  false_break_reclaimed: "假破收复",
  confirmed_breakdown: "确认破位",
  disaster_stop: "灾难止损",
  data_insufficient: "数据不足",
  core_position: "核心持仓",
  trading_position: "交易持仓",
  prepare_reduce_trading: "准备减仓",
  position_stop_exit: "止损状态机清仓",
  position_stop_reduce: "止损状态机减仓",
  position_state_temporary_exit: "暂离观察减机动仓",
  profit_reduce: "高位走弱兑现减仓",
  profit_reduce_dynamic_lots: "动态手数兑现减仓",
  pressure_touched_close: "收盘触及压力位",
  profit_reduce_family_momentum: "动量/顶背离",
  profit_reduce_family_volume_price: "放量滞涨/顶部结构",
  profit_reduce_family_intraday: "分时/VWAP 失守",
  profit_reduce_family_risk_or_sector: "加速过热/逃逸/板块走弱",
  profit_reduce_core_only_untouched: "仅核心仓不自动兑现",
  position_add: "浮盈回踩加仓",
  position_add_observation_only: "加仓观察期仅计数",
  stop_state_forbids_add: "止损状态禁止加仓",
  add_pullback_evidence_missing: "缺回踩企稳证据",
  observation_zone_t: "观察区正 T",
  swing_t_inverse: "高位反 T",
  swing_t_observation_only: "波段 T 观察期仅计数",
  unfulfilled_buyback_commitment: "反 T 买回承诺未履约",
  probe: "探针时点价",
  probe_bar_missing: "探针缺席已作废",
  position_stop_state_suspected_breakdown: "疑似破位",
  position_stop_state_confirmed_breakdown: "确认破位",
  position_stop_state_disaster_stop: "灾难止损",
  mixed_role_strategy_position: "多组持仓交人工",
  temporary_exit_core_only_no_auto_reduce: "仅核心仓不自动减仓",
  exit_available: "可离场",
  blocked_no_action: "阻断不操作",
  structural_stop: "结构失效线",
  warning_price: "预警线",
  trailing_stop_raise: "移动止损上移",
  "trailing_stop_raise:ma20": "移动止损上移（MA20）",
  "trailing_stop_raise:ma60": "移动止损上移（MA60）",
  "trailing_stop_raise:structure": "移动止损上移（结构位）",

  // ML / 门状态
  sufficient_signal: "信号充足",
  insufficient_signal: "信号不足",
  auc_mean: "AUC 均值",
  feature_stability: "特征稳定性",
  top_quantile_lift: "头部分位提升",
  missing_baseline: "缺基线",
  missing_window_bars: "缺窗口 K 线",

  // 常用条件名与理由码
  core_setup_confirmed: "核心形态确认",
  core_setup_unconfirmed: "核心形态未确认",
  volume_confirm: "量能确认",
  ma10_turn_up: "MA10 拐头向上",
  stage_confirmed: "阶段确认",
  trend_breakout: "趋势突破",
  not_applicable: "不适用",
  intraday_confirmation_missing: "缺盘中确认",
  source_conflict: "数据源冲突",
  dual_source_confirmed: "双源确认",
  insufficient_history: "历史数据不足",
  non_positive_close: "收盘价非正",
  daily_source_blocked: "日线数据源阻断",
  no_budget_leg: "无预算腿",
  action_plan_blocked: "执行计划阻断",
  action_has_no_budget_leg: "动作缺预算腿",
  t_action_execution_legs_required: "T 动作需执行腿",
  t_action_insufficient_cash: "T 动作现金不足",
  t_legs_matched: "T 腿匹配",
  position_symbol_mismatch: "持仓标的不匹配",
  sellable_quantity_mismatch: "可卖数量不匹配",
  insufficient_sellable_quantity: "可卖数量不足",
  loss_without_fresh_setup: "无新形态却亏损",
  required_action_levels_missing: "缺动作价格位",
  confirmation_bias: "确认偏误",
  recency_bias: "近因偏差",
  fomo_risk: "追高风险",
  suspected: "疑似",
  price_extended_no_chase: "涨幅偏大禁追",
  sector_not_retreat: "板块未退潮",
  execution_plan_pending: "执行计划待确认",
  "point-in-time source observations and facts are available":
    "时点数据源与行情事实校验通过",
  "chasing an extended price has asymmetric downside":
    "价格已大幅偏离支撑位，此时追高盈亏比明显不利。",
  "recent acceleration is mean-reverting evidence, not continuation proof":
    "短期急涨更可能是脉冲透支，不等同于趋势延续的确认信号。",
  conflicting_evidence_present: "证据冲突",
  missing_core_evidence: "缺核心证据",
  unknown_no_rule_matched: "无匹配规则",
  invalid_trade_date: "无效交易日",
  non_numeric: "非数值",
  non_positive_size: "申报数量非正",
  overnight_open: "隔夜跳空",
  // 2026-11-13 收盘包扫描补全：预算 / 候选时效 / 价格与量能 / 板块同步
  budget_action_has_no_budget_leg: "预算动作缺预算腿",
  budget_action_plan_blocked: "预算执行计划被阻断",
  stop_distance_exceeds_limit: "止损距离超限",
  budget_stop_distance_exceeds_limit: "预算止损距离超限",
  position_state_holding_no_new_entry: "持仓中不重复开仓",
  candidate_not_today_actionable: "候选非今日可执行",
  confirm_required_setup_evidence: "需形态证据确认",
  acceleration_risk_suspected: "疑似加速风险",
  deceleration_confirmed: "减速确认",
  deceleration_evidence_missing: "缺减速证据",
  no_candidate: "无候选",
  price_above_reference: "价格高于参考位",
  price_below_reference: "价格低于参考位",
  price_testing_reference_held: "价格测试参考位未破",
  price_within_band: "价格在进场带内",
  volume_shrinking: "量能收缩",
  sector_intraday_probe_missing: "缺板块盘中探测",
  sector_retreat: "板块退潮",
  sector_overheated: "板块加速高潮",
  sector_strong_for_breakout: "突破需板块强势",
  sector_ready_for_range_pullback: "区间回踩需板块右侧或修复",
  sector_repair_watch_starter: "板块修复观察试仓",
  sector_repair_watch_third: "板块修复观察 1/3 试仓",
  sector_repair_watch: "板块修复观察",
  repairing: "修复观察",
  not_synchronized: "未同步",
  // 模拟盘撮合/账户状态
  reconciled: "已对账",
  price_above_entry_band: "价格高于进场带",
  max_positions_exceeded: "超过最大持仓数",
  plan_not_executable: "计划不可执行",

  // 2026-11-28 补全：setup_evaluator 的必需字段名 / 条件名。
  // 这些是 reason_codes 的后缀，缺了就会在界面上原样冒英文。
  intraday_vwap: "分时均价",
  last_above_intraday_vwap: "现价在分时均价上方",
  new_low_15m: "15 分钟新低",
  new_low_30m: "30 分钟新低",
  intraday_not_making_new_low: "盘中未创新低",
  reclaimed_vwap: "收复分时均价",
  sector_sync: "板块同步",
  market_tailwind: "市场顺风",
  volume_confirms: "放量确认",
  breakout_holds: "突破守住",
  volume_price_support: "量价支撑",
  failed_reclaim_vwap: "收复均价失败",
  failed_breakout: "突破失败",
  pullback_near_ma5: "靠近 MA5 回踩",
  pullback_holds_ma10: "回踩守住 MA10",
  ma60_slope_not_accelerating_down: "MA60 下行未加速",
  flat_or_budget_confirmed: "空仓或预算已确认",
  // T+1 开盘场景值（t1_plan / next_day_plan）
  high_open: "高开",
  flat_open: "平开",
  low_open: "低开",
  // 结构 / 量价描述（锚定 VWAP、量价形态、形态名）
  stage_low_reversal: "阶段低点反转",
  ma20_reclaim_shrink: "MA20 收复缩量",
  pullback_volume_ok: "回踩量能正常",
  pullback_volume_shrinking: "缩量回踩",
  reclaim_volume_ok: "收复量能正常",
  reclaim_volume_normal: "平量收复",
  reclaim_volume_heavy: "放量收复",
  reclaim_volume_light: "缩量收复",
  breakout: "突破起算",
  squeeze: "缩口挤压",
  expanding: "开口扩张",
  synchronized: "同步共振",
  above: "位于上方",
  below: "位于下方",
  inside: "位于区间内",
  testing: "测试中",
  broken: "已跌破",
  main: "主板",
  chinext: "创业板",
  star: "科创板",
  bse: "北交所",
  volume: "量能",
  stop_inside_a_limit_move: "止损位于单日跌停幅度内",
  t1_locked_blocks_same_day_stop: "T+1 锁仓阻断当日止损",
  limit_run_consumes_budget: "连续跌停将耗尽风险预算",
  dense_zone: "筹码密集区",
  ma5_ma20: "MA5/MA20",
  platform_prior_high: "平台前高",
  window_vwap: "窗口 VWAP",
  daily_history: "日线历史",
  // 对象类型 / 数据来源
  signal_evidence: "信号证据",
  strategy_candidate: "策略候选",
  signal_input: "信号输入",
  v2_risk_conflict_pipeline: "风险冲突管线",
  // 决策级流水阶段（transition_history 的 from/to）
  data_checked: "数据已校验",
  features_ready: "特征就绪",
  candidates_generated: "候选已生成",
  risk_covered: "风险已覆盖",
  portfolio_resolved: "组合已确定",
  plan_published: "计划已发布",
  review_pending_window: "评价窗口未结束",
  review_missing_report_artifact: "缺日报工件",
  review_missing_signal_artifact: "缺信号工件",
  review_missing_realized_bar: "缺实际 K 线",
  review_missing_probe_artifact: "缺探测工件",
  review_schema_mismatch: "结构不匹配",
  review_source_blocked: "数据源阻断",
  review_gap_above_entry: "跳空高于进场带",
  review_touched_entry: "触及进场带",
  review_never_reached_entry: "未触及进场带",
  review_hit_pressure: "触及压力位",
  review_broke_invalidation: "跌破失效位",
  review_closed_above_entry: "收盘高于进场带",
  review_closed_below_entry: "收盘低于进场带",
  review_no_follow_through: "无跟进",
  review_ranked_below_final_actions: "排名低于最终动作",
  review_actionable_cap: "可执行数上限",
  review_intraday_confirmation_missing: "缺盘中确认",
  review_ohlc_path_ambiguous: "K 线路径歧义",
  review_non_actionable_by_design: "设计上不可执行",

  // 技术指标：保留英文术语，只规范大小写（工件里是小写 key）
  ma5: "MA5",
  ma10: "MA10",
  ma20: "MA20",
  ma60: "MA60",
  macd: "MACD",
  vwap: "VWAP",
  atr: "ATR",
  rsi14: "RSI14",

  // 策略标识（strategies/definitions.py）
  ma5_pullback_right_side: "MA5 回踩右侧",
  trend_breakout_pullback: "趋势突破回踩",
  sector_prelaunch_starter: "板块启动前试仓",
  v2_trend_structure: "趋势结构",
  v2_setup_evaluator: "形态评估",

  // 事件日内族门进度（gate-status.json）
  forward_sample_accumulation: "前向样本积累",
  accumulating: "攒样中",
  sample_ready: "样本达标",
};

/** 对象键 / 表格列名 → 中文标签。未命中原样返回。 */
export const FIELD_LABELS: Record<string, string> = {
  trade_date: "交易日",
  generated_at: "生成时间",
  data_date: "数据日期",
  checked_at: "检查时间",
  last_success_at: "最近成功时间",
  review_date: "复盘日期",
  window_start: "窗口开始",
  window_end: "窗口结束",
  as_of: "数据截至",
  as_of_date: "数据截至",
  report_id: "报告 ID",
  candidate_id: "候选 ID",
  evidence_id: "证据 ID",
  gate_key: "闸门键",
  fact_key: "事实键",
  source: "来源",
  status: "状态",
  reason_codes: "理由码",
  reason: "原因",
  action_type: "动作",
  canonical_action: "标准动作",
  object_id: "对象 ID",
  entry_band: "进场带",
  pressure: "压力位",
  invalidation: "失效位",
  size: "数量",
  position_ratio: "仓位比例",
  trigger_price: "触发价",
  next_day_plan: "次日计划",
  no_chase: "不追高",
  order_side: "方向",
  classification: "分类",
  resolved_classification: "最终分类",
  candidate_classification: "时效分类",
  signal_stage: "信号阶段",
  structure_rule: "结构规则",
  structure_stage: "结构阶段",
  structure_transition: "结构迁移",
  sector_id: "板块",
  sector_stage: "板块阶段",
  market_regime: "市场环境",
  strategy_id: "策略",
  strategy_version: "策略版本",
  role: "角色",
  lifecycle_scope: "生命周期范围",
  overlay: "风险覆盖",
  action_before: "原动作",
  action_after: "现动作",
  action_strength: "动作强度",
  kind: "类型",
  confidence: "置信度",
  is_hard_constraint: "硬约束",
  total_quantity: "总数量",
  sellable_quantity: "可卖数量",
  locked_quantity: "锁定数量",
  budget_used: "已用预算",
  budget_total: "预算总额",
  risk_budget: "单笔风险预算",
  total_risk_budget: "总风险预算",
  used_risk_budget: "已用风险预算",
  peak_equity: "峰值权益",
  drawdown_pct: "回撤",
  total_equity: "总权益",
  starting_cash: "起始现金",
  snapshot_at: "快照时间",
  reconciliation_status: "对账状态",
  account_id: "账户",
  version: "版本",
  proposed_quantity: "申报数量",
  cash_delta: "现金变动",
  exposure_delta: "敞口变动",
  binding_cap: "约束上限",
  code: "代码",
  thscode: "代码",
  data_kind: "数据种类",
  adjustment: "复权",
  forward: "前复权",
  back: "后复权",
  symbol: "标的",
  name: "名称",
  time: "时间",
  type: "类型",
  gap_type: "缺口类型",
  session: "时段",
  decision_status: "决策状态",
  indicators: "指标",
  buy_day: "买入日",
  sell_earliest: "最早卖出日",
  note: "备注",
  trigger: "触发",
  wait: "等待",
  cancel: "取消",
  becomes_sellable: "次日可卖",
  key: "基线",
  start: "开始",
  end: "结束",
  label: "分段",
  tier: "分层",
  id: "编号",
  command: "命令",
  window: "窗口",
  paging: "分页",
  model_status: "模型状态",
  verdict: "判定",
  failed_gates: "未过门项",
  outcome: "结果",
  resolution: "处置",
  resolution_rule: "处置规则",
  winner: "胜出动作",
  reconfirm: "重新确认条件",
  warnings: "警告",
  evidence_refs: "证据引用",
  conditions: "条件",
  required: "必选",
  supporting: "辅助",
  veto: "否决规则",
};

/** 带前缀的组合码：condition_failed:xxx / priority:watch_only / stage:xxx 等。 */
const PREFIX_RULES: ReadonlyArray<readonly [RegExp, string]> = [
  [/^condition_passed:(.+)$/, "条件满足："],
  [/^condition_failed:(.+)$/, "条件未满足："],
  // required 条件拿不到证据时写 condition_unknown（setup_evaluator.py:283-284）：
  // 是"未取证"，不是"没通过"——必须和 failed 分开，否则会把数据缺口误读成否决。
  [/^condition_unknown:(.+)$/, "条件未取证："],
  [/^missing_required:(.+)$/, "缺少必需条件："],
  [/^priority:(.+)$/, "优先级："],
  [/^veto:(.+)$/, "已触发否决："],
  [/^stage:(.+)$/, "阶段："],
  [/^tier:(.+)$/, "分层："],
  [/^screen:(.+)$/, "筛选："],
];

/**
 * 内容寻址组合标识符的可读化规则。只拆解后端固定格式里**本身有真实语义**
 * 的段（代码、日期、动作、报告运行 id），不推断、不编造：
 *  - candidate_id：`SYMBOL:DATE:setup_status`；
 *  - 预算 / 风险处置 / 复盘钩子 id：`REPORT_ID:SYMBOL:budget` 等；
 *  - 证据引用：`fact:` / `probe:sha256:` / `raw:sha256:` / `source-history:` /
 *    `universe-manifest:`（sha256 指纹完整保留，审计可对照原始工件）；
 *  - 工件内 JSON 指针：`#/strategy_candidates/...`。
 * gate key（如 `v2-point-in-time-source:DATE:session`）刻意不在列 —— 证据
 * 标识符保持原样，是既有纪律。
 */
const ADJ_LABELS: Record<string, string> = {
  forward: "前复权",
  none: "不复权",
  back: "后复权",
};

const ID_RULES: ReadonlyArray<
  readonly [RegExp, (m: RegExpExecArray) => string]
> = [
  // candidate_id / object_id：000538.SZ:2026-11-13:watch_or_reject
  [
    /^([0-9]{6}\.(?:SZ|SH)):(\d{4}-\d{2}-\d{2}):([a-z0-9_]+)$/,
    (m) => `${m[1]} · ${m[2]} · ${labelOf(m[3])}`,
  ],
  // 预算决策 id：REPORT_ID:SYMBOL:budget
  [
    /^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z]+-[0-9TZ]+:([0-9]{6}\.(?:SZ|SH)):budget$/,
    (m) => `预算决策 · ${m[1]}`,
  ],
  // 风险处置计划 id：REPORT_ID:SYMBOL:risk-resolved
  [
    /^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z]+-[0-9TZ]+:([0-9]{6}\.(?:SZ|SH)):risk-resolved$/,
    (m) => `风险处置 · ${m[1]}`,
  ],
  // 复盘钩子 id：REPORT_ID:review
  [
    /^([0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z]+-[0-9TZ]+):review$/,
    (m) => `复盘钩子 · ${m[1]}`,
  ],
  // 事实证据：fact:SYMBOL:DATE 与 fact:SYMBOL:SOURCE:KIND:DATE:ADJ
  [
    /^fact:([0-9]{6}\.(?:SZ|SH)):(\d{4}-\d{2}-\d{2})$/,
    (m) => `事实证据 · ${m[1]} · ${m[2]}`,
  ],
  [
    /^fact:([0-9]{6}\.(?:SZ|SH|TI)):(\w+):([a-z_]+):(\d{4}-\d{2}-\d{2}):(\w+)$/,
    (m) =>
      `事实证据 · ${m[1]} · ${m[2]} · ${labelOf(m[3])} · ${m[4]} · ${ADJ_LABELS[m[5]] ?? m[5]}`,
  ],
  // fact_key：SYMBOL:SOURCE:KIND:DATE:ADJ（无 fact: 前缀的裸形状）
  [
    /^([0-9]{6}\.(?:SZ|SH|TI)):(\w+):([a-z_]+):(\d{4}-\d{2}-\d{2}):(\w+)$/,
    (m) =>
      `${m[1]} · ${m[2]} · ${labelOf(m[3])} · ${m[4]} · ${ADJ_LABELS[m[5]] ?? m[5]}`,
  ],
  // 内容指纹：sha256 完整保留，只译前缀
  [/^probe:sha256:(.+)$/, (m) => `探测证据 sha256:${m[1]}`],
  [/^raw:sha256:(.+)$/, (m) => `原始证据 sha256:${m[1]}`],
  [/^universe-manifest:sha256:(.+)$/, (m) => `股票池清单 sha256:${m[1]}`],
  // trailing_stop_raise:ma20 (trade_date=2026-12-28)
  [
    /^(trailing_stop_raise:[a-z0-9_]+)\s+\((.+)\)$/,
    (m) => `${labelOf(m[1])}（${m[2]}）`,
  ],
  // 数据源历史引用：source-history:CODE:SOURCE:TIME
  [
    /^source-history:([0-9A-Za-z.]+):(\w+):(.+)$/,
    (m) => `源历史 · ${m[1]} · ${m[2]} · ${formatDateTime(m[3])}`,
  ],
];

/** 枚举值 / 理由码 → 中文；未命中原样返回。 */
export function labelOf(value: string): string {
  if (!value) return value;
  const exact = VALUE_LABELS[value];
  if (exact) return exact;
  for (const [pattern, prefix] of PREFIX_RULES) {
    const matched = pattern.exec(value);
    if (matched) {
      // missing_required 会把多个字段名拼在同一个后缀里（逗号分隔，
      // setup_evaluator.py:286-288）；逐项翻译，否则整串原样冒英文。
      const tail = matched[1];
      const rendered = tail.includes(",")
        ? tail
            .split(",")
            .map((part) => labelOf(part.trim()))
            .join("、")
        : labelOf(tail);
      return `${prefix}${rendered}`;
    }
  }
  for (const [pattern, format] of ID_RULES) {
    const matched = pattern.exec(value);
    if (matched) return format(matched);
  }
  const kvMatched = /^([a-z0-9_]+)=([a-z0-9_]+)$/.exec(value);
  if (kvMatched) {
    const [, rawKey, rawVal] = kvMatched;
    if (VALUE_LABELS[rawKey] || VALUE_LABELS[rawVal]) {
      return `${labelOf(rawKey)}：${labelOf(rawVal)}`;
    }
  }
  return value;
}

/** 字段名 → 中文标签；未命中原样返回。 */
export function fieldLabel(key: string): string {
  return FIELD_LABELS[key] ?? key;
}

/**
 * 反查：已经是中文展示文本时还原成后端英文 key。
 * 用于「颜色 / 样式按原始枚举查表、文案按中文显示」的组件，避免上游
 * 统一展示层翻译过后颜色降级。无对应项时原样返回。
 */
export function keyOf(value: string): string {
  if (VALUE_LABELS[value]) return value;
  // 技术指标缩写（MA5 / MA10 / VWAP …）的 key 与 label 只差大小写，本身
  // 就是展示文本，不能反查成小写 key —— 否则颜色/样式表会查空。
  const matched = Object.entries(VALUE_LABELS).find(
    ([key, label]) =>
      label === value && label.toLowerCase() !== key.toLowerCase(),
  );
  return matched?.[0] ?? value;
}

/**
 * 阶段标签的简明中文说明（鼠标悬停 Tooltip 文案）。
 *
 * 只用交易者能直接理解的语言解释“系统为什么贴这个标签”，
 * 不暴露内部文件名、行号或开发变更日志，也不暗示买卖建议。
 */
export const STAGE_EXPLANATIONS: Record<string, string> = {
  // ── 大盘风险状态 ──
  risk_on:
    "风险偏好：整体环境偏暖，允许按规则寻找形态清晰的候选；仍须逐只核对盘中证据与止损位置。",
  risk_off:
    "风险规避：整体环境偏冷，系统收紧开仓条件，优先控制回撤和已有持仓风险。",
  neutral: "中性：多空力量均衡，没有明显的整体顺风或逆风，以观察和精选为主。",

  // ── 板块阶段 ──
  retreat:
    "退潮（均线口径）：板块收盘价低于 MA20（含 MA5 ≤ MA20 及相对强度为负的 MA20 下方反抽）。属于滞后指标：即使板块当天放量反弹，只要收盘还没回到 MA20 上方且未达到启动前条件，仍会显示退潮。",
  breakdown: "破位：跌破关键支撑位或失效位，原有上涨/震荡结构遭到破坏。",
  pre_launch:
    "启动前：短期均线 MA5 已上穿 MA20 且相对强度不弱，但收盘价尚未站稳 MA20，确定性弱于右侧确认。",
  right_side_confirmed:
    "右侧确认：收盘价与 MA5 均在 MA20 上方，且相对强度为正。该判据不看成交量和 MA60，有时可能是下跌途中的反弹修复，不一定等于主升浪。",
  acceleration_climax:
    "加速高潮：板块偏离 MA20 过大或 RSI14 进入高位过热区间。过热不代表立刻见顶，但此时追高的性价比明显下降。",
  rotation: "轮动：市场风格在板块间快速切换，没有单一主线持续领涨。",
  repair_watch:
    "修复观察：板块收盘价已站上 MA20，但相对强度或 MA5 尚未转强确认。允许贴线回踩形态以 1/3 风险预算试仓，拦截突破追涨与左侧反转。",
  unclassified:
    "未分类：当前信号未落入既定板块阶段分类，建议查看数据详情确认。",
  unavailable:
    "不可用：板块行情数据缺失或样本不足，系统按保守原则不做阶段判定。",

  // ── 市场均线状态 ──
  trend:
    "趋势（均线排列）：基准指数收盘价 > MA20 且 MA20 > MA60。描述中期均线结构，不是当天涨跌；收盘站上 MA20 但 MA20 仍在 MA60 下方时判为震荡。",
  range:
    "震荡（均线排列）：既不满足多头趋势也不满足弱势空头排列的中间状态，例如指数站上 MA20 但 MA20 仍在 MA60 下方。",
  weak: "弱势（均线排列）：基准指数收盘价 < MA20 且 MA20 < MA60。它描述均线排列，不是当日涨跌——大盘当天上涨时仍可能显示弱势。",
  mixed:
    "基准分叉：沪指、深指、创业板或科创等不同基准指数处于不同状态，属于正常的市场分化现象，并非数据故障。",
  conflict:
    "冲突：同一基准指数出现了彼此矛盾的状态判定，需要进一步核对原始数据。",

  // ── 个股结构阶段 ──
  trend_extension:
    "趋势延伸：MA5 > MA20 > MA60 多头排列，收盘价在 MA5 上方且三线同步向上。",
  trend_pullback:
    "趋势内回踩：均线多头排列且三线向上，股价回落到 MA20 与 MA5 之间进行蓄势整理。",
  trend_reclaim:
    "趋势收复：股价从下方重新站回短期均线，但 MA60 仍走平或略向下。",
  prelaunch_turn:
    "启动前转向：短期均线开始拐头向上，但股价仍位于 MA20 / MA60 下方。",
  compression_turn: "压缩转向：均线高度收敛后出现向上拐点，MA60 下行斜率趋缓。",
  base_building:
    "底部构筑：股价守住走平的 MA20 附近反复震荡，但长期均线尚未走平。",
  downtrend: "下降趋势：MA5 / MA20 / MA60 呈现空头排列且三线同步向下。",
  unknown: "未分类：当前未命中任何已知结构规则，系统保持保守处理。",

  // ── 入场形态分类 ──
  reversal_starter:
    "反转试仓：针对底部转向或启动前标的的小仓位观察与试错检查。",
  ma_pullback_confirm: "MA 回踩确认：多头趋势回踩均线支撑后的企稳入场检查。",
  ma20_support_reclaim:
    "MA20 支撑收复：底部构筑阶段重新站稳 MA20 后的入场检查。",
  trend_reclaim_vwap:
    "趋势收复 VWAP：趋势收复阶段结合分时均价站稳情况的入场检查。",
  breakout_follow: "突破跟随：趋势延伸阶段对突破有效性及量能的确认检查。",
  watch_or_reject:
    "观察或剔除：处于下跌或破位阶段的默认出口，暂不评估主动买入条件。",
  temporary_exit_watch: "临时离场观察：触发阶段性避险减仓后进入观察跟踪状态。",

  // ── 候选结论 ──
  watch_only: "仅观察：尚未满足全部进场条件，今天不生成可执行买入动作。",
  confirmed_entry: "确认进场：核心形态与必选条件已通过，可进入执行计划评估。",
  starter_only: "仅试仓：只允许极小仓位试探，不等同于完整建仓。",
};

/**
 * 字段与指标的简明中文说明（鼠标悬停 Tooltip 文案）。
 *
 * 保持专业口径准确，去掉内部代码路径、行号与开发备注。
 */
export const FIELD_EXPLANATIONS: Record<string, string> = {
  // ── 市场与板块 ──
  market_state:
    "市场状态：基于大盘中期均线排列（收盘 / MA20 / MA60）的三档分类，反映趋势环境而非当天涨跌。",
  market_regime:
    "市场环境：趋势 = 收盘 > MA20 > MA60；弱势 = 收盘 < MA20 < MA60；其余为震荡。",
  market_benchmark:
    "判定大盘状态时所参考的对应指数（创业板指 / 科创50 / 深证成指 / 上证指数）。",
  by_benchmark:
    "各主要基准指数各自所处的状态。不同指数出现分化属于正常现象，仅同指数自相矛盾时才报冲突。",
  sector_state:
    "板块状态：反映各所属板块的均线阶段；建议结合当日涨跌幅和量比一起判断是否正在反攻修复。",
  sector_stage:
    "板块阶段：只依据收盘价、MA5、MA20 和相对强度计算，相比当日盘面涨跌会有一定滞后。",
  sector_day_change_pct:
    "板块当日涨跌幅（%）：配合滞后的阶段标签一起看，可以识别「前期退潮、今天开始反攻」的情况。",
  sector_volume_ratio_5:
    "板块量比：当日成交量 ÷ 近 5 日均量。大于 1 为放量，小于 1 为缩量。",
  sector_above_ma5:
    "板块指数收盘价是否站上 MA5 短期均线，用于观察短期修复进度。",
  sector_distance_ma5_pct:
    "板块收盘价偏离 MA5 的百分比；正值表示在均线上方，负值表示在均线下方。",
  sector_sync_status:
    "板块同步状态：个股与所属板块方向是否一致。若显示「未判定」，通常是因为没抓到盘中探针数据，不等于不同步。",
  sync_evidence:
    "板块同步校验所需盘中数据的获取完整度（可用 / 部分可用 / 不可用）。",

  // ── 结构、形态与条件 ──
  structure_stage:
    "个股结构阶段：只看个股自身均线排列与斜率，与所属板块强弱互不影响。",
  structure_rule: "命中的具体结构分类规则。",
  structure_transition: "结构阶段从上一状态切换到当前状态的记录。",
  setup_type: "形态类型：决定该标的走哪一套入场条件检查标准。",
  setup_evaluation:
    "形态评估结果：同时展示该形态声明的规则清单以及每条条件的实际检查结果。",
  required:
    "必选条件清单：这是规则要求具备的条件列表，具体是否通过请看上方每条条件的状态。",
  supporting: "辅助条件清单：属于加分项，不单独否决候选。",
  veto: "否决规则清单（声明）：列出该形态下一旦触发就会拦截进场的规则，不代表已经触发；真正触发的会列在「已触发否决」中。",
  conditions:
    "条件检查明细：状态分为「通过 / 失败 / 未取证 / 缺失」，其中「未取证」代表缺乏数据，不等同于条件失败。",
  classification: "该候选的最终分类结论（如仅观察 / 确认进场）。",
  reason_codes:
    "判定理由码：条件未满足代表实际未通过；条件未取证（condition_unknown）代表缺少输入数据，不能直接当成否定结论；已触发否决代表命中拦截规则。",

  // ── 盘中探针相关 ──
  intraday_vwap:
    "分时均价（当日 VWAP）：需双源盘中探针校验一致才落值；未取到时标记为 unknown，不猜数值。",
  last_above_intraday_vwap:
    "现价是否在分时均价上方：探针缺失时会标记为 unknown，不能读成「在均价下方」。",
  new_low_15m:
    "近 15 分钟是否创出盘中新低：探针缺失时标记为 unknown，不能读成「没有新低」。",
  new_low_30m:
    "近 30 分钟是否创出盘中新低：探针缺失时标记为 unknown，不能读成「没有新低」。",
  intraday_not_making_new_low:
    "盘中未创新低：需同时取得 15 分钟与 30 分钟探针结果才能判定；数据缺失时显示未取证。",
  reclaimed_vwap:
    "收复分时均价：需要现价在分时均价上方的探针结果。数据缺失时显示未取证，不能读成「没有站上」。",
  sector_sync:
    "板块同步：个股与板块指数方向一致。若探针数据缺失，会显示未取证而非不同步。",
  market_tailwind:
    "市场顺风：对应基准指数处于顺风趋势环境。在震荡或弱势市场下，依赖顺风的形态可能无法通过。",

  // ── 价格与风控 ──
  current_price: "现价：决策生成时刻采集到的价格快照，盘中轮次为盘中价。",
  entry_band:
    "进场带：允许考虑进场的合理价格区间，现价落入区间内才符合位置要求。",
  trigger_price: "触发价：股价有效突破或站上该价位时才满足触发条件。",
  pressure: "压力位：上方主要阻力参考位置（如平台前高）。",
  invalidation:
    "失效位：跌破即代表买入逻辑失效的风控参考线，系统按买入价到失效位的距离反推可买股数。",
  invalidation_price: "失效位：跌破即代表买入逻辑失效的风控参考线。",
  chase_forbidden_above: "禁追上限：高于该价位禁止追高，以控制入场盈亏比。",
  atr: "ATR（平均真实波幅）：衡量近期日均波动金额，用于参考止损宽度。",
  atr_pct: "ATR 占股价百分比：例如 2% 表示日均价格波动约占股价的 2%。",
  risk_overlay:
    "风险覆盖：风控层对原动作进行的降级或拦截提示；仅硬否决为强制拦截。",
  overlay: "风险覆盖类别：如背离预警、高量滞涨或加速风险等。",
  hard_veto: "硬否决：为「是」时表示强制一票否决；为「否」时仅作为降级或提示。",
  action_before:
    "风险层处理前的原始动作；若与处理后不同，说明动作已被风控降级。",
  action_after: "风险层处理后的最终动作。",
  top_structure: "顶部结构：K 线是否出现明显的顶部反转形态。",
  high_volume_stalling: "高量滞涨：成交量显著放大但股价滞涨，需警惕派发风险。",
  bearish_divergence: "顶背离：股价创出新高但动量指标未能同步新高。",
  divergence_grade: "背离级别：预警级仅作提示，不等同于趋势确认见顶。",
  acceleration_risk: "加速风险：短期上涨斜率过快；疑似状态不等同于已经见顶。",
  no_chase: "禁追：标记本次决策不允许追高买入。",
  missed_low_risk_entry:
    "错失低风险入场：记录历史上曾出现低风险买点但未参与，用于复盘归因。",

  // ── 账户与资金 ──
  cash_available: "可用现金：当前可用于开仓或加仓的资金余额。",
  cash_reserved: "冻结现金：已预留或被挂单占用的资金，暂不参与新交易。",
  risk_budget:
    "单笔风险预算（元）：单笔交易允许承担的最大亏损上限（按权益比例计算）。系统按「买入价到失效位的距离」反推可买股数，这是亏损上限而非仓位上限。",
  total_risk_budget:
    "总风险预算（元）：全部在场持仓合计允许承担的总风险上限，独立于单笔风险预算。",
  used_risk_budget:
    "已用风险预算（元）：当前所有持仓按「成本价到当前有效结构止损（含上移后的止损线）」的距离合计；止损上移后占用随之减少。",
  peak_equity:
    "峰值权益：模拟盘结算以来记录的最高总权益（只升不降），用于计算当前回撤幅度。",
  drawdown_pct: "回撤：当前总权益相对于历史峰值权益下降的百分比。",
  sellable_quantity:
    "可卖数量：受 A 股 T+1 规则限制，当日买入的股份次日才可卖出。",
  locked_quantity: "锁定数量：当日新买入、需等到下一交易日才能卖出的股份。",
  budget_decisions:
    "预算裁定清单：若理由为「动作缺预算腿」，表示该动作本身无需动用资金，并非资金不足。",
  total_equity: "总权益：账户总资产 = 可用现金 + 冻结现金 + 持仓最新市值。",
  starting_cash: "起始现金：账户初始投入本金。",
  snapshot_at: "快照时间：该条账户数据落盘的时间。",
  reconciliation_status:
    "对账状态：账户账本与成交明细核对后的结果（已对账或存在差异）。",

  // ── 数据质量与研究指标 ──
  source_gates:
    "数据门：校验每类行情数据是否完整可靠。仅当状态为「可用」时才允许作为动作依据；冲突、过期或单源都会保守拦截。",
  data_integrity:
    "数据完整性：全部核心数据门通过时才为「就绪」，否则不出可执行动作。",
  evidence: "证据条目：支撑结论的底层数据记录，不同类型证据的置信度权重不同。",
  confidence:
    "置信度：衡量该条证据的可信度；0 表示该条目不直接提供方向判别力。",
  is_hard_constraint: "硬约束：为「是」表示不可跳过或妥协的条件。",
  observations:
    "时点事实：记录每根 K 线或报价的采集来源与复权方式，用于审计溯源。",
  reconciliation: "对账结果：核验模拟盘账本资金与逐笔成交记录是否完全一致。",
  consistent: "一致标记：账本与成交核对是否完全吻合。",
  strategy_candidates:
    "策略候选：当前冻结决策包中纳入评估并完成条件打标的标的列表。",
  executable_actions:
    "可执行动作：通过全部数据门、形态确认及风控校验后，真正允许执行的动作条数。",
  conflict_gates:
    "冲突数据门：不同数据源对同一标的给出明显不一致行情而被拦截的数据门数量。",
  source_health: "数据源健康度：近期检查状态正常的数据源标的占总检查数的比例。",
  paper_round: "最近模拟盘撮合：最近一次落盘的模拟盘交易轮次及账本对账结果。",
  mfe_mean: "MFE（最大有利波动均值）：信号出现后观察窗口内平均最高浮盈幅度。",
  mae_mean: "MAE（最大不利波动均值）：信号出现后观察窗口内平均最大浮亏幅度。",
  win_rate_pct: "胜率：已完结样本中取得正收益的比例。",
  wrong_exit_fraction: "错误退出率：触发止损离场后股价反而重新走强的比例。",
  sold_too_early_fraction: "过早卖出率：离场后观察期内错失明显后续涨幅的比例。",
  profit_factor: "盈亏比：总盈利金额除以总亏损金额，大于 1 表示总体正期望。",
  auc_mean:
    "AUC 均值：衡量模型对正负样本排序区分能力的指标，0.5 相当于随机猜测，越高越好。",
  top_quantile_lift:
    "头部分位提升：模型打分最高分组相对整体基准的超额收益提升。",
  gap_days: "缺口日：应交易但缺失完整结算快照、无法计算日盈亏的交易日数量。",
};

/** 常见数据门键 → 简明中文名称（原 gate key 仍保留供审计对照）。 */
const GATE_TITLES: Record<string, string> = {
  intraday: "盘中行情数据门",
  daily_history: "日线历史数据门",
  daily: "日线行情数据门",
  sector_intraday: "板块盘中数据门",
  sector_daily: "板块日线数据门",
  fundamentals: "基本面数据门",
  quote: "实时快照数据门",
};

export function gateDisplayName(gateKey: string): string | null {
  if (!gateKey) return null;
  if (GATE_TITLES[gateKey]) return GATE_TITLES[gateKey];
  if (gateKey.startsWith("v2-point-in-time-source:")) {
    return "时点行情综合校验门";
  }
  return null;
}

/** 运行轮次类型 → 简明中文标题（原英文标识可并行展示）。 */
const RUN_KIND_LABELS: Record<string, string> = {
  preopen: "盘前决策",
  intraday: "盘中决策",
  close: "收盘决策",
  paper_round: "模拟盘撮合",
  pool_rotation: "候选池重评",
  review: "复盘扫描",
};

export function runKindLabel(kind: string): string {
  return RUN_KIND_LABELS[kind] ?? labelOf(kind);
}

/** 把 `!= sector_retreat` 这类程序表达式转成自然中文。 */
export function humanizeRequirement(requirement: string): string {
  const trimmed = requirement.trim();
  const notEqual = /^!=\s*(.+)$/.exec(trimmed);
  if (notEqual) {
    return `需不触发「${labelOf(notEqual[1].trim())}」`;
  }
  const equal = /^==\s*(.+)$/.exec(trimmed);
  if (equal) {
    return `需满足「${labelOf(equal[1].trim())}」`;
  }
  return labelOf(trimmed);
}

/** 阶段值 → 中文说明；未命中的 stage 返回 undefined。 */
export function stageExplanation(stage: string): string | undefined {
  return STAGE_EXPLANATIONS[stage];
}

/** 字段 key → 中文说明；未命中的 key 返回 undefined。 */
export function fieldExplanation(key: string): string | undefined {
  return FIELD_EXPLANATIONS[key];
}

// 881 板块代码 → 名称，取自 sector_memberships.sector_name。
// 未命中时保留原代码，不猜名称。
const SECTOR_NAMES: Record<string, string> = {
  "881105.TI": "煤炭开采加工",
  "881133.TI": "饮料制造",
  "881141.TI": "中药",
  "881148.TI": "港口航运",
  "881155.TI": "银行",
  "881162.TI": "通信服务",
  "881166.TI": "军工装备",
  "881273.TI": "白酒",
};

export function sectorLabel(code: unknown): string {
  if (typeof code !== "string" || !code.trim()) return "—";
  return SECTOR_NAMES[code] ?? code;
}

const SOURCE_PROVIDERS: Record<string, string> = {
  hithink: "同花顺",
  tencent: "腾讯行情",
  akshare: "AkShare",
  tushare: "Tushare",
};

const SOURCE_ADJ_LABELS: Record<string, string> = {
  forward: "前复权",
  backward: "后复权",
  back: "后复权",
  none: "不复权",
};

/** 单个数据源标识（如 `hithink` / `tencent`）→ 中文名。 */
export function sourceProviderLabel(source: string): string {
  const trimmed = source.trim();
  if (!trimmed) return "—";
  return SOURCE_PROVIDERS[trimmed] ?? labelOf(trimmed);
}

/** 把 `hithink:hithink-finance:forward` 这类数据源标识转成可读中文。 */
export function sourceIdentityLabel(identity: string): string {
  const trimmed = identity.trim();
  if (!trimmed) return "";
  const parts = trimmed.split(":");
  if (parts.length >= 2) {
    const provider = SOURCE_PROVIDERS[parts[0]] ?? parts[0];
    const adjRaw = parts[parts.length - 1];
    const adj = SOURCE_ADJ_LABELS[adjRaw];
    if (adj) return `${provider}（${adj}）`;
  }
  return labelOf(trimmed);
}

const ML_MODEL_STATUS_LABELS: Record<string, string> = {
  "enabled but insufficient signal: research-only": "观察期 · 信号不足",
  "enabled: sufficient signal": "观察期 · 信号达标",
  disabled: "已停用",
};

/** ML 观察模式模型状态英文串 → 简明中文标签。 */
export function mlModelStatusLabel(status: string): string {
  const trimmed = status.trim();
  if (!trimmed) return "—";
  return ML_MODEL_STATUS_LABELS[trimmed] ?? labelOf(trimmed);
}
