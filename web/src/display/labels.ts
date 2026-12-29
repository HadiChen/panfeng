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
  conflicting_evidence_present: "证据冲突",
  missing_core_evidence: "缺核心证据",
  unknown_no_rule_matched: "无匹配规则",
  invalid_trade_date: "无效交易日",
  non_numeric: "非数值",
  non_positive_size: "申报数量非正",
  overnight_open: "隔夜跳空",
  // 2026-11-13 收盘包扫描补全：预算 / 候选时效 / 价格与量能 / 板块同步
  budget_action_has_no_budget_leg: "预算动作缺预算腿",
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
  reclaim_volume_ok: "收复量能正常",
  reclaim_volume_normal: "平量收复",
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
 * 阶段标签的中文说明（鼠标悬停 Tooltip 文案）。
 *
 * 文案对齐判定口径（`panfeng/regime/sector_stage.py` 的 `classify_sector_stage`、
 * `panfeng/regime/structure.py`）：只描述「系统为何贴这个标签」，不夸大、不暗示
 * 买卖建议。未命中的 stage 返回 undefined，调用方据此决定不显示 Tooltip。
 */
export const STAGE_EXPLANATIONS: Record<string, string> = {
  // ── 板块层（判据：panfeng/regime/sector_stage.py:34-42，只看 close/ma5/ma20/RS(+RSI14)）──
  retreat:
    "退潮（均线口径）：收盘价 < MA20 且 MA5 ≤ MA20，或无任何规则命中时的兜底（sector_stage.py:36,42）。⚠️ 滞后指标：板块当天放量上涨、只要收盘仍在 MA20 下方就仍判退潮；它说的是「还没修复到均线上方」，不是「今天在跌」。",
  breakdown:
    "破位：跌破失效位 / 关键支撑，或结构被破坏（regime/structure.py 结构规则顺位 1）。",
  pre_launch:
    "启动前：MA5 > MA20 且相对强度 ≥ 0（且收盘价尚未站上 MA20），sector_stage.py:40。确定性弱于右侧确认。",
  right_side_confirmed:
    "右侧确认：收盘价 > MA20 且 MA5 > MA20 且相对强度 > 0（sector_stage.py:38）。⚠️ 不看成交量、不看 MA60、相对强度门槛只是 >0；可能是下跌途中的反弹修复，不等于主升浪。",
  acceleration_climax:
    "加速高潮：较 MA20 偏离 ≥ 10% 或 RSI14 ≥ 80（sector_stage.py:34）。最先判定、优先级最高。过热 ≠ 见顶，只是追进去性价比差。",
  rotation: "轮动：市场风格切换，资金在板块间流动，没有单一主线持续主导。",
  repair_watch: "修复观察：板块经历下跌后尝试修复，形态尚未确认，列入观察。",
  unclassified:
    "未分类：无任何板块阶段信号落入此桶（内部兜底，正常不应出现）。",
  unavailable:
    "不可用：板块数据缺失或不足，无法判定阶段（sector_stage.py:12-24 fail-closed 兜底）。",

  // ── 市场层（判据：panfeng/regime/market_regime.py:20-24、automation/v2_decision.py:138-190）──
  trend:
    "趋势（均线排列）：收盘价 > MA20 且 MA20 > MA60（market_regime.py:20-24）。⚠️ 不是涨跌判断；另外「收盘 > MA20 但 MA20 < MA60」会落到震荡而不是趋势。",
  range:
    "震荡（均线排列）：不满足趋势也不满足弱势的中间档（market_regime.py:20-24），例如收盘 > MA20 但 MA20 < MA60。",
  weak: "弱势（均线排列）：收盘价 < MA20 且 MA20 < MA60（market_regime.py:20-24）。指数当天上涨仍可能是弱势 —— 它描述均线排列，不是当日涨跌。",
  mixed:
    "基准分叉：同一决策包内不同基准（沪指/深指/创业板/科创）给出不同状态，v2_decision.py:138-190 汇总为 mixed 并给出 by_benchmark。属正常世界状态，不是数据故障。",
  conflict:
    "冲突：同一基准出现多个不同 regime，才报 conflict（v2_decision.py:138-190）；与跨基准的 mixed 不同。",

  // ── 个股结构层（判据：panfeng/regime/structure.py:102-155，先命中先返回，与板块无关）──
  trend_extension:
    "趋势延伸：MA5 > MA20 > MA60 且收盘 > MA5、三线斜率全向上（structure.py）。",
  trend_pullback:
    "趋势内回踩：MA5 > MA20 > MA60、MA20 < 收盘 ≤ MA5、三线斜率全向上（structure.py，2026-11-11 补的规则空洞）。",
  trend_reclaim:
    "趋势收复：价格从下方上穿均线，但 MA60 仍走平 / 向下（structure.py）。",
  prelaunch_turn:
    "启动前转向：短期均线转角向上，价格仍在 MA20 / MA60 下方（structure.py）。",
  compression_turn:
    "压缩转向：均线收敛后再度转向，MA60 斜率减速（structure.py）。",
  base_building:
    "底部构筑：价格守住走平的 MA20，但长均线仍向下（structure.py）。",
  downtrend: "下降趋势：MA5/MA20/MA60 空头排列、三线向下（structure.py）。",
  unknown:
    "未分类（个股结构）：没有规则命中；正常不应出现，出现即规则缺口（structure.py 兜底）。",

  // ── 形态层（判据：panfeng/strategies/setup_evaluator.py:173-189 SETUP_STRUCTURE_MAP）──
  reversal_starter:
    "反转试仓：压缩 / 启动前转向对应的入场检查（setup_evaluator.py SETUP_SPECS）。",
  ma_pullback_confirm:
    "MA 回踩确认：多头回踩的入场检查；trend_pullback 于 2026-11-11 路由到此（setup_evaluator.py:173-189）。",
  ma20_support_reclaim:
    "MA20 支撑收复：底部构筑对应的入场检查（setup_evaluator.py SETUP_STRUCTURE_MAP）。",
  trend_reclaim_vwap:
    "趋势收复 VWAP：趋势收复对应的入场检查（setup_evaluator.py SETUP_STRUCTURE_MAP）。",
  breakout_follow:
    "突破跟随：趋势延伸对应的入场检查（setup_evaluator.py SETUP_STRUCTURE_MAP）。",
  watch_or_reject:
    "观察或剔除：下跌 / 破位的默认出口；必选与辅助条件皆空，只保留两条否决规则（setup_evaluator.py:164-166）。",
  temporary_exit_watch:
    "临时离场观察：临时离场后的观察出口（setup_evaluator.py）。",

  // ── 结论层 ──
  watch_only: "仅观察：未达到进场确认，今天不产生可执行动作（候选最终分类）。",
  confirmed_entry:
    "确认进场：核心形态条件通过、可进入执行计划（候选最终分类）。",
  starter_only: "仅试仓：只允许小仓试探，不等同于完整建仓。",
};

/**
 * 账户字段的中文说明（鼠标悬停 Tooltip 文案）。
 *
 * 口径对齐 `panfeng/portfolio/account.py`、`execution/orders.py`、`automation/v2_pipeline.py`
 * 里对 `risk_budget` 的定义与用法：`risk_budget` 是「单笔最大可承受亏损额（元）」，
 * 系统按「价格到失效位的距离」反推单笔可买股数
 * （可买手数 = floor(risk_budget ÷ 每股最大亏损 ÷ 每手股数)）；
 * `used_risk_budget` 是已承担的风险敞口，剩余可动用 = risk_budget − used_risk_budget。
 */
export const FIELD_EXPLANATIONS: Record<string, string> = {
  // ── A 市场层 ──
  market_state:
    "市场状态：大盘中期均线排列的三档分类（regime/market_regime.py:20-24），不是当日涨跌判断。当前工件只有 status + trade_date，无收盘价 / MA20 / MA60，因此只能复核标签、不能复核数字。",
  market_regime:
    "市场环境：同 market_state。trend = 收盘 > MA20 且 MA20 > MA60；weak = 收盘 < MA20 且 MA20 < MA60；其余 range（market_regime.py:20-24）。",
  market_benchmark:
    "判定市场状态所用的基准指数（automation/signal_input.py 的 market_benchmark_for()）：创业板→399006.SZ、科创→000688.SH、深市→399001.SZ、其余→000001.SH。同一决策包内不同票可能挂不同基准。",
  by_benchmark:
    "各基准各自的市场状态（automation/v2_decision.py:138-190）。沪指 weak + 创业板 range 是正常世界状态；只有同基准出现多个 regime 才报 conflict。",

  // ── B 板块层 ──
  sector_state:
    "板块状态：{板块代码: 阶段词} 的字典。阶段词只描述均线排列，不含当日涨幅 / 量能；要看修复进度需配合 sector_day_change_pct 等量（automation/v2_decision.py 的 _aggregate_sector_state）。",
  sector_stage:
    "板块阶段：见悬停说明。只看 close / MA5 / MA20 / 相对强度(+RSI14)（regime/sector_stage.py:34-42），滞后于当日涨跌。",
  sector_day_change_pct:
    "板块当日涨跌幅（%）：板块指数相对上一交易日收盘的变化。与 retreat 并排看才能识别「跌了很久、今天反攻」（signal_input.py 的 _sector_strength_observation，2026-11-28 新增观测字段，不参与任何 gate）。",
  sector_volume_ratio_5:
    "板块量比：今日成交量 ÷ 近 5 日均量。>1 放量、<1 缩量；反攻要带量才算数。观测字段，不单独否决。",
  sector_above_ma5:
    "板块是否站上 MA5：短期均线修复进度，配合 retreat 一起读。观测字段，不参与 gate。",
  sector_distance_ma5_pct:
    "板块现价距 MA5 的百分比偏离；正值在均线上方。观测字段，不参与 gate。",
  sector_sync_status:
    "板块同步状态：个股与板块方向是否一致（evaluate_sector_sync）。unknown = 没抓到探针的证据缺口，不是「不同步」；两种含义已于 2026-11-28 拆开到 sync_evidence.status。",
  sync_evidence:
    "板块同步取证可得性（v2_decision.py 的 _aggregate_sector_state）：available / partial / unavailable。partial 会列出具体缺哪个板块的探针代码。",

  // ── C 个股结构层 ──
  structure_stage:
    "个股结构阶段：回答「这只票自己长什么样」，与板块无关（regime/structure.py:102-155，先命中先返回）。所以「结构 trend_pullback（还行）+ 板块 retreat（不行）」不是矛盾，是漏斗的两层。",
  structure_rule: "命中的具体结构规则名（见 structure.py 判定顺位）。",
  structure_transition:
    "结构迁移：上一阶段 → 当前阶段，按 transition_history 顺序记录。",

  // ── D 形态与结论层 ──
  setup_type:
    "形态类型：走哪套入场条件检查，由结构路由而来（strategies/setup_evaluator.py:173-189 的 SETUP_STRUCTURE_MAP，唯一真源）。",
  setup_evaluation:
    "形态评估结果：包含必选 / 辅助 / 否决规则清单，以及每条条件的实际状态。规则清单 ≠ 已触发事件。",
  required:
    "必选条件清单：必须具备的条件名。这是声明清单，不是执行结果；实际通过 / 失败看 conditions[].state。",
  supporting:
    "辅助条件清单：加分项、不单独否决。同一条件在不同形态里 required 不同（如 volume_confirms 在 MA_PULLBACK_CONFIRM 是辅助、在 BREAKOUT_FOLLOW 是必选）。",
  veto: "否决规则清单（触发即拦）：这是声明的规则清单，不代表已触发。只有 features[field] is True 才写入 reason_codes 的 veto:*（setup_evaluator.py:289-291）。",
  conditions:
    "条件明细：每条条件的实际状态，state ∈ passed / failed / unknown / missing，required 标必选 / 可选，reason_code 形如 condition_failed:<name> 或 condition_unknown:<name>。",
  classification:
    "最终分类：watch_only / confirmed_entry 等。resolved_classification 与 classification 实测恒等，界面不并列显示（P4 字段只出现一次）。",
  reason_codes:
    "判定理由码：condition_failed:* = 条件确实没过（正常结果）；condition_unknown:* = 条件的输入证据缺失、无法判定（setup_evaluator.py:283-284，不是否决）；missing_required:* = 必选字段没取到值（setup_evaluator.py:286-288）；veto:* = 否决规则已触发。",

  // 分时探针字段：fail-closed 时整组为字符串 "unknown"
  // （signal_input.py:2509-2517），下面四字段与两条未知条件因此同时出现。
  intraday_vwap:
    "分时均价（当日 VWAP）：双源盘中探针都抓到且差异 ≤0.15% 才落值；抓不到就填 unknown（signal_input.py:2509-2517、2547-2555），此时形态评估按缺必需字段处理。",
  last_above_intraday_vwap:
    "现价是否在分时均价上方：双源盘中探针必须都给出同一个布尔值；unknown = 没抓到探针，不是「在均价下方」（signal_input.py:2556-2564）。",
  new_low_15m:
    "15 分钟新低：近 15 分钟是否创出低点。unknown = 分时探针没抓到（signal_input.py:2557、2563），不能当成「没有新低」。",
  new_low_30m:
    "30 分钟新低：近 30 分钟是否创出低点。unknown = 分时探针没抓到（signal_input.py:2558、2563），不能当成「没有新低」。",
  intraday_not_making_new_low:
    "条件「盘中未创新低」：仅当 15m 与 30m 新低两个值都取到时才能判定（setup_evaluator.py:731-737）。两者皆 unknown → 条件状态 unknown，不是失败、也不是通过。",
  reclaimed_vwap:
    "条件「收复分时均价」：需要现价在分时均价上方的布尔值（setup_evaluator.py:738-742、914-917）。探针缺失时该布尔为 unknown → 条件未取证，不能读成「没站上」。",
  sector_sync:
    "板块同步：个股与板块指数、以及至少一只核心股方向一致才为 true（evaluate_sector_sync）。unknown = 探针没抓到，不是「不同步」。",
  market_tailwind:
    "市场顺风：基准指数的市场方向为 tailwind（market_benchmark_for 按板块分派基准）。weak / range 下这条必选条件会 failed；MA_PULLBACK_CONFIRM 不检查它。",

  // ── E 价位层 ──
  current_price: "现价：决策生成时的价格快照，盘中轮是盘中价，不是收盘价。",
  entry_band:
    "进场带：允许进场的价格区间（low ~ high）。现价落在带内才算位置合适。",
  trigger_price:
    "触发价：越过这条才激活入场，常等于 MA5 或平台位（setup_evaluation.trigger_price）。",
  pressure: "压力位：上方阻力，来自 platform_prior_high 等。",
  invalidation:
    "失效位（与 invalidation_price 同义，界面只显示一次）：跌破即逻辑失效。它是风控基准——按「买入价到失效位的距离」反推单笔可买股数。",
  invalidation_price: "失效位：同 invalidation，恒等字段，见其说明。",
  chase_forbidden_above:
    "禁追线：高于此价不许追，防追高；超延展时的小仓试错同样受此限。",
  atr: "ATR：平均真实波幅（金额）。",
  atr_pct: "ATR 占价比：2% ≈ 日均波动 2 元/百元。止损宽度要与此匹配。",

  // ── F 风险层 ──
  risk_overlay:
    "风险覆盖：风险层给动作打的补丁（risk_overlay.overlay）。hard_veto=true 才是一票否决；overlay 值如 divergence_warning 只是告警。",
  overlay: "风险覆盖类型：见 risk_overlay。",
  hard_veto:
    "硬否决标记：为 true 才是真正的一票否决；false 时上方列的规则只是告警。",
  action_before:
    "风险层处理前的动作。与 action_after 不同 = 风险层降级了动作，这个变化比结论本身重要。",
  action_after: "风险层处理后的动作。见 action_before。",
  top_structure: "顶部结构：是否出现顶部形态（布尔）。",
  high_volume_stalling:
    "高量滞涨：放量却不涨（布尔），量能来自 volume_ma5 对比。",
  bearish_divergence: "顶背离：价格创新高但指标未创新高（布尔）。",
  divergence_grade: "背离级别：early_warning 是预警级，不是确认。",
  acceleration_risk: "加速风险：涨速过快。suspected = 疑似，不等于成立。",
  no_chase: "禁追：本次不许追价（布尔）。",
  missed_low_risk_entry:
    "错失低风险入场：曾经有过好位置没进，用于复盘归因，不是批评。",

  // ── G 资金层 ──
  cash_available:
    "可用现金：当前可用来下单的现金余额（模拟账户实测 100,000）。",
  cash_reserved: "冻结现金：预留、不参与交易的现金（模拟账户实测 10,000）。",
  risk_budget:
    "单笔风险预算（元）：账户允许某一笔交易最多亏损的上限，结算时按最新权益 × 1% 重定。系统按「买入价到失效位的距离」反推可买股数。这不是仓位上限，是亏损上限。",
  total_risk_budget:
    "总风险预算（元）：所有在场持仓合计风险敞口的上限（权益 × 3%），独立于单笔风险预算；结算时随权益重定。",
  used_risk_budget:
    "已用风险预算（元）：全部持仓按成本到止损距离合计承担的风险敞口；剩余 = 总风险预算 − 已用风险预算。",
  peak_equity:
    "峰值权益：结算滚动记录的权益高点（只升不降）；当前权益自峰值回撤 10% 会触发可选的回撤熔断。",
  drawdown_pct: "回撤：当前总权益相对峰值权益的下降百分比。",
  sellable_quantity:
    "可卖数量：A 股 T+1，当日买入不可卖。sellable=0 时做 T 无意义。",
  locked_quantity: "锁定数量：当日买入、次日才能卖的持仓。",
  budget_decisions:
    "预算裁定清单：status=rejected 且 reason_codes=[action_has_no_budget_leg] 表示「本次动作本来就没有资金腿」，不是资金不够。",
  total_equity: "总权益：账户总资产 = 可用现金 + 持仓市值。",
  starting_cash: "起始现金：账户初始投入的本金。",
  snapshot_at: "快照时间：该账户状态快照的采集时间。",
  reconciliation_status:
    "对账状态：账户账本与交易记录核对的结果（已对账 / 异常）。",

  // ── H 数据质量层 ──
  source_gates:
    "数据门：每类数据源能不能用。status=available 才放行；conflict = 多源打架；其余一律阻断（fail-closed）。",
  data_integrity: "完整性状态：ready 才出可执行结论；其余不出。",
  evidence:
    "证据条目：每条结论背后的证据。confidence 实测有 0.0 的（结构类），不是所有证据等权。",
  confidence: "置信度：这条证据的可信程度，0.0 表示该证据不提供判别力。",
  is_hard_constraint: "硬约束标记：为 true 表示这条证据不可协商。",
  observations: "时点事实：每根 bar 的来源链，工程审计口径，不上主界面。",
  reconciliation:
    "对账：paper 账本与账本对得上（consistent=true）；不一致要人看。",
  consistent: "一致标记：对账结果是否一致。",
};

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
