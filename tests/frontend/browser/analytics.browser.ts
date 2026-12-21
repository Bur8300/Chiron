// UI-10 AI Token Analitiği in a real browser: charts, 360 px layout, WCAG 2.1 AA (#194, NFR-15).
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const chem = { id: "chem", name: "Kimya" };
const people = ["Elif Aksoy", "Irmak Yıldırım", "Defne Çelik"].map((full_name, i) => ({
  id: String(i),
  full_name,
  class_name: i === 2 ? "10-B" : "10-A",
}));
const report = {
  from: "2026-12-01",
  to: "2026-12-21",
  total_tokens: 21450,
  request_count: 20,
  global_average_tokens: 9800,
  by_course: [
    { course_id: "k", course_name: "Kimya 10", total_tokens: 14000, average_tokens: 7000, request_count: 12 },
    { course_id: "m", course_name: "Matematik 10", total_tokens: 6950, average_tokens: 6950, request_count: 7 },
    { course_id: null, course_name: "Derse bağlı değil", total_tokens: 500, average_tokens: 500, request_count: 1 },
  ],
  by_class: [
    { class_id: "a", class_name: "10-A", total_tokens: 21450, average_tokens: 10725, student_count: 2 },
  ],
  by_student: people.map((student, i) => ({
    student,
    total_tokens: [12400, 9050, 0][i],
    request_count: [12, 8, 0][i],
    monthly_quota_percent: [84, 45.25, 0][i],
    top_course_name: ["Kimya 10", "Matematik 10", null][i],
  })),
  by_purpose: [
    { purpose: "question", total_tokens: 11000, request_count: 12 },
    { purpose: "summary", total_tokens: 6000, request_count: 4 },
    { purpose: "quiz", total_tokens: 3950, request_count: 3 },
    { purpose: "study_plan", total_tokens: 500, request_count: 1 },
  ],
  daily_series: [18, 19, 20, 21].map((day, i) => ({
    date: `2026-12-${day}`,
    total_tokens: [4000, 6000, 5450, 6000][i],
    request_count: 5,
    by_course: [
      { course_id: "k", total_tokens: [3000, 4000, 3000, 4000][i] },
      { course_id: "m", total_tokens: [1000, 2000, 1950, 2000][i] },
      ...(i === 2 ? [{ course_id: null, total_tokens: 500 }] : []),
    ],
  })),
};

for (const role of ["teacher", "administrator"]) {
  test(`${role} token analytics works on small and large screens`, async ({ page }, info) => {
    const teacher = role === "teacher";
    await page.route("**/api/v1/**", (route) => {
      const path = new URL(route.request().url()).pathname;
      const json = path.endsWith("/refresh")
        ? { access_token: "token", token_type: "bearer", expires_in: 900 }
        : path.endsWith("/me")
          ? { id: "staff", full_name: "Örnek Kullanıcı", portal_id: "demo", role, subject: teacher ? chem : undefined }
          : report;
      return route.fulfill({ json });
    });
    await page.goto(teacher ? "/ogretmen/token-analitigi" : "/yonetici/token-analitigi");
    await expect(page.getByRole("table", { name: "Öğrenci token tablosu" })).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Rol" })).toHaveCount(teacher ? 0 : 1);
    for (const width of [360, 1360]) {
      await page.setViewportSize({ width, height: 960 });
      // Both Recharts charts draw their bars.
      await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
      await page.screenshot({ path: info.outputPath(`${role}${width}.png`), fullPage: true, animations: "disabled" });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(result.violations).toEqual([]);
    }
    // The school average is above the highest bar; the axis grows to show its line.
    await expect(page.locator(".recharts-reference-line-line")).toHaveCount(1);
    await page.getByRole("button", { name: "Tablo görünümü" }).click();
    await expect(page.getByRole("table", { name: "Günlük token kullanımı" })).toBeVisible();
  });
}
