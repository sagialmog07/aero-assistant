import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { checkAxe, loginAs } from "./helpers";

test.describe("Shift report", () => {
  test("a worker writes a report and downloads it as a PDF", async ({ page }) => {
    await loginAs(page, "worker");
    await page.goto("/report");
    await page.getByLabel("תאריך").fill("2027-01-09");
    await page.getByLabel("אתר", { exact: true }).fill("אתר לדוגמה");
    await page.getByLabel("הנדסה").fill("הערה ארוכה לדוגמה עם מספר 12 ומילה in English. ".repeat(8));
    await checkAxe(page);
    await page.getByRole("button", { name: "סיום", exact: true }).click();

    const waiting = page.waitForEvent("download");
    await page.getByRole("button", { name: "הורדת הדוח (PDF)" }).click();
    const download = await waiting;

    expect(download.suggestedFilename()).toBe("דוח משמרת 9.1.27.pdf");
    const file = readFileSync(await download.path());
    expect(file.subarray(0, 5).toString()).toBe("%PDF-");
    expect(file.length).toBeGreaterThan(20_000);
    if (process.env.REPORT_SAMPLE) await download.saveAs(process.env.REPORT_SAMPLE);
  });
});
