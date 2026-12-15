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
});
