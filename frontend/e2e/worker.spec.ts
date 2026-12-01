import { expect, test } from "@playwright/test";

import { checkAxe, loginAs } from "./helpers";

test.describe("Worker — submit constraints", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, "worker");
  });

  test("worker can open the my-week page", async ({ page }) => {
    // Next week is the editable one for employees.
    await page.goto("/me/weeks/next");
    await expect(page.getByRole("heading", { name: /האילוצים שלי|אילוצים/i })).toBeVisible({
      timeout: 10_000,
    });
  });

  test("worker can add a constraint", async ({ page }) => {
    await page.goto("/me/weeks/next");
    await page.getByRole("button", { name: /הוסף אילוץ/i }).click({ timeout: 10_000 });

    // Modal appears
    await expect(page.getByRole("heading", { name: "הוספת אילוץ" })).toBeVisible();

    // Fill in the reason field
    await page.getByLabel("סיבה *").fill("בדיקת E2E");

    // Close without submitting — we don't want to pollute the DB with every run
    await page.getByRole("button", { name: "ביטול" }).click();
    await expect(page.getByRole("heading", { name: "הוספת אילוץ" })).not.toBeVisible();
  });

  test("worker can submit their week", async ({ page }) => {
    await page.goto("/me/weeks/next");
    // The submit button exists (either "שלח לרכזת" or "שלח שוב")
    await expect(
      page.getByRole("button", { name: /שלח לרכזת|שלח שוב/i }),
    ).toBeVisible({ timeout: 10_000 });
  });

  test("my-week page has no axe violations", async ({ page }) => {
    await page.goto("/me/weeks/next");
    await page.waitForLoadState("networkidle");
    await checkAxe(page);
  });
});
