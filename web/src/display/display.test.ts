import { describe, expect, it } from "@rstest/core";
import {
  displayCell,
  displayList,
  displayText,
  fieldLabel,
  formatClock,
  formatDate,
  formatDateTime,
  keyOf,
  labelOf,
} from "./index";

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
