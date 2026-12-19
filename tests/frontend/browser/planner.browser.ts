import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("weekly topic cards fit phone and desktop and link to course resources", async ({
  page,
}, info) => {
  const plan = {
    week_start: "2026-12-14",
    grades_read_at: "2026-12-14T03:00:00Z",
    created_at: "2026-12-14T03:10:00Z",
    status: "ready",
    items: [
      {
        topic: { id: "a", name: "Kimyasal bağlar" },
        course_id: "chem",
        reason: "below_threshold",
        success_rate: 45,
        class_average: null,
        hours: 2,
        steps: [
          {
            kind: "review_topic",
            text: "İyonik ve kovalent bağları karşılaştır.",
          },
          {
            kind: "practice_questions",
            text: "Bağ türleriyle ilgili soruları çöz.",
          },
        ],
      },
      {
        topic: { id: "b", name: "Atom modelleri" },
        course_id: "chem",
        reason: "below_class_average",
        success_rate: 70,
        class_average: 90,
        hours: 1,
        steps: [
          {
            kind: "review_topic",
            text: "Atom modellerini tarih sırasına koy.",
          },
          {
            kind: "practice_questions",
            text: "Her modelin özelliklerini örneklerle eşleştir.",
          },
        ],
      },
    ],
  };
  await page.route("**/api/v1/**", (route) => {
    const url = route.request().url();
    const json = url.endsWith("/refresh")
      ? { access_token: "token", token_type: "bearer", expires_in: 900 }
      : url.endsWith("/me")
        ? {
            id: "u",
            full_name: "Örnek Öğrenci",
            role: "student",
            portal_id: "demo",
          }
        : plan;
    return route.fulfill({ json });
  });
  await page.goto("/ogrenci/calisma-plani");
  await expect(page.getByRole("article")).toHaveCount(2);
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.screenshot({
      path: info.outputPath("plan-" + width + ".png"),
      animations: "disabled",
      fullPage: true,
    });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  }
  const step = page.getByRole("link", { name: /İyonik/ });
  await step.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/kaynaklar\?course=chem$/);
});
