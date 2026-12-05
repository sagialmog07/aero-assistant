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

  test("manager can compute roster options", async ({ page }) => {
    await page.goto("/weeks/next/plan");
    await page.getByRole("button", { name: /הרץ שיבוץ/i }).click();
    await page.getByRole("button", { name: "חשב אפשרויות" }).click();
    // Options, or nothing left to fill: either way the server answered.
    await expect(page.getByRole("dialog").getByRole("button", { name: "חשב מחדש" })).toBeVisible({
      timeout: 30_000,
    });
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
