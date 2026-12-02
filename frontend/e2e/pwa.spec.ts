import { expect, test } from "@playwright/test";

test("every icon the app names for installing exists and has its stated size", async ({
  request,
  page,
}) => {
  const manifest = await (await request.get("/manifest.json")).json();
  await page.goto("/login");
  const apple = await page.locator('link[rel="apple-touch-icon"]').getAttribute("href");
  const icons = [...manifest.icons, { src: apple, sizes: "180x180", type: "image/png" }];
  for (const icon of icons.filter((i) => i.type === "image/png")) {
    const response = await request.get(icon.src);
    expect(response.headers()["content-type"]).toContain("image/png");
    const bytes = await response.body();
    // A PNG states its width and height right after its signature.
    expect(`${bytes.readUInt32BE(16)}x${bytes.readUInt32BE(20)}`).toBe(icon.sizes);
  }
  expect(manifest.icons.some((i: { purpose: string }) => i.purpose === "maskable")).toBe(true);
});
