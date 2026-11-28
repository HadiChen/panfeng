import { describe, expect, it } from "@rstest/core";
import { screen } from "@testing-library/react";
import { renderPage, setupPageServer } from "../../pages/pageTestUtils";
import { DecisionAnswerBar, DecisionBlockers } from "./DecisionAnswer";

setupPageServer();

const verdict = {
  headline:
    "0 只可开仓；8 只候选全部观察；主因 veto:sector_retreat（影响 7 只）",
  counts: { confirmed_entry: 0, watch_only: 8, rejected: 0 },
  primary_blocker: "veto:sector_retreat",
};
const blockers = [
  {
    layer: "sector",
    rule: "veto:sector_retreat",
    current: "sector_retreat",
    required: "!= sector_retreat",
    affected: 7,
  },
];

describe("DecisionAnswerBar", () => {
  it("renders the backend-authored headline verbatim; never recomputes it", () => {
    renderPage({
      route: "/",
      path: "/",
      element: <DecisionAnswerBar verdict={verdict} />,
    });
    const bar = screen.getByLabelText("结论带");
    expect(bar).toHaveTextContent(verdict.headline);
    expect(bar).toHaveTextContent("确认进场 0");
    expect(bar).toHaveTextContent("仅观察 8");
  });

  it("degrades to 未取证 when the verdict is missing", () => {
    renderPage({
      route: "/",
      path: "/",
      element: <DecisionAnswerBar verdict={undefined} />,
    });
    const bar = screen.getByLabelText("结论带");
    expect(bar).toHaveTextContent("未取证");
    expect(bar).not.toHaveTextContent("无阻断");
  });
});

describe("DecisionBlockers", () => {
  it("renders structured blockers with layer, rule and measured affected count", () => {
    renderPage({
      route: "/",
      path: "/",
      element: <DecisionBlockers blockers={blockers} verdictAvailable={true} />,
    });
    const list = screen.getByLabelText("阻断清单");
    expect(list).toHaveTextContent("板块");
    expect(list).toHaveTextContent("veto:sector_retreat");
    expect(list).toHaveTextContent("7 只");
    expect(list).not.toHaveTextContent("未取证");
  });

  it("distinguishes 未取证 from 无阻断", () => {
    const unknown = renderPage({
      route: "/",
      path: "/",
      element: <DecisionBlockers blockers={[]} verdictAvailable={false} />,
    });
    expect(unknown.getByLabelText("阻断清单")).toHaveTextContent("未取证");
    unknown.unmount();

    const clean = renderPage({
      route: "/",
      path: "/",
      element: <DecisionBlockers blockers={[]} verdictAvailable={true} />,
    });
    expect(clean.getByLabelText("阻断清单")).toHaveTextContent("无阻断项");
    expect(clean.getByLabelText("阻断清单")).not.toHaveTextContent("未取证");
  });
});
