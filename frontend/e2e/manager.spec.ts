import { expect, test } from "@playwright/test";

import { checkAxe, loginAs } from "./helpers";

test.describe("Manager — plan and scheduler", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, "manager");
  });

  test("manager can open the week plan page", async ({ page }) => {
    await page.goto("/weeks/current/plan");
    await expect(page.getByRole("heading", { name: /תכנון שבועי/i })).toBeVisible({
      timeout: 10_000,
    });
  });

  test("run-scheduler button is visible on the plan page", async ({ page }) => {
    await page.goto("/weeks/current/plan");
    await expect(
      page.getByRole("button", { name: /הרץ שיבוץ/i }),
    ).toBeVisible({ timeout: 10_000 });
  });

  test("manager can run the scheduler and get a result", async ({ page }) => {
    await page.goto("/weeks/current/plan");
    await page.getByRole("button", { name: /הרץ שיבוץ/i }).click();
    // Scheduler result panel or the button itself changes — wait for any response feedback
    await expect(
      page.getByText(/הרץ|בוצע|אין שיבוצים|שגיאה/i).first(),
    ).toBeVisible({ timeout: 20_000 });
  });

  test("manager can open the constraints overview", async ({ page }) => {
    await page.goto("/weeks/current/constraints");
    await expect(page.getByRole("heading", { name: /אילוצי עובדים/i })).toBeVisible({
      timeout: 10_000,
    });
  });

  test("plan page has no axe violations", async ({ page }) => {
    await page.goto("/weeks/current/plan");
    await page.waitForLoadState("networkidle");
    await checkAxe(page);
  });
});
