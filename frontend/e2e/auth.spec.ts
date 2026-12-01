import { expect, test } from "@playwright/test";

import { checkAxe, loginAs } from "./helpers";

test.describe("Authentication", () => {
  test("manager can log in and reach the dashboard", async ({ page }) => {
    await loginAs(page, "manager");
    await expect(page.getByText("מסך הבית")).toBeVisible();
  });

  test("worker can log in and reach the dashboard", async ({ page }) => {
    await loginAs(page, "worker");
    await expect(page.getByText("הפרופיל שלי")).toBeVisible();
  });

  test("wrong password shows an error", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("שם משתמש").fill("nobody");
    await page.getByLabel("סיסמה").fill("wrongpassword");
    await page.getByRole("button", { name: "כניסה" }).click();
    await expect(page.getByRole("alert")).toBeVisible({ timeout: 5_000 });
  });

  test("login page has no axe violations", async ({ page }) => {
    await page.goto("/login");
    await checkAxe(page);
  });
});
