import { expect, test } from "@playwright/test";

test.describe("LedgerLoop E2E workflow", () => {
  test("queue, case review, overview, memory, activity, and learning lab load cleanly", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/exceptions");

    // Queue loads with seeded rows and scrolls only inside the table container on desktop
    await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible();
    await expect(page.getByText("EXC-201")).toBeVisible();
    await expect(page.getByRole("cell", { name: "Sri Sai Traders" }).first()).toBeVisible();

    const scrollMetrics = await page.evaluate(() => {
      const scroller = document.querySelector('[data-testid="exceptions-table-scroller"]');
      return {
        docOverflowY: document.documentElement.scrollHeight > window.innerHeight,
        tableScrollable: scroller ? scroller.scrollHeight > scroller.clientHeight : false,
      };
    });
    expect(scrollMetrics.docOverflowY).toBe(false);
    expect(scrollMetrics.tableScrollable).toBe(true);

    // Open Case Review for EXC-201
    await page.getByRole("cell", { name: "EXC-201" }).click();
    await expect(page).toHaveURL(/\/exceptions\/EXC-201/);
    await expect(page.getByText("Three-way invoice comparison")).toBeVisible();
    await expect(page.getByText("Deterministic findings")).toBeVisible();

    // Toggle OFF/ON and generate recommendation (degrades cleanly when unconfigured)
    await page.getByRole("button", { name: "off", exact: true }).click();
    await page.getByRole("button", { name: /Generate recommendation/i }).click();
    await expect(page.getByText(/Safe escalation fallback|Recommend|Escalate|Hold/i).first()).toBeVisible();

    // Navigate to Overview, Memory, Activity, Learning Lab and verify no whole-page overflow
    const assertNoPageOverflow = async () => {
      const overflow = await page.evaluate(
        () => document.documentElement.scrollHeight > window.innerHeight
      );
      expect(overflow).toBe(false);
    };

    await assertNoPageOverflow();

    await page.getByRole("link", { name: "Overview" }).click();
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await assertNoPageOverflow();

    await page.getByRole("link", { name: "Memory" }).click();
    await expect(page.getByRole("heading", { name: "Memory Explorer" })).toBeVisible();
    await assertNoPageOverflow();

    await page.getByRole("link", { name: "Activity" }).click();
    await expect(page.getByRole("heading", { name: "Learning Activity" })).toBeVisible();
    await assertNoPageOverflow();

    await page.getByRole("link", { name: "Learning Lab" }).click();
    await expect(page.getByRole("heading", { name: "Learning Lab" })).toBeVisible();
    await assertNoPageOverflow();

    // Responsive check at 390px mobile
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/exceptions");
    await expect(page.getByRole("button", { name: "Toggle navigation" })).toBeVisible();

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
