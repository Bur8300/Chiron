import { expect, test } from "@playwright/test";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

test("the design prototype opens each desktop and phone wireframe", async ({ page }) => {
  const index = resolve("../docs/design/wireframes/index.html");
  await page.goto(pathToFileURL(index).href);
  const links = page.locator("nav a");
  await expect(links).toHaveCount(12);
  const image = page.locator("#wireframe");
  for (const mode of ["desktop", "phone"]) {
    await page.setViewportSize({ width: mode === "phone" ? 360 : 1360, height: 800 });
    await page.locator("#" + mode).click();
    for (const link of await links.all()) {
      const key = (await link.getAttribute("href"))?.slice(1);
      await link.click();
      await expect(link).toHaveAttribute("aria-current", "page");
      await expect(image).toHaveAttribute("src", key + "-" + mode + ".svg");
      await image.evaluate((element: HTMLImageElement) => element.decode());
      await expect(image).toHaveAccessibleName(/.+/);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
  }
});
