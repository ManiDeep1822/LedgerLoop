import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOT_DIR = path.resolve(__dirname, "../../../docs/screenshots");

test.describe("Phase 9 Visual & Functional QA", () => {
  test("captures all screens across 5 viewports with zero errors or overflow", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));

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
      await expect(page.getByText("EXC-201")).toBeVisible();

      const hasOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth
      );
      expect(hasOverflow).toBe(false);

      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, `exceptions-${vp.name}.png`),
        fullPage: false,
      });

      await page.goto("/exceptions/EXC-201");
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

    // Desktop 1440x900 full screen & dialog captures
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

    // Empty state on Exceptions search
    await page.goto("/exceptions");
    await page.getByLabel("Search exceptions").fill("NON_EXISTENT_QUERY_999");
    await expect(page.getByText("No exception cases match the current filters.")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "exceptions-empty-1440x900.png") });
    await page.getByRole("button", { name: "Clear filters" }).click();

    // New Case dialog + validation
    await page.getByRole("button", { name: "New case" }).click();
    await page.getByRole("button", { name: "Create case" }).click();
    await expect(page.getByText("Invoice number is required.")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "new-case-dialog-1440x900.png") });
    await page.getByRole("button", { name: "Cancel" }).click();

    // Correction dialog + validation
    await page.goto("/exceptions/EXC-201");
    await page.getByRole("button", { name: "Correct" }).click();
    await page.getByRole("button", { name: "Save & retain" }).click();
    await expect(
      page.getByText("Please provide a clear explanation (at least 5 characters).")
    ).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "correction-dialog-1440x900.png") });

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
