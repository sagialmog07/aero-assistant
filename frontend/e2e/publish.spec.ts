import { expect, test } from "@playwright/test";

import { approveShortfalls, checkAxe, loginAs, nextSunday } from "./helpers";

test.describe("Publishing the roster", () => {
  test("a manager publishes next week and a worker sees it", async ({ page, browser }) => {
    const manager = await browser.newPage();
    await loginAs(manager, "manager");
    await approveShortfalls(manager, nextSunday());
    await manager.goto("/weeks/next/plan");
    const publish = /^(שלח פרסום|פרסם שוב)$/;
    await manager.getByRole("button", { name: publish }).click();
    await manager.getByRole("dialog").getByRole("button", { name: publish }).click();
    await expect(manager.getByText(/פורסם ב-/)).toBeVisible({ timeout: 10_000 });
    await manager.close();

    await loginAs(page, "worker");
    await page.goto("/weeks/next/roster");
    await expect(page.getByText(/פורסם ב-/)).toBeVisible({ timeout: 10_000 });
  });

  test("the calendar's month view has no axe violations", async ({ page }) => {
    await loginAs(page, "worker");
    await page.goto("/calendar");
    await page.getByRole("tab", { name: "חודש" }).click();
    await expect(page.getByRole("button", { name: "לחודש הבא" })).toBeVisible({
      timeout: 10_000,
    });
    await checkAxe(page);
  });
});
