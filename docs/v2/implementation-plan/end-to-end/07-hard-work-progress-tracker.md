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
| 0 | 工作区收口：提交未完成的 paper execution 加固 | —（git 工作区） | ✅ 已完成（2026-10-18：加固由并行 review 提交 `b827b88`，191 paper 测试全绿；walk-forward 证据 `877c608`；本 tracker `6d0c57b`） |
| 32 | P0-2 DTO 单点化 / v1 单向适配器 | TODO:98 | ✅ 已完成（2026-10-18，详见下文批次 32 节） |
| 33 | P0-6 策略条件补齐（33a/33b/33c） | TODO:213, 220, 222–224 | ✅ 已完成（2026-10-18，详见下文批次 33 节） |
| 33d | 批次 4 真实正例（**时间门**，不占代码批次） | TODO:238 | ⏳ 等真实形态 |
| 34 | P3-2 运行运维和监控（34a–34d） | TODO:751–772 | ✅ 已完成（2026-10-18，`08-batch-34-ops-monitoring.md`；:767 连续交易日、:768、:771 合格日真实运行随下一交易日补档） |
| 35 | P3-3 只读产品输出 UI（35a–35d） | TODO:778–801 | ⬜ 未开工 |
| 36 | 候选池构建（v2.1 提前接入，Step 2–8） | `docs/v2.1/candidate-pool-construction.md` | ⬜ 未开工（Step 1 已完成） |
| 37 | P3-1a 横截面因子策略族 | TODO:730–731 | ⬜ 未开工 |
| 38 | P3-1b 行业轮动与指数增强 | TODO:732–733 | ⬜ 未开工 |
| 39 | P3-1c 均值回归与反转 | TODO:734–735 | ⬜ 未开工 |
| 40 | P3-1d 事件、竞价和日内策略 | TODO:736–737 | ⬜ 未开工 |
| 41 | P3-1e 机器学习策略族 | TODO:738–739 | ⬜ 未开工 |
| 42 | P3-4 系统级独立复审和最终验收 | TODO:807–820 | ⬜ 未开工 |

**依赖链**：0 → 32 → 33 → 34 → 35 → 36 → 37 → 38 → 39 → 40 → 41 → 42（串行推进；
36 依赖 34 的"收盘后冻结工件"约束落地；42 必须最后）。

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

### 批次 35：P3-3 只读产品输出（UI 不得替代业务验收）⬜

TODO 原文范围：:778–801（21 条）。前置：批次 32 契约单点化。

**35a API 层**
- [ ] FastAPI 只读规范 v2 不可变工件，不重算/排序/升级动作（:778）
- [ ] 只绑本机回环地址（:779）
- [ ] 仅 GET 查询路由（报告、候选详情、证据、账户快照、复盘）；POST/PUT/PATCH/DELETE 明确拒绝（:780）
- [ ] 请求处理器只读冻结工件，不触发刷新/同步/扫描/重算/网络/后台写（:781）
- [ ] 仓储层路径限制在批准 v2 报告根目录内，拒绝穿越/符号链接/缺失/摘要不匹配/篡改（:782）
- [ ] 只接受 `research_only=true`、`offline=true`、契约有效且引用完整的工件；任一缺失即 fail-closed（:783）
- [ ] v1 路由兼容保留；v2 独立强类型响应模型（:784）
- [ ] API 自动化测试：回环绑定、全 GET、写方法被拒、处理期间无刷新器/同步器/扫描器/写入器被调用（:794）
- [ ] 逐项拒绝测试：穿越/逃逸/根外路径/缺失工件/摘要篡改/标志错误/来源链不完整（:795）
- [ ] 同一工件经文件/API/前端读取结果逐字一致（:796）
- [ ] 既有 v1 合同测试继续通过（:797）

**35b 前端页面**
- [ ] React/Semi Design v2 仪表盘：数据完整性、来源状态、市场/板块、结构、交易设定、风险、冲突、账户、批次、预算、可卖/锁定、执行计划、次日三场景、复盘、生命周期全展示（:787）
- [ ] UI 明确区分 unknown / partial / blocked / watch / reject / executable（:788）
- [ ] UI 无券商连接、下单、撤单、账户写入入口（:789）
- [ ] 桌面+移动端真实浏览器验证：长文本、原因码、三场景、账户批次不重叠不截断（:800）

**35c ECharts 时序契约**
- [ ] 持久化 v2 时序数据契约（时间、交易日、来源状态、价格、均线、VWAP、成交量、动作、缺口表达）（:785）
- [ ] ECharts 只消费契约；断档显示断档，不插值（:785, :798）
- [ ] 前后端 schema 同源生成或校验，字段漂移致构建/测试失败（:793）

**35d 包体优化**
- [ ] Rspack 按路由拆分、按需加载、依赖审计；记录优化前后产物大小与拆分块清单（:786, :799）
- [ ] 重跑类型检查、Biome、Rstest、Rspack 构建（:799）
- [ ] UI 不用于关闭任何未过业务验收的待办（:801）

### 批次 36：候选池构建（v2.1 提前）⬜

权威设计：`docs/v2.1/candidate-pool-construction.md`（Step 1 离线回放验证已于 2026-10-15 完成，证据 `evidence/candidate-pool-replay-2026-10/report.md`；Step 2–8 未开工）。对接 `paper-trading-landing-plan.md` PT-0 模式 2。

- [ ] Step 2 行业映射：`index catalog` + `index constituents` 反查落库，闭合 P2-5 残余
- [ ] Step 3 L0/L1 工具与测试：离线测试钉住分页、失败降级、不完整分页
- [ ] Step 4 L2 板块排序接线：复用现有 sector 模块，不新建排序器
- [ ] Step 5 L3 结构准入接线：复用 `structure.py`，注意 HithinkClient 限流与分批
- [ ] Step 6 工件契约与不可变性测试：幂等、内容冲突拒绝、blocked 传播
- [ ] Step 7 开关接入：走 `automation.local.yaml` 新增段，默认关闭
- [ ] Step 8 真实样本验收：连续 ≥3 个真实交易日，与人工 watchlist 对比记录差异
- [ ] 验收门：可复现（同输入同输出含 digest）；manifest 不指向 `configs/watchlist.yaml`；point-in-time universe 快照落库；收盘后冻结工件供次日消费
- [ ] 完成后勾 `paper-trading-landing-plan.md` PT-0 模式 2

### 批次 37：P3-1a 横截面因子策略族 ⬜

TODO:730–731。依赖批次 36（候选池提供横截面所需标的宽度）。

- [ ] 动量、质量、成长、估值、波动率、流动性和相对强弱排名；输出排名、分层组合或目标权重，不直接生成账户动作
- [ ] 因子拥挤、风格切换、行业暴露、换手成本和样本外失效处理

### 批次 38：P3-1b 行业轮动与指数增强 ⬜

TODO:732–733。

- [ ] 行业/主题强弱排序、ETF/指数轮动、强行业内部选股和指数增强；输出方向权重和候选
- [ ] 防止单一龙头假主线；行业相关性和高潮追逐检查；宏观假设须由当前价格和相对强弱确认

### 批次 39：P3-1c 均值回归与反转 ⬜

TODO:734–735。

- [ ] 只在下跌动能衰减、止跌证据出现且失效位清晰时输出小仓修复候选
- [ ] 不把触线当支撑；持续创新低和板块弱势时不接刀

### 批次 40：P3-1d 事件、竞价和日内策略 ⬜

TODO:736–737。

- [ ] 只用决策时点已可得信息；输出执行窗口、盘中条件和成交计划
- [ ] 独立验证分钟数据、成交假设、滑点和 T+1，不沿用日线策略验证结论

### 批次 41：P3-1e 机器学习策略族 ⬜

TODO:738–739。门槛最高，最后做。

- [ ] 稳定特征、清晰标签、严格时间切分和足够样本后才启用；输出概率、排名和风险估计
- [ ] 检查未来函数、过拟合、特征漂移、风格变化和极端输出；不绕过结构失效、预算、持仓和执行约束

**批次 37–41 共同验收（TODO:743–745，每族逐项勾）**：
- [ ] 每族至少一个真实输入、候选输出、边界拒绝、策略归属、样本外验证和模拟交易工件
- [ ] 未完成独立验证和生命周期晋级的策略保持 disabled / candidate / research_only
- [ ] 任何策略不越过组合、持仓和执行层直接生成账户动作

### 批次 42：P3-4 系统级独立复审和最终验收 ⬜（必须最后）

TODO:807–820。已勾 2 条（:810 真实数据验收记录、:811 文档状态更新规则）。

- [ ] 每阶段独立规格复核 + 独立代码质量复核；修复后重新复核（:807）
- [ ] 真实心跳任务系统集成测试，不只依赖独立模块和测试夹具（:808）
- [ ] 临时最小复现实验覆盖二十项缺口和全部 P0/P1 硬业务语义（:809）
- [ ] 最终验收：真实链路完整通过（:815）、至少一个真实可执行候选 + 真实无动作/阻断样本（:816）、每个动作可答七问（:817）、全量测试/静态检查/构建/真实数据测试通过且无已知 P0/P1 缺陷（:818）、P2/P3 扩展未完成不得冒充 Full Ready（:819）、最终独立审查给出"已按文档实现"与"可用于本机真实盯盘与持仓决策"结论（:820）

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
