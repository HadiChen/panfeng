import { Navigate, Route, Routes } from "react-router-dom";
import { DataQualityPage } from "../pages/DataQualityPage";
import { DecisionPage } from "../pages/DecisionPage";
import { OverviewPage } from "../pages/OverviewPage";
import { ReportDetailPage } from "../pages/ReportDetailPage";
import { ReportsPage } from "../pages/ReportsPage";
import { ReviewDetailPage } from "../pages/ReviewDetailPage";
import { ReviewsPage } from "../pages/ReviewsPage";
import { AppShell } from "./AppShell";

export function DashboardRouter() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/decisions" element={<DecisionPage />} />
        <Route path="/decisions/:reportId" element={<DecisionPage />} />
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
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
