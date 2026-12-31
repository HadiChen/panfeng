# v2.0 剩余硬活批次进度对照（批次 0 / 32–42）

> **目的**：临时对照文档，跟踪 TODO.md 中"真没做的硬活"（P0-2 剩项、P0-6 策略条件、P3 整章）
> 的完成进度。正式实施时每批仍按惯例先写独立批次文档（含文件清单），本文档只做进度对照与完成确认。
> **立项**：老大拍板，2026-10-18。
>
> **拍板记录（2026-10-18）**：
> 1. 批次顺序认可：0 → 32 → 33 → 34 → 35 → 36 → 37–41 → 42；
> 2. P3-1 扩展策略族**五族全做**；**候选池提前**至策略族之前（批次 36）；
> 3. 本文档作为进度对照，大家据此确认完成情况。

---

## 一、总览

| 批次 | 内容 | 对应原始条目 | 状态 |
|---|---|---|---|
| 60 | 数据地基补齐（基本面 PIT 回补）+ 大盘择时仓位总闸 | 12-16 策略研究结论 | 🔶 进行中（2026-12-16；代码/测试/regime 闸完成，3650 passed；PIT 历史回补后台长任务约 13h 仍在跑，回补完成后才能出因子验证结论。批次文档 `29-batch-60-data-foundation-and-regime-gate.md`） |
| 0 | 工作区收口：提交未完成的 paper execution 加固 | —（git 工作区） | ✅ 已完成（2026-10-18：加固由并行 review 提交 `b827b88`，191 paper 测试全绿；walk-forward 证据 `877c608`；本 tracker `6d0c57b`） |
| 32 | P0-2 DTO 单点化 / v1 单向适配器 | TODO:98 | ✅ 已完成（2026-10-18，详见下文批次 32 节） |
| 33 | P0-6 策略条件补齐（33a/33b/33c） | TODO:213, 220, 222–224 | ✅ 已完成（2026-10-18，详见下文批次 33 节） |
| 33d | 批次 4 真实正例（**时间门**，不占代码批次） | TODO:238 | ⏳ 等真实形态 |
| 34 | P3-2 运行运维和监控（34a–34d） | TODO:751–772 | ✅ 已完成（2026-10-18，`08-batch-34-ops-monitoring.md`；:767 连续交易日、:768、:771 合格日真实运行随下一交易日补档） |
| 35 | P3-3 只读产品输出 UI（35a–35d） | TODO:778–801 | ✅ 已完成（2026-10-18，`09-batch-35-readonly-ui.md`；主入口 1012KB→10.6KB，echarts 独立按需块，e2e 桌面+移动 20/20） |
| 36 | 候选池构建（v2.1 提前接入，Step 2–8） | `docs/v2.1/candidate-pool-construction.md` | ✅ Step 2–6 完成（Step 7 划出、Step 8 ⏳ 时间门；证据 `evidence/batch-36-candidate-pool-2026-10-18/`） |
| 37 | P3-1a 横截面因子策略族 | TODO:730–731 | ✅ 已完成（2026-10-18，`11-batch-37-cross-section-factors.md`；质量/成长/估值 data-gated 缺口显式，21 只真实截面+OOS IC 冒烟） |
| 38 | P3-1b 行业轮动与指数增强 | TODO:732–733 | ✅ 已完成（2026-10-18，`12-batch-38-sector-rotation.md`；ETF/指数回测引擎扩展划出，覆盖缺口工件级披露） |
| 39 | P3-1c 均值回归与反转 | TODO:734–735 | ✅ 已完成（2026-10-18，`13-batch-39-mean-reversion.md`；REVERSAL_STARTER 加三条件，回测策略 candidate + 4 段 walk-forward 证据） |
| 40 | P3-1d 事件、竞价和日内策略 | TODO:736–737 | ✅ 已完成（2026-10-18，`14-batch-40-event-intraday.md`；竞价 data-gated 缺口显式，95 事件计划 + 分钟级独立验证真实冒烟，重放逐字节一致） |
| 41 | P3-1e 机器学习策略族 | TODO:738–739 | ✅ 已完成（2026-10-18，`15-batch-41-machine-learning.md`；真实数据 **未启用**（波动率特征 PSI 0.59 卡 feature_stability 门），保持 candidate 不进决策链） |
| 42 | P3-4 系统级独立复审和最终验收 | TODO:807–820 | ✅ 已完成（2026-10-18，`16-batch-42-final-review.md`；诚实结论：**不宣称 v2 Full Ready**，P2/P3 八项未完成显式标记） |
| 43 | v2 代码级残余三项收口（执行计划三字段 / 观察区物化 / 状态变化对比） | TODO:425–426、:448 | ✅ 已完成（2026-10-19，`17-batch-43-v2-residuals.md`；仓位比例分母拍板 = 总权益（成本口径显式标注）、加仓条件投影 SETUP_SPECS、成交限制纯报告接线；观察区判据 `low <= ma` 零阈值、no_auto_buy 恒真；状态变化清单同源两侧只呈现。真实离线重放验证） |
| 44 | 数据债①：分钟双源一致性实证（offset 诊断/时段密度/噪声带宽分层） | 批次 40 遗留 1 | ✅ 已完成（2026-10-19，`18-batch-44-minute-alignment.md`；**实证关闭**：无系统性位移（每日 best_offset=0，off=0 一致率 0.93–0.95），差异 = tick 级快照取值噪声（真异常率 0.085%，全部 ≤46bps），非"对齐"可修复项） |
| 45 | 数据债②：行业指数扩充 13→320（全量 sector-memberships 反查 + 320 指数日线回填） | 批次 36 Step 2 遗留 + 数据债清单 | ✅ 已完成（2026-10-19，`19-batch-45-sector-index-expansion.md`；**0 行根因查实**：批次 36 冒烟用临时 root + `--max-indices 2`，生产库从未反查。本批 `sector_memberships` 0→10282（320 指数，digest ed7aa9cb…）；320 指数日线 2022-01-04 起经 `tools/fetch_sector_indices.py` 派生 watchlist 复用 fetch_hithink 全套 provenance 机器回填；configs/watchlist.yaml 未动） |
| 46 | 探针新低判定基线改两源共同窗口低点（方案 C，双源 conflict 深层根因） | 2026-10-19 on-demand 300418 分析 | 📝 **提案已落文档，未拍板未开工**（`20-batch-46-probe-newlow-baseline-proposal.md`；病 1"极值噪声连坐"已由方案 A 消费字段驱动 gate 落地，病 2"新低基线不一致"是真分歧待本批治理） |

**依赖链**：0 → 32 → 33 → 34 → 35 → 36 → 37 → 38 → 39 → 40 → 41 → 42 → 43 → 44 → 45
（串行推进；36 依赖 34 的"收盘后冻结工件"约束落地；42 必须最后；43 是 42 后的
残余收口，随 review pass 更正 P2-3 误报后立项；44 收数据债第一项；
45 收数据债第二项并补上批次 36 只冒烟未落生产的反查缺口。46 为独立提案，
不阻塞任何批次，拍板后排期。）

---

## 二、各批次范围与验收

### 批次 0：工作区收口 ✅（2026-10-18）

- [x] 未提交改动由并行独立 review 完成审查并提交（`b827b88`：8 个真实缺陷修复——同日批次滚动预留、T+1 按交易日重述、tradability 加载失败降级告警、多源日线按 ingested_at 定价等）
- [x] paper 全量测试 191 条全绿 + 改动文件 ruff 干净
- [x] walk-forward 2026-10-16 证据入库（`877c608`）、本 tracker 入库（`6d0c57b`）

### 批次 32：P0-2 DTO 单点化 ✅（2026-10-18）

- [x] 词表单点化：contracts 新增 `Side`/`Session`/`MarketRegime` + 方向子集三常量；role/horizon 词表收编（`POSITION_LOT_ROLES` canonical 长形式 + 归一化别名表成为唯一来源）；11 个模块的字面量重抄全部改为 contracts 派生（snapshot/duckdb_store/heartbeat/v2_pipeline/time_context/signal_input/source_status/backtesting×2/rules/review）
- [x] 解析面公开化：9 个 coercer 公开别名导出，compat/decision_bundle/market_context 不再 import 私有名
- [x] 显式适配：`portfolio/ledger.lot_to_position_lot()` 单向适配器（contracts docstring 预留项）
- [x] 刻意保留（有记录）：v1 `SignalCandidate`、`SourceGateVerdict`、`CandidateTransition`/`StateTransition`、`PaperOrder` 双同名（改名随批次 35）
- [x] 守卫 `tests/test_contract_vocabularies.py` 17 条；30+ 文件 ruff/mypy 干净；全量 pytest 2978 条通过
- [x] TODO:98 已勾
- **划出项（后续批次）**：risk/overlay 与 v2_pipeline 候选 dict 的 typed 化、v2_decision 对 rows 的键级投影 typed 化、`invalidation/invalidation_price` 双键收敛——属决策链大工程，独立排批

### 批次 33：P0-6 策略条件补齐 ✅（2026-10-18）

**33a `reversal_starter` 辅助条件补齐**（TODO:213）
- [x] `macd_improve_or_divergence` 辅助：柱体 >0 或较前日放大（`macd_histogram_prev` 已由 signal_input 摊平）或 `bullish_divergence`；required=False
- [x] `sector_repair_or_leader` 辅助：以 `sector_sync` 读取（其 synchronized 判定已含"至少一个验证过的核心股探针"语义；更细粒度已声明不编造）
- [x] 辅助缺失不否决、强辅助不拯救必需门（双向测试钉住）

**33b `trend_reclaim_vwap` 必需条件补齐**（TODO:220）
- [x] 新增 `ma10_slope_pct_5d` 事实（structure_features slopes + signal_input 两条投影）+ `ma10_turn_up` 必需
- [x] `price_at_ma60` 扩展"站上或回踩确认"（close ≥ MA60×0.98）
- [x] `vwap_near_anchor` 必需：锚定 VWAP 与 MA60 偏差 ≤3%，缺失 unknown→watch
- [x] "板块+核心股同步"由 sector_sync 必需承担（生产者语义已核）

**33c `breakout_follow` 整组**（TODO:222–224）
- [x] 必需五项核验已在生产语义（tailwind/sector_sync/vwap/breakout_holds/volume_confirms）
- [x] 辅助：`relative_strength_positive`（声明代理）、`shallow_pullback_after_breakout`（≤6%）、`not_overextended`（既有）
- [x] 否决显式化：`veto:failed_breakout`（放量滞涨跌回突破位）、`veto:sector_retreat`、`veto:risk_veto`
- [x] 小仓试错：`_size_candidate` 对 breakout_follow 风险仓除 2（`breakout_follow_half`）

- [x] 守卫：test_setup_evaluator.py +7 条、test_p0_6_batch2.py +1 条、夹具更新 2 处（fail-closed 生效的证据：缺新必需证据的旧行从 signal 降为 watch）
- [x] TODO:213/220/222/223/224 已勾；全量 pytest 2985 通过；ruff/mypy 干净
- 33d 批次 4 真实正例仍为时间门（等真实形态），不随本批关闭

**33d 批次 4 真实正例**（TODO:238）⏳ 时间门
- [ ] 等待真实成立的 setup（ma_pullback_confirm / ma20_support_reclaim / trend_reclaim_vwap / breakout_follow 任一），用完整收盘工件验证并保存 `executable=false` 不变量
- 归入持续运行观察，由批次 34 运维护航，不占代码批次。

### 批次 34：P3-2 运行运维和监控 ✅（2026-10-18）

批次文档：`08-batch-34-ops-monitoring.md`；证据：`evidence/batch-34-ops-2026-10-18/report.md`。
侦察确认已实现（本批复核后勾选）：数据任务主源先于补充源（heartbeat 编排 + raw_cache）、
冻结输入（open_snapshot_store + 无联网报告）、唯一 ID/输入摘要/工件不可覆盖。

**34a 工件纪律**
- [x] 数据任务先主源后补充源，失败保留错误和原始包（:751）
- [x] 日报/扫描读冻结输入，报告阶段不临时联网（:752）
- [x] 报告唯一 ID + 输入摘要，工件不可覆盖（:753）
- [x] 所有工件含公共头（:761）—— `artifact_header.py` build/validate + daily 报告嵌入 + `--run-id`

**34b 监控指标持久化**
- [x] 指标序列落库（:754）—— `operations_metrics` 表（migration 017），21 项：source 成功率/
  延迟(逐层)/日期偏差/来源冲突/候选数/可执行数/策略信号频率/状态抖动/互斥冲突/T+1 错误/
  错过/误报/待复核；缺席源显式 `source_absent` 不造零。真实样本：2026-10-16 收集 21 条。
- [ ] 连续真实交易日发现状态抖动/互斥动作/T+1 错误/漏报等（:767）⏳ 时间门（随真实轮累积）

**34c `panfeng-oos` 自动任务**
- [x] 交易日闸门 + ≥2026-09-09 + 完整收盘 + 无既有批次；2026-09-08 冻结基线永不计入（:756）
- [x] 固定 MA5 预注册绑定/冻结清单/`trend,range`/前复权/000001.SH/原成本；禁按结果改参（:757）
  —— 绑定固化为 `configs/oos_runner.yaml`（预注册工件）
- [x] 无合格日只记跳过原因（幂等 skip 记录），不创建 forward-append 工件（:758）
- [x] 不改写受保护历史/不 git/不连券商（:759）—— 运行前后递归 SHA 清单核验
- [x] 专项测试 + 全量 pytest + Ruff + mypy + py_compile + JSON 解析（:768 的代码侧流程；
      pre-commit/git 检查随批次提交流程执行）
- [x] 受保护历史证据目录递归 SHA 清单重算逐字未变（:769）
- [x] 无合格日真实运行验收（:770）—— 2026-10-18 周日真实运行：明确跳过、零新增目录、
  零历史变化、零 git 写
- [ ] 合格完整收盘日真实运行验收（:771）⏳ 随下一交易日（2026-10-19）automation 真实触发补档
- [x] 每个完整收盘交易日独立批次；不完整跳过记录（:755）
- [x] 同日期重跑逐字幂等（:772）—— 重放比对，差异即 immutable conflict（15 条测试钉住）

**34d 写入锁与并发**
- [x] 写入锁记录持有者/开始时间/数据库/目标任务；失败后释放（:760）—— `target_task` 落地
- [x] DuckDB 并发写入确定性串行或拒绝，失败后锁可恢复（:765）—— 陈旧锁安全接管（死亡 pid、
  同主机限定），6 条测试钉住

测试：新增 37 条（header 8 / lock 6 / metrics 8 / oos runner 15）；test_daily_report 根契约
登记 `artifact_header`。

### 批次 35：P3-3 只读产品输出（UI 不得替代业务验收）✅（2026-10-18）

批次文档：`09-batch-35-readonly-ui.md`。侦察确认已实现：v2 投影层 fail-closed 工件校验
（research_only/offline/必需段/sidecar 摘要/路径约束）、强类型模型、digest 逐字一致测试、
DecisionPage 全板块展示（账户/预算/可卖锁定/三场景/冲突/生命周期）、路由级 lazy。

**35a API 层**
- [x] FastAPI/React 只读 v2 不可变工件，不重算/排序/升级（:778）
- [x] 只绑本机回环（:779）—— config 强制 + 测试
- [x] 仅 GET 查询路由，写方法明确拒绝（:780）—— 新增 `/api/v2` 命名空间 9 条路由，
  POST/PUT/PATCH/DELETE → 405 `v2_read_only`，零写入副作用
- [x] 请求处理器只读冻结工件，不触发刷新/同步/扫描/重算/网络（:781）—— writer lease /
  HithinkClient 注入守卫测试
- [x] 仓储层路径限制 + 拒绝穿越/符号链接/缺失/摘要不匹配/篡改（:782）—— 新增符号链接逃逸、
  sidecar 篡改、标志篡改对抗测试
- [x] 只接受 research_only/offline/规范有效工件，fail-closed（:783）
- [x] v1 兼容保留；v2 独立强类型模型（:784）—— v1/v2 同工件响应逐字一致测试
- [x] API 自动化测试（:794–797）；既有 v1 合同测试继续通过

**35b 前端页面**
- [x] 全板块展示（:787/:788）—— 侦察确认既有，状态词表由 DecisionStatusTag/SourceGateBadge 承担
- [x] UI 无券商连接/下单/撤单/账户写入入口（:789）—— client.ts 源码级 GET-only 守卫测试
- [x] 桌面+移动真实浏览器验证（:800）—— playwright 双 project 20/20

**35c ECharts 时序契约**
- [x] 持久化 v2 时序契约 + 成交量/缺口表达（:785）—— 契约已含 volume/缺口；
  ECharts 只消费契约（EChartsTimeSeries 组件），connectNulls:false 断线不插值，
  缺口 markLine + 表格双渲染逐字一致，动作 markPoint（:798）
- [x] 前后端 schema 同源（:793）—— openapi 重导出（9 条 v2 路径）+ api:types 校验

**35d 包体优化**
- [x] 依赖级分包 + 量化记录（:786/:799）—— main.js 1,012,165→10,593 B、main.css
  418,754→26,052 B；vendor-semi 559,610 JS + 392,787 CSS、vendor-react 261,128、
  vendor-echarts 566,630（仅时序页按需加载，不在入口图）；tsc/biome/rstest(57)/
  rspack build/playwright(20) 全链复跑

### 批次 36：候选池构建（v2.1 提前）✅（Step 7 划出 / Step 8 ⏳）

权威设计：`docs/v2.1/candidate-pool-construction.md`（Step 1 离线回放验证已于 2026-10-15 完成，证据 `evidence/candidate-pool-replay-2026-10/report.md`）。证据：`evidence/batch-36-candidate-pool-2026-10-18/report.md`（含真实 catalog/constituents/全链 sector-map 冒烟 + 幂等重放）。对接 `paper-trading-landing-plan.md` PT-0 模式 2。

- [x] Step 2 行业映射：`index catalog`（实测 320 条）+ `index constituents` 反查落库（migration `018_sector_memberships.sql`），闭合 P2-5 残余
- [x] Step 3 L0/L1 工具与测试：离线测试钉住分页（total 漂移/**短页**/重复/overshoot）、失败降级、不完整分页
- [x] Step 4 L2 板块归属：复用现有 sector 语义，未新建排序器（强弱排序留给 regime/sector_stage 既有函数）
- [x] Step 5 L3 结构准入接线：复用 `structure.py` + `build_structure_feature_snapshot`，特征改读冻结 `daily_bars`（比运行时拉 history 更 point-in-time 安全，证据文档偏差记录 #2）
- [x] Step 6 工件契约与不可变性测试：逐字节幂等、内容冲突拒绝、blocked 传播、observation-only 对抗测试（动作字段注入即拒绝）、换手率/量比/市值 grep 级断言
- [ ] Step 7 开关接入：⏳ 划出（进 pre_scan 必须改 `v2_pipeline.py`/`signal_input.py`，设计文档明令本批不触碰；在 pre_scan 消费批次一并接线）
- [ ] Step 8 真实样本验收：⏳ 时间门（连续 ≥3 个真实交易日，与人工 watchlist 对比记录差异）
- [x] 验收门（本批可测部分）：同输入逐字节一致含 digest；不指向 `configs/watchlist.yaml`（独立 root/工件）；universe manifest digest 进池工件绑定 point-in-time；收盘后冻结工件（文件工件，次日可消费）
- [ ] 完成后勾 `paper-trading-landing-plan.md` PT-0 模式 2（待 Step 7 接线后）

### 批次 37：P3-1a 横截面因子策略族 ✅

TODO:730–731。证据：`evidence/batch-37-factor-rank-2026-10-18/report.md`。

- [x] 动量、波动率、流动性（绝对成交额口径）、相对强弱四因子排名 + lead/mid/lag 分层（并列平均名次、中位数分档、不加权合成单一分数）；输出排名/分层，不直接生成账户动作
- [x] 质量/成长/估值 **data-gated 显式缺口**（库内无基本面/估值数据源，代理即伪造；`data_gated_factors` 落工件留痕）
- [x] 因子拥挤（截面分布 p10/p50/p90+极值占比）、行业暴露（tier 内行业分布，经批次 36 sector_map，缺失=unavailable）、风格切换（IC 按基准 regime 分解）、换手成本（tier 迁移率+费率注记）、样本外失效（IC 70/30 切分 in/OOS 对比+衰减标记）五项全部落工件
- [x] 工件 observation-only 对抗测试 + 逐字节幂等 + 冲突拒绝；换手率/量比/市值 grep 级零出现
- [x] registry：`cross_section_factor_rank` candidate（永不 eligible），P0-4 门禁 33 项回归全过
- [x] 真实冒烟：21 只（daily_bars forward 口径）2026-10-16 截面 + OOS IC（诚实结论：小样本四因子均 decayed，排名只作观察层不做 alpha）

### 批次 38：P3-1b 行业轮动与指数增强 ✅（回测引擎扩展划出）

TODO:732–733。证据：`evidence/batch-38-sector-strength-2026-10-18/report.md`。

- [x] 行业/主题强弱排序：在库 13 指数（9 行业 .TI + 4 宽基）跑 sector_stage + relative_strength + 5d/20d 收益（复用 `classify_sector_stage` 与 signal_input 同款口径，不新建排序器）；ETF 研究注记（在库 7 只 RS 排名 + data_gap 声明）
- [x] 防单一龙头假主线：涨停梯队集中度（≥2 板占比/最高连板，真实 `continue_day_cnt`）+ 板块 Top1 占比（注入 sector_memberships 归属，缺席 unavailable）；行业相关性 20d pearson 矩阵；高潮追逐（acceleration_climax → chase_risk flag）；宏观确认（基准 retreat → risk_off）
- [x] 覆盖缺口显式披露（13 在库 vs 320 目录 + ETF 一篮子缺口，工件 `coverage.note`/`data_gap`）；回测引擎不可交易 ETF/指数 → 轮动回测划出
- [x] 工件 observation-only + 逐字节幂等 + 冲突拒绝；换手率/量比/市值 grep 级零出现
- [x] 真实冒烟：2026-10-16 全 12 指数 rank（全部 retreat 与市场实况一致）、基准 risk_off、95 家涨停梯队 11 连板、重放幂等

### 批次 39：P3-1c 均值回归与反转 ✅（模拟交易工件随 PT 链持续攒）

TODO:734–735。证据：`evidence/batch-39-mean-reversion-2026-10-18/report.md`。

- [x] `stop_decline_evidence` required 条件（收盘站回 MA5 或 20 日收盘低点不再下移且价格在其上；**触线不算**，close==MA5 不成立）、`rsi_bottom_turn` supporting（前值<35 且回升；缺 RSI=unknown 不 fail-open）、`persistent_new_lows` veto（低点仍下移 + 昨收在其下 → 不接刀，与失效位破位互补）
- [x] REVERSAL_STARTER 保持 active；红灯先行（贴线 reject / 缺前值 watch / veto 三态各有测试钉死）；板块弱势 veto（sector_retreat）不弱化；spec required 增 ma5
- [x] `backtesting/strategies/mean_reversion_repair.py` + BACKTEST_STRATEGIES 注册 + registry candidate 定义；真实 walk-forward（4 段 OOS、16 笔、回撤全 <3.4%）：**诚实结论 = 16 笔样本不足以宣称 alpha，保持 candidate 不晋 active**（板块条件在生产 spec 侧，回测 feed 无板块数据不伪造）

### 批次 40：P3-1d 事件、竞价和日内策略 ✅（2026-10-18）

TODO:736–737。证据：`evidence/batch-40-event-intraday-2026-10-18/report.md`。

- [x] 决策时点纪律 fail-closed：事件行 ingested_at > generated_at → `future_event_row` 拒绝；`panfeng/screening/event_intraday.py` 三件套（execution_window/intraday_conditions/fill_plan），价格带上限 = 涨停价不追，untradable 走 refuse_untradable；registry `event_intraday_plan` candidate 永不 eligible
- [x] 独立验证（`panfeng/screening/intraday_validation.py`，TODO:737）：完整性（240 口径/午休/缺口）、双源一致（tencent open/high/low 全 NULL 实锤，字段级可比 bar 数披露，745 close 不一致集中早盘 = 时间戳语义错位，披露不静默取边）、成交假设分钟级重测（akshare 训练日 p50=0.82bps/p90=7.29bps）、滑点带（p50=20.14bps/p90=50bps）、T+1 独立检查器；holdout 时间切分（train 10-12~15 / holdout 10-16），5 日样本不宣称显著
- [x] 数据门控与覆盖现实（不伪造）：竞价 = `auction_data_gap` 落工件；涨停池 ∩ 分钟标的 = 空 → 95/95 事件 `minute_validation: unavailable`；daily_bars 不覆盖全市场涨停标的 → reference_missing 显式状态
- [x] 真实冒烟 2026-10-16：95 事件零拒绝 + 双工件重放逐字节一致；`tests/test_event_intraday.py` 10 + `tests/test_intraday_validation.py` 8，红灯先行

### 批次 41：P3-1e 机器学习策略族 ✅（2026-10-18）

TODO:738–739。真正结论 = **未启用**（fail-closed），model 保持 candidate。
证据：`evidence/batch-41-ml-2026-10-18/report.md`。

- [x] 启用门槛四道（`panfeng/ml/readiness.py`）：特征稳定性 PSI + 缺失率 / 标签清晰度（正例率 34.2%、对齐违规 0）/ 时间切分（walk-forward 3 折 + purge 5 + embargo 1）/ 样本量（每折 train ≥2264、正例 ≥627）。真实结果：样本与标签与切分全过，**卡 feature_stability**（`vol_20d` PSI 0.589、`atr_pct_20` PSI 0.588）→ ready=false → 不启用（诊断层剔除两特征后二次判定 ready=true，明确标注"不构成启用依据"）
- [x] TODO:739 四类检查（`panfeng/ml/validation.py`）：未来函数（前缀黑名单 + 标签实现日对齐，真实零违规、注入必被点名）、过拟合（in/OOS gap + 标签置换对照，确定性轮转保证可重放）、特征漂移（自实现 PSI）、风格变化（regime 分解，不可算记 unavailable）、极端输出（概率裁剪 [0.01,0.99] + 极端占比）
- [x] 不引依赖：自实现 L2 逻辑回归（numpy 向量化，标准化只取训练折）；不绕约束：工件只含 probability/rank/risk_estimate + `constraint_boundaries` 四约束全 downstream，动作字段注入即拒；registry `ml_probability_rank` candidate 永不 eligible
- [x] `tests/test_ml_readiness.py` 13 项红灯先行（含健康平稳面板过闸正对照、趋势漂移不过闸反对照）

### 批次 50：P3-1e 机器学习遗留项收口 ✅（2026-10-22）

TODO:738–739 遗留项。结论 = **漂移门已解决，但真实信号不足 → 仍 research-only**。
证据：`evidence/batch-50-ml-rank-2026-10-22/report.md`。

- [x] 波动率特征跨期漂移：`rank_features_by_day` 逐日横截面排名。真实 raw PSI `vol_20d` 0.6064 / `atr_pct_20` 0.6131 → rank PSI 0.1670 / 0.1675（阈值 0.25），主门 `ready=true`、零失败门；raw 模式复跑仍 fail-closed，两口径工件互不覆盖。备选 σ-zscore 真实复算 PSI≈0.68 更差，已拒。
- [x] readiness 回读全局 `FEATURE_NAMES` 的缺陷：改为从面板实际数值列推导（排除 identity 列），注入特征面才真的被门评估。
- [x] 新增 discrimination gate（启用后审查）：真实 3 折 OOS AUC `[0.5285, 0.4927, 0.5252]`、均值 0.5155 < 0.52 → 拒绝；`model_status="enabled but insufficient signal: research-only"`、`rows=[]`；registry 仍 candidate 永不 eligible。
- [x] 两个门禁失明缺陷：① NaN 概率进入 AUC 使 `NaN < 0.52` 假通过 → 训练/预测完整性过滤 + `_auc` 有限性检查 + 全折均值口径；② 置换对照按 `p>=0.5` accuracy 且先逐日去均值，在正例率 34% 下失明（real_accuracy 0.1777 反低于全猜负类）→ 改为 in-sample rank AUC + 逐日轮转，真实 real_auc 0.5343 vs 置换均值 0.5198、margin +0.0144 → ok。
- [x] 回归 `tests/test_ml_readiness.py` 28 项全绿（原 13 → 新增 15）；mypy / ruff 全过；工件固定 `--generated-at` 两次逐字节一致（瘦身后 sha256 `6eae9f09…`；原运行 `7d9f30a8…`，其 124MB 体积系 `extreme_output` 逐值落概率所致，已修为只落 `clipped_summary` 摘要，见批次 50 报告）
- [ ] 特征面数据债（明确不解决）：`chip_source_observations` 0 行、`sector_snapshots` 仅 2026-08-25~2026-10-22 约 2 个月，故仍只有 8 个价量特征，不伪造基本面/行业/筹码。
- [ ] 真实 OOS / paper 跟踪：时间门控，待模型真正启用后按交易日累积；当前 `rows=[]` 无候选可跟踪。

### 后续（2026-12-31）：ML 观察模式定稿 + 前向影子账本 ✅

定位：ML 不追收益引擎（判别力门 `top_quantile_lift` 均值 −0.00085 未过、同信息集信号层已证伪），改为「研究探针 + 风控过滤器观察模式」，不进入决策链、不新增定时任务。总纲 `docs/v2/ml-observation-mode.md`。

- [x] 迁移 026 `ml_shadow_ledger` + DuckDBStore 账本读写/收益回填；close 轮 heartbeat 在 v2 决策之后顺带执行 `ml_observation` 辅助层（失败只记 `ml_observation_failed` 降级，不影响动作）；冻结观察模型 `panfeng/ml/shadow_model.json`（version `f62bd65bfe523f3a`、trained_through 2026-12-23）；`tools/build_ml_observation.py` 人工重放；合同测试钉死决策链不 import `panfeng.ml`、不引用账本（`tests/test_ml_observation.py` 14 例）
- [x] 真实库副本验证 2026-12-30 close：33 候选全部落账并打分（全市场横截面 5367 只有效打分，横截面不足 200 只时 fail-closed 不打分）
- [ ] 观察期：合入后首个 close 轮起逐日攒「候选 → T+1/3/5/10 前向收益」；晋升门槛 ≥200 候选 / ≥60 交易日 / 被拦组与可执行组按日聚合净收益分化 / 跨 ≥2 个 regime，未达标不训练、不拦截
- [x] 前端界面同步观察期口径（2026-12-31）：研究页「ML 就绪」改名「ML 观察期」，置顶条固定声明「不参与任何决策」（不再红字报错，判别力事实作为研究结论陈列），新增「观察期进度」区读 `GET /api/v2/research/ml-observation`（只读聚合 `ml_shadow_ledger`：候选/交易日/regime 相对门槛、已打分、待回填、可执行·被拦、模型版本；缺库/缺表空态 fail-closed）；`mode=observation`、`participates_in_decisions=false` 随响应返回；研究页所有表格换共享 `ScrollableTable` 修移动端 axe scrollable-region-focusable

### 批次 51：因子族实施与族验收 ✅（2026-10-23）

TODO:730–731 增量（`cross_section_factor_rank@1.1.0`）。结论 = **因子族已实施（观察层）**，不产账户动作。
证据：`evidence/factor-family/`（2 年分层回测 + 耗时影响）；计划 `strategy-families/factor-family-plan.md` §5b。

- [x] Task 1 全市场清单与日线摄取：`panfeng/factors/universe.py` + `bars_ingest.py` + `tools/fetch_universe{,_bars}.py` + 迁移 020（`stock_universe`）。真实回补已落库：5580 只 universe、daily_bars 577.2 万行（5377 只，hithink/forward）
- [x] Task 2 财务/估值摄取：`panfeng/factors/fundamentals.py` + `tools/fetch_valuations.py` / `fetch_fundamentals.py` / `fetch_factor_benchmark.py`（`valuation_snapshots` 5580 行、`fundamentals_snapshots` 2 行）；as-of 首见可见性，历史禁回填；akshare 双源被代理拒连如实披露
- [x] Task 3 耗时影响：`tools/measure_factor_ingest_impact.py`，证据 `universe-ingest-impact/impact-2026-10-23.json`——既有 watchlist 日链查询耗时 0.0376s→0.0320s 未升（gate 0.5 未触发）；全目录日报 5362 只 3.31s 另计；scheduler 整体 wall-clock 待接线后补测
- [x] Task 4 因子计算：`panfeng/factors/compute.py`（20d 复用 screening；60/120d + 估值/质量/成长；缺值 None 不伪造）
- [x] Task 5 排名与日报：`panfeng/factors/reporting.py` + `tools/factor_daily_report.py`（逐因子分位、无合成总分，对齐 v2.1）
- [x] Task 6 注册：`cross_section_factor_rank@1.1.0`，`factor_percentiles` 进 OutputContract；candidate 永不 eligible 不变
- [x] Task 7 分层回测：`panfeng/factors/portfolio.py`（T+1/涨跌停/停牌/费率，不引 Backtrader）+ `tools/factor_{portfolio_replay,stratified_backtest}.py`；2 年真实回测 **-12.5%**/回撤 43.3%/换手 41.5（批次 54 review 修正：原 +23.7% 系「当日收盘信号→当日开盘成交」未来函数与涨跌停价未取整漏判所致，修复后重跑），**分层不单调已披露不修参**
- [x] 回归：`tests/test_factor_*.py` 67 项全绿；全量 3395 passed / 17 failed 均为既有基线（stash 对照）；ruff/mypy 过
- [ ] 残余（显式）：scheduler 接线未做（接线时补 3 交易日耗时实测）；分层不单调与正收益不构成 alpha 证据；估值/质量/成长因子无历史深度

### 批次 52：轮动族 Task 0/1 + 事件日内族 Task 0 硬门判定 ✅（2026-10-23）

轮动族（迁移编号自 021 起）+ 事件族 Task 0 判定。结论 = **轮动族口径拍板与摄取层就绪（行业指数主口径、ETF 交易映射）；事件族降级前向样本积累**。

- [x] 轮动族 Task 0 三项口径拍板（登记业务评估文档 P2-1）：① 同花顺行业指数为主口径（hithink 同源）② 行业指数为强弱锚、ETF 仅交易映射 ③ ETF 范围行业/主题+宽基先行
- [x] 轮动族 Task 1 行业指数摄取：`panfeng/rotation/industry_index.py` + 迁移 021（`industry_index_meta`/`etf_meta`/`industry_etf_map`）+ `duckdb_store` 注册；回归 `tests/test_rotation_family_migration.py`
- [x] 事件日内族 Task 0 硬门判定（降级「前向样本积累」）：竞价快照无历史、分钟线单源不稳、涨停池 6.2 年历史；证据 `evidence/event-family/data-feasibility/`

### 批次 53：轮动族 Task 2-7 实施 ✅（2026-10-23）

轮动族（与因子族并行）。结论 = **排名/下钻/注册/回测代码落地并真实运行；ETF 可交易层数据门未过（不伪造映射）**。
证据：`evidence/rotation-family/`（README + 排名工件 + 下钻工件 + sha256）。

- [x] Task 2 ETF 层：`panfeng/rotation/etf.py`——fund profile 解析（无跟踪指数字段，如实记录）+ curated 行业→ETF 映射解析与门禁（未知代码拒绝、manually_verified 默认 False）+ fund history 摄取；回归 `tests/test_rotation_etf.py`
- [x] Task 3 符号类型：`panfeng/symbols.py` 改后缀+代码段联合判定，修复 `000001.SZ`（平安银行）被误判 index 的既有缺陷；对抗用例 `tests/test_symbol_asset_types.py`（ETF/宽基/行业指数/北交所拒绝）
- [x] Task 4 排名：`panfeng/strategies/rotation/ranking.py`——momentum_60d/excess（相对截面等权）/trend_quality/activity 四维逐因子分位，**无合成总分**（v2.1），tier=分位中位数；`tools/rotation_ranking.py` 真实运行 334 指数（lead 118/middle 101/lag 114，evidence 全 partial：指数无换手数据）
- [x] Task 5 下钻：`drilldown.py` + `tools/rotation_drilldown.py`——真实 `sector_memberships` 成分 + 注入式趋势族求值器，只做减法；非空候选待趋势族生产链接入（显式残余）
- [x] Task 6 注册：`industry_rotation@1.0.0`（candidate 永不 eligible，research_only 输出契约）
- [x] Task 7 回测：`panfeng/strategies/rotation/backtest.py`（自包含指数级研究锚）——4.7 年真实回测 **-47.3%**、回撤 62.6%、换手 96.7 vs 基准 +0.7%（批次 54 review 修正存续标的记账后重跑）；**跑输基准，披露不修参**
- [ ] 残余（显式）：ETF curated 映射 + ETF 轮动回测（数据门）；下钻非空候选（集成门）；申万双源抽样对账；回测口径再评估须先知情决策登记

### 批次 54：三族细致 review 与缺陷修复 ✅（2026-10-23）

合并后对批次 50–53 全部新代码做细致审查（两路独立审查 + 人工复核），发现并修复 19 处缺陷。**两项已落库回测证据数字因修复而改变，均已重跑并登记**。

**证据数字修正（重跑刷新，sha256 已更新）**：
- 因子族分层回测：+23.7% → **-12.5%**（原数字被未来函数与涨跌停漏判抬高）；tier 收益与不单调结论不变。
- 轮动族指数回测：-51.3% → **-47.3%**（存续标的记账缺陷）；排名工件逐行不变。

- [x] 【高】`tools/factor_stratified_backtest.py` / `factor_portfolio_replay.py`：当日收盘信号当日开盘成交（未来函数）→ schedule 平移至下一交易日执行
- [x] 【高】`panfeng/factors/portfolio.py`：涨跌停价未按 `round(prev_close*(1±ratio),2)` 取整，一字板漏判 → 取整判定 + 成交价对涨跌停封顶/托底
- [x] 【高】`panfeng/strategies/rotation/backtest.py`：再平衡对存续标的"保留旧仓 + 叠加买入"（违反等权）→ 重写为市值标记等权（减/补至目标权重，缺收盘价整体拦截 fail-closed）
- [x] 【高】`panfeng/rotation/industry_index.py`：调用不存在的 `store.delete_where`（必崩 AttributeError）→ `DuckDBStore` 实现参数化 `delete_where`（fail-closed：仅数据表、拒绝空谓词）
- [x] 【中】`panfeng/ml/readiness.py`：PSI 零质量桶跳过（低估漂移）→ live 桶清空计满额惩罚；PSI 不可评估特征静默过门 → 显式 `unevaluated_features` 并计 failed；折数缩水不 block → `len(fold_rows) != folds` 即 fail；`label_realized_at` NaT 静默豁免 → 计为对齐违规
- [x] 【中】`panfeng/ml/validation.py`：`sample_oos_better` 判断反转（in/OOS 写反）→ 修正，测试断言同步纠正
- [x] 【中】`panfeng/rotation/etf.py`：`_ms_to_date` 用 UTC 致 `list_date` 系统性早一天 → 改 Asia/Shanghai 约定；空 profile 页静默 0 行 → block
- [x] 【中】`panfeng/rotation/industry_index.py`：`adjust='none'` 仅声明未校验 → 落库前校验，payload 覆盖即 fail-closed
- [x] 【中】`panfeng/factors/portfolio.py`：超配目标股永不减仓（等权名不副实）→ 超配按前收盘估值剪回预算；调仓预算用当日收盘 mark（未来信息）→ 改前一收盘；错网格调仓静默跳过 → `off_grid_rebalances` 披露；换手口径注明双边
- [x] 【中】`panfeng/storage/duckdb_store.py`：`read_latest_fundamentals` 同期多 as-of 行取值不确定 → `ROW_NUMBER(... ORDER BY report_period DESC, as_of_date DESC)` 确定性
- [x] 【中】`panfeng/screening/factors.py`：turnover 缺失补 0 进 `liquidity_20d`（fail-open）→ 缺失即 None
- [x] 【中】`panfeng/factors/reporting.py`：单因子仅 1 个非缺失值给满分位 → <2 保持缺省
- [x] 【中】`tools/factor_stratified_backtest.py`：`open or close` 把 0 开盘价伪造成交价 → `open > 0` 校验；tier 收益 truthiness 丢 0 值 → 显式 None 判断；死代码 `next_horizon_index` 删除；口径差异（open-to-open vs close-to-close、末期 horizon 截断）写入 limitations
- [x] 【中】`tools/factor_portfolio_replay.py`：合成排序用分位求和（覆盖偏差）→ 改均值口径并披露
- [x] 【低】`tools/factor_daily_report.py`：基准加载吞一切异常 → 仅捕获缺表 `CatalogException`
- [x] 【低】`panfeng/factors/bars_ingest.py`：名实不符死常量 `TZ_SHANGHAI = timezone.utc` 删除
- [x] 【低】`panfeng/strategies/rotation/ranking.py`：市场均值含 benchmark（与契约矛盾）→ 截面全面剔除；无分位 unknown 行排序键取 1.0 排到榜首 → 改排末尾
- [ ] 残余（显式，未修）：① 前复权行键不含复权锚点，增量重取存在序列内部失真风险（需复权因子表或重叠区校验，属 schema 级改造）；② 置换对照在日内样本数与 rotation 不互质时退化为恒等置换（fail-closed 方向误杀）；③ 逐日排名无最小横截面保护；④ catalog 未命中静默回退 group 推断；⑤ curated map/重复码格式校验缺位；⑥ replay 工具未接线（接线时一并实测耗时）

**批次 37–41 共同验收（TODO:743–745）**：
- [ ] 每族至少一个真实输入、候选输出、边界拒绝、策略归属、样本外验证和模拟交易工件
      （⏳ 时间门控：新五族全部 candidate 未启用，模拟交易工件随 paper 轮次累积）
- [x] 未完成独立验证和生命周期晋级的策略保持 disabled / candidate / research_only
      （2026-10-19 review 核实关闭：五族 registry 测试逐族钉住 candidate 永不 eligible）
- [x] 任何策略不越过组合、持仓和执行层直接生成账户动作
      （2026-10-19 review 核实关闭：observation-only 守卫 + AST 级 v1 旁路检查钉住）

### 批次 42：P3-4 系统级独立复审和最终验收 ✅（2026-10-18，必须最后）

TODO:807–820（:810/:811 此前已勾）。证据：`evidence/batch-42-final-review-2026-10-18/report.md`。
**诚实结论：不宣称 `v2 Full Ready`。**

- [x] :807 独立规格复核 + 代码质量复核（`tools/final_review.py` → `spec-code-review-*.json`）：生产链 16 段逐段「实现模块 / 规格文档 / 真实证据工件 + SHA-256」三项齐全、**偏差 0**；代码质量复核是实测（`ruff check panfeng tools` exit 0、`mypy contracts/portfolio/risk/ml/screening` exit 0、全量 pytest 3160 passed）
- [x] :808 真实心跳系统集成：真实 `tools/heartbeat.py` 入口 `--session offline --refresh none` 跑通（休市日合法、不碰实时数据）→ `status=completed`、8 候选全 `watch_or_reject`、`final_actions=[]`、来源追溯完整（source gate + raw sha256 + 两个 manifest digest）；记录含命令/HEAD/工件/SHA-256。**真实交易日盘中/收盘轮仍 ⏳ 时间门控**
- [x] :809 二十项缺口最小复现：`tests/test_min_repro_gaps.py` **25 项全绿**，逐项走生产代码路径（含 AST 级 v1 旁路检查、真实工件 schema 检查、LotLedger 批次归属、预算/契约枚举识别、decision_report 冻结工具性质）
- [x] :815 链路 16 段证据齐全；:816 记 `time_gated`（本次给出真实**无动作**样本，真实**可执行候选**待真实交易日）；:817 七问对最新真实报告核对 **7/7 齐备**；:818 pytest/ruff/mypy 实测通过（前端构建批次 35 已验证）；:819 `full_ready_claim=false` + **8 项未完成 P2/P3** 逐项标记 research_only/candidate/not_implemented/time_gated；:820 两段式结论 = 盯盘（research-only）可用，**自动化持仓决策暂不宣称**

### 批次 55：UI 换库 antd 6 + 设计系统重建（UI 优化批次 A）✅（2026-10-30）

批次文档：`end-to-end/23-batch-55-ui-antd6-migration.md`；基线 `51dac04`。

- [x] Semi UI → antd 6 全量迁移：兼容层 `web/src/ui.tsx` 单点 shim，8 页面 + 徽章组件 + EvidencePanel 全换 import 来源，业务逻辑/aria 语义/fail-closed 零改动；`@douyinfe` 零残留
- [x] 设计系统单点：`web/src/theme/antdTheme.ts`（A 股红涨绿跌 token）+ `web/src/styles/app.css`（删 theme.css 1020 行 + terminal.css 1228 行的 Semi 内部覆盖）
- [x] 验证链全绿：rspack build → rstest 57/57 → tsc → biome → playwright 12 passed（桌面+移动，axe serious/critical 零违规，GET-only 双守卫原样通过）
- [x] 测试基建修复：jsdom 锁 25.0.1（jsdom 26+ computed-style 对 antd 6 大样式表单次 getComputedStyle 200ms+，role 查询单次 8.3s、用例 40s 超时；CPU profile 定位，25.x 快 190 倍）
- [ ] 后续批次：~~B 决策工作台重构~~（批次 56 完成）/ C-1 策略族只读端点 / C 可视化扩容 / D 总览收口（见 business-review/2026-10-30-ui-overhaul-analysis.md）

---

### 批次 56：决策工作台重构（UI 优化批次 B）✅（2026-10-30）

批次文档：`end-to-end/24-batch-56-decision-workbench.md`。

- [x] 信息分层重排：候选/执行与 T+1/持仓与预算/最终动作/审计/原始 DTO 六 tab（全 forceRender，e2e 按用户路径切 tab 断言）
- [x] 候选卡列表替代表格：setup 条件清单/价格位/阶段流水/风险纪律标记/证据表 + SideSheet 证据抽屉
- [x] 审计区结构化：冲突处置卡/行为纪律提醒/持仓明细/预算决策/每标的执行计划/T+1 三场景直显
- [x] 后端透传 2 字段：`execution_plans`/`pipeline_stage`（fail-closed 缺省空/None，pytest 2 用例红灯→绿灯；openapi/schema.d.ts 同步）
- [x] 验证链全绿：pytest **3464 passed** → rspack build → rstest **72/72** → tsc → biome → playwright **20/20**（axe serious/critical 零违规，GET-only 双守卫通过）
- [x] 修复批次 55 遗留 5 个存量 e2e 失败（批次 55 验收只跑了 12/20）：antd 6 Select ARIA 镜像节点/选中值不在 input.value/DatePicker 弹层遮挡/mobile page-stack flex 撑破/抽屉遮罩拦截——修复明细见批次文档 §六
- [ ] 后续批次：~~C-1 策略族只读端点~~（批次 57 完成，库表端点拆批次 58）/ C 可视化扩容 / D 总览收口

---

### 批次 57：研究族只读端点（UI 优化批次 C-1，后端）✅（2026-10-30）

批次文档：`end-to-end/25-batch-57-research-readonly-api.md`。

- [x] 7 个 GET 端点（`/api/v2/research/`）：factor-ranking（top/sort/evidence_status）、
  rotation-ranking（tier/equity 抽样）、stop-baseline-replay、walk-forward、
  ml-readiness、event-gates、attribution/{kind}
- [x] 新增 `research_schemas.py`（18 个 DTO）+ `research_api.py`（store + service + 错误层级）；
  config 增加三个工件根（强制位于 project_root 之内）
- [x] fail-closed 全条：路径约束 + sidecar 摘要 + research_only/offline 标志 +
  非有限数拒绝 + 非法参数 422 + 缺失 404 + 写方法 405（19 用例中 11 条对抗）
- [x] 真实工件冒烟：因子 5362 行 / 轮动 333 行业 / 五基线 95 笔 / walk-forward 5 段 /
  ML 3 折（auc_mean 0.563、model_status research-only）/ 95 条能力 / 三类归因
- [x] 验证链全绿：pytest **3483 passed**（+19）→ rspack build → rstest 72/72 → tsc →
  biome → playwright **20/20**；ruff/mypy 对改动文件全绿；openapi 纯增量（+18 schema/+7 path）
- [x] 形状修正三处（真实工件驱动）：归因三类结构不同改通用透传、baseline_keys 字典序、
  mypy 类型窄化收敛为 6 个辅助函数——明细见批次文档 §七
- [ ] 后续批次：C-1b 库表端点 + 复盘聚合（批次 58）→ C 前端可视化四 tab → D 总览收口

---

### 批次 58：库表只读端点 + 复盘聚合 MFE/MAE（UI 优化批次 C-1b，后端）✅（2026-10-31）

批次文档：`end-to-end/26-batch-58-research-db-endpoints.md`。

- [x] 16 个 GET 端点：行情组 7（daily/index/fund-bars、limit-pools、sentiment、
  sectors、indicators）+ 账户运维组 7（account summary/transactions/lots/paper-round、
  ops source-status/metrics/runs）+ 复盘组 2（reviews/anomalies、**reviews/mfe-mae 聚合**）
- [x] 新增 `market_schemas/api.py`、`account_schemas/api.py`、`review_schemas/api.py`、
  `artifact_files.py`（单根 fail-closed 工件读取器）；错误映射 6 条新增
- [x] **MFE/MAE 是全库唯一新增服务端计算**：baseline=信号日收盘、窗口=evaluation_window、
  按分类聚合 mean/median/win_rate/gap；缺失走 skipped 计数；一次性批量拉 bars
  （生产 577 万行，2630 信号聚合 2.76s）
- [x] 三层语义钉进测试：库/表缺失=空态 200、按日快照无数据=404 no_data、参数非法=422；
  thscode 用 path converter 防编码穿越绕过校验
- [x] 真实库冒烟 17 请求全 200；MFE/MAE 首读数：watch_only n=2460、outcome 1135、
  胜率 53.4%（详见批次文档 §七）
- [x] 验证链全绿：pytest **3523 passed**（+40）→ build → rstest 72/72 → tsc → biome；
  ruff/mypy 改动文件全绿；openapi 纯增量（16 path / +22 schema）
- [x] 后续批次：~~C 前端可视化（批次 59）~~ / ~~D 总览收口~~ 均完成（2026-10-31）

### 批次 59：策略族研究可视化（UI 优化批次 C，前端）✅（2026-10-31）

批次文档：`end-to-end/27-batch-59-research-visualization.md`。

- [x] `/research` 五 tab：因子截面（动态因子选择 + top-N 表 + rejected_counts）、
  行业轮动（tier Tags + 回放资金曲线 ECharts 折线 + scope_note/composite None 逐字）、
  回放与复盘（五基线 + walk-forward + MFE/MAE 分组表 + p2-7 异常）、
  事件日内（门状态板恒 unknown + 95 条能力清单）、ML 就绪（红字 research-only 永不 eligible）
- [x] 新增 `ResearchPage.tsx`（6 rstest 用例红灯先行）、`EChartsLine.tsx`
  （echarts/core 按需轻量折线，只画传入点零计算）、`research.spec.ts`（桌面+移动+axe）
- [x] ui.tsx shim 加性补齐（Alert/Paragraph/Title level/Space style/Select options/
  Tabs items 模式），既有页面零改动；Tag 走 shim 对比度映射修复 axe ×20
- [x] 真实数据联调：因子 5362 行、轮动回放曲线、五基线 95 笔、walk-forward 分段全渲染
- [x] 验证链全绿：biome → tsc → build → rstest **18 文件 80 测试** → e2e 全量 **24/24**
  （axe serious/critical 零违规）；执行发现与修复明细见批次文档 §七
  （含：schema.d.ts 漏生成重跑修复；e2e mfe-mae 断言改为 fail-closed 降级态——
  fixture json_path 按生产契约相对仓库根解析必 404，fail-closed 按设计工作）
- [x] 2026-11-14 口径修正：ML 就绪红字「模型未过 OOS 门」原为硬编码，与 batch-50
  冻结工件（`ready=true`、AUC 0.563 已过门、未过项 `top_quantile_lift`）不符 →
  改为由响应字段驱动，缺字段 fail-closed、过门不自动称 eligible；单测 4 分支 +
  e2e 断言同步，batch-50 report / 25 / 27 / business-review 加更正注记

### 批次 D：总览收口（Overview 真 KPI + 全站回归）✅（2026-10-31）

批次文档：`end-to-end/28-batch-d-overview-finalize.md`。

- [x] Overview 新增「研究族 KPI」区块（`ResearchKpiSection`）：paper 权益/可用/风险预算、
  watch_only 胜率 + outcome 样本、数据源 ok/退化计数、paper 轮日期 + reconciliation；
  数字全端点透传，区块级降级不阻塞主内容
- [x] OverviewPage.test.tsx +2（透传渲染 + 降级）；test/handlers.ts 补 4 端点默认 handler
- [x] 全站回归：e2e 全量 24/24 + axe 零违规（批次 59/D 同一 dist 一并验证）
- [x] **UI 优化系列全部收口**：A/55 ✅ B/56 ✅ C-1/57 ✅ C-1b/58 ✅ C/59 ✅ D ✅
- [ ] 划出项（已在批次文档声明，非遗漏）：行业指数行情图、退潮段色带、
  paper 净值时间轴——等 paper 攒出真实净值样本后按需立项

### 批次 65：持仓动作策略 Phase 1（G1 减仓自动通道）✅（2026-12-29）

批次文档：`end-to-end/31-batch-65-position-reduce-channel.md`。

- [x] 动态减仓公式 `compute_dynamic_reduce_quantity`（`panfeng/stop/actions.py`）：
  破位深度（`structural_stop → disaster_stop`，天然适配 ATR 宽度）+ 残余 `risk_budget`
  安全带兜底；A 股整手 `[100, sellable]`，单手（100 股）直接出清不归零
- [x] 双通道接线：`suspected_breakdown` → `build_stop_reduce_items`（动态减机动仓）；
  `TEMPORARY_EXIT` → 单组 `trading_position` 全量整手减仓（修复原风险原因码反阻断自身卖单
  缺陷）；核心仓单独持有或混组 fail-closed；`EXIT` 严格优先于 `REDUCE`
- [x] `heartbeat.py` 透传 `risk_budget` / `structural_stop` / `disaster_stop` / `reduce_sizing`；
  `execution_plan.py` 增补可选 `action_source` / `action_source_detail`（向后兼容）
- [x] 看板决策页标注减仓/清仓来源与止损状态中文标签（`DecisionPage.tsx` + `labels.ts`）
- [x] 真实数据回放（临时副本，未动生产库）：`600018.SH` 2800→2200（减 6 手），
  `601225.SH` 100→0（单手出清），对账差额 `-0.004` 零违规

### 批次 66：持仓动作策略 Phase 2（G2a 移动止损线）✅（2026-12-29）

批次文档：`end-to-end/32-batch-66-trailing-stop-raise.md`。

- [x] 迁移 `025_stop_policy_adjustments.sql` 与 `panfeng/stop/persistence.py`：
  追加写 `stop_policy_adjustments`，按 `since = min(lot.executed_at)` 隔离当前开仓生命周期
  （清仓后重开不继承旧止损线），`structural_stop` 取历史最大值保证单调不降
- [x] `panfeng/stop/policy.py`：`StopPolicy` 增加可选 `trailing_reference` /
  `trailing_activation`；`default_trailing_rule` 按周期/角色映射 `ma20` / `ma60`；
  `evaluate_trailing_stop_raise` 严格按 `warning_price → structural_stop → disaster_stop`
  顺序上移并量化至 `0.0001`（浮亏或 `trailing_price >= close` 不触发）
- [x] `panfeng/automation/heartbeat.py` 传入 `session`，仅 `session == "close"` 评估并持久化上移，
  回落跌破走既有 `confirmed_breakdown → exit_available` 自动清仓通道；
  `stop_exit.py` / `v2_pipeline.py` 在候选 `reason_codes` 与 `action_source_detail` 标注
  `trailing_stop_raise`（不改动 `ExecutionPlan.reason_codes` 契约）
- [x] 只读看板 `GET /api/v2/account/stop-adjustments` + OpenAPI/TS 同步 +
  `PaperPage.tsx`「止损线轨迹」卡片与中文标签
- [x] 真实数据回放（临时副本，未动生产库）：2026-12-18..2026-12-28 持久化 53 条调整记录，
  模拟回落触发 `600018.SH` 自动 `EXIT` 闭环

### 批次 67：持仓动作策略 Phase 3（G2b 高位走弱兑现减仓）✅（2026-12-29）

批次文档：`end-to-end/33-batch-67-profit-reduce.md`。

- [x] 新增 `panfeng/automation/profit_reduce.py`：4 个独立走弱证据族（`momentum` /
  `volume_price` / `intraday` / `risk_or_sector`），`top_structure` 与
  `high_volume_stalling` 同族防重复计数；仅动单一机动仓组（核心仓不动、混组 fail-closed）
- [x] 动态 A 股整手减仓 `ceil(total_lots * (family_count - 1) / 3)`（单手出清 100 股）；
  `classification` 保持 `hold_manage`（§5.2）；走 `resolve_conflicts` 与 `refuse_untradable`
- [x] `v2_pipeline.py` 接线于 `stop_rulings` 之后（优先级 `stop_exit > stop_reduce >
  TEMPORARY_EXIT > profit_reduce > 常规候选`），看板补齐中文标签与单测
- [x] 真实数据回放（临时副本，未动生产库）：负对照 0 误触发；`601000.SH`
  `500→300`（`next_open` `2026-12-29` 价 `5.41458`），对账 `reconciled` 零违规

### 批次 68：持仓动作策略 Phase 4（G4 浮盈回踩加仓）✅（2026-12-29）

批次文档：`end-to-end/34-batch-68-position-add.md`。

- [x] 新增 `panfeng/automation/position_add.py` 并接入 `v2_pipeline.py`（默认
  `allow_position_add_execution=False` 观察计数，放开实跑需拍板）
- [x] 守卫完整：浮盈 + `confirmed_entry` + 回踩企稳 + 价位完备 + `add_allowed` + 无硬否决；
  保留 `loss_without_fresh_setup` 硬闸，优先级低于 `EXIT`/`REDUCE`
- [x] 真实数据回放（临时副本，未动生产库）：`600018.SH` 观察模式不下单；放开模式按
  `symbol_cap` 限幅至 `2100`，并被真实账户总风险帽（剩余 `-406.07`）正确拒单

### 批次 69：持仓动作策略 Phase 5（G3 波段正反 T 与探针离散撮合）✅（2026-12-29）

批次文档：`end-to-end/35-batch-69-swing-t.md`。

- [x] `panfeng/portfolio/t1.py`：`BuybackCommitment` 与 `TActionPlan.buyback_commitment`
- [x] 新增 `panfeng/automation/swing_t.py` 与 `panfeng/execution/swing_t_review.py`
  （不改动 `ANOMALY_RULES` 8 规则契约）
- [x] `broker.py` 新增 `FILL_BASIS_PROBE` / `probe@HH:MM`（探针缺席 `probe_bar_missing` 作废）；
  `orders.py` 新增可选 `expand_t_legs=False`（保持旧契约兼容）；`v2_pipeline.py`
  跳过 T 腿的买入定仓覆写，默认 `allow_swing_t_execution=False` 观察计数
- [x] **v2.1 持仓动作策略五个 Phase 全部落地**（65 G1 / 66 G2a / 67 G2b / 68 G4 / 69 G3）；
  G4 与 G3 默认观察计数模式，放开实跑需拍板

---

## 三、并行时间门线（不占批次，依赖批次 34 护航）

| 事项 | 对应条目 | 等什么 |
|---|---|---|
| PT-5 持续运行验收（连续 N 个交易日） | paper-trading-landing-plan | 真实收盘轮累积样本 |
| P2-7 异常监控验证 | TODO:701 | 连续真实交易日 |
| 规则调整预注册 | TODO:702 | 每次规则调整时 |
| VWAP 单源读数进决策判据（20 日一致率） | TODO:552/581 | ≥20 交易日样本（早测 60 组全 1.000） |
| P0-6 批次 4 真实正例 | TODO:238 | 真实 setup 形态出现 |
| SectorView B 方向（版本化） | TODO:621 | 启动条件两条同时满足（2026-10-17 复核未满足） |
| 失败腿补偿端到端 | TODO:425 | 第一笔真实成交 |
| 风控参数统计反推 | TODO:342 | 模拟交易样本足够 |

---

## 四、维护规则

1. 每批**开工前**：写正式批次文档（含文件清单）到本目录（08 起编号），本文档状态改 🔶 进行中。
2. 每批**完成后**：① 勾本 tracker 对应项并填日期与证据路径；② 勾 TODO.md 对应原始条目；③ evidence 目录留验收记录。三处同步，单一事实以 TODO.md + evidence 为准，本文档只做对照。
3. 状态图例：⬜ 未开工 / 🔶 进行中 / ✅ 已完成（附日期）/ ⏳ 时间门等待 / ⛔ 阻塞（附原因）。
