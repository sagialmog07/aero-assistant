import { expect, test } from "@playwright/test";

import { approveShortfalls, checkAxe, loginAs } from "./helpers";

function lastSunday(): string {
  const day = new Date();
  day.setDate(day.getDate() - day.getDay() - 7);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

test.describe("History — looking back", () => {
  test("a worker opens last week's published roster from the history screen", async ({
    page,
    browser,
  }) => {
    const week = lastSunday();
    const manager = await browser.newPage();
    await loginAs(manager, "manager");
    await approveShortfalls(manager, week);
    const published = await manager.request.post(`/api/weeks/${week}/publish`);
    expect(published.ok()).toBeTruthy();
    await manager.close();

    await page.setViewportSize({ width: 390, height: 844 });
    await loginAs(page, "worker");
    await page.goto("/history");
    await page.getByRole("tab", { name: "סידורים שפורסמו" }).click();
    await page.locator(`a[href="/weeks/${week}/roster"]`).click();

    await expect(page).toHaveURL(`/weeks/${week}/roster`);
    // Wait for the roster itself, so that the history list is gone.
    await expect(page.getByRole("heading", { name: /תכנון שבועי/ })).toBeVisible();
    await expect(page.getByText(/פורסם ב-/)).toBeVisible({ timeout: 10_000 });
  });

  test("both home screens have no axe violations", async ({ page, browser }) => {
    await loginAs(page, "worker");
    await expect(page.getByRole("heading", { name: "המשמרות הקרובות שלי" })).toBeVisible();
    await checkAxe(page);
    // The accessibility checker needs a page that has its own context.
    const context = await browser.newContext();
    const manager = await context.newPage();
    await loginAs(manager, "manager");
    await expect(manager.getByRole("heading", { name: /^שבוע נוכחי:/ })).toBeVisible();
    await checkAxe(manager);
    await context.close();
  });

  test("history page has no axe violations", async ({ page }) => {
    await loginAs(page, "worker");
    await page.goto("/history");
    await expect(page.getByRole("heading", { name: "היסטוריה" })).toBeVisible();
    await checkAxe(page);
  });
});
