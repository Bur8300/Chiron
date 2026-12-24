// The demo flow in the browser, with a mocked API (#196, WBS-10.5).
//
// The flow is the 4-act scenario of ISS-13 in the product package of Burak, with the demo
// accounts of #197 (OGR-1001 Elif, OGT-2001 Murat):
//   1. Elif activates her account with a one-time code.
//   2. Murat uploads a source, assigns a quiz or summary to the weak group, writes a plan note.
//   3. Elif asks a question, gets a summary, solves a quiz and ticks a plan step.
//   4. Murat sees the results and the token analytics.
// The chained test runs the steps that exist on main. The probes at the end check only the
// entry control of each screen that is not built yet. They are `test.fail`: when the screen
// lands, the probe passes, the run fails, and the screen PR removes `test.fail`.
// The real end-to-end check against the backend is the demo rehearsal (#197).
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import type { components } from "../../../frontend/src/api/generated/schema";

type Schema = components["schemas"];
type Role = "student" | "teacher";

const chemistry: Schema["Subject"] = { id: "chem", name: "Kimya" };
const elif: Schema["StudentRef"] = { id: "elif", full_name: "Elif Aksoy", class_name: "10-A" };
const activationCode = "K7M2-QX9P";
const people: Record<Role, Schema["User"]> = {
  student: { id: "elif", portal_id: "OGR-1001", full_name: "Elif Aksoy", role: "student" },
  teacher: {
    id: "murat",
    portal_id: "OGT-2001",
    full_name: "Murat Ercan",
    role: "teacher",
    subject: chemistry,
  },
};
const book = "Kimya 10 ders kitabı.pdf";
const source: Schema["Source"] = {
  id: "s",
  course_id: "c",
  file_name: book,
  format: "pdf",
  size_bytes: 1_000_000,
  status: "ready",
  created_at: "2026-12-18T09:00:00Z",
} as Schema["Source"];
const citation: Schema["Citation"] = {
  marker: 1,
  passage_id: "p",
  source_id: "s",
  source_file_name: book,
  location: { page: 12 },
} as Schema["Citation"];
const summary = {
  id: "sum",
  course_id: "c",
  source_ids: ["s"],
  created_at: "2026-12-18T10:00:00Z",
  job: { id: "j1", status: "done" },
};
const topic = { id: "mol", name: "Mol kavramı" };
const questions = Array.from({ length: 5 }, (_, i) => ({
  id: `q${i}`,
  text: `Mol kavramı sorusu ${i + 1}`,
  topic,
  options: ["a", "b", "c", "d"].map((letter) => ({ id: `${letter}${i}`, text: `Şık ${letter}` })),
}));
const quiz = {
  id: "quiz",
  course_id: "c",
  source_ids: ["s"],
  submitted: false,
  created_at: "2026-12-18T11:00:00Z",
  job: { id: "j2", status: "done" },
  questions,
};
const result: Schema["QuizResult"] = {
  score: 80,
  topic_scores: [{ topic, correct: 4, total: 5 }],
  questions: questions.map((q, i) => ({
    question_id: q.id,
    selected_option_id: `a${i}`,
    correct_option_id: i === 4 ? `b${i}` : `a${i}`,
    is_correct: i !== 4,
    citation,
  })),
};
const plan = {
  week_start: "2026-12-21",
  grades_read_at: "2026-12-21T03:00:00Z",
  created_at: "2026-12-21T03:10:00Z",
  status: "ready",
  items: [
    {
      topic,
      course_id: "c",
      reason: "below_threshold",
      success_rate: 45,
      class_average: null,
      hours: 2,
      steps: [{ id: "step-1", kind: "review_topic", text: "Mol ve Avogadro sayısını tekrar et." }],
    },
  ],
};
const performance: Schema["StudentPerformance"][] = [
  { student: elif, topics: [{ subject: chemistry, topic, success_rate: 45 }] },
];
const analytics: Schema["TokenAnalyticsReport"] = {
  from: "2026-12-01",
  to: "2026-12-21",
  total_tokens: 1200,
  request_count: 3,
  global_average_tokens: null,
  by_course: [
    { course_id: "c", course_name: "Kimya 10", total_tokens: 1200, average_tokens: 1200, request_count: 3 },
  ],
  by_class: [
    { class_id: "10a", class_name: "10-A", total_tokens: 1200, average_tokens: 1200, student_count: 1 },
  ],
  by_student: [
    { student: elif, total_tokens: 1200, request_count: 3, monthly_quota_percent: 0.02, top_course_name: "Kimya 10" },
  ],
  by_purpose: [{ purpose: "question", total_tokens: 1200, request_count: 3 }],
  daily_series: [
    {
      date: "2026-12-21",
      total_tokens: 1200,
      request_count: 3,
      by_course: [{ course_id: "c", total_tokens: 1200 }],
    },
  ],
};

/** A fake API with a session. The answers follow contracts/openapi.yaml. */
async function fakeApi(page: Page) {
  const state: { role: Role | null; quiz: typeof quiz & { result?: Schema["QuizResult"] } } = {
    role: null,
    quiz: { ...quiz },
  };
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1", "");
    const json = (body: unknown, status = 200) => route.fulfill({ status, json: body });
    if (path === "/auth/login") {
      const { portal_id } = request.postDataJSON();
      state.role = portal_id.startsWith("OGT") ? "teacher" : "student";
      return json({ access_token: "t", refresh_token: "r", token_type: "bearer", expires_in: 900 });
    }
    if (path === "/auth/activate") {
      if (request.postDataJSON().activation_code !== activationCode)
        return json({ status: 400, code: "activation_failed", title: "Activation failed" }, 400);
      state.role = "student";
      return json({ access_token: "t", refresh_token: "r", token_type: "bearer", expires_in: 900 });
    }
    if (path === "/auth/logout") {
      state.role = null;
      return route.fulfill({ status: 204 });
    }
    if (!state.role)
      return json({ status: 401, code: "unauthorized", title: "Unauthorized" }, 401);
    if (path === "/auth/refresh")
      return json({ access_token: "t", token_type: "bearer", expires_in: 900 });
    if (path === "/me") return json(people[state.role]);
    if (path === "/me/token-usage")
      return json({ used_tokens: 1200, limit_tokens: 5_000_000, resets_at: "2027-01-01T00:00:00Z" });
    if (path === "/courses") return json([{ id: "c", name: "Kimya 10", class_name: "10-A" }]);
    if (path === "/courses/c/sources") return json([source]);
    if (path === "/courses/c/conversations") return json([]);
    if (path === "/courses/c/questions") {
      if (request.method() === "GET") return json({ items: [], next_cursor: null });
      const answer = {
        id: "a",
        question: "Kütlenin korunumu yasasını kim bulmuştur?",
        answer: "Lavoisier bulmuştur [1].",
        has_answer: true,
        citations: [citation],
        source_ids: ["s"],
        created_at: "2026-12-21T10:00:00Z",
      };
      return route.fulfill({
        contentType: "text/event-stream",
        body: `event: answer.done\ndata: ${JSON.stringify(answer)}\n\n`,
      });
    }
    if (path === "/passages/p")
      return json({ id: "p", source_id: "s", text: "Lavoisier kütlenin korunumunu buldu." });
    if (path.endsWith("/summaries")) return json([summary]);
    if (path === "/summaries/sum/pdf")
      return route.fulfill({ contentType: "application/pdf", body: "%PDF-1.7" });
    if (path.endsWith("/quizzes"))
      return request.method() === "POST" ? json(state.quiz, 202) : json([]);
    if (path === "/quizzes/quiz") return json(state.quiz);
    if (path === "/quizzes/quiz/submission") {
      state.quiz = { ...state.quiz, submitted: true, result };
      return json(result);
    }
    if (path === "/study-plans/current") return json(plan);
    if (path === "/dashboard/students") return json(performance);
    if (path === "/dashboard/students/elif") return json(performance[0]);
    if (path === "/dashboard/token-analytics") return json(analytics);
    return json({ status: 404, code: "not_found", title: "Not found" }, 404);
  });
}

async function login(page: Page, portalId: string) {
  await page.goto("/giris");
  await page.getByLabel("Portal kimliği").fill(portalId);
  await page.getByLabel("Şifre", { exact: true }).fill("mavi-kalem-42");
  await page.getByRole("button", { name: "Giriş yap", exact: true }).click();
}

async function fitsAndIsAccessible(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    width,
  );
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

for (const width of [1360, 360]) {
  test(`demo flow of the built screens at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await fakeApi(page);

    // Act 1: Elif activates her account with the one-time code.
    await page.goto("/hesap-etkinlestir");
    await page.getByLabel("Portal kimliği").fill("OGR-1001");
    await page.getByLabel(/aktivasyon kodu/i).fill(activationCode);
    await page.locator("#password").fill("mavi-kalem-42");
    await page.getByLabel("Şifreyi tekrar yaz").fill("mavi-kalem-42");
    await fitsAndIsAccessible(page, width);
    await page.getByRole("button", { name: "Hesabını etkinleştir", exact: true }).click();
    await expect(page).toHaveURL(/ogrenci\/dersler$/);

    // Act 3: Elif studies.

    await page.goto("/ogrenci/soru-cevap");
    const question = page.getByRole("textbox", { name: "Sorun" });
    await question.fill("Kütlenin korunumu yasasını kim bulmuştur?");
    await question.press("Enter");
    await expect(page.getByText("Lavoisier bulmuştur")).toBeVisible();
    await page.getByRole("button", { name: /Sayfa 12/ }).click();
    await expect(page.getByText("Lavoisier kütlenin korunumunu buldu.")).toBeVisible();
    await fitsAndIsAccessible(page, width);

    await page.goto("/ogrenci/ozetler");
    const download = page.waitForEvent("download");
    await page.getByText("PDF indir").click();
    expect((await download).suggestedFilename()).toMatch(/\.pdf$/);

    await page.goto("/ogrenci/sinavlar");
    await page.getByRole("checkbox", { name: book }).check();
    await page.getByText("Sınav oluştur").click();
    await page.getByText("Sınavı çöz").click();
    for (const q of questions)
      await page
        .getByRole("group", { name: new RegExp(`${q.text}$`) })
        .getByRole("radio")
        .first()
        .check();
    await page.getByRole("button", { name: "Sınavı gönder" }).click();
    await expect(page.getByText(/Puanın/)).toBeInViewport();
    await expect(page.getByText("%80")).toBeVisible();
    await fitsAndIsAccessible(page, width);

    await page.goto("/ogrenci/calisma-plani");
    await expect(page.getByText("Mol ve Avogadro sayısını tekrar et.")).toBeVisible();

    // Act 4: Murat sees the result and the token usage of his student.
    await page.goto("/hesabim");
    await page.getByRole("button", { name: "Çıkış yap", exact: true }).click();
    await login(page, "OGT-2001");
    await expect(page).toHaveURL(/ogretmen\/ogrenciler$/);
    const table = page.getByRole("table", { name: "Konu bazında başarı" });
    await expect(table.getByText("Elif Aksoy")).toBeVisible();
    await expect(table.getByText("%45")).toBeVisible();
    await fitsAndIsAccessible(page, width);
    // The browser Back button returns from the detail to the list. Forward opens it again.
    const back = page.getByRole("button", { name: "Listeye dön" });
    await table.getByRole("button", { name: /Elif Aksoy/ }).click();
    await expect(back).toBeFocused();
    await page.goBack();
    await expect(table.getByRole("button", { name: /Elif Aksoy/ })).toBeFocused();
    await page.goForward();
    await back.click();
    await expect(table.getByRole("button", { name: /Elif Aksoy/ })).toBeFocused();
    await expect(page).toHaveURL(/ogretmen\/ogrenciler$/);

    if (width === 360) await page.getByRole("button", { name: "Menüyü aç" }).click();
    await page
      .getByRole("navigation")
      .getByRole("link", { name: "AI Token Analitiği", exact: true })
      .click();
    await expect(page).toHaveURL(/ogretmen\/token-analitigi$/);
    const tokens = page
      .getByRole("table", { name: "Öğrenci token tablosu" })
      .getByRole("row", { name: /Elif Aksoy/ });
    await expect(tokens.getByText("1.200")).toBeVisible();
    await fitsAndIsAccessible(page, width);
  });
}

test("act 3: Soru sor has a new conversation button (#192)", async ({ page }) => {
  await fakeApi(page);
  await login(page, "OGR-1001");
  await page.goto("/ogrenci/soru-cevap");
  await expect(page.getByRole("button", { name: /yeni sohbet/i })).toBeVisible({ timeout: 3000 });
});

// ---------------------------------------------------------------- screens not built yet

test.describe("demo screens that are not built yet", () => {
  test.beforeEach(async ({ page }) => fakeApi(page));

  test("act 2: the teacher can upload a source for the students (#195)", async ({ page }) => {
    await login(page, "OGT-2001");
    // "Kaynak Yükle" in the HTML prototype of the package.
    await expect(page.getByText(/kaynak yükle/i).first()).toBeVisible({ timeout: 3000 });
  });

  test("act 2: the teacher can write a study plan note (#195)", async ({ page }) => {
    await login(page, "OGT-2001");
    await page.getByRole("button", { name: /Elif Aksoy/ }).click();
    // "Çalışma Planına Not Ekle" in the HTML prototype of the package.
    await expect(page.getByText(/not ekle/i).first()).toBeVisible({ timeout: 3000 });
  });

  test("act 3: a plan step can be ticked (#195)", async ({ page }) => {
    await login(page, "OGR-1001");
    await page.goto("/ogrenci/calisma-plani");
    await expect(page.getByRole("checkbox", { name: /Mol ve Avogadro/ })).toBeVisible({
      timeout: 3000,
    });
  });
});
