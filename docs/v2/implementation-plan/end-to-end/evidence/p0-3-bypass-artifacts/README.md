# P0-3+ 批次①：旁路产物消费盘点（2026-10-12）

TODO.md P0-3 段末立项条目的第①步：盘点 signal-scan / opportunity_pool / v1 日报
三类旁路产物的全部消费方，区分**透传展示**（dict 原样流过，无键级判断，不需要
规范 DTO）与**键级业务判断**（读了字段做 if/匹配，是规范接入的真实对象）。

结论先说：**键级消费点共 5 处，透传展示 4 处；`reports/compat.py` 生产代码零调用**
（唯一 import 是它的测试）。没有发现"悄悄读字段做决策"的隐藏消费点。

## 一、signal-scan 产物（`signal-scan-pre.json`/`.md`）

生产者：`tools/signal_scan.py:255`（离线）+ `panfeng/automation/heartbeat.py:524-532`
（生产链只写 pre；final_scan 已随 v1 日报停产删除）。形状由
`reports/snapshot.py:1438`（`SIGNAL_V1_KEYS` exact-keys）钉死。

| 消费方 | 位置 | 类型 | 键级判断内容 |
|---|---|---|---|
| heartbeat probe 候选选择 | `heartbeat.py:579-621, 804-806` | **键级** | `classification == "tomorrow_confirm"`、`reason_codes` 含 `intraday_confirmation_missing`、`source_status.intraday.allowed` |
| snapshot 建 opportunity_pool | `reports/snapshot.py:1135-1166, 1169-1188` | **键级** | `classification == "reject"` 决定 pool status；source gate 重建 |
| 离线 `data/reports/signals.json` | 无生产代码消费方 | 透传 | —（README 用例/backtest 除外） |

## 二、opportunity_pool

生产者：`reports/snapshot.py:1135-1166`（自 v1 signal artifact 投影，候选 dict
原样冻结）。

| 消费方 | 位置 | 类型 | 说明 |
|---|---|---|---|
| `reports/daily.py` | `:39-46, 75-78` | **键级** | `_action_type_for(classification)` 决定 candidate_actions |
| `reports/render.py` | `:16-157` | 透传 | markdown 计数/表格 |
| `reports/review.py` | `:81-195` | **键级** | candidates + final_actions 复盘匹配/结果分类 |
| `dashboard/service.py` | `:204-218` | 透传 | pydantic 模型重建（与 P0-2"dashboard 透传层保持 dict"结论一致） |
| `reports/compat.py` | `:292-308` | **键级** | fail-closed 形状校验 + 适配（保留为只读兼容） |

## 三、v1 日报工件（2026-09-18 停产）

| 消费方 | 位置 | 类型 | 说明 |
|---|---|---|---|
| `dashboard/artifacts.py` | `:23-146` | 透传 | 只读展示 |
| `tools/review_signals.py` → `reports/review.py` | `review.py:81+` | **键级** | 复盘匹配 |

`panfeng/reports/compat.py` 本身：生产代码零调用方，唯一 import 是
`tests/test_v1_compat.py:10-13`。

## 四、对批次②③的含义

- **批次②（规范接入）的真实范围**只有 5 个键级点：heartbeat probe 选择、
  snapshot pool 构建、`reports/daily`、`reports/review`、`compat` 适配器。
  建议形态：候选 dict 经 `StrategyCandidate.from_dict` 或声明式 adapter，
  classification/reason_codes 的判断改读 DTO 字段；`deserialize_decision_bundle_payload`
  已是现成的统一入口形状。
- **透传层不动**（render/dashboard/artifacts），与 P0-2 收口结论一致。
- v1 日报已停产：review 链是唯一键级消费，接规范形状时以只读兼容为先，
  不复活生产。

## 五、本批未做（已探明路径）

批次②③（改动本身）未实施——本报告只交付盘点。实施时以上表 5 处为唯一
改动面，逐点配回归。
