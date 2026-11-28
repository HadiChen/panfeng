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
  exit_available: "可离场",
  blocked_no_action: "阻断不操作",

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
  used_risk_budget: "已用风险预算",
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
  veto: "否决项",
};

/** 带前缀的组合码：condition_failed:xxx / priority:watch_only / stage:xxx 等。 */
const PREFIX_RULES: ReadonlyArray<readonly [RegExp, string]> = [
  [/^condition_passed:(.+)$/, "条件满足："],
  [/^condition_failed:(.+)$/, "条件未满足："],
  [/^missing_required:(.+)$/, "缺少必需条件："],
  [/^priority:(.+)$/, "优先级："],
  [/^veto:(.+)$/, "否决项："],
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
    if (matched) return `${prefix}${labelOf(matched[1])}`;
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
  retreat:
    "退潮：收盘价在 20 日线下方且 5 日线 ≤ 20 日线（或新结构判据下的破位 / 下降趋势 / 底部构筑）。短期弱势，风险偏好下降，列入退潮板块池。",
  breakdown:
    "破位：价格跌破关键支撑或失效位，板块结构转弱，原先的做多逻辑被破坏。",
  pre_launch:
    "启动前：5 日线已在 20 日线上方、近 20 日相对强度 ≥ 0，但收盘价尚未站上 20 日线。处于转强酝酿期，列入领先板块池但确定性弱于右侧确认。",
  right_side_confirmed:
    "右侧确认：收盘价站上 20 日线、5 日线在 20 日线上方、近 20 日相对强度 > 0。仅表示短期技术形态转好、进入领先板块池 —— 不等于主升浪已确立：不看 MA60、不验证量能、相对强度门槛极低（>0 即可），可能是下跌途中的一次反弹修复。",
  acceleration_climax:
    "加速高潮：短期涨幅过大（较 20 日线偏离 ≥ 10%）或 RSI14 ≥ 80，板块处于过热阶段，追高风险大。",
  rotation: "轮动：市场风格切换，资金在板块间流动，没有单一主线持续主导。",
  repair_watch: "修复观察：板块经历下跌后尝试修复，形态尚未确认，列入观察。",
  unclassified:
    "未分类：无任何板块阶段信号落入此桶（内部兜底，正常不应出现）。",
  unavailable: "不可用：板块数据缺失或不足，无法判定阶段（fail-closed 兜底）。",
  trend: "趋势：市场整体处于有方向运行的趋势状态。",
  range: "震荡：市场区间波动，无明显方向。",
  weak: "弱势：市场整体偏弱，风险偏好下降。",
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
  risk_budget:
    "单笔风险预算（元）：账户允许某一笔交易最多亏损的金额上限。系统按「买入价到失效位的距离」反推可买股数——可买手数 = floor(单笔风险预算 ÷ 每股最大亏损 ÷ 每手股数)。亏到这个上限就必须停。当前模拟账户设为 2000 元。",
  used_risk_budget:
    "已用风险预算（元）：已下单 / 持仓所承担的风险敞口。剩余可动用风险 = 单笔风险预算 − 已用风险预算。",
  total_equity: "总权益：账户总资产 = 可用现金 + 持仓市值。",
  cash_available: "可用现金：当前可用来下单的现金余额。",
  cash_reserved: "冻结现金：预留、不参与交易的现金（如应对风险的最低留存）。",
  starting_cash: "起始现金：账户初始投入的本金。",
  snapshot_at: "快照时间：该账户状态快照的采集时间。",
  reconciliation_status:
    "对账状态：账户账本与交易记录核对的结果（已对账 / 异常）。",
};

/** 阶段值 → 中文说明；未命中的 stage 返回 undefined。 */
export function stageExplanation(stage: string): string | undefined {
  return STAGE_EXPLANATIONS[stage];
}

/** 字段 key → 中文说明；未命中的 key 返回 undefined。 */
export function fieldExplanation(key: string): string | undefined {
  return FIELD_EXPLANATIONS[key];
}
