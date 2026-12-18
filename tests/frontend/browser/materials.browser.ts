import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("mobile summary download and quiz generation", async ({ page }, info) => {
  await page.setViewportSize({ width: 360, height: 840 });
  const item = {
    id: "i",
    source_ids: ["s"],
    created_at: "2026-12-18T13:00:00Z",
    job: { id: "j", status: "done" },
  };
  const quiz = {
    ...item,
    submitted: false,
    questions: Array.from({ length: 5 }, (_, i) => ({
      id: String(i),
      text: "Bir mol maddenin tanecik sayısı hangi sabitle ifade edilir?",
      topic: { name: "Mol Kavramı" },
      options: [
        { id: "a", text: "Avogadro sabiti" },
        { id: "b", text: "Planck sabiti" },
      ],
    })),
  };
  await page.route("**/api/v1/**", async (route) => {
    const r = route.request();
    const path = new URL(r.url()).pathname.split("/").pop();
    if (path === "pdf")
      return route.fulfill({
        contentType: "application/pdf",
        body: "%PDF-1.7",
      });
    if (path === "quizzes" && r.method() === "POST") {
      expect(r.postDataJSON()).toEqual({ source_ids: ["s"] });
      return route.fulfill({ status: 202, json: quiz });
    }
    const responses: Record<string, unknown> = {
      refresh: { access_token: "token", token_type: "bearer", expires_in: 900 },
      me: {
        id: "student",
        portal_id: "mock",
        full_name: "Örnek Öğrenci",
        role: "student",
      },
      courses: [{ id: "c", name: "Kimya", class_name: "10-A" }],
      sources: [
        { id: "s", file_name: "Kimya ders notları.pdf", status: "ready" },
      ],
      summaries: [item],
      quizzes: [],
      i: quiz,
    };
    return route.fulfill({ json: responses[path!] });
  });
  async function check(name: string) {
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(360);
    await page.screenshot({
      path: info.outputPath(name + ".png"),
      animations: "disabled",
    });
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  }
  await page.goto("/ogrenci/ozetler");
  await page.getByRole("checkbox").check();
  await check("summary");
  const download = page.waitForEvent("download", { timeout: 5000 });
  await page.getByText("PDF indir").click();
  expect((await download).suggestedFilename()).toBe("Chiron-i.pdf");
  await page.goto("/ogrenci/sinavlar");
  await page.getByRole("checkbox").check();
  await page.getByText("Sınav oluştur").click();
  await page.getByText("Sınavı çöz").click();
  await page.getByRole("radio").first().check();
  await page.evaluate(() => window.scrollTo(0, 0));
  await check("quiz");
});
