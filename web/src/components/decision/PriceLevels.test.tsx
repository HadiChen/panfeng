import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { PriceLevels } from "./PriceLevels";

const candidate = {
  current_price: 24.3,
  pressure: 26.8,
  invalidation: 22.7,
  invalidation_price: 22.7,
  trigger_price: 25.9,
  chase_forbidden_above: 26.35,
  entry_band: { low: 24.1, high: 24.5 },
  ma5: 23.9,
  atr: 0.92,
  atr_pct: 0.038,
  volume_ma5: 41230000,
};

describe("PriceLevels", () => {
  it("renders every provided level and technical context verbatim", () => {
    const view = render(<PriceLevels candidate={candidate} />);

    const levels = view.getByLabelText("价格位");
    expect(levels).toHaveTextContent("现价");
    expect(levels).toHaveTextContent("24.30");
    expect(levels).toHaveTextContent("压力");
    expect(levels).toHaveTextContent("26.80");
    expect(levels).toHaveTextContent("失效");
    expect(levels).toHaveTextContent("22.70");
    expect(levels).toHaveTextContent("触发");
    expect(levels).toHaveTextContent("25.90");
    expect(levels).toHaveTextContent("禁追上限");
    expect(levels).toHaveTextContent("26.35");
    expect(levels).toHaveTextContent("入场区间");
    expect(levels).toHaveTextContent("24.10 – 24.50");
    expect(levels).toHaveTextContent("MA5");
    expect(levels).toHaveTextContent("23.90");
    expect(levels).toHaveTextContent("ATR");
    expect(levels).toHaveTextContent("0.92");
    expect(levels).toHaveTextContent("3.80%");
    expect(levels).toHaveTextContent("量能 MA5");
    expect(levels).toHaveTextContent("41230000");
  });

  it("falls back to 未提供 when the candidate carries no levels", () => {
    const view = render(<PriceLevels candidate={{ code: "600460.SH" }} />);
    expect(view.getByText("未提供")).toBeVisible();
  });

  it("renders only the levels that exist when some are missing", () => {
    const view = render(
      <PriceLevels candidate={{ current_price: 10.5, pressure: null }} />,
    );
    const levels = view.getByLabelText("价格位");
    expect(levels).toHaveTextContent("现价");
    expect(levels).toHaveTextContent("10.50");
    expect(levels).not.toHaveTextContent("压力");
    expect(levels).not.toHaveTextContent("失效");
  });
});
