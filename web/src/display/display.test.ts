import { describe, expect, it } from "@rstest/core";
import {
  displayCell,
  displayList,
  displayText,
  extractReportIdFromRun,
  fieldLabel,
  formatCleanNumber,
  formatClock,
  formatDate,
  formatDateTime,
  gateDisplayName,
  humanizeRequirement,
  keyOf,
  labelOf,
  mlModelStatusLabel,
  parseCompactUtcClock,
  resolveSymbolName,
  runKindLabel,
  shortPathLabel,
  sourceIdentityLabel,
  sourceProviderLabel,
} from "./index";
import { fieldExplanation, stageExplanation } from "./labels";

describe("formatDateTime — UTC+8, second precision", () => {
  it("converts a UTC Z timestamp with microseconds to Beijing time", () => {
    expect(formatDateTime("2026-11-13T09:31:17.348095Z")).toBe(
      "2026-11-13 17:31:17",
    );
  });

  it("converts +00:00 and +08:00 offsets", () => {
    expect(formatDateTime("2026-09-04T01:48:13.669447+00:00")).toBe(
      "2026-09-04 09:48:13",
    );
    expect(formatDateTime("2026-09-22T07:30:00+08:00")).toBe(
      "2026-09-22 07:30:00",
    );
  });

  it("rolls over the calendar day at the UTC midnight boundary", () => {
    expect(formatDateTime("2026-11-13T23:30:00Z")).toBe("2026-11-14 07:30:00");
    expect(formatDate("2026-11-13T23:30:00Z")).toBe("2026-11-14");
  });

  it("drops fractional seconds and pads a missing second", () => {
    expect(formatDateTime("2026-09-18T15:30:00.000000")).toBe(
      "2026-09-18 15:30:00",
    );
    expect(formatDateTime("2026-09-18T15:30")).toBe("2026-09-18 15:30:00");
    expect(formatDateTime("2026-09-18 15:30:00")).toBe("2026-09-18 15:30:00");
  });

  it("treats a timezone-less wall clock as local time (no silent +8)", () => {
    expect(formatDateTime("2026-09-04T02:00:00")).toBe("2026-09-04 02:00:00");
    expect(formatClock("2026-09-04T02:00:00")).toBe("02:00");
  });

  it("leaves date-only values and non-time strings untouched", () => {
    expect(formatDateTime("2026-09-04")).toBe("2026-09-04");
    expect(formatDate("2026-09-04")).toBe("2026-09-04");
    expect(formatDate("")).toBe("未提供");
    for (const raw of [
      "2026-08-29-close-20260829T070000000000Z",
      "v2-point-in-time-source:2026-09-04:close",
      "600460.SH",
      "condition_failed:core_setup_confirmed",
      "ma5_pullback_right_side",
    ]) {
      expect(formatDateTime(raw)).toBe(raw);
    }
  });
});

describe("labelOf / fieldLabel", () => {
  it("translates enums, factor names and reason codes", () => {
    expect(labelOf("right_side_confirmed")).toBe("右侧确认");
    expect(labelOf("ps_ttm")).toBe("市销率(TTM)");
    expect(labelOf("momentum_20d")).toBe("20 日动量");
    expect(labelOf("watch_only")).toBe("仅观察");
    expect(labelOf("no_action")).toBe("不操作");
  });

  it("translates prefixed composite codes recursively", () => {
    expect(labelOf("priority:watch_only")).toBe("优先级：仅观察");
    expect(labelOf("condition_failed:core_setup_confirmed")).toBe(
      "条件未满足：核心形态确认",
    );
    expect(labelOf("condition_passed:core_setup_confirmed")).toBe(
      "条件满足：核心形态确认",
    );
  });

  it("translates setup condition names and splits comma-joined required fields", () => {
    // setup_evaluator.py:286-288 把缺失的必需字段用逗号拼成一个后缀。
    expect(
      labelOf(
        "missing_required:intraday_vwap,last_above_intraday_vwap,new_low_15m,new_low_30m",
      ),
    ).toBe(
      "缺少必需条件：分时均价、现价在分时均价上方、15 分钟新低、30 分钟新低",
    );
    // condition_unknown 是"没证据"，绝不能翻成"未满足"。
    expect(labelOf("condition_unknown:intraday_not_making_new_low")).toBe(
      "条件未取证：盘中未创新低",
    );
    expect(labelOf("condition_unknown:reclaimed_vwap")).toBe(
      "条件未取证：收复分时均价",
    );
    expect(labelOf("condition_failed:reclaimed_vwap")).toBe(
      "条件未满足：收复分时均价",
    );
  });

  it("translates the 2026-11-13 decision-package vocabulary", () => {
    expect(labelOf("confirm_required_setup_evidence")).toBe("需形态证据确认");
    expect(labelOf("acceleration_risk_suspected")).toBe("疑似加速风险");
    expect(labelOf("candidate_not_today_actionable")).toBe("候选非今日可执行");
    expect(labelOf("flat_open")).toBe("平开");
    expect(labelOf("data_checked")).toBe("数据已校验");
    expect(labelOf("recency_bias")).toBe("近因偏差");
  });

  it("formats composite content-addressed identifiers into readable text", () => {
    // candidate_id：代码 · 日期 · 中文形态状态
    expect(labelOf("000538.SZ:2026-11-13:watch_or_reject")).toBe(
      "000538.SZ · 2026-11-13 · 观察或剔除",
    );
    // 预算 / 风险处置 / 复盘钩子 id
    const run = "2026-11-13-close-20261113T093134000000Z";
    expect(labelOf(`${run}:000538.SZ:budget`)).toBe("预算决策 · 000538.SZ");
    expect(labelOf(`${run}:600809.SH:risk-resolved`)).toBe(
      "风险处置 · 600809.SH",
    );
    expect(labelOf(`${run}:review`)).toBe(`复盘钩子 · ${run}`);
    // 证据引用：指纹完整保留，只译前缀
    const digest =
      "388ead3030b738f1e7b9f7826abc5cd4e40f1e57417d85637a5a0b9e79c1fd08";
    expect(labelOf(`probe:sha256:${digest}`)).toBe(`探测证据 sha256:${digest}`);
    expect(labelOf(`fact:000538.SZ:2026-11-13`)).toBe(
      "事实证据 · 000538.SZ · 2026-11-13",
    );
    expect(
      labelOf("fact:000538.SZ:hithink:daily_history:2026-11-13:forward"),
    ).toBe("事实证据 · 000538.SZ · hithink · 日线历史 · 2026-11-13 · 前复权");
    expect(labelOf("000538.SZ:hithink:daily_history:2026-11-13:none")).toBe(
      "000538.SZ · hithink · 日线历史 · 2026-11-13 · 不复权",
    );
    expect(
      labelOf(
        "source-history:000538.SZ:hithink:2026-11-13T09:31:03.806448+00:00",
      ),
    ).toBe("源历史 · 000538.SZ · hithink · 2026-11-13 17:31:03");
    // 工件内 JSON 指针：审计校验要用原文，刻意不翻译
    expect(
      labelOf("#/strategy_candidates/600809.SH:2026-11-13:watch_or_reject"),
    ).toBe("#/strategy_candidates/600809.SH:2026-11-13:watch_or_reject");
  });

  it("keeps gate ids and report ids verbatim", () => {
    expect(labelOf("2026-11-13-close-20261113T093134000000Z")).toBe(
      "2026-11-13-close-20261113T093134000000Z",
    );
    expect(labelOf("v2-point-in-time-source:2026-11-13:close")).toBe(
      "v2-point-in-time-source:2026-11-13:close",
    );
  });

  it("returns unknown values and technical identifiers verbatim", () => {
    expect(labelOf("MA5")).toBe("MA5");
    expect(labelOf("VWAP")).toBe("VWAP");
    expect(labelOf("some_future_enum")).toBe("some_future_enum");
    expect(labelOf("v2-point-in-time-source:2026-09-04:close")).toBe(
      "v2-point-in-time-source:2026-09-04:close",
    );
  });

  it("maps field keys but keeps unlisted keys", () => {
    expect(fieldLabel("action_type")).toBe("动作");
    expect(fieldLabel("generated_at")).toBe("生成时间");
    expect(fieldLabel("not_in_dictionary")).toBe("not_in_dictionary");
  });

  it("reverse-looks-up a Chinese label so color/style keys keep working", () => {
    expect(keyOf("部分可用")).toBe("partial");
    expect(keyOf("partial")).toBe("partial");
    expect(keyOf("MA5")).toBe("MA5");
  });
});

describe("displayText / displayCell / displayList", () => {
  it("handles booleans, numbers, time strings and empty values", () => {
    expect(displayText(true)).toBe("是");
    expect(displayText(false)).toBe("否");
    expect(displayText(42)).toBe("42");
    expect(displayText("2026-11-13T09:31:17.348095Z")).toBe(
      "2026-11-13 17:31:17",
    );
    expect(displayText(null, "未提供")).toBe("未提供");
  });

  it("renders table cells and reason-code lists", () => {
    expect(displayCell(["no_budget_leg", "source_conflict"])).toBe(
      "无预算腿、数据源冲突",
    );
    expect(displayCell([])).toBe("—");
    expect(displayCell({ low: 24.1, high: 24.5 })).toBe(
      '{"low":24.1,"high":24.5}',
    );
    expect(displayList(["condition_failed:ma10_turn_up"])).toBe(
      "条件未满足：MA10 拐头向上",
    );
  });
});

describe("veto 语义：规则清单 vs 已触发", () => {
  it("veto 字段是规则清单，不是已触发事件", () => {
    expect(fieldLabel("veto")).toBe("否决规则");
    expect(labelOf("veto:source_conflict")).toBe("已触发否决：数据源冲突");
  });
});

describe("指标词典（R-1）", () => {
  it("状态词带判据说明，且明确标注滞后口径", () => {
    const retreat = stageExplanation("retreat");
    expect(retreat).toBeDefined();
    expect(retreat).toContain("MA20");
    expect(retreat).toContain("滞后");
    const weak = stageExplanation("weak");
    expect(weak).toBeDefined();
    expect(weak).toContain("均线排列");
    expect(weak).toContain("不是当日涨跌");
    // 个股结构层与市场层同名词不串味
    expect(stageExplanation("downtrend")).toContain("空头排列");
    expect(stageExplanation("breakdown")).toContain("失效位");
    expect(stageExplanation("right_side_confirmed")).toContain("反弹修复");
    expect(stageExplanation("not_a_stage")).toBeUndefined();
  });

  it("字段解释覆盖八组口径，risk_budget 明确是亏损上限而非仓位", () => {
    for (const key of [
      "market_benchmark",
      "sector_day_change_pct",
      "sync_evidence",
      "structure_stage",
      "setup_type",
      "veto",
      "invalidation",
      "risk_overlay",
      "risk_budget",
      "total_risk_budget",
      "peak_equity",
      "source_gates",
    ]) {
      expect(fieldExplanation(key), `缺少字段说明 ${key}`).toBeDefined();
    }
    expect(fieldExplanation("risk_budget")).toContain("亏损上限");
    expect(fieldExplanation("total_risk_budget")).toContain("总风险");
    expect(fieldExplanation("peak_equity")).toContain("峰值");
    expect(fieldExplanation("veto")).toContain("声明");
    expect(fieldExplanation("not_a_field")).toBeUndefined();
  });

  it("explains why the intraday probe reason codes appear together", () => {
    // 这四条 + 两条未知条件是同一个根因：双源盘中探针没通过校验。
    for (const key of [
      "intraday_vwap",
      "last_above_intraday_vwap",
      "new_low_15m",
      "new_low_30m",
      "intraday_not_making_new_low",
      "reclaimed_vwap",
    ]) {
      expect(fieldExplanation(key), `缺少分时字段说明 ${key}`).toBeDefined();
    }
    expect(fieldExplanation("intraday_vwap")).toContain("探针");
    expect(fieldExplanation("intraday_vwap")).toContain("unknown");
    expect(fieldExplanation("reclaimed_vwap")).toContain("不能读成");
    expect(fieldExplanation("reason_codes")).toContain("condition_unknown");
  });
});

describe("resolveSymbolName — name === code 视为缺失", () => {
  const lookup = (code: string) =>
    ({ "600809.SH": "山西汾酒", "000538.SZ": "云南白药" })[code] ?? null;

  it("原始名称可用时优先用它", () => {
    expect(resolveSymbolName("贵州茅台", "600519.SH", lookup)).toBe("贵州茅台");
  });

  it("name 等于代码时走目录，不把代码显示两遍", () => {
    expect(resolveSymbolName("600809.SH", "600809.SH", lookup)).toBe(
      "山西汾酒",
    );
    expect(resolveSymbolName("000538.SZ", "000538.SZ", lookup)).toBe(
      "云南白药",
    );
  });

  it("name 缺失或目录查不到时返回空串，由调用方兜底", () => {
    expect(resolveSymbolName("", "600809.SH", () => null)).toBe("");
    expect(resolveSymbolName("999999.SZ", "999999.SZ", lookup)).toBe("");
  });
});

describe("gateDisplayName / runKindLabel / humanizeRequirement", () => {
  it("provides plain-Chinese names for gate keys, run kinds and requirements", () => {
    expect(gateDisplayName("intraday")).toBe("盘中行情数据门");
    expect(gateDisplayName("v2-point-in-time-source:2026-09-04:close")).toBe(
      "时点行情综合校验门",
    );
    expect(gateDisplayName("unknown_custom_gate")).toBeNull();
    expect(runKindLabel("preopen")).toBe("盘前决策");
    expect(runKindLabel("paper_round")).toBe("模拟盘撮合");
    expect(humanizeRequirement("!= sector_retreat")).toBe(
      "需不触发「板块退潮」",
    );
  });

  it("translates real-data mixed, no-chase, reminder and key=value terms", () => {
    expect(labelOf("mixed")).toBe("基准分叉");
    expect(labelOf("price_extended_no_chase")).toBe("涨幅偏大禁追");
    expect(labelOf("condition_failed:sector_not_retreat")).toBe(
      "条件未满足：板块未退潮",
    );
    expect(labelOf("fomo_risk")).toBe("追高风险");
    expect(labelOf("acceleration_risk=suspected")).toBe("加速风险：疑似");
    expect(formatCleanNumber(100500)).toBe("100500");
    expect(formatCleanNumber("58595.617000")).toBe("58,595.62");
    expect(formatCleanNumber("1026.976170")).toBe("1,026.98");
    expect(formatCleanNumber(null)).toBe("—");
    expect(
      shortPathLabel("data/reports/v2/2026-12-29-paper/paper_round.json"),
    ).toBe("…/2026-12-29-paper/paper_round.json");
  });

  it("parses compact UTC clocks, report IDs, source labels and insight terms", () => {
    expect(
      parseCompactUtcClock("2026-12-29-intraday-20261229T064822000000Z"),
    ).toBe("14:48");
    expect(parseCompactUtcClock("2026-12-29-paper")).toBeNull();
    expect(
      extractReportIdFromRun(
        "run-1",
        "data/reports/v2/2026-12-29-intraday-20261229T064822000000Z/report.json",
      ),
    ).toBe("2026-12-29-intraday-20261229T064822000000Z");
    expect(extractReportIdFromRun("2026-12-28-preopen", null)).toBe(
      "2026-12-28-preopen",
    );
    expect(
      extractReportIdFromRun(
        "2026-12-29-paper",
        "data/reports/v2/2026-12-29-paper/paper_round.json",
      ),
    ).toBeNull();
    expect(sourceIdentityLabel("hithink:hithink-finance:forward")).toBe(
      "同花顺（前复权）",
    );
    expect(sourceIdentityLabel("hithink:hithink-finance:none")).toBe(
      "同花顺（不复权）",
    );
    expect(sourceProviderLabel("hithink")).toBe("同花顺");
    expect(sourceProviderLabel("tencent")).toBe("腾讯行情");
    expect(
      mlModelStatusLabel("enabled but insufficient signal: research-only"),
    ).toBe("观察期 · 信号不足");
    expect(mlModelStatusLabel("enabled: sufficient signal")).toBe(
      "观察期 · 信号达标",
    );
    expect(labelOf("squeeze")).toBe("缩口挤压");
    expect(labelOf("stop_inside_a_limit_move")).toBe("止损位于单日跌停幅度内");
    expect(labelOf("t1_locked_blocks_same_day_stop")).toBe(
      "T+1 锁仓阻断当日止损",
    );
    expect(labelOf("main")).toBe("主板");
    expect(labelOf("veto:sector_overheated")).toBe("已触发否决：板块加速高潮");
    expect(labelOf("condition_failed:sector_strong_for_breakout")).toBe(
      "条件未满足：突破需板块强势",
    );
    expect(labelOf("sector_repair_watch_starter")).toBe("板块修复观察试仓");
    expect(labelOf("veto:sector_repair_watch")).toBe(
      "已触发否决：板块修复观察",
    );
    expect(labelOf("condition_failed:sector_ready_for_range_pullback")).toBe(
      "条件未满足：区间回踩需板块右侧或修复",
    );
  });
});
