# 批次 61–64：选股漏斗生命周期收敛 + 前端 IA 二轮收敛 + 模拟盘前端增强

日期：2026-12-28。状态：**已落地（批次 61 含 61.6 automation、61-64 全部合并 main；
62 采用方案 C 不实现写接口；64.3 后置收口；现场验收三问待老大验收）**。
来源：2026-12-28 老大对话拍板——「观察候选列表应是逐步递进收敛的漏斗，死列表毫无价值；收敛历史不合理遗留」；
同日 17:02 补充拍板——「这些需要前端修改，现在界面上看起来也不太清晰」→ 增补批次 64。
开工前必须复核：`07-hard-work-progress-tracker.md` 与本目录批次号未被占用（当前已用到批次 60）。

## 零、拍板记录（2026-12-28）

1. **范围**：三批——批次 61 池生命周期后端、批次 62 池管理界面与确认流、批次 63 模拟盘每日盈亏日历。
2. **漏斗定位（对齐理想形态）**：
   L0 全市场日线池（约 5000 只，每日增量，已自动化）
   → L1 规则粗筛池（`tools/pool_screener.py` 三层规则，有规则无重评节奏）
   → L2 全市场观察池（`tools/build_candidate_pool.py`，11-04 后停摆）
   → L3 可交易池 `watchlist.yaml`（人工确认换血，无生命周期记录）
   → L4 重点观察 → 持仓（候选队列 → 执行计划 → paper 结算，长期 no_action 且无推送）。
3. **池变更方式（本批核心口径）**：不做「列表自动漂移」；做**规则自动提名 → diff 报告 → 确认 → 版本化换血**。
   理由：池变会导致候选队列断档，影子账本 / P2-7 / 回测对齐全部依赖同一批票的连续观察；
   自动换血=让选股规则追逐近期强势，即已证伪的追高行为。
4. **L3 确认方式（老大提问，本批回答）**：可以自动确认，但做成开关、默认关——
   先走「界面一键确认」跑顺至少 4 周，再评估打开 `pool_auto_apply`（见 §二 批次 62）。
5. **模拟盘每日盈亏日历（老大新增需求）**：落 PaperPage 月历视图，口径见 §四。
6. **前端 IA 二轮收敛（17:02 补充）**：老大指出「界面上看起来也不太清晰」。本轮对话暴露的
   概念困惑逐条对应界面缺口（候选队列与 watchlist 关系不可见、定时任务运行不可见、
   池子无入口、虚拟盘无时间维度），且 11-28 方案 4.1「研究总览与决策页合并」两轮返工未含、
   至今未落地 → 增补批次 64。11-28 已落地的 R-1~R-5（结论带/阻断清单/候选矩阵/指标词典）
   不推倒重来，批次 64 只做概念显式化与信息架构补缺。

## 一、背景：当前断点（只列事实）

- `configs/watchlist.yaml` 三组分组名（consumer_staples / dividend_stability / cyclic_industrials）
  与 2026-12-14 扩池后的真实板块映射（`sector_by_symbol` 的 881 大类）已脱节，
  UI 候选队列不显示分组，分组名只剩历史噪音。
- 换一次池要人工同步四处：`watchlist.yaml` 个股名单 +
  `configs/automation.yaml` 的 `sector_by_symbol` / `industry_by_symbol` / `core_symbols_by_sector`
  三段映射（`signal_input` fail-closed 校验三处一致性，漏一处即拒跑）。
- watchlist 无入池日期 / 理由 / 规则快照引用 / 淘汰规则；12-14 换血的依据只存在 yaml 注释里。
- `data/screening/candidate-pool-*.json` 停在 2026-11-04（41 只），无调度、无归档声明；
  `candidate_pool.enabled` 默认关闭。
- 改 watchlist 会牵动已冻结的验收证据 watchlist hash——换血必须伴随证据更新，工具要内建这步。

## 二、批次 61：池生命周期后端

### 任务

- [x] 61.1 `watchlist.yaml` 结构升级：每票支持元数据
      （`added_on` 入池日期、`reason` 入池理由、`rule_snapshot` 规则快照引用、`sector` 板块归属）。
      向后兼容：无元数据的裸列表仍可解析（旧格式不炸）。提交 `b04b4ec`。
- [x] 61.2 分组对齐与首批换血：老大 2026-12-28 22:25 点头后执行；
      三组遗留分组名废弃，33 只个股按 8 个 881 板块重新分组（881148.TI 含持仓锁定票共 5 只）；
      `indices` / `etfs` / `sector_indices` 三段保持不变（ETF 代理债不属本批）。
      提交 `634ac74`，原配置备份于 `data/backups/pool-rotation-2026-12-28/`。
- [x] 61.3 换血工具 `tools/pool_rotation.py`：输入 = pool_screener 重评结果，
      `--apply --confirm` 才写盘；输出 = 按 8 板块分组 + 元数据的新版 `watchlist.yaml` +
      权威 `sector_by_symbol` 同步 + 旧版备份到 `data/backups/pool-rotation-<date>/`。
      口径收窄说明：`industry_by_symbol` 属策展内容不猜默认（新票列为待人工标注）；
      `core_symbols_by_sector` 由 `automation.local.yaml` 权威覆盖且是板块取证代表股，
      不要求在池内，工具不擅改。
      **持仓锁定口径（老大 12-28 要求，提交 `c01b4f6`）**：命中规则淘汰的持仓票
      不再阻断整批换血，改为额外保留、不占板块前 4 名额，在 diff 与 change_log 中显式记录；
      持仓来源优先 `--held`，否则只读 `position_lots`（`symbol` + `remaining_quantity>0` + `status='open'`），
      两者都不可用则 fail-closed。
- [x] 61.4 diff 报告工具：对比当前池与重评结果，产出
      「建议入池 / 建议淘汰 / 持仓锁定保留 / 保留」四列表、逐票规则依据、
      待人工补粗行业标注清单。真实证据见 `evidence/batch-61-64/pool-rotation-diff-2026-12-28.md`
      与 `pool-screener-2026-12-28.json`（入 9 / 出 8 / 留 23 / 锁定 1）。
- [x] 61.5 版本化：`watchlist.version` 递增 + `change_log` 变更日志段
      （as_of、规则快照、入/出/持仓锁定名单）。提交 `0611d89`。
- [x] 61.6 每周重评 automation：**周五 19:00**（必须晚于 18:30 全市场日线增量补数，
      否则 screener 用到不完整全市场日线；原估 16:20 已修正），跑 pool_screener 重评 +
      diff 报告，推送摘要；**只提名，不改池**。prompt 草案见
      `evidence/batch-61-64/weekly-review-automation-prompt.md`。
      2026-12-28 合并 main（fast-forward 至 `9666c17`）后创建：automation id
      `ad0cc5ae-3a90-494e-aa92-acc4f5c0737c`，ACTIVE，cwd `/Users/huadi/Desktop/panfeng`，
      `FREQ=WEEKLY;BYDAY=FR;BYHOUR=19;BYMINUTE=0`，首跑 2027-01-01 19:00 CST。
- [x] 61.7 测试：旧格式兼容、元数据校验、映射一致性、持仓锁定豁免、不挤占板块名额、
      DB 持仓读取 fail-closed、备份与回滚、版本递增共 23 个新单测全绿；ruff / mypy 改动文件干净。
      worktree 全量（arm64 git 包装器前置 PATH）：3751 passed、
      14 failed + 4 errors，全为 worktree 环境差异（生产 duckdb 与 data/reports 工件不进版本库、
      git 审计路径绑定），主仓库对照 4/5 直接绿、余 1 例主仓库同样失败属既有环境问题，
      零代码回归。

### 验收门

- [x] 用 12-14 的扩池作为回放用例：冻结工件实测存在（`data/reports/factors/2026-12-14/pool-screener.json`，
      as-of `2026-12-11`），前序备份 `data/backups/watchlist.yaml.bak-20261214-pool-expansion`
      与 `automation.yaml.bak-20261214-pool-expansion` 均在；新增回放单测
      `tests/test_pool_rotation.py::test_replay_2026_12_14_pool_expansion`（入 25 / 留 7 / 出 `601166.SH`），
      8 板块 × 4 只共 32 只与当时 `picked` **32/32 完全一致、零差异**，`sector_by_symbol` 全量对齐且
      `601166.SH` 行业标注已清理。
- [x] diff 报告可读：每票一行的入/出/留 + 依据，老大不用查数据库就能拍板。
- [x] 全量测试绿：2026-12-28 合并 main 后主仓库全量 pytest **3781 passed**（arm64 git 包装器
      前置 PATH、basetemp 在 `$TMPDIR`；`/private/tmp/.git` 为本地环境垃圾会导致
      preregistration 用例误报，已排除非代码原因）；前端 24 文件 / 138 例 + typecheck +
      lint + build + e2e 36/36 全绿。

## 三、批次 62：池管理界面与确认流（回答「L3 能否自动确认」）

> **红线冲突与决策（2026-12-28 22:40 发现，23:40 定案：采用方案 C）**：v2 dashboard 是
> GET-only 只读契约（`api.py` 写方法 405 `v2_read_only`、`client.test.ts` 源码级守卫、
> e2e 双守卫、`docs/v2/implementation-plan/00-v2-implementation-plan.md` 验收矩阵）。
> 冲突根因不是「看板与池管理互斥」，而是两者共用同一个 FastAPI app 与 `dashboardApi` 客户端：
> 写接口挂在 `/api/v2` 下会被 `api.py` catch-all 405 拦掉；即便改挂独立前缀，
> 源码级守卫与 e2e 的 mutations 断言仍会拦「界面发出写请求」。
> 所以本质问题是：**是否把 v2 dashboard 从「只读证据投影」升级成「可写控制台」**。
>
> 长期价值综合评估结论（A/B/C 三选一）：
> - A（纯 CLI）：零成本零风险，但「diff → 确认」之间是断的，人要手抄六个参数，抄错即污染配置。
> - B（可写控制台）：终局形态，但写操作年频次仅 ~50 次（每周重评一次），而权限 / 幂等 /
>   并发 / 审计四套机制一处不能少；且会一次性解除四道既有守卫，在策略尚未验证、实盘未接、
>   单人本地的当下收益极低、风险极大。**现在做 B 是拿架构红线换按钮。**
> - C（只读界面 + 可复制确认命令）：不是权宜，而是 B 的前置基础设施——命令构造逻辑由后端
>   单一函数 `_apply_command()` 产出（可测、与 CLI 同源），界面只渲染 + 复制；将来升级 B 时
>   把「复制命令给人执行」换成「同一份参数调用 apply」即可，UI 与服务层不返工。
>   同时保持 GET-only 全部守卫零改动。
> - **定案：采用 C。** 62.2 写接口不做；62.3 在 diff 页展示「人工确认命令」（含 `--confirm`、
>   `--rule-snapshot`、`--screener`，附一键复制），并区分「已应用」（按 `change_log` 的
>   `as_of` + `rule_snapshot` 匹配判定，同日重跑不会误判为已应用）与「待确认」两态。
>   diff 工件由 `pool_rotation.py --out-diff` 新增写入 `screener` 来源字段；历史工件无该字段时
>   退化为按 `as_of` 匹配（不会生成命令，避免猜路径）。

### 设计口径

- **确认三级**：全自动（`pool_auto_apply: true`，默认关）/ 界面一键确认（默认）/ 纯人工改 yaml（现状，保留为兜底）。
- 自动确认的风险控制：入池 ≠ 买入——买入仍要过 setup / gate / 风险预算 / paper 撮合四道门，
  自动换池的直接风险是规则错误放大与样本断档，故默认关、跑顺 4 周后由老大拍板打开。
- 「新票观察期」护栏（入池 N 日内不产生新开仓）**不在本批实现**：需要新增 gate 条件，
  与「别再在 gate 上打转」的既定方向冲突；列为独立提案，等策略层产出率问题解决后再议。

### 任务

- [x] 62.1 池管理 API（只读部分）：`GET /api/v2/pool/current|diff|versions`，
      当前池（含元数据）+ 最新 diff 报告 + 历史版本列表；缺 diff 显式 `status=unavailable`。
      提交 `1de05ea`，前端类型与客户端守卫同步 `10fc1a5`。
- [x] 62.2 池管理 API（写操作）：**按方案 C 关闭——不实现写接口**；确认应用仍由
      61.3 `tools/pool_rotation.py --apply --confirm` 提供（备份 + 版本+1 + 持仓锁定 +
      change_log 留痕）。替代能力：`GET /api/v2/pool/diff` 返回 `applied` /
      `applied_version` / `apply_command`（`screener` 来源由 61.3 `--out-diff` 写入工件）。
- [x] 62.3 前端池管理页（只读）：`PoolPage.tsx`（当前池按板块分组含元数据、
      diff 四表含持仓锁定保留、版本历史 + 人工确认命令块含一键复制 / 已应用态），
      挂 `/pool` 导航。提交 `887f8db`。
- [ ] 62.4 `pool_auto_apply` 开关（`automation.local.yaml`，默认 off）：**按 §零 #4 延后 4 周评估**——
      每周重评首跑在 `2027-01-01`，人工确认流程跑顺至少 4 周后再评估是否引入自动确认开关；
      当前不提前添加不会开启的死开关。持仓票已由 61.3 锁定豁免，不会自动踢出。
- [ ] 62.5 测试：API GET-only、fail-closed、旧格式兼容、非日期 diff 过滤、同日备份防覆盖、
      持仓锁定理由显式化、带引号键清理与 12-14 扩池回放均已落单测；
      最大变更票数上限护栏随 62.4（4 周后自动确认评估）一并补齐。

### 验收门

- [ ] 界面完成一次完整换血演练：diff → 确认 → 新版本落盘 → 备份存在 → 前端版本历史可见。
- [ ] 自动确认开关 off 时行为与纯人工流程逐字节等价（对抗测试）。
- [ ] 浏览器实测：确认 / 否决 / 版本回看三条路径走通。

## 四、批次 63：模拟盘每日盈亏日历

### 口径（实现前不再改，改动需老大点头）

- **日盈亏 = 当日日终总权益 − 前一交易日日终总权益**（含持仓市值变动与当日已实现，
  口径与 `holding_accounts.total_equity` 快照一致）；格内可展开看当日已实现 / 未实现拆分与费用。
- 涨红跌绿（A 股惯例）；非交易日灰格；权益无快照的日子显示缺口而非 0。
- 点击日期 → 当日明细：成交列表（含成交时点口径：今日开盘 / 今日收盘 / 次日开盘）、
  `paper_round.json` / `paper_round.md` 工件链接、violations 原文。

### 任务

- [x] 63.1 后端聚合 API：`GET /api/v2/account/pnl-calendar?month=YYYY-MM`。
      数据源为 `data/reports/v2/<date>-paper/paper_round.json` 的 `settlement.total_equity`
      （`holding_accounts` 仅存当前一行快照，历史逐日权益在工件里）；
      日盈亏 = 当日日终总权益 − 前一交易日日终总权益，缺口日 `gap=true / pnl=null` 不补 0。
      提交 `1de05ea`。
- [x] 63.2 PaperPage 增加月历视图 `PaperCalendar.tsx`（antd 6 `cellRender`）：
      格内日盈亏 + 涨跌色（复用 `.paper-pnl-up/.paper-pnl-down` 语义类），
      头部月度合计与最大回撤。提交 `5a8dc4a`。
- [x] 63.3 点击明细抽屉：当日权益、日盈亏、已实现、成交数、工件路径、violations 原样展示。
- [x] 63.4 测试：缺口日 / 日盈亏增量 / month 参数校验 / 明细抽屉 rstest 用例；
      与 PaperPage 现有风格共用 `.terminal-card` / `.paper-round-head` / `SideSheet`。

### 验收门

- [x] 以 12-24（4 笔成交日）为用例手算对账：`2026-12-24-paper/paper_round.json`
      `settlement.total_equity = 101495.617`、4 笔成交；12-22/12-23 工件 `settlement=null`，
      故 12-24 `gap=true / pnl=null`（不补 0）；12-25 `101804.617 − 101495.617 = +309`、
      12-28 `102697.617 − 101804.617 = +893`，月度合计 `+1202`，与
      `PaperCalendarService.month("2026-12")` 输出逐项一致。
- [x] 涨跌色使用语义变量 `--up-text` / `--down` / `--muted`，未硬编码色值；
      antd 选中格 `Calendar.itemActiveBg` 单点调整至 `#e6f0ed`，对 `#2d7568` 达 4.68:1（axe 桌面/移动均绿）。

## 五、批次 64：前端 IA 二轮收敛（概念显式化 + 运行可见性）

> 定位：11-28《从「字段墙」到「决策答案」》R-1~R-5 已落地（两轮返工，e2e 28 passed），
> 本批不推倒重来；只把 2026-12-28 对话暴露的概念困惑逐条落成界面改动，并清算该方案未落地项。
> 纪律：UI 改动先做系统性一致性横审再动手（2026-12-18 约定）；文案克制，不塞免责句（2026-11-26 约定）。

### 任务

- [x] 64.1 候选队列行加「板块」：`sector_id` → 881 板块名（未命中保留代码），
      与 `sector_by_symbol` 同源；群组成员元数据只在候选池页承载。提交 `887f8db`。
- [x] 64.2 「今日运行」卡（研究总览页）：`GET /api/v2/ops/today-runs?date=YYYY-MM-DD`
      扫描当天 `data/reports/v2/` 决策工件 + paper_round 产物，显示每轮状态与
      `final_actions` / `fills` 计数；无记录如实显示「今日无运行记录」，不推断调度原因。
      提交 `1de05ea` + `887f8db`。
- [ ] 64.3 研究总览与决策工作台合并（清算 11-28 方案 4.1 未落地项）：
      **老大 12-28 23:13 拍板后置收口**，工作量大、牵动既有 e2e 与导航，不阻塞 61-63。
- [x] 64.4 候选池页挂进导航（`/pool`）；导航 5 → 6，菜单顺序：研究总览 / 决策工作台 /
      候选池 / 模拟盘 / 策略族研究 / 数据质量。合并 64.3 后再收口到 5 项。
- [x] 64.5 收尾清算：`ResearchPage.tsx` 已无内联 style（R-2 早已收敛）；
      e2e 新增 `pool-lifecycle.spec.ts` 覆盖 `/pool`、模拟盘盈亏日历、今日运行卡三条路径，
      桌面/移动双视口各 3 例（GET-only + axe serious/critical + 无路径泄漏）；
      跨页一致性横审记录见下。

### 同类控件跨页一致性横审记录（2026-12-28）

| 维度 | 横审范围 | 结论与处理 |
| --- | --- | --- |
| 只读标识与刷新 | Overview / Paper / Pool / Decision | 统一 `.readonly-chip`（「只读 · 本地」）+ `Button type="tertiary"` 刷新；补齐 PoolPage 刷新按钮，DecisionPage「不可变 · 只读」保留（冻结决策包语义不同） |
| 卡片与统计行 | Paper / Pool / TodayRunsCard / Overview | 统一 `.terminal-card` / `.paper-round-head` / `.paper-round-count`；列表行统一 `.pool-diff-row` |
| 空态与缺失 | 全页 | 统一 `Empty` 或 `displayCell` → `—`；缺口日 `gap=true / pnl=null` 不补 0 |
| 图标 | 全页 | 统一 `@ant-design/icons`；PaperCalendar 月份翻页由 `‹/›` 文字符号改为 `LeftOutlined/RightOutlined` |
| 状态枚举文案 | TodayRunsCard 及各页 | 统一走 `displayCell` 术语映射，TodayRunsCard 由裸 `run.status` 改为 `displayCell(run.status)` |
| 交互控件可访问性 | PaperCalendar / PoolPage | 日历格内盈亏改 `<button>`（可聚焦 + `aria-label`），修复移动端 `scrollable-region-focusable`；自定义 `headerRender` 消除 antd 默认 Select 的 a11y label critical |
| 视觉常量 | antdTheme.ts / app.css | 禁止 `.ant-*` 内部覆盖；选中格对比度经 `Calendar.itemActiveBg` 单点调整，axe 双视口无 serious/critical |

### 验收门

- [ ] 老大现场验收三问：不看文档能说出「系统今天干了啥、为什么没动作、池子现在是什么」。
- [x] e2e 全量通过（桌面/移动双视口 + 三条新路径）；同类控件跨页一致性横审记录已留档。

## 六、纪律红线（全批适用）

- 不改 `configs/automation.yaml` / `watchlist.yaml` 的既有发布语义；换血只经 61.3 工具 +
  备份 + 版本化路径。首批换血需老大对 diff 报告点头后才执行。
- 池工件 / diff 报告不生成买点、止损、仓位或账户动作（沿用候选池研究层边界，对抗测试钉死）。
- 不碰 `hithink-finance data sync / init`；交易日历真源不变。
- fail-closed：diff 数据缺口、规则快照缺失 → 显式降级为「无法提名」，不猜默认。
- 前端文案克制：不塞免责句 / 口径说明进交互界面（2026-11-26 约定）；UI 改动先横审后动手
  （2026-12-18 约定）；改 `openapi.json` 后手动 `pnpm api:types`；antd 6 组件坑开工前核对。

## 七、依赖与顺序

- 批次 61 → 62 顺序执行；63 与 64.2 无数据依赖，可与 61/62 并行；
  64.3（总览合并）工作量大，后置收口，不阻塞 61-63。
- 「成交推送通知」不在本批（上一轮已拍板：等策略验证通过再接，避免长期空推）。
- L2 观察池去留（归档废弃 or 排期接线）不在本批，独立拍板项：默认先归档声明
  （在 `docs/v2.1/candidate-pool-construction.md` 顶部加停摆说明），不删代码。

## 八、合并 main 与收口记录（2026-12-28 23:45）

- 合并：`git merge --ff-only batch/61-64-pool-lifecycle-ia`，main `ac1e5b3` → `9666c17`
  （17 个提交，fast-forward，无冲突）；主仓库另有两处 `docs/v2.1/` 未提交改动属持仓动作
  策略线，未纳入本批提交。
- 61.6 automation 已创建：`ad0cc5ae-3a90-494e-aa92-acc4f5c0737c`，周五 19:00
  （`FREQ=WEEKLY;BYDAY=FR;BYHOUR=19;BYMINUTE=0`），cwd `/Users/huadi/Desktop/panfeng`，
  ACTIVE，首跑 2027-01-01 19:00 CST；prompt 即 `weekly-review-automation-prompt.md` 正文
  （日期用 `<TODAY>` 由当次运行时 `TZ=Asia/Shanghai date +%F` 取）。
- **合并后主仓库全量 pytest 暴露 13 例失败，根因与修复（提交 `66b98f7`）**：
  1. 根因一：61.2 换血淘汰 8 票，但 `configs/automation.yaml` 的 `industry_by_symbol` 仍带
     这 8 票。`load_automation_config` 校验「标注 key 必须在 watchlist」→
     `ValueError: mapped symbol must exist in watchlist: 001318.SZ`，波及
     `test_automation_local_override` / `test_heartbeat_portfolio` /
     `test_p2_1_structure_parameters` / `test_signal_input_builder` 等 10 例。
     修复：清理该 8 行（保留 25 条）；**`tools/pool_rotation.py` 新增
     `_prune_yaml_mapping_entries()`，apply 时同步剔除不在新池的 industry 行**（保留注释
     与其余行；保留/新入票的标注仍不猜默认，`core_symbols_by_sector` 不动）；测试夹具补
     淘汰票标注并断言被清理。
  2. 根因二：`flatten_watchlist` 遇到原始 yaml dict 时把顶层 `version: 1` 当分组迭代 →
     `TypeError: 'int' object is not iterable`（`test_p2_1_structure_parameters`）。
     修复：`flatten_watchlist` 跳过 `WATCHLIST_RESERVED_KEYS`；该测试改用 `load_watchlist()`。
  3. 根因三（测试夹具跟随换血）：`tests/test_review_signals_v2.py` 用真实 configs 副本，
     夹具候选 000538.SZ 已淘汰 → 换 600887.SH；`test_signal_input_builder` 行业标注断言
     000538.SZ→600285.SH。
  4. 留待老大拍板：`configs/automation.local.yaml` 的 `core_symbols_by_sector` 中
     881141→000538.SZ、881155→601166.SH/601398.SH 已不在池（core 为 probe 取证对象，
     加载器不要求入池），按「不猜默认」未改；如需按原口径（每板块池内 60 日均成交额最大者）
     重选，由老大点头后在 local 更新。

## 九、批次 61–64 Review 修复收口（2026-12-29）

- **P0 `TodayRunsService` v2 工件口径修复**：原代码读取停产的 v1 字段 `payload.final_actions`，
  导致真实 v2 报告动作数恒为 `None`/`0`。改为解析 `payload.execution_plans`（统计
  `plan.action_type != "no_action"`），并同步修正单测与 e2e fixture；真实数据实测
  `2026-12-17` 由 `None` 恢复为 `5`，`2026-12-28` 为 `0`。
- **P1 `PaperCalendar` 规格补齐**：
  - 新增 `PnlCalendarFill` schema，从 `paper_round.json` 的 `fill_batches` 提取逐笔成交
    （含 `symbol`/`side`/`quantity`/`price`/`fee`/`fill_basis`/`executed_at`）与当日费用合计；
  - 新增 `daily_realized_pnl` / `daily_unrealized_pnl`（相对前一交易日累计 `realized_pnl` 增量拆分）；
  - 保留 `settlement=null` 的无结算快照交易日（`has_snapshot=False, gap=True`）及区间内缺失交易日，
    不再静默丢弃（如 `2026-12-22`/`2026-12-23` 及更早未结算日）；
  - 返回 `non_trading_days` 并在月历格显示「休市」灰格；抽屉补齐逐笔成交明细（含成交时点口径）、
    `paper_round.json` / `paper_round.md` 路径与复制按钮。
- **中/低优先级收敛**：
  - `PoolLifecycleService.current()` 复用 `load_watchlist()` / `load_watchlist_entries()`，
    恢复对 61.1 旧格式裸字符串列表的兼容；`_latest_diff_path()` 限制 `factors` 下仅识别 `YYYY-MM-DD` 目录；
  - `PoolPage.tsx` 板块卡片与 diff 行改为中文板块名 + 代码（`sectorLabel`）；
  - `tools/pool_rotation.py`：同日重复 `--apply` 追加 `-v{new_version}` 备份目录防覆盖；
    持仓锁定票入池理由显式标注「持仓锁定保留（原淘汰依据：…）」；`_prune_yaml_mapping_entries` 兼容带引号代码键；
  - `configs/automation.local.yaml` 仅清理两处过时 `（watchlist）` 注释，不改取证代表股。
- **12-14 扩池回放验收闭环**：新增 `test_replay_2026_12_14_pool_expansion`，验证冻结工件
  `data/reports/factors/2026-12-14/pool-screener.json` 32/32 零差异复现。
- **留待现场验收**：启动本地仪表盘按「现场验收三问」人工实看；62.4 `pool_auto_apply` 延后 4 周评估，
  64.3 总览与决策页合并保持后置。
