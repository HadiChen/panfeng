import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Spin } from "../ui";
import { AppShell } from "./AppShell";

// P3-3 / 785: route-level code splitting. Each page is a separate async chunk so
// the entry stays small and a page's code only loads when its route is visited.
const OverviewPage = lazy(() =>
  import("../pages/OverviewPage").then((m) => ({ default: m.OverviewPage })),
);
const DecisionPage = lazy(() =>
  import("../pages/DecisionPage").then((m) => ({ default: m.DecisionPage })),
);
const ReportsPage = lazy(() =>
  import("../pages/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const ReportDetailPage = lazy(() =>
  import("../pages/ReportDetailPage").then((m) => ({
    default: m.ReportDetailPage,
  })),
);
const ReviewsPage = lazy(() =>
  import("../pages/ReviewsPage").then((m) => ({ default: m.ReviewsPage })),
);
const ReviewDetailPage = lazy(() =>
  import("../pages/ReviewDetailPage").then((m) => ({
    default: m.ReviewDetailPage,
  })),
);
const DataQualityPage = lazy(() =>
  import("../pages/DataQualityPage").then((m) => ({
    default: m.DataQualityPage,
  })),
);
const DecisionTimeseriesPage = lazy(() =>
  import("../pages/DecisionTimeseriesPage").then((m) => ({
    default: m.DecisionTimeseriesPage,
  })),
);
const ResearchPage = lazy(() =>
  import("../pages/ResearchPage").then((m) => ({ default: m.ResearchPage })),
);
const PaperPage = lazy(() =>
  import("../pages/PaperPage").then((m) => ({ default: m.PaperPage })),
);
const PoolPage = lazy(() =>
  import("../pages/PoolPage").then((m) => ({ default: m.PoolPage })),
);

function RouteFallback() {
  return (
    <div
      style={{
        display: "flex",
        justifyContent: "center",
        padding: "48px 0",
      }}
    >
      <Spin size="large" />
    </div>
  );
}

export function DashboardRouter() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/decisions" element={<DecisionPage />} />
          <Route path="/decisions/:reportId" element={<DecisionPage />} />
          <Route
            path="/decisions/:reportId/timeseries"
            element={<DecisionTimeseriesPage />}
          />
          {/* 历史归档路由保留给旧链接/书签直达，但不占菜单入口：
              界面只展示当前在跑的决策与研究链路。 */}
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/reports/:reportId" element={<ReportDetailPage />} />
          <Route path="/reports/:reportId/reviews" element={<ReviewsPage />} />
          <Route path="/reviews" element={<ReviewsPage />} />
          <Route
            path="/decisions/:reportId/data-quality"
            element={<DataQualityPage />}
          />
          <Route path="/data-quality" element={<DataQualityPage />} />
          <Route path="/reviews/:reviewId" element={<ReviewDetailPage />} />
          <Route path="/research" element={<ResearchPage />} />
          <Route path="/pool" element={<PoolPage />} />
          <Route path="/paper" element={<PaperPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
