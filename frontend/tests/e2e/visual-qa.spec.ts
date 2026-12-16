import { createHmac } from "node:crypto";
import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOT_DIR = path.resolve(__dirname, "../../../docs/screenshots");

function generateTotp(base32Secret: string): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const cleaned = base32Secret.replace(/=+$/, "").toUpperCase();
  let bits = 0;
  let value = 0;
  const bytes: number[] = [];
  for (const char of cleaned) {
    const idx = alphabet.indexOf(char);
    if (idx === -1) continue;
    value = (value << 5) | idx;
    bits += 5;
    if (bits >= 8) {
      bytes.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  const key = Buffer.from(bytes);
  const counter = Math.floor(Date.now() / 1000 / 30);
  const buf = Buffer.alloc(8);
  buf.writeBigUInt64BE(BigInt(counter));
  const hmac = createHmac("sha1", key).update(buf).digest();
  const offset = hmac[hmac.length - 1] & 0x0f;
  const code =
    (((hmac[offset] & 0x7f) << 24) |
      ((hmac[offset + 1] & 0xff) << 16) |
      ((hmac[offset + 2] & 0xff) << 8) |
      (hmac[offset + 3] & 0xff)) %
    1_000_000;
  return String(code).padStart(6, "0");
}

test.describe("ERP-A Visual & Functional QA", () => {
  test("captures auth, settings, and core screens across viewports with zero errors or overflow", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.setViewportSize({ width: 1440, height: 900 });

    // Capture Login and Onboarding screens
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Sign in to LedgerLoop" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "login-1440x900.png") });

    await page.goto("/onboarding");
    await expect(page.getByRole("heading", { name: "Create organization workspace" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "onboarding-1440x900.png") });

    // Onboard a workspace for authenticated visual captures
    const unique = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    await page.locator("#org-name").fill(`QA Corp ${unique}`);
    await page.locator("#admin-name").fill("Priya Nair");
    await page.locator("#admin-email").fill(`qa-${unique}@example.com`);
    await page.locator("#admin-password").fill("StrongPass123!");
    await page.getByRole("button", { name: /Create workspace/i }).click();
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    // Enable MFA so privileged admin can create exception cases
    await page.goto("/settings/security");
    await expect(page.getByRole("heading", { name: "Security & MFA" })).toBeVisible();
    await page.getByRole("button", { name: "Set up TOTP MFA" }).click();
    const secretText = (await page.locator("code").first().textContent())?.trim() ?? "";
    await page.locator('input[type="text"]').last().fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Confirm & enable" }).click();
    await expect(page.getByText("Enabled", { exact: true })).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "security-settings-1440x900.png") });

    // Create 1 exception case so Case Review and Exceptions have a row
    await page.goto("/exceptions");
    await page.getByRole("button", { name: "New case" }).click();
    await page.getByPlaceholder("SST-2299").fill(`QA-INV-${unique}`);
    await page.getByRole("button", { name: "Create case" }).click();
    await expect(page.getByText("Three-way invoice comparison")).toBeVisible({ timeout: 15000 });
    const caseUrl = page.url();

    const viewports = [
      { name: "1920x1080", width: 1920, height: 1080 },
      { name: "1440x900", width: 1440, height: 900 },
      { name: "1280x720", width: 1280, height: 720 },
      { name: "768w", width: 768, height: 1024 },
      { name: "390w", width: 390, height: 844 },
    ];

    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/exceptions");
      await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible();

      const hasOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth
      );
      expect(hasOverflow).toBe(false);

      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, `exceptions-${vp.name}.png`),
        fullPage: false,
      });

      await page.goto(caseUrl);
      await expect(page.getByText("Three-way invoice comparison")).toBeVisible();
      const reviewOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth
      );
      expect(reviewOverflow).toBe(false);
      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, `case-review-${vp.name}.png`),
        fullPage: false,
      });
    }

    // Desktop 1440x900 full screen & settings captures
    await page.setViewportSize({ width: 1440, height: 900 });

    await page.goto("/overview");
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "overview-1440x900.png") });

    await page.goto("/memory");
    await expect(page.getByRole("heading", { name: "Memory Explorer" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "memory-1440x900.png") });

    await page.goto("/activity");
    await expect(page.getByRole("heading", { name: "Learning Activity" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "activity-1440x900.png") });

    await page.goto("/learning-lab");
    await expect(page.getByRole("heading", { name: "Learning Lab" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "learning-lab-1440x900.png") });

    await page.goto("/settings/team");
    await expect(page.getByRole("heading", { name: "Team & Roles" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "team-settings-1440x900.png") });

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });

  test("captures ERP-B master data, procurement, invoices, and document verification workspace", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/onboarding");
    const unique = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    await page.locator("#org-name").fill(`ERPB Corp ${unique}`);
    await page.locator("#admin-name").fill("Priya Nair");
    await page.locator("#admin-email").fill(`erpb-${unique}@example.com`);
    await page.locator("#admin-password").fill("StrongPass123!");
    await page.getByRole("button", { name: /Create workspace/i }).click();
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    // Enable MFA
    await page.goto("/settings/security");
    await page.getByRole("button", { name: "Set up TOTP MFA" }).click();
    const secretText = (await page.locator("code").first().textContent())?.trim() ?? "";
    await page.locator('input[type="text"]').last().fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Confirm & enable" }).click();
    await expect(page.getByText("Enabled", { exact: true })).toBeVisible({ timeout: 10000 });

    // 1. Vendors
    await page.goto("/vendors");
    await expect(page.getByRole("heading", { name: "Vendors" })).toBeVisible();
    await page.getByRole("button", { name: "Add vendor" }).click();
    await page.getByPlaceholder("Apex Freight Pvt Ltd").fill("Apex ERP-B Logistics");
    await page.getByPlaceholder("ABCDE1234F", { exact: true }).fill("ZZZPQ9876K");
    await page.getByPlaceholder("009911223344").fill("998877665544");
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("******876K")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "vendors-1440x900.png") });

    // 2. Purchase Orders
    await page.goto("/procurement/purchase-orders");
    await expect(page.getByRole("heading", { name: "Purchase Orders" })).toBeVisible();
    await page.getByRole("button", { name: "New purchase order" }).click();
    await page.getByRole("button", { name: "Issue PO" }).click();
    await expect(page.getByText("issued").first()).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "purchase-orders-1440x900.png") });

    // 3. Goods Receipts
    await page.goto("/procurement/goods-receipts");
    await expect(page.getByRole("heading", { name: "Goods Receipts" })).toBeVisible();
    await page.getByRole("button", { name: "Record GRN" }).click();
    await expect(page.getByText("GRN-")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "goods-receipts-1440x900.png") });

    // 4. Document Inbox & Verification Workspace (CSV upload -> verify -> invoice)
    await page.goto("/inbox/documents");
    await expect(page.getByRole("heading", { name: "Document Inbox" })).toBeVisible();
    await page.getByLabel("Upload financial document").setInputFiles({
      name: `erpb-${unique}.csv`,
      mimeType: "text/csv",
      buffer: Buffer.from(
        `invoice_number,invoice_date,due_date,line_ref,description,qty,unit_price_paise,tax_paise\nINV-E2E-${unique},2026-12-10,2026-12-30,10,Logistics Lot,100,100000,1800000\n`
      ),
    });
    await page.getByRole("button", { name: "Upload & ingest" }).click();
    await expect(page.getByRole("heading", { name: `erpb-${unique}.csv` })).toBeVisible({
      timeout: 15000,
    });
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "document-verification-1440x900.png"),
    });

    await page.getByRole("button", { name: "Confirm & create invoice" }).click();
    await expect(page).toHaveURL(/\/(exceptions|invoices)\//, { timeout: 15000 });

    await page.goto("/inbox/documents");
    await expect(page.getByText(`erpb-${unique}.csv`)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "document-inbox-1440x900.png") });

    await page.goto("/invoices");
    await expect(page.getByRole("heading", { name: "Invoices" })).toBeVisible();
    await expect(page.getByText(`INV-E2E-${unique}`)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "invoices-1440x900.png") });

    expect(consoleErrors).toEqual([]);
  });

  test("captures ERP-C double-entry accounting, COA, periods, journals, GL, and trial balance", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/onboarding");
    const unique = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    await page.locator("#org-name").fill(`ERPC Corp ${unique}`);
    await page.locator("#admin-name").fill("Arjun Mehta");
    await page.locator("#admin-email").fill(`erpc-${unique}@example.com`);
    await page.locator("#admin-password").fill("StrongPass123!");
    await page.getByRole("button", { name: /Create workspace/i }).click();
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    // Enable MFA for CONTROLLER / FINANCE_ADMIN accounting controls
    await page.goto("/settings/security");
    await page.getByRole("button", { name: "Set up TOTP MFA" }).click();
    const secretText = (await page.locator("code").first().textContent())?.trim() ?? "";
    await page.locator('input[type="text"]').last().fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Confirm & enable" }).click();
    await expect(page.getByText("Enabled", { exact: true })).toBeVisible({ timeout: 10000 });

    // 1. Chart of Accounts
    await page.goto("/accounting/accounts");
    await expect(page.getByRole("heading", { name: "Chart of Accounts" })).toBeVisible();
    await expect(page.getByText("Cash & Bank")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "accounting-coa-1440x900.png") });

    // 2. Fiscal Periods
    await page.goto("/accounting/periods");
    await expect(page.getByRole("heading", { name: /Accounting Periods/i })).toBeVisible();
    await page.getByRole("button", { name: "New Fiscal Year" }).click();
    await page.getByRole("button", { name: "Create Fiscal Year" }).click();
    await expect(page.getByText("Apr 2026")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "accounting-periods-1440x900.png") });

    // 3. Journals: verify live balancing disables Save & Post until balanced
    await page.goto("/accounting/journals");
    await expect(page.getByRole("heading", { name: "Journal Entries" })).toBeVisible();
    await page.getByRole("button", { name: "New Journal" }).click();
    await page.getByPlaceholder("e.g. Monthly office rent accrual").fill("Opening Capital Cash");

    const line1Acct = page.getByLabel("Line 1 account");
    const line2Acct = page.getByLabel("Line 2 account");
    await line1Acct.selectOption({ index: 1 }); // 1100 Cash & Bank
    await line2Acct.selectOption({ index: 7 }); // 3200 Opening Balance Offset

    await page.getByLabel("Line 1 debit").fill("5000");
    await page.getByLabel("Line 2 credit").fill("4000");
    await expect(page.getByText(/Out of balance/)).toBeVisible();
    await expect(page.getByRole("button", { name: /Save & Post/i })).toBeDisabled();

    await page.getByLabel("Line 2 credit").fill("5000");
    await expect(page.getByText(/Balanced/)).toBeVisible();
    await expect(page.getByRole("button", { name: /Save & Post/i })).toBeEnabled();
    await page.getByRole("button", { name: /Save & Post/i }).click();

    await expect(page).toHaveURL(/\/accounting\/journals\/JRN-/, { timeout: 15000 });
    await expect(page.getByText("Immutable", { exact: true })).toBeVisible();
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "accounting-journal-detail-1440x900.png"),
    });

    // 4. General Ledger
    await page.goto("/accounting/ledger");
    await expect(page.getByRole("heading", { name: "General Ledger" })).toBeVisible();
    await expect(page.getByText("Opening Capital Cash")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "accounting-ledger-1440x900.png") });

    // 5. Trial Balance
    await page.goto("/reports/trial-balance");
    await expect(page.getByRole("heading", { name: "Trial Balance" })).toBeVisible();
    await expect(page.getByText("Trial Balance Reconciled")).toBeVisible({ timeout: 10000 });
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "accounting-trial-balance-1440x900.png"),
    });

    // 6. Accounting Hub Overview
    await page.goto("/accounting");
    await expect(
      page.getByRole("heading", { name: "Double-Entry Accounting Engine" })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "accounting-overview-1440x900.png") });

    expect(consoleErrors).toEqual([]);
  });

  test("captures ERP-D versioned Indian tax, GST, TDS Sec 393, ITC, GSTR-2B, and reports", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/onboarding");
    const unique = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    await page.locator("#org-name").fill(`ERPD Corp ${unique}`);
    await page.locator("#admin-name").fill("Kavya Iyer");
    await page.locator("#admin-email").fill(`erpd-${unique}@example.com`);
    await page.locator("#admin-password").fill("StrongPass123!");
    await page.getByRole("button", { name: /Create workspace/i }).click();
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    // Enable MFA
    await page.goto("/settings/security");
    await page.getByRole("button", { name: "Set up TOTP MFA" }).click();
    const secretText = (await page.locator("code").first().textContent())?.trim() ?? "";
    await page.locator('input[type="text"]').last().fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Confirm & enable" }).click();
    await expect(page.getByText("Enabled", { exact: true })).toBeVisible({ timeout: 10000 });

    // 1. Tax Hub
    await page.goto("/tax");
    await expect(
      page.getByRole("heading", { name: /Indian Tax & Compliance Engine/i })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "tax-overview-1440x900.png") });

    // 2. Versioned Tax Rules (1961 vs 2025 Sec 393)
    await page.goto("/tax/rules");
    await expect(page.getByRole("heading", { name: "Versioned Tax Rules" })).toBeVisible();
    await expect(page.getByText("393(1)-T6(i)").first()).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "tax-rules-1440x900.png") });

    // 3. GST & TDS Calculators, ITC, Reconciliation & Reports
    await page.goto("/tax/gst");
    await expect(page.getByRole("heading", { name: "GST Determination Engine" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "tax-gst-1440x900.png") });

    await page.goto("/tax/tds");
    await expect(page.getByRole("heading", { name: /TDS Engine/i })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "tax-tds-1440x900.png") });

    await page.goto("/tax/itc");
    await expect(page.getByRole("heading", { name: /Input Tax Credit/i })).toBeVisible();

    await page.goto("/tax/reconciliation");
    await expect(page.getByRole("heading", { name: "GSTR-2B Reconciliation" })).toBeVisible();

    await page.goto("/reports/gst");
    await expect(
      page.getByRole("heading", { name: /GST Purchase & Liability Register/i })
    ).toBeVisible();

    await page.goto("/reports/tds");
    await expect(
      page.getByRole("heading", { name: /TDS Deduction & Liability Register/i })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "tax-reports-1440x900.png") });

    expect(consoleErrors).toEqual([]);
  });

  test("captures ERP-E approvals, workflows, payables, aging, payments, and AP/GL reconciliation", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/onboarding");
    const unique = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    await page.locator("#org-name").fill(`ERPE Corp ${unique}`);
    await page.locator("#admin-name").fill("Vikram Rao");
    await page.locator("#admin-email").fill(`erpe-${unique}@example.com`);
    await page.locator("#admin-password").fill("StrongPass123!");
    await page.getByRole("button", { name: /Create workspace/i }).click();
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    // Enable MFA
    await page.goto("/settings/security");
    await page.getByRole("button", { name: "Set up TOTP MFA" }).click();
    const secretText = (await page.locator("code").first().textContent())?.trim() ?? "";
    await page.locator('input[type="text"]').last().fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Confirm & enable" }).click();
    await expect(page.getByText("Enabled", { exact: true })).toBeVisible({ timeout: 10000 });

    await page.goto("/approvals");
    await expect(page.getByRole("heading", { name: "Approvals Inbox" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "approvals-inbox-1440x900.png") });

    await page.goto("/settings/approval-workflows");
    await expect(page.getByRole("heading", { name: "Approval Workflow Policies" })).toBeVisible();
    await expect(page.getByText("1:AP_LEAD")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "approval-workflows-1440x900.png") });

    await page.goto("/payables");
    await expect(page.getByRole("heading", { name: "Accounts Payable Subledger" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "payables-1440x900.png") });

    await page.goto("/payables/aging");
    await expect(page.getByRole("heading", { name: "AP Aging Report" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "payables-aging-1440x900.png") });

    await page.goto("/payments");
    await expect(page.getByRole("heading", { name: "Payment Batches" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "payments-1440x900.png") });

    await page.goto("/payments/new");
    await expect(page.getByRole("heading", { name: "Create Payment Batch" })).toBeVisible();

    await page.goto("/reports/accounts-payable");
    await expect(
      page.getByRole("heading", { name: /Accounts Payable & GL Reconciliation Report/i })
    ).toBeVisible();
    await expect(page.getByText("AP Subledger Reconciled")).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "ap-reconciliation-1440x900.png") });

    // ERP-F routes & screenshots
    await page.goto("/customers");
    await expect(page.getByRole("heading", { name: "Customers" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "customers-1440x900.png") });

    await page.goto("/ar");
    await expect(
      page.getByRole("heading", { name: "Accounts Receivable Subledger" })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "ar-subledger-1440x900.png") });

    await page.goto("/ar/invoices");
    await expect(page.getByRole("heading", { name: "Customer Invoices (AR)" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "ar-invoices-1440x900.png") });

    await page.goto("/ar/receipts");
    await expect(
      page.getByRole("heading", { name: /Customer Receipts & Unapplied Cash/i })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "ar-receipts-1440x900.png") });

    await page.goto("/ar/aging");
    await expect(page.getByRole("heading", { name: "Accounts Receivable Aging" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "ar-aging-1440x900.png") });

    await page.goto("/banking/accounts");
    await expect(page.getByRole("heading", { name: "Bank Accounts" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "bank-accounts-1440x900.png") });

    await page.goto("/banking/statements");
    await expect(page.getByRole("heading", { name: "Bank Statements" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "bank-statements-1440x900.png") });

    await page.goto("/reconciliation");
    await expect(
      page.getByRole("heading", { name: "Bank Reconciliation Workspace" })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "reconciliation-1440x900.png") });

    await page.goto("/reports/accounts-receivable");
    await expect(
      page.getByRole("heading", { name: /Accounts Receivable & Reconciliation Report/i })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "ar-report-1440x900.png") });

    // ERP-G routes & screenshots
    await page.goto("/dashboard");
    await expect(
      page.getByRole("heading", { name: "Executive Financial Dashboard" })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "executive-dashboard-1440x900.png") });

    await page.goto("/reports");
    await expect(
      page.getByRole("heading", { name: /Financial & Compliance Reports/i })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "reports-hub-1440x900.png") });

    await page.goto("/reports/balance-sheet");
    await expect(page.getByRole("heading", { name: "Balance Sheet" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "balance-sheet-1440x900.png") });

    await page.goto("/reports/profit-loss");
    await expect(page.getByRole("heading", { name: /Profit & Loss Statement/i })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "profit-loss-1440x900.png") });

    await page.goto("/reports/cash-flow");
    await expect(page.getByRole("heading", { name: /Cash Flow Statement/i })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "cash-flow-1440x900.png") });

    await page.goto("/reports/financial-ratios");
    await expect(page.getByRole("heading", { name: "Financial Ratios" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "financial-ratios-1440x900.png") });

    await page.goto("/intelligence");
    await expect(
      page.getByRole("heading", { name: "Hindsight Organizational Intelligence" })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "intelligence-hub-1440x900.png") });

    await page.goto("/intelligence/assistant");
    await expect(
      page.getByRole("heading", { name: /Financial Intelligence Assistant/i })
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "financial-assistant-1440x900.png") });

    await page.goto("/intelligence/anomalies");
    await expect(page.getByRole("heading", { name: "Proactive Anomaly Review" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "anomalies-1440x900.png") });

    expect(consoleErrors).toEqual([]);
  });
});
