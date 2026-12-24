import type { Locator } from "@playwright/test";
import { bookName, passageText, uploadName } from "./mockApi";
import { expect, expectFitsPhone, openFromMenu, test } from "./phone";

test("student signs in, opens a course and uploads a PDF", async ({
  page,
  api,
}) => {
  await page.goto("/");
  // The button is enabled after the session check. Text typed during the check can be lost.
  const signIn = page.getByRole("button", { name: "Giriş yap", exact: true });
  await expect(signIn).toBeEnabled();
  await page.getByLabel("Portal kimliği").fill("OGR-1001");
  await page.getByLabel("Şifre", { exact: true }).fill("mock-password");
  await expectFitsPhone(page);
  await signIn.tap();
  await expect(page).toHaveURL(/\/ogrenci\/dersler$/);

  await page.getByRole("button", { name: /Kimya 10/ }).tap();
  await expect(page.getByText("Kimyasal bağlar")).toBeVisible();
  await expect(page.getByTitle(bookName)).toBeVisible();
  await expectFitsPhone(page);

  await page.getByRole("link", { name: "Kaynakları yönet" }).tap();
  await expect(
    page.getByRole("combobox", { name: "Ders", exact: true }),
  ).toHaveValue("chem-10");
  const picker = page.waitForEvent("filechooser");
  await page.getByText("Dosya seç").tap();
  await (
    await picker
  ).setFiles({
    name: uploadName,
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7"),
  });
  await page.getByRole("button", { name: "Yükle", exact: true }).tap();

  const row = page.getByRole("listitem").filter({ hasText: uploadName });
  await expect(row.getByText("İşleniyor")).toBeVisible();
  await expect(row.getByText("Hazır")).toBeVisible();
  await expectFitsPhone(page);
  expect(api.uploads).toEqual([
    expect.stringContaining("multipart/form-data; boundary="),
  ]);
});

test("student asks a question and opens the cited passage", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  await openFromMenu(page, "Soru sor");
  const rail = page.getByRole("button", { name: /^Kaynaklar ·/ });
  await rail.tap();
  await page
    .getByRole("combobox", { name: "Ders", exact: true })
    .selectOption("chem-10");
  await rail.tap();
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByTitle(bookName).getByRole("checkbox")).toBeChecked();
  await sheet.getByRole("button", {name: "Tamam"}).tap();
  await page.getByLabel("Sorun", { exact: true }).fill("Mol nedir?");
  await page.getByRole("button", { name: "Gönder", exact: true }).tap();

  await expect(page.getByText("Mol, madde miktarının birimidir")).toBeVisible();
  const citation = page.getByRole("button", { name: /Sayfa 4/ });
  await citation.tap();
  await expect(page.getByText(passageText)).toBeVisible();
  await expectFitsPhone(page);
  await page.getByRole("button", { name: "Kapat" }).tap();
  await expect(page.getByText(passageText)).toBeHidden();
});

test("a new answer is above the question box in a long conversation", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/soru-cevap");
  await page.getByRole("button", { name: /^Kaynaklar ·/ }).tap();
  await page
    .getByRole("combobox", { name: "Ders", exact: true })
    .selectOption("chem-10");
  const question = page.locator("#question-text");
  const send = page.getByRole("button", { name: "Gönder", exact: true });
  const answers = page.getByRole("article");
  const aboveTheBox = (locator: Locator) =>
    expect
      .poll(() =>
        locator.evaluate((element) => {
          const box = element.getBoundingClientRect();
          const form = document.querySelector("form.sticky")!;
          return box.top >= 0 && box.bottom <= form.getBoundingClientRect().top;
        }),
      )
      .toBe(true);

  for (let count = 1; count <= 4; count++) {
    await question.fill(`Mol nedir? (${count})`);
    await send.tap();
    await expect(answers).toHaveCount(count);
    await expect(answers.last()).toContainText(`Mol nedir? (${count})`);
    await aboveTheBox(answers.last().getByText("Mol, madde miktarının birimidir"));
  }

  // Enter sends the question too. This key press must not stop the scroll.
  await question.fill("Mol nedir? (5)");
  await question.press("Enter");
  await expect(answers).toHaveCount(5);
  await aboveTheBox(answers.last().getByText("Mol, madde miktarının birimidir"));

  // The student also sees that the answer is on the way. A tap does not stop the scroll.
  let answer = () => {};
  await page.route("**/courses/*/questions", async (route) => {
    await new Promise<void>((resolve) => (answer = resolve));
    await route.fallback();
  });
  const pending = page.getByText("Yanıt hazırlanıyor");
  await question.fill("Mol nedir? (6)");
  await send.tap();
  await aboveTheBox(pending);
  await pending.tap();
  answer();
  await expect(answers).toHaveCount(6);
  await expect(answers.last()).toContainText("Mol nedir? (6)");
  await aboveTheBox(answers.last().getByText("Mol, madde miktarının birimidir"));

  // The page does not move when the student scrolled up to read an earlier answer.
  await question.fill("Mol nedir? (7)");
  await send.tap();
  await aboveTheBox(pending);
  await page.evaluate(() => window.scrollTo(0, 100));
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(100);
  answer();
  await expect(answers).toHaveCount(7);
  await expect(question).toBeEnabled();
  expect(await page.evaluate(() => window.scrollY)).toBe(100);
});

test("student creates a summary and downloads the PDF", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  await openFromMenu(page, "Özetlerim");
  await page
    .getByRole("combobox", { name: "Ders", exact: true })
    .selectOption("chem-10");
  await page.getByLabel(bookName).tap();
  await page.getByRole("button", { name: "Özet oluştur" }).tap();
  await expect(page.getByText("Sırada")).toBeVisible();

  const save = page.getByRole("button", { name: "PDF indir" });
  await expect(save).toBeVisible();
  await expectFitsPhone(page);
  const download = page.waitForEvent("download");
  await save.tap();
  expect((await download).suggestedFilename()).toBe("Chiron-summary.pdf");
});

test("student creates a quiz, submits it and sees the result", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  await openFromMenu(page, "Kısa sınavlar");
  await page
    .getByRole("combobox", { name: "Ders", exact: true })
    .selectOption("chem-10");
  await page.getByLabel(bookName).tap();
  await page.getByRole("button", { name: "Sınav oluştur" }).tap();
  await page.getByRole("button", { name: "Sınavı çöz" }).tap();

  // Four correct answers. The last question stays blank.
  const questions = page.getByRole("group");
  await expect(questions).toHaveCount(5);
  for (let i = 0; i < 4; i++) {
    const answer = questions.nth(i).getByLabel("Avogadro sabiti");
    await answer.tap();
    await expect(answer).toBeChecked();
  }
  await expect(page.getByText("Yanıtlanan · 4/5")).toBeVisible();
  await expectFitsPhone(page);
  await page.getByRole("button", { name: "Sınavı gönder" }).tap();

  await expect(page.getByText("Puanın %80")).toBeVisible();
  await expect(page.getByText("Yanıtın · Boş")).toHaveCount(1);
  await page
    .getByRole("button", { name: /Sayfa 4/ })
    .first()
    .tap();
  await expect(page.getByText(passageText)).toBeVisible();
  await expectFitsPhone(page);
  expect(api.submissions).toHaveLength(1);
  expect(api.submissions[0].answers).toHaveLength(4);
});

test("student opens the study plan and goes to the course sources", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  await openFromMenu(page, "Çalışma planım", "Haftalık çalışma planım");
  const step = page.getByRole("link", { name: /Bağ türlerini karşılaştır/ });
  await expect(step).toBeVisible();
  await expectFitsPhone(page);
  await step.tap();
  await expect(page).toHaveURL(/\/ogrenci\/kaynaklar\?course=chem-10$/);
  await expect(page.getByTitle(bookName)).toBeVisible();

  await page.goBack();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Haftalık çalışma planım",
  );
});

test("student signs out and Back does not open the account again", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  await openFromMenu(page, "Hesabım");
  await expect(page.getByText("Örnek Öğrenci")).toBeVisible();
  await expectFitsPhone(page);
  await page.getByRole("button", { name: "Çıkış yap" }).tap();
  await expect(page).toHaveURL(/\/giris$/);
  await page.goBack();
  await expect(page).toHaveURL(/\/giris$/);
  await expect(page.getByText("Örnek Öğrenci")).toHaveCount(0);
});
