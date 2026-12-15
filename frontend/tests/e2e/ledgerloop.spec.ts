import { createHmac } from "node:crypto";
import { expect, test } from "@playwright/test";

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

test.describe("LedgerLoop ERP-A authenticated workflows", () => {
  test("redirects unauthenticated users, onboards org, enables MFA, creates case, navigates ERP screens, and verifies zero token storage", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    // 1. Protected route redirects to /login (ignore expected initial unauthenticated 401 on /auth/me)
    await page.goto("/exceptions");
    await expect(page.getByRole("heading", { name: "Sign in to LedgerLoop" })).toBeVisible({
      timeout: 15000,
    });
    consoleErrors.length = 0;

    // 2. Navigate to /onboarding and create a fresh organization
    await page.goto("/onboarding");
    await expect(page.getByRole("heading", { name: "Create organization workspace" })).toBeVisible();

    const unique = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    const email = `e2e-admin-${unique}@example.com`;
    await page.locator("#org-name").fill(`E2E Logistics ${unique}`);
    await page.locator("#admin-name").fill("Priya Nair");
    await page.locator("#admin-email").fill(email);
    await page.locator("#admin-password").fill("StrongPass123!");
    await page.getByRole("button", { name: /Create workspace/i }).click();

    // 3. Lands on authenticated Exceptions queue
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    // 4. Verify zero auth tokens in localStorage or sessionStorage
    const storageTokens = await page.evaluate(() => ({
      lsKeys: Object.keys(window.localStorage),
      ssKeys: Object.keys(window.sessionStorage),
    }));
    expect(storageTokens.lsKeys.join(",")).not.toMatch(/token|jwt|auth/i);
    expect(storageTokens.ssKeys.join(",")).not.toMatch(/token|jwt|auth/i);

    // 5. Enable mandatory TOTP MFA for FINANCE_ADMIN in /settings/security
    await page.goto("/settings/security");
    await expect(page.getByRole("heading", { name: "Security & MFA" })).toBeVisible();
    await page.getByRole("button", { name: "Set up TOTP MFA" }).click();
    const secretText = (await page.locator("code").first().textContent())?.trim() ?? "";
    expect(secretText.length).toBeGreaterThan(10);
    // Avoid 30s TOTP boundary rollover
    if (Math.floor(Date.now() / 1000) % 30 >= 27) {
      await page.waitForTimeout(3500);
    }
    await page.locator('input[type="text"]').last().fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Confirm & enable" }).click();
    await expect(page.getByText("Enabled", { exact: true })).toBeVisible({ timeout: 10000 });

    // 6. Create an exception case in the new workspace
    await page.goto("/exceptions");
    await page.getByRole("button", { name: "New case" }).click();
    await page.getByPlaceholder("SST-2299").fill(`E2E-INV-${unique}`);
    await page.getByRole("button", { name: "Create case" }).click();
    await expect(page.getByText("Three-way invoice comparison")).toBeVisible({ timeout: 15000 });

    // 7. Navigate across Overview, Memory, Activity, Learning Lab, Team Settings
    await page.goto("/overview");
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();

    await page.goto("/memory");
    await expect(page.getByRole("heading", { name: "Memory Explorer" })).toBeVisible();

    await page.goto("/activity");
    await expect(page.getByRole("heading", { name: "Learning Activity" })).toBeVisible();

    await page.goto("/learning-lab");
    await expect(page.getByRole("heading", { name: "Learning Lab" })).toBeVisible();

    await page.goto("/settings/team");
    await expect(page.getByRole("heading", { name: "Team & Roles" })).toBeVisible();
    await expect(page.getByText(email)).toBeVisible();

    // 7.5 Verify /accept-invite, /verify-email, and /reset-password UI routes render
    await page.goto("/accept-invite");
    await expect(page.getByRole("heading", { name: "Accept workspace invitation" })).toBeVisible();

    await page.goto("/verify-email");
    await expect(page.getByRole("heading", { name: "Verify email address" })).toBeVisible();

    await page.goto("/reset-password");
    await expect(page.getByRole("heading", { name: "Reset password" })).toBeVisible();

    // 8. Sign out and sign back in (including MFA recovery toggle & TOTP verification)
    await page.goto("/exceptions");
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in to LedgerLoop" })).toBeVisible({
      timeout: 15000,
    });

    await page.locator("#login-email").fill(email);
    await page.locator("#login-password").fill("StrongPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page.locator("#mfa-code")).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: "Use recovery code" }).click();
    await expect(page.getByText("Single-use recovery code")).toBeVisible();
    await page.getByRole("button", { name: "Use authenticator code" }).click();
    await page.locator("#mfa-code").fill(generateTotp(secretText));
    await page.getByRole("button", { name: "Verify MFA" }).click();
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible({ timeout: 15000 });

    expect(consoleErrors).toEqual([]);
  });
});
