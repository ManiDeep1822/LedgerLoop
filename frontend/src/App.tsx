import { Navigate, Route, Routes } from "react-router-dom";
import { RequireAuth } from "@/app/AuthContext";
import { AppShell } from "@/components/layout/AppShell";
import { AcceptInvitePage } from "@/features/auth/AcceptInvitePage";
import { LoginPage } from "@/features/auth/LoginPage";
import { OnboardingPage } from "@/features/auth/OnboardingPage";
import { ResetPasswordPage } from "@/features/auth/ResetPasswordPage";
import { VerifyEmailPage } from "@/features/auth/VerifyEmailPage";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { ExceptionsQueuePage } from "@/features/exceptions/ExceptionsQueuePage";
import { CaseReviewPage } from "@/features/exceptions/CaseReviewPage";
import { MemoryExplorerPage } from "@/features/memory/MemoryExplorerPage";
import { ActivityPage } from "@/features/activity/ActivityPage";
import { LearningLabPage } from "@/features/evaluation/LearningLabPage";
import { TeamSettingsPage } from "@/features/settings/TeamSettingsPage";
import { SecuritySettingsPage } from "@/features/settings/SecuritySettingsPage";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/onboarding" element={<OnboardingPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/accept-invite" element={<AcceptInvitePage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />

      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          <Route path="/" element={<Navigate to="/exceptions" replace />} />
          <Route path="/overview" element={<OverviewPage />} />
          <Route path="/exceptions" element={<ExceptionsQueuePage />} />
          <Route path="/exceptions/:id" element={<CaseReviewPage />} />
          <Route path="/memory" element={<MemoryExplorerPage />} />
          <Route path="/activity" element={<ActivityPage />} />
          <Route path="/learning-lab" element={<LearningLabPage />} />
          <Route path="/settings/team" element={<TeamSettingsPage />} />
          <Route path="/settings/security" element={<SecuritySettingsPage />} />
        </Route>
      </Route>
    </Routes>
  );
}
