# 候选池构建（大盘选股）实施方案草案

> **状态：Step 2–6 已实现（批次 36，2026-10-18）；Step 7 划出、Step 8 时间门。**
> 开工前必须重新对照
> `docs/v2/implementation-plan/end-to-end/` 下当前批次文档确认文件与批次号未被占用。
>
> **Step 1（离线回放验证）已于 2026-10-15 完成**，结论见
> 下方第七节；**Step 2–6 已于 2026-10-18 随批次 36 完成**（`panfeng/screening/` 五模块 +
> `tools/build_candidate_pool.py` + migration 018，证据
> `docs/v2/implementation-plan/evidence/batch-36-candidate-pool-2026-10-18/report.md`）。
> Step 7 划出（pre_scan 接线需改本设计明令不碰的 `v2_pipeline.py`/`signal_input.py`）、
> Step 8 时间门。
> [回放证据](evidence/candidate-pool-replay-2026-10/report.md)：历史回放可行、全市场横截面可得、
> 池规模可收敛。

## 一、定位与来处

本文回答 `docs/v2/macro-research-foundation.md` 第四节「由上而下的选股路径」中**第一个缺口**：

```text
市场环境 → 市场风格 → 行业/主题 → 行业阶段 → 板块确认 → 个股技术结构 → 分时执行
           └──────────────── 这一段代码里没有 ────────────────┘
```

对应待办：`TODO.md` P3-1（第 725 行）「行业轮动与指数增强…**强行业内部选股**」，未勾选，属 P3 最末优先级。

### 本文的硬边界（沿用 `docs/v2.1/README.md`）

- 不把多个辅助指标组合成「全部满足才允许动作」的总分系统，不做综合评分或多数投票。
- 不生成买点、止损、仓位或账户动作；输出只是**候选池**，不替代结构、风险、预算、执行门禁。
- 不自动生成 `research_thesis`（假设与证伪条件是策展内容，自动生成等于伪造研究）。
- 不绕过 A 股 T+1、持仓批次和可卖数量约束。
- 不因本文而宣称 v2 代码已具备对应能力。

### 为什么现在只是草案

P0/P1/P2 仍有 48 项未勾（86.6%），P2-7 卡在时间门控（0 笔成交，验收无法开始），选股在 P3 最末。
在样本不足以证伪的时候加一个全市场扫描器，只会多出一堆无法验收的候选。**本文先于排期存在，供决策用。**

## 二、现状盘点（代码事实，非文档承诺）

| 能力 | 位置 | 状态 |
| --- | --- | --- |
| 研究层叙述契约（三要素缺一即 `unverified`）、行业模板、行为风险 | `panfeng/research.py` | 已实现 |
| 板块视图 `sector_view`、情绪三池（涨停/跌停/炸板）、板块宽度 | `data/sentiment.py`、`tools/build_research_observation.py` | 已实现 |
| 大盘状态 | `regime/market_regime.py` | 已实现（仅 MA20/MA60 三分类） |
| 个股结构阶段、斜率、setup 求值 | `regime/structure.py`、`strategies/setup_evaluator.py` | 已实现 |
| 相对强弱、板块同步、板块阶段 | `indicators/relative_strength_producer.py`、`regime/sector_sync.py`、`regime/sector_stage.py` | 已实现 |
| point-in-time universe 表 | `storage/migrations/003_point_in_time_inputs.sql` 的 `universe_snapshots` | 已存在，需复用 |
| **全市场标的全集获取** | — | **未实现** |
| **横截面粗筛** | — | **未实现** |
| **个股→行业/概念映射** | — | **未实现**（P2-5 唯一残余：watchlist/config 无行业标注字段） |
| **板块强弱排序与轮动** | — | **未实现** |

当前 `configs/watchlist.yaml` 是手写清单（4 指数 + 2 ETF + 8 个股 + 9 板块指数 ≈ 23 个标的）。
`panfeng/validation/universe.py` 是 point-in-time 成分校验，**不是选股器**。全市场扫描至今为零。

## 三、硬约束（设计时不可绕过）

1. **hithink 本地库禁用**：严禁 `data sync` / `data init`。全市场历史面板拿不到，
   因此**不可能**对 5000 只票直接算 MA60/MA20/斜率。这是全部设计的形状来源。
2. **不修改 `configs/watchlist.yaml`、`configs/automation.yaml`**。新开关只能落在
   `configs/automation.local.yaml`（注意：该文件是顶层键整体替换，非深合并）。
3. **不在报告阶段临时联网**（P3-2 待办）。候选池必须是收盘后生成的**冻结工件**，供次日消费。
4. **限流**：`HithinkClient` 有 `_wait_for_slot`。全市场结果必须 `--output` 落盘、只报摘要，
   不得塞进上下文；批量请求分批执行并记录每批参数。
5. `market.history` 是**单标的**接口（`--thscode` 必填）。历史成本随标的数线性增长，这是硬成本。

## 四、数据接口清单（已核实 `hithink-finance schema`，非推测）

| 层 | 命令 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| L0 全集 | `symbol list` | `--asset-type a-share`、`--limit`（1-10000）、`--offset`、`--output` | **实测：单次 `--limit 6000` 取完 5580**，返回含 `name`/`list_date`（ST、次新可直接判） |
| L1 快照 | `market snapshot` | `--thscodes`、`--limit`（默认 100）、`--offset`、`--output` | **实测：`--limit 1000` 可用，6 页取完 5580**；仅当日，无日期参数；**无换手率/量比/市值** |
| L1 涨停池 | `special limit-up-pool` | `--date-ms`（**支持历史交易日**）、`--page`、`--size`（1-200）、`--sort-field` | **实测回放与存量工件逐日一致**；自带 `is_st`/`is_new`/`limit_up_reason` |
| L1 跌停/炸板 | `special limit-down-pool`、`special limit-break-pool` | 同上 | 已有 `sentiment.py` 落盘口径 |
| L1 资金/热度 | `special dragon-tiger`、`special hot-stock`、`special anomaly-list` | 见各自 reference | 辅助，不作单独通过条件 |
| L2 行业目录 | `index catalog` | `--tag {industry, cn_concept, region, tszs}` | 补齐行业标注字段的数据源 |
| L2 成分股 | `index constituents` | `--thscode`（单个，必填） | 反建个股→板块映射 |
| L2 板块历史 | `index history` | 见 reference | 算板块相对强弱 |
| L3 个股历史 | `market history` | `--thscode`、`--start-ms`、`--end-ms`、`--adjust forward` | 单标的，10 年窗口 |

**关键机会**：`special limit-up-pool` 支持 `--date-ms`，意味着粗筛逻辑可以**用历史交易日离线回放验证**，
不必等到盘中、也不必依赖实时配额。这是本方案能低成本验证的前提。

## 五、分层设计

```text
L0 universe      全 A 标的全集 → 复用 universe_snapshots（不建新表）
   ↓
L1 粗筛          横截面 + 三池 + 龙虎榜，排除式规则，降到 30~80 只
   ↓
L2 板块归属      index catalog/constituents 反查 → 板块强弱排序 → 板块内相对强弱
   ↓
L3 结构准入      逐只 market history → 现有 structure.py → structure_stage
   ↓
输出             冻结工件 candidate-pool-YYYYMMDD.json
```

### L1 粗筛：排除式，不是打分式

**可用字段已实测写死**（2026-10-14 全量快照）：`price_change_ratio_pct`、`turnover`、`volume`、
`open/high/low/last/prev_price`。**换手率、量比、市值、流通股本一律不可得**——
凡依赖这些字段的筛选规则不得写入本方案（见 `evidence/candidate-pool-replay-2026-10/report.md` 第六节）。

按项目一贯的 fail-closed 风格，粗筛只做**剔除**与**降维**，不做加权排序：

- 剔除：ST/退市、停牌（`tools/fetch_suspension.py` 与 `suspension_events` 表已有口径）、
  当日涨停/跌停（不可成交，直接排除，不进池）、成交额低于阈值的流动性不足标的；
- 剔除：历史长度不足（无 MA60 所需样本）→ 标记 `insufficient_history`，**不得**当通过；
- 保留条件（并列，任一命中即入池，但不构成买点）：进入涨停/跌停/炸板池、龙虎榜、异动榜、
  热榜，或属于当日强势板块成分且量价处于阈值区间。

粗筛输出是**待查清单**，不是买点。目标规模 30~80 只（待定，见第九节）。

### L2 板块归属（必需环节，不是增强）

**回放实测推翻了「L2 可选」的原措辞**：2026-10-14 全市场 5580 只，经 ST/次新/停牌/涨跌停排除后
仍剩 5287 只可交易；叠加成交额 ≥2 亿仍有 **1500 只**。单靠流动性阈值收敛不到目标规模，
**板块归属与板块内相对强弱排序是收敛到 30~80 的必需环节**。

`index catalog --tag industry` / `--tag cn_concept` 取目录，逐个 `index constituents` 取成分，
反建「个股 → 行业/概念」映射表落库。**这一步顺带闭合 P2-5 唯一残余的行业标注字段。**
板块强弱排序与个股相对强弱**复用现有** `regime/sector_stage.py`、`sector_sync.py`、
`indicators/relative_strength_producer.py`，不另写一套。
防假主线沿用 `data/sentiment.py` 的 `sector_breadth_evidence`：单票在板块宽度里只算 1 家。

### L3 结构准入

只对 L2 幸存者逐只拉 `market history`（约 60~120 个交易日，前复权），进现有
`regime/structure.py` 得到 `structure_stage`。**没有合法 structure_stage 的不得进池**
（`unknown` / `insufficient` 一律不通过，不得用其他层强势表现替代）。

## 六、工件契约（草案字段）

候选池写入独立不可变工件，字段草案：

```text
schema_version, run_id, as_of_date, generated_at
universe_manifest_digest        # 复用 universe_snapshots 的 digest，绑定 point-in-time
members[]: { thscode, asset_type, sectors[], screen_reason_codes[],
             structure_stage, relative_strength, evidence_refs[] }
rejected_counts{ reason_code: n }   # 被拒统计，便于事后审计粗筛是否过严/过松
source_status{}                      # 每层的 available / blocked / partial
status: complete | partial | blocked
```

约束：同 `as_of_date` 不同内容**拒绝覆盖**（对齐现有不可变工件约定）；相同输入重跑内容一致；
任一层 `blocked` 时整体 `blocked`，不产出残缺池。

## 七、实施步骤（草案，勾选项待排期后启用）

- [x] **Step 1 离线回放验证可行性**（**已完成 2026-10-15**，证据：`evidence/candidate-pool-replay-2026-10/report.md`）：
      回放 2026-10-13/10-14 两个真实交易日，三池数字与存量真实工件逐日一致（39/11/24、70/10/19）；
      全市场快照 6 页取完 5580 只、无重复无缺失；快照价与库内收盘价 8/8 一致（收盘后生成成立）；
      池规模实测 39~113 只，**30/50/80 三档均可达**。未改任何生产代码。
- [x] **Step 2 建立行业映射**（**已完成 2026-10-18 批次 36**）：`index catalog` + `index constituents` 反查落库
      （migration `018_sector_memberships.sql`，设计预写的 `016_candidate_pools` 未采用——池工件为文件工件，
      落库的是反查表），闭合 P2-5 残余。真实冒烟：catalog 320 条 / constituents 29 条 / 全链 2 指数 39 membership
      落库 + 工件 + 幂等重放（`evidence/batch-36-candidate-pool-2026-10-18/report.md`）。
- [x] **Step 3 L0/L1 工具与测试**（**已完成 2026-10-18 批次 36**）：注入 runner 的离线测试（`tests/test_candidate_pool.py`）
      钉住分页完整性：total 漂移、**短页提前拦截**（返回条数 < size 且未达 total 即 blocked，不只依赖停止条件）、
      重复 thscode、overshoot；失败降级与不完整分页 fail-closed。
- [x] **Step 4 L2 板块归属接线**（**已完成 2026-10-18 批次 36**）：映射层落库 + 池成员携带板块归属；
      板块强弱排序复用 regime/sector_stage 既有函数，未新建排序器。
- [x] **Step 5 L3 结构准入接线**（**已完成 2026-10-18 批次 36**）：复用 `structure.py` +
      `build_structure_feature_snapshot`；特征输入改读**冻结 `daily_bars`**（设计原文为逐只拉 market history——
      库内前复权 bar 已带 provenance，更 point-in-time 安全且不受限流影响，偏差已记录于证据文档）。
      `unknown`/样本不足不进池，显式 `insufficient_history`。
- [x] **Step 6 工件契约与不可变性测试**（**已完成 2026-10-18 批次 36**）：同 as_of 逐字节幂等、内容冲突拒绝、
      blocked 传播（sector_map 缺失 → 整体 blocked 零成员）、observation-only 对抗测试（买点/仓位/止损/动作字段
      注入即拒绝）、换手率/量比/市值 grep 级断言。
- [ ] **Step 7 开关接入**（⏳ **批次 36 划出**：进 pre_scan 必须改 `v2_pipeline.py`/`signal_input.py`，
      本批明令不触碰；在 pre_scan 消费批次一并接线）：走 `automation.local.yaml` 新增段，**默认关闭**；
      池只作为**附加观察池**进 pre_scan，不自动生成 action，不替换 watchlist。
- [ ] **Step 8 真实样本验收**（⏳ 时间门）：连续 ≥3 个真实交易日，与人工 watchlist 对比并记录差异原因。

**Files（草案，开工前必须复核未与当前批次冲突）：**

- Create: `panfeng/screening/`（**已拍板 B**，2026-10-15，见第九节第 3 问）：
  `__init__.py`、`universe.py`（L0）、`cross_section.py`（L1）、`sector_map.py`（L2，顺带闭合 P2-5 残余）、
  `pool.py`（编排 + 冻结工件 + blocked 传播）
- Create: `tools/build_candidate_pool.py`
- Create: `tests/test_candidate_pool*.py`、`tests/test_sector_map.py`
- Create migration: `panfeng/storage/migrations/016_candidate_pools.sql`（仅当需独立表；优先复用 `universe_snapshots`）
- **不修改**：`configs/watchlist.yaml`、`configs/automation.yaml`、
  `panfeng/automation/signal_input.py`、`panfeng/automation/v2_pipeline.py`
  （后两者当前有其他线程在改，绝不触碰）

## 八、验收门（任一不满足即不得宣称可用）

- 任一层数据源 `blocked` → 整体 `blocked`，产出原因，不猜测、不降级为「部分可用」。
- 池内每只必须有合法 `structure_stage` 或显式 `insufficient_history` 排除；`unknown` 不得当通过。
- 涨停、跌停、停牌、ST 必须被排除或显式标注不可交易。
- 候选池不得输出买点、仓位、止损或任何账户动作（研究层边界，需对抗测试钉死）。
- 同 `as_of_date` 不同内容拒绝覆盖；相同输入重跑逐字节一致。
- **分页完整性断言**：翻页必须持续到「返回条数 < size」，`total` 与实收条数不符即 `blocked`
  （回放只验证了单页场景，极端行情日三池可能超过 200）。
- **换手率、量比、市值不得出现在任何筛选规则中**（当前数据源不可得，用了就是伪造）。
- 报告阶段不得临时联网：候选池必须是前一日收盘后冻结的工件。

## 九、未决问题（需老大拍板）

**已由 Step 1 回放验证给出答案（不再是未决）**：

- ~~池规模上限~~ → 实测 39~113 只可控，**建议默认 50**（涨幅 ≥5% + 成交额 ≥2 亿 → 55 只，
  再经板块与结构准入自然收敛）。
- ~~`market snapshot --limit` 上限~~ → 实测 **1000 可用**，全市场 5580 只需 6 页；
  `symbol list` 单次 6000 即可取完全集（比预估更省）。

**仍需拍板：**

1. ~~候选池能否自动进入 watchlist 通道~~ → **不进（老大 2026-10-15 拍板）**：候选池只做附加观察池，
   人工确认后才追加到 watchlist；保持 watchlist 人工权威与可回溯性，绝不让自动池污染人工清单。
2. ~~每日固定配额消耗~~ → **暂时不限制（老大 2026-10-15 拍板）**：全市场快照 6 次 +
   池内数十只 `market history` 的日耗配额先放开，待真实样本跑出后再评估是否要节流。
3. ~~代码落位~~ → **B：新建 `panfeng/screening/`（2026-10-15 拍板）**。
   老大规则：单文件 → 并入 `regime/`；大模块 → 新目录。实测估算本实现是 **4 个模块、
   约 800~1000 行生产代码**（L0 取数 / L1 粗筛 / L2 板块映射 / 编排+冻结工件，另加 CLI 与测试），
   属「大模块」→ 按规则走 B。依据见下方「代码落位释义」。
4. **换手率/市值不可得** —— 影响/建议/依据见**附录十一 A**（结论：接受，只用绝对成交额+成交量做流动性下限）。
5. **退市判定** —— 影响/建议/依据见**附录十一 B**（结论：实现前必须一次性确认退市股是否出列表，不猜默认）。
6. **涨停池题材是自由文本** —— 影响/建议/依据见**附录十一 C**（结论：定位为辅助题材标签，不进主分类）。
7. ~~强势入池口径~~ → **默认 涨幅 ≥5% + 成交额 ≥2 亿（→55 只，老大 2026-10-15 采纳建议）**；
   ≥3% + ≥2 亿（→113 只）作为可调宽档，弱势日候选池为空属预期内、非 bug。依据见附录十一 D。

### 代码落位释义（回答老大「什么意思」）

「代码落位」= 候选池这套新逻辑（L0 取全集 / L1 横截面粗筛 / L2 板块归属 / L3 结构准入 / 生成冻结工件）
**物理上放在 `panfeng/` 包的哪个位置**。两种选择：

- **A. 并入现有 `panfeng/regime/`**：新增一个模块，如 `panfeng/regime/candidate_pool.py`。
  `regime/` 已装大盘状态、板块阶段、个股结构（`market_regime.py`/`sector_stage.py`/`structure.py`），
  正好是 L2/L3 要复用的；且符合 v2 实施计划「代码按领域职责进入现有包、不新建平行顶层目录」的硬规则。
- **B. 新建顶层包 `panfeng/screening/`**：单独放这套逻辑，目录干净、与现有模块零耦合。

**为什么需要你拍**：它决定未来维护时这套逻辑跟谁挨着、是否会抢 `regime/` 的导入/命名空间，
以及是否踩 v2 目录约定（约定明确禁止 `panfeng/v2/` 这种平行代码树；`screening/` 虽不是 `v2/` 但精神上也是新顶层包，有争议）。

**现实冲突点（必须知道）**：另一线程正在改 `panfeng/regime/`（它新增了 `intraday_support.py`，
还在改 `signal_input.py`/`v2_pipeline.py`）。选 A 把候选池也塞进 `regime/` → 实现时须跟该线程负责人对齐、确认不撞文件；
选 B 新目录反而零重叠、最不易冲突，但代价是踩目录约定。

**最终拍板（2026-10-15）：B（新建 `panfeng/screening/`）**，依据：

1. **规模证据**（wc -l 实测现有可比模块）：`structure.py` 481、`build_research_observation.py` 335、
   `sentiment.py` 287、`sector_sync.py` 199——现有单模块 30~481 行。候选池含四块独立职责
   （L0 universe 取数 ≈150 / L1 横截面粗筛 ≈250 / L2 板块映射 ≈200 / 编排+冻结工件 ≈250，
   另 CLI ≈120），合计约 **900~1000 行 + 测试**。塞进 `regime/` 单文件会成千行大杂烩；
   拆成 `regime/` 下 3~4 个文件又让该包「Market and sector state classification」的语义失真
   （选股不是状态分类）。
2. **线程安全**：另一线程正在改 `regime/`（`intraday_support.py` 等），B 与其零重叠。
3. **约定处理（不静默违规）**：v2 计划明文禁止的是 `panfeng/v2/` 这种**按版本**的平行代码树
   （`00-v2-implementation-plan.md:7`、`end-to-end/README.md:16`）；`screening/` 是**按领域**的新包
   ——「全市场选股」在现有 7 个包（data/indicators/regime/strategies/risk/reports/dashboard）里
   没有归属地。开工时须向批次负责人报备此扩包决定并在本文档留痕。

## 十一、三问的影响 / 建议 / 依据（2026-10-15 老大问，附在分析里备查）

### A. 换手率 / 量比 / 市值不可得

- **影响什么**
  - 粗筛的流动性维度只能用绝对指标（`turnover` 成交额元、`volume` 成交量），无法用换手率 / 量比
    （需流通股本归一化）或市值做排除或排序。
  - 流动性下限是「规模无关」的：小盘股需真实放量才过 2 亿，大盘股在低换手率下也容易过 →
    候选池天然偏向中大盘、流动性好的票。这与「强行业内部选股」目标不冲突（要的是可交易、可买够量的票）。
  - 无法在粗筛阶段用换手率区分「高换手投机」与「低换手机构」两种资金性质。
  - **不影响**：ST/次新/停牌/涨跌停排除（不依赖这些字段）；板块归属（走 `index`）；结构层（走
    `market history` 单标的，若单标的接口自带换手率可后置到 L3 个股精筛，不进 L1）。
- **建议**：**接受**，不另找数据源、不阻塞方案。流动性下限一律以成交额（元）为旋钮
  （≥2 亿→1500 只，再叠强势+板块→30~80，已实测收敛）。换手率只可能在 L3 个股层作为非强制加分项，
  且依赖 `market history` 单标的是否提供该字段。
- **依据**
  - 实测证据（report 第六节 2）：快照五字段写死，换手率/量比/市值确实不可得。
  - 设计是**排除式而非打分式**，不需要归一化活性指标；成交额阈值本身已把噪声压住（第四节 39~113 收敛成立）。
  - 替代指标存在：成交额（元）与成交量均可用且已用于有效阈值。
  - 成本：为换手率接第二数据源会撞来源闸门与多源冲突裁决（第十节），收益远低于成本。

### B. 退市判定要不要单独确认

- **影响什么**
  - universe 的 `end_date` 全为空（report 第六节 5），无法用 `end_date` 判退市。
  - 未知风险：退市标的是否根本不出现在 `symbol list` 输出，本次未验证。两情形后果不同：
    - 若退市股根本不出列表 → 无影响（自然剔除）。
    - 若退市股仍在列表且 `end_date` 空 → 混入全集，粗筛可能收进「死代码」，并在 L1 快照 / L3
      `history` 调用时返回空 → 要么污染观察池，要么造成 `partial` / `blocked`。
  - 关系候选池数据卫生，以及 L1/L3 喂入坏 code 的健壮性。
- **建议**：**实现前必须做一次一次性确认**（成本极低），不在未知上写默认逻辑。具体：取一只已知退市股
  （如已退的 *ST 个股），用 `symbol list` 当日或任一历史日回放，实测它是否出现、若出现 `end_date` 是否为空。
  - 若确认「退市股不出现在列表」→ L0 无需额外代码，依赖 universe 全集本身即可。
  - 若退市股仍在列表 → 在 L0 加 fail-closed 守卫：「code 不在当日 `universe_snapshots` 视为退市剔除」，
    并以 `list_date` + 全市场快照缺失双判，不猜默认值。
- **依据**
  - report 第六节 5：`end_date` 全空、退市判定未验证，属已知未知数。
  - 项目 fail-closed 原则：不猜默认值，链路残缺显式标 `blocked`，不得降级为「部分可用」。
  - 风险代价：一只死代码进池会污染观察池、浪费 `history` 配额；确认成本仅一次 CLI 调用。

### C. 涨停池题材噪音容忍度

- **影响什么**
  - 涨停池 `limit_up_reason` 是自由文本（例："业绩预增+覆铜板+黄金采选"），不是标准行业分类（report 第六节 3）。
  - 容忍度高（直接当板块标签）→ 板块分布碎片化、不可聚合、不可比，板块强弱排序失真。
  - 容忍度低（一律丢弃）→ 丢掉「当天为何涨」的强信号，浪费涨停池自带题材信息。
  - 定位提醒：涨停池本身只能做「板块热度归因 + 次日候选」（report 第五节），不能进当日买点池，
    故题材信息的用途是**归因/标签**，不是分类键。
- **建议**：**定位为「辅助题材标签，不进主分类」**，容忍度如下——
  - 主板块归属：唯一权威源 = `index catalog` + `index constituents` 标准行业/概念指数；
    板块强弱排序只认标准指数内相对强弱。
  - `limit_up_reason`：原样挂在候选个股的 `screen_reason_codes` / 题材字段，仅供人工浏览与次日验证，
    **不参与板块排序计算，也不做解析拆分成标准板块**（解析成本高于收益且易错）。
- **依据**
  - report 第六节 3 + 第五节：自由文本非标准分类，必须映射到 `index`；涨停池只适合做归因标签而非分类键。
  - 设计同源闸门：单一权威源（`index catalog`）避免多源冲突裁决；题材自由文本恰恰是多源噪音源。
  - 收益成本：保留原样文本成本 ≈0，解析成标准板块需维护映射表且易错，故不解析。

### D. 强势入池口径（涨幅 + 成交额阈值）

- **待选口径（实测，report 第四节）**
  - 涨幅 ≥5% 且 成交额 ≥2 亿 → **55 只**
  - 涨幅 ≥3% 且 成交额 ≥2 亿 → 113 只
  - 涨幅 ≥5% 且 成交额 ≥5 亿 → 39 只（更严，偏核心龙头）
- **建议（已采纳）**：**默认 涨幅 ≥5% + 成交额 ≥2 亿**，→55 只；≥3%+≥2 亿作为可调宽档。
- **依据**
  - 语义匹配：候选池定位「强行业内部选股 / 强股观察」。≥5% 当日涨幅是明确强势信号，可过滤纯 beta 漂移
    （大盘涨 1% 个股跟涨 2~3%）；≥3% 会收进大量 beta 跟随票（113 只），噪声大。
  - 下游会再砍：L2 板块相对强弱 + L3 结构准入（structure_stage）会把 55 再砍到 30~50，落目标带内；
    若从 113 起步，源头噪声高、下游要砍更多。
  - 其他入池路径已兜底突破股：L1 保留条件是「任一命中即入池」，涨停/跌停/炸板池、龙虎榜、异动榜、
    热榜、强势板块成分都会网住真正启动但未达 +5% 的票 → 纯动量门槛设 5% 不漏"涨 3~4% 但板块强+结构好"的票。
  - 流动性下限 ≥2 亿保留：10 万模拟账户下，成交额 <2 亿的票买不够量 / 冲击成本不划算。
  - 观察池要高信噪比：候选池不进 watchlist、只做人工辅助观察，55 比 113 更便于浏览，
    符合「辅助但不喧宾夺主」。
  - 弱势日为空属预期内：≥5% 在 market_state=weak（如 2026-10-15 当日 4 板块全 retreat）可能收不到几只甚至为空，
    但空池与「0 动作根因 = 板块 retreat」一致，非 bug；若担心太空可放宽到 ≥3%，口径是配置旋钮不锁死。

## 十、明确不做

- 不做综合评分、多数投票或加权排序替代证据优先级。
- 不自动生成研究假设（thesis）。
- 不引入 westock / wind 作为第二主源（非 panfeng 主源，且会撞来源闸门与多源冲突裁决）；
  alphapai 类内容只能喂研究层叙述，三要素缺一即 `unverified`，不许提升信号阶段。
- 不跑 `data sync` / `data init`，不把全市场历史面板当作可得资源。
- 不在 heartbeat 主链内插入本步骤；不改动其他线程正在编辑的文件。
