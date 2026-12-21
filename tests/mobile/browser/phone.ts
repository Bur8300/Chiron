import { expect, test as base, type Page } from "@playwright/test";
import { MockApi } from "./mockApi";

export { expect };

/** Each test gets its own mock API. A call without a mock fails the test. */
export const test = base.extend<{ api: MockApi }>({
  api: async ({ page }, provide) => {
    const api = new MockApi();
    await api.install(page);
    await provide(api);
    expect(api.unexpected, "calls without a mock").toEqual([]);
  },
});

/** Open a page through the phone menu, as a user does. */
export async function openFromMenu(page: Page, label: string, title = label) {
  await page.getByRole("button", { name: "Menüyü aç" }).tap();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: label, exact: true })
    .tap();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
  await expect(page.getByRole("navigation")).toBeHidden();
}

/** NFR-13: the page has no sideways scroll and no control outside the screen. */
export async function expectFitsPhone(page: Page) {
  // A phone browser can widen innerWidth to the content. Compare with the screen width.
  const width = page.viewportSize()!.width;
  const { scroll, outside } = await page.evaluate((width) => {
    const controls = document.querySelectorAll(
      "h1, a, button, input, select, textarea",
    );
    return {
      scroll: document.documentElement.scrollWidth,
      outside: [...controls]
        .filter((control) => {
          const box = control.getBoundingClientRect();
          // Hidden controls and screen reader controls are 0 or 1 px wide.
          return box.width > 1 && (box.left < -0.5 || box.right > width + 0.5);
        })
        .map((control) => control.outerHTML.slice(0, 120)),
    };
  }, width);
  expect(outside, "controls outside the screen").toEqual([]);
  expect(scroll, "page width").toBeLessThanOrEqual(width);
}
