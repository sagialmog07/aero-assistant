import AxeBuilder from "@axe-core/playwright";
import { type Page, expect } from "@playwright/test";

import { E2E_MANAGER, E2E_WORKER } from "./global-setup";

export async function loginAs(page: Page, role: "manager" | "worker") {
  const creds = role === "manager" ? E2E_MANAGER : E2E_WORKER;
  await page.goto("/login");
  await page.getByLabel("שם משתמש").fill(creds.username);
  await page.getByLabel("סיסמה").fill(creds.password);
  await page.getByRole("button", { name: "כניסה" }).click();
  // Wait for redirect to home
  await expect(page).toHaveURL("/", { timeout: 10_000 });
}

export async function checkAxe(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .disableRules([
      "color-contrast", // Mantine palette; not our call
      "label", // Mantine hides unlabelled inputs inside composite pickers (Select, DatePicker, etc.)
    ])
    .analyze();
  expect(results.violations).toEqual([]);
}
