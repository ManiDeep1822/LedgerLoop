import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { ExceptionsQueuePage } from "@/features/exceptions/ExceptionsQueuePage";
import { CaseReviewPage } from "@/features/exceptions/CaseReviewPage";
import { MemoryExplorerPage } from "@/features/memory/MemoryExplorerPage";
import { ActivityPage } from "@/features/activity/ActivityPage";
import { LearningLabPage } from "@/features/evaluation/LearningLabPage";

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<Navigate to="/exceptions" replace />} />
        <Route path="/overview" element={<OverviewPage />} />
        <Route path="/exceptions" element={<ExceptionsQueuePage />} />
        <Route path="/exceptions/:id" element={<CaseReviewPage />} />
        <Route path="/memory" element={<MemoryExplorerPage />} />
        <Route path="/activity" element={<ActivityPage />} />
        <Route path="/learning-lab" element={<LearningLabPage />} />
      </Route>
    </Routes>
  );
}
