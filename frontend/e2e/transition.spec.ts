import { expect, test } from "@playwright/test";

import { loginAs } from "./helpers";

test.describe("Moving between screens from the side menu", () => {
  test("each click on the menu starts a view transition", async ({ page }) => {
    await loginAs(page, "manager");
    const menu = page.getByRole("navigation", { name: "תפריט ראשי" });
    await expect(menu).toBeVisible();
    // Counts the browser's view transitions, which the menu links ask for.
    await page.evaluate(() => {
      const w = window as unknown as { __transitions: number };
      w.__transitions = 0;
      const start = document.startViewTransition.bind(document);
      document.startViewTransition = (...args: Parameters<typeof start>) => {
        w.__transitions++;
        return start(...args);
      };
    });

    const count = () =>
      page.evaluate(() => (window as unknown as { __transitions: number }).__transitions);

    // Opening the group is not a move between screens, so it starts no transition.
    await menu.getByText("כלים נוספים").click();
    await menu.locator('a[href="/vehicles"]').click();
    await expect(page).toHaveURL(/\/vehicles$/);
    await expect.poll(count).toBe(1);
    await menu.locator('a[href="/calendar"]').click();
    await expect(page).toHaveURL(/\/calendar$/);
    await expect.poll(count).toBe(2);
  });

  test("the screen and the menu are separate layers, so only the screen moves", async ({
    page,
  }) => {
    await loginAs(page, "manager");
    await expect(page.locator(".aero-screen")).toBeVisible();
    const names = await page.evaluate(() =>
      ["aero-screen", "aero-menu", "aero-header"].map(
        (cls) => getComputedStyle(document.querySelector(`.${cls}`)!).viewTransitionName,
      ),
    );
    expect(names).toEqual(["aero-screen", "aero-menu", "aero-header"]);
  });
});
