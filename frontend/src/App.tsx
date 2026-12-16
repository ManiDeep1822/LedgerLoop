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
import { VendorsPage } from "@/features/vendors/VendorsPage";
import { VendorDetailPage } from "@/features/vendors/VendorDetailPage";
import { PurchaseOrdersPage } from "@/features/procurement/PurchaseOrdersPage";
import { PurchaseOrderDetailPage } from "@/features/procurement/PurchaseOrderDetailPage";
import { GoodsReceiptsPage } from "@/features/procurement/GoodsReceiptsPage";
import { InvoicesPage } from "@/features/invoices/InvoicesPage";
import { InvoiceDetailPage } from "@/features/invoices/InvoiceDetailPage";
import { DocumentInboxPage } from "@/features/documents/DocumentInboxPage";
import { DocumentVerificationPage } from "@/features/documents/DocumentVerificationPage";
import { AccountingOverviewPage } from "@/pages/AccountingOverviewPage";
import { ChartOfAccountsPage } from "@/pages/ChartOfAccountsPage";
import { JournalsPage } from "@/pages/JournalsPage";
import { JournalDetailPage } from "@/pages/JournalDetailPage";
import { GeneralLedgerPage } from "@/pages/GeneralLedgerPage";
import { AccountingPeriodsPage } from "@/pages/AccountingPeriodsPage";
import { TrialBalancePage } from "@/pages/TrialBalancePage";
import { TaxOverviewPage } from "@/pages/TaxOverviewPage";
import { TaxGstPage } from "@/pages/TaxGstPage";
import { TaxTdsPage } from "@/pages/TaxTdsPage";
import { TaxItcPage } from "@/pages/TaxItcPage";
import { TaxReconciliationPage } from "@/pages/TaxReconciliationPage";
import { TaxRulesPage } from "@/pages/TaxRulesPage";
import { TaxRuleDetailPage } from "@/pages/TaxRuleDetailPage";
import { GstReportPage } from "@/pages/GstReportPage";
import { TdsReportPage } from "@/pages/TdsReportPage";
import { ApprovalsInboxPage } from "@/pages/ApprovalsInboxPage";
import { ApprovalDetailPage } from "@/pages/ApprovalDetailPage";
import { ApprovalWorkflowsPage } from "@/pages/ApprovalWorkflowsPage";
import { PayablesPage } from "@/pages/PayablesPage";
import { PayableDetailPage } from "@/pages/PayableDetailPage";
import { PayablesAgingPage } from "@/pages/PayablesAgingPage";
import { VendorStatementPage } from "@/pages/VendorStatementPage";
import { PaymentsPage } from "@/pages/PaymentsPage";
import { NewPaymentBatchPage } from "@/pages/NewPaymentBatchPage";
import { PaymentBatchDetailPage } from "@/pages/PaymentBatchDetailPage";
import { ApReportPage } from "@/pages/ApReportPage";
import { CustomersPage } from "@/pages/CustomersPage";
import { CustomerDetailPage } from "@/pages/CustomerDetailPage";
import { ArOverviewPage } from "@/pages/ArOverviewPage";
import { ArInvoicesPage } from "@/pages/ArInvoicesPage";
import { ArInvoiceDetailPage } from "@/pages/ArInvoiceDetailPage";
import { ArReceiptsPage } from "@/pages/ArReceiptsPage";
import { ArAgingPage } from "@/pages/ArAgingPage";
import { BankAccountsPage } from "@/pages/BankAccountsPage";
import { BankStatementsPage } from "@/pages/BankStatementsPage";
import { BankStatementDetailPage } from "@/pages/BankStatementDetailPage";
import { ReconciliationPage } from "@/pages/ReconciliationPage";
import { ReconciliationDetailPage } from "@/pages/ReconciliationDetailPage";
import { ArReportPage } from "@/pages/ArReportPage";
import { ExecutiveDashboardPage } from "@/pages/ExecutiveDashboardPage";
import { ReportsHubPage } from "@/pages/ReportsHubPage";
import { BalanceSheetPage } from "@/pages/BalanceSheetPage";
import { ProfitLossPage } from "@/pages/ProfitLossPage";
import { CashFlowPage } from "@/pages/CashFlowPage";
import { FinancialRatiosPage } from "@/pages/FinancialRatiosPage";
import { IntelligenceHubPage } from "@/pages/IntelligenceHubPage";
import { FinancialAssistantPage } from "@/pages/FinancialAssistantPage";
import { AnomaliesPage } from "@/pages/AnomaliesPage";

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
          <Route path="/vendors" element={<VendorsPage />} />
          <Route path="/vendors/:id" element={<VendorDetailPage />} />
          <Route path="/procurement/purchase-orders" element={<PurchaseOrdersPage />} />
          <Route path="/procurement/purchase-orders/:id" element={<PurchaseOrderDetailPage />} />
          <Route path="/procurement/goods-receipts" element={<GoodsReceiptsPage />} />
          <Route path="/invoices" element={<InvoicesPage />} />
          <Route path="/invoices/:id" element={<InvoiceDetailPage />} />
          <Route path="/inbox/documents" element={<DocumentInboxPage />} />
          <Route path="/inbox/documents/:id" element={<DocumentVerificationPage />} />
          <Route path="/accounting" element={<AccountingOverviewPage />} />
          <Route path="/accounting/accounts" element={<ChartOfAccountsPage />} />
          <Route path="/accounting/journals" element={<JournalsPage />} />
          <Route path="/accounting/journals/:id" element={<JournalDetailPage />} />
          <Route path="/accounting/ledger" element={<GeneralLedgerPage />} />
          <Route path="/accounting/periods" element={<AccountingPeriodsPage />} />
          <Route path="/reports/trial-balance" element={<TrialBalancePage />} />
          <Route path="/tax" element={<TaxOverviewPage />} />
          <Route path="/tax/gst" element={<TaxGstPage />} />
          <Route path="/tax/tds" element={<TaxTdsPage />} />
          <Route path="/tax/itc" element={<TaxItcPage />} />
          <Route path="/tax/reconciliation" element={<TaxReconciliationPage />} />
          <Route path="/tax/rules" element={<TaxRulesPage />} />
          <Route path="/tax/rules/:id" element={<TaxRuleDetailPage />} />
          <Route path="/reports/gst" element={<GstReportPage />} />
          <Route path="/reports/tds" element={<TdsReportPage />} />
          <Route path="/approvals" element={<ApprovalsInboxPage />} />
          <Route path="/approvals/:id" element={<ApprovalDetailPage />} />
          <Route path="/settings/approval-workflows" element={<ApprovalWorkflowsPage />} />
          <Route path="/payables" element={<PayablesPage />} />
          <Route path="/payables/aging" element={<PayablesAgingPage />} />
          <Route path="/payables/:id" element={<PayableDetailPage />} />
          <Route path="/vendors/:id/statement" element={<VendorStatementPage />} />
          <Route path="/payments" element={<PaymentsPage />} />
          <Route path="/payments/new" element={<NewPaymentBatchPage />} />
          <Route path="/payments/:id" element={<PaymentBatchDetailPage />} />
          <Route path="/reports/accounts-payable" element={<ApReportPage />} />
          <Route path="/customers" element={<CustomersPage />} />
          <Route path="/customers/:id" element={<CustomerDetailPage />} />
          <Route path="/ar" element={<ArOverviewPage />} />
          <Route path="/ar/invoices" element={<ArInvoicesPage />} />
          <Route path="/ar/invoices/:id" element={<ArInvoiceDetailPage />} />
          <Route path="/ar/receipts" element={<ArReceiptsPage />} />
          <Route path="/ar/aging" element={<ArAgingPage />} />
          <Route path="/banking/accounts" element={<BankAccountsPage />} />
          <Route path="/banking/statements" element={<BankStatementsPage />} />
          <Route path="/banking/statements/:id" element={<BankStatementDetailPage />} />
          <Route path="/reconciliation" element={<ReconciliationPage />} />
          <Route path="/reconciliation/:id" element={<ReconciliationDetailPage />} />
          <Route path="/reports/accounts-receivable" element={<ArReportPage />} />
          <Route path="/dashboard" element={<ExecutiveDashboardPage />} />
          <Route path="/reports" element={<ReportsHubPage />} />
          <Route path="/reports/balance-sheet" element={<BalanceSheetPage />} />
          <Route path="/reports/profit-loss" element={<ProfitLossPage />} />
          <Route path="/reports/cash-flow" element={<CashFlowPage />} />
          <Route path="/reports/financial-ratios" element={<FinancialRatiosPage />} />
          <Route path="/intelligence" element={<IntelligenceHubPage />} />
          <Route path="/intelligence/assistant" element={<FinancialAssistantPage />} />
          <Route path="/intelligence/anomalies" element={<AnomaliesPage />} />
        </Route>
      </Route>
    </Routes>
  );
}
