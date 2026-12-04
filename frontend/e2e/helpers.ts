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

/** A week is published only once everyone below their contract in it is ticked. */
export async function approveShortfalls(manager: Page, week: string) {
  const url = `/api/weeks/${week}/shortfalls`;
  const listed = await manager.request.get(url);
  expect(listed.ok()).toBeTruthy();
  const { people } = await listed.json();
  for (const entry of people) {
    const ticked = await manager.request.put(`${url}/${entry.person.employee_id}/approval`, {
      data: { contract: entry.contract, assignment_ids: entry.assignment_ids },
    });
    expect(ticked.ok()).toBeTruthy();
  }
}

/** The first day of next week, as the API writes it. */
export function nextSunday(): string {
  const day = new Date();
  day.setDate(day.getDate() - day.getDay() + 7);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}
