// One-time codes for students (FR-02, UI-08, #195) in the browser, with a mocked API.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const names = [
  "Elif Aksoy",
  "Can Demir",
  "Abdurrahman Karamanoğulları",
  ...Array.from({ length: 37 }, (_, i) => "Örnek Öğrenci " + (i + 4)),
];
const students = names.map((full_name, i) => ({ id: "s" + i, full_name, class_name: "10-A" }));

async function fakeApi(page: Page) {
  await page.route("**/api/v1/**", (route) => {
    const url = route.request().url();
    if (url.endsWith("/refresh"))
      return route.fulfill({
        json: { access_token: "token", token_type: "bearer", expires_in: 900 },
      });
    if (url.endsWith("/me"))
      return route.fulfill({
        json: {
          id: "t",
          role: "teacher",
          portal_id: "OGT-2001",
          full_name: "Murat Ercan",
          subject: { id: "c", name: "Kimya" },
        },
      });
    const issued = students.map((student, i) => ({
      user_id: student.id,
      portal_id: "OGR-100" + i,
      full_name: student.full_name,
      purpose: "activation",
      code: "K7M2-QX" + String(i + 1).padStart(2, "0"),
      expires_at: "2027-01-06T09:00:00Z",
    }));
    if (url.endsWith("/bulk")) return route.fulfill({ status: 201, json: issued });
    if (url.endsWith("/access-codes")) return route.fulfill({ status: 201, json: issued[0] });
    return route.fulfill({ json: students.map((student) => ({ student, topics: [] })) });
  });
}

async function accessible(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

for (const width of [360, 1360]) {
  test(`one-time codes at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 800 });
    await fakeApi(page);
    await page.goto("/ogretmen/ogrenciler");

    // One student, with the keyboard only.
    const open = page.getByRole("button", { name: "Kod üret", exact: true }).first();
    await expect(open).toHaveAccessibleDescription(/Elif Aksoy/);
    await accessible(page, width);
    await page.screenshot({ path: info.outputPath("codes-list.png"), fullPage: true });
    await open.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    await accessible(page, width);
    await page.screenshot({ path: info.outputPath("codes-single.png") });
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(open).toBeFocused();

    // The class.
    await page.getByRole("button", { name: "Toplu aktivasyon kodu üret" }).click();
    await dialog.getByRole("button", { name: "Kodları üret" }).click();
    await expect(dialog.getByText("K7M2-QX01")).toBeVisible();
    await accessible(page, width);
    expect(await dialog.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: info.outputPath("codes-bulk.png") });

    // The printed page has only the codes.
    await page.emulateMedia({ media: "print" });
    await expect(dialog.getByText("K7M2-QX03")).toBeVisible();
    await expect(dialog.getByRole("button")).toHaveCount(0);
    await expect(page.locator("#root")).toBeHidden();
    await page.screenshot({ path: info.outputPath("codes-print.png") });
    // A long list goes to the next page. It is not cut at the end of the first page.
    const pdf = await page.pdf({ format: "A4", path: info.outputPath("codes.pdf") });
    expect(pdf.toString("latin1").match(/\/Type\s*\/Page\b/g)!.length).toBeGreaterThan(1);
    await page.emulateMedia({ media: "screen" });
    await dialog.getByRole("button", { name: "Kapat" }).click();
    await expect(page.getByText("K7M2-QX01")).toHaveCount(0);
  });
}

test("Escape does not close the dialog during a request or when it shows codes", async ({ page }) => {
  await fakeApi(page);
  let answer!: () => void;
  const wait = new Promise<void>((resolve) => (answer = resolve));
  await page.route("**/access-codes/bulk", async (route) => {
    await wait;
    await route.fallback();
  });
  await page.goto("/ogretmen/ogrenciler");
  await page.getByRole("button", { name: "Toplu aktivasyon kodu üret" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Kodları üret" }).click();
  await expect(dialog.getByRole("button", { name: "Üretiliyor…" })).toBeDisabled();
  for (let i = 0; i < 3; i++) await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();
  answer();
  await expect(dialog.getByText("K7M2-QX01")).toBeVisible();
  await expect(dialog.getByRole("heading")).toBeFocused();
  for (let i = 0; i < 3; i++) await page.keyboard.press("Escape");
  await expect(dialog.getByText("K7M2-QX01")).toBeVisible();
  await dialog.getByRole("button", { name: "Kapat" }).click();
  await expect(dialog).toHaveCount(0);
});
