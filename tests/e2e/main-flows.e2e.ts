// The main flows of the web application on the real system (WBS-10.5, T-10). The browser uses
// the production image: the API, PostgreSQL, Redis and the worker are real. Only EVREN is a fake
// (fake_evren.py). The other browser tests check the screens in detail with a mocked API.
//
// The tests use one school and run in this order, because the teacher sees the work of the
// student. After a failure, Playwright skips the rest.
import { expect, test, type Page } from "@playwright/test";

const password = "mavi-kalem-42";
const file = "mol-kavrami.pdf";
const avogadro = "Bir mol madde 6,02 çarpı on üzeri yirmi üç tanecik içerir ve bu değere Avogadro sayısı denir";
// The worker takes a job in a few seconds. The limit is the one of a job (NFR-18).
const job = { timeout: 120_000 };

test.describe.configure({ mode: "serial" });

async function activate(page: Page, portalId: string, code: string) {
  await page.goto("/hesap-etkinlestir");
  await page.getByLabel("Portal kimliği").fill(portalId);
  await page.getByLabel("Aktivasyon kodu").fill(code);
  await page.getByLabel("Yeni şifre").fill(password);
  await page.getByLabel("Şifreyi tekrar yaz").fill(password);
  await page.getByRole("button", { name: "Hesabını etkinleştir", exact: true }).click();
}

async function login(page: Page, portalId: string) {
  await page.goto("/giris");
  const submit = page.getByRole("button", { name: "Giriş yap", exact: true });
  await expect(submit).toBeEnabled(); // After the session check.
  await page.getByLabel("Portal kimliği").fill(portalId);
  await page.getByLabel("Şifre", { exact: true }).fill(password);
  await submit.click();
}

/** The administrator gives a one-time code on the accounts page (UC-02, UI-09). */
async function activationCode(page: Page, fullName: string, tab: "Öğrenciler" | "Öğretmenler") {
  await login(page, "YON-3001");
  await expect(page).toHaveURL(/\/yonetici\//);
  await page.goto("/yonetici/hesaplar");
  await page.getByRole("tab", { name: tab }).click();
  await page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: fullName, exact: true }) })
    .getByRole("button", { name: "Kod üret", exact: true })
    .click();
  const dialog = page.getByRole("dialog", { name: "Tek kullanımlık kod" });
  await dialog.getByRole("button", { name: "Kodu üret" }).click();
  const code = await dialog.getByText(/^[A-Z0-9]{4}-[A-Z0-9]{4}$/).textContent();
  await dialog.getByRole("button", { name: "Kapat" }).click();
  await logout(page);
  return code!;
}

async function logout(page: Page) {
  await page.goto("/hesabim");
  await page.getByRole("button", { name: "Çıkış yap", exact: true }).click();
  await expect(page).toHaveURL(/\/giris$/);
}

/** A PDF with two pages of real text. The text is written for this test. */
async function coursePdf(page: Page) {
  await page.setContent(`
    <p>Mol, kimyada madde miktarını ölçmek için kullanılan birimdir. Kimyacılar atomları tek tek
    sayamaz, bu yüzden tanecikleri büyük gruplar hâlinde sayar ve bu grubu mol olarak adlandırır.</p>
    <p style="break-before: page">${avogadro}. Bu sayı, İtalyan bilim insanı Amedeo Avogadro'nun
    adını taşır ve bütün maddeler için aynıdır, çünkü yalnızca tanecik sayısını gösterir.</p>`);
  return page.pdf({ format: "A4" });
}

test("the administrator activates the account and imports the portal (UC-01, UC-02)", async ({
  page,
}) => {
  await activate(page, "YON-3001", process.env.E2E_ADMIN_CODE!);
  await expect(page).toHaveURL(/\/yonetici\//);

  await page.goto("/yonetici/hesaplar");
  await expect(page.getByRole("heading", { name: "Elif Aksoy" })).toBeVisible();
  await page.getByRole("button", { name: "Portaldan yeni hesapları al" }).click();
  await expect(page.getByText("İçe aktarma tamamlandı")).toBeVisible(job);
});

const monthlyUsage = /Aylık token kullanımı · [1-9][\d.]* \/ [1-9][\d.]*/;

test("the student uploads a PDF and works with it (UC-01, UC-03 to UC-07)", async ({ page }) => {
  const pdf = await coursePdf(page);
  await activate(page, "OGR-1001", await activationCode(page, "Elif Aksoy", "Öğrenciler"));
  await expect(page).toHaveURL(/\/ogrenci\/dersler$/);

  await test.step("upload a source", async () => {
    await page.getByRole("button", { name: /Kimya 10/ }).click();
    await expect(page.getByText("Mol Kavramı")).toBeVisible();
    await page.getByRole("link", { name: "Kaynakları yönet" }).click();
    const picker = page.waitForEvent("filechooser");
    await page.getByText("Dosya seç").click();
    await (await picker).setFiles({ name: file, mimeType: "application/pdf", buffer: pdf });
    await page.getByRole("button", { name: "Yükle", exact: true }).click();
    const row = page.getByRole("listitem").filter({ hasText: file });
    await expect(row.getByText("Hazır")).toBeVisible(job);
  });

  await test.step("ask a question and open the cited passage", async () => {
    await page.goto("/ogrenci/soru-cevap");
    await chooseChemistry(page);
    await expect(page.getByLabel(file, { exact: true })).toBeChecked();
    await page.getByLabel("Sorun", { exact: true }).fill("Avogadro sayısı kaç taneciktir?");
    await page.getByRole("button", { name: "Gönder", exact: true }).click();
    await expect(page.getByText(avogadro)).toBeVisible({ timeout: 30_000 });
    // The answer used tokens, so the quota bar is not at 0 (FR-37).
    await expect(page.getByText(monthlyUsage)).toBeVisible();
    await page.getByRole("button", { name: /Sayfa 2/ }).click();
    await expect(page.getByText(/İtalyan bilim insanı Amedeo Avogadro/)).toBeVisible();
    await page.getByRole("dialog").getByRole("button", { name: "Kapat" }).click();
  });

  await test.step("a question about another topic gets no answer", async () => {
    // Start without the previous turn so retrieval uses only the unrelated question.
    await page.getByRole("button", { name: "+ Yeni sohbet", exact: true }).click();
    await expect(page.getByText(avogadro)).toHaveCount(0);
    await page.getByLabel("Sorun", { exact: true }).fill("Osmanlı Devleti hangi yıl kuruldu?");
    await page.getByRole("button", { name: "Gönder", exact: true }).click();
    await expect(
      page.getByText("Seçtiğin kaynaklarda bu sorunun yanıtı bulunamadı."),
    ).toBeVisible({ timeout: 30_000 });
  });

  await test.step("create a summary and download the PDF", async () => {
    await page.goto("/ogrenci/ozetler");
    await chooseChemistry(page);
    await page.getByRole("checkbox", { name: file }).check();
    await page.getByRole("button", { name: "Özet oluştur" }).click();
    const save = page.getByRole("button", { name: "PDF indir" });
    await expect(save).toBeVisible(job);
    const download = page.waitForEvent("download");
    await save.click();
    const chunks: Buffer[] = [];
    for await (const chunk of await (await download).createReadStream()) chunks.push(chunk);
    expect(Buffer.concat(chunks).subarray(0, 5).toString()).toBe("%PDF-");
  });

  await test.step("create a quiz, submit it and see the score", async () => {
    await page.goto("/ogrenci/sinavlar");
    await chooseChemistry(page);
    await page.getByRole("checkbox", { name: file }).check();
    await page.getByRole("button", { name: "Sınav oluştur" }).click();
    const solve = page.getByRole("button", { name: "Sınavı çöz" });
    await expect(solve).toBeVisible(job);
    await solve.click();
    // Four correct answers and one wrong answer.
    const questions = page.getByRole("group");
    await expect(questions).toHaveCount(5);
    for (let i = 0; i < 5; i++)
      await questions
        .nth(i)
        .getByLabel(i < 4 ? "Doğru şık" : "Yanlış şık A")
        .check();
    await page.getByRole("button", { name: "Sınavı gönder" }).click();
    await expect(page.getByText("Puanın %80")).toBeVisible();
    await expect(page.getByRole("button", { name: /Sayfa 1/ })).toHaveCount(5);
  });

  await test.step("the work is still there after a new login", async () => {
    await page.goto("/hesabim");
    await expect(page.getByText(monthlyUsage)).toBeVisible();
    await page.getByRole("button", { name: "Çıkış yap", exact: true }).click();
    await login(page, "OGR-1001");
    await expect(page).toHaveURL(/\/ogrenci\/dersler$/);
    await page.goto("/ogrenci/soru-cevap");
    await chooseChemistry(page);
    await page.getByRole("button", { name: "Sohbetler", exact: true }).click();
    await page.getByRole("button", { name: "Avogadro sayısı kaç taneciktir?", exact: true }).click();
    await expect(page.getByText(avogadro)).toBeVisible();
  });
});

test("the student sees the weekly plan of the worker (UC-08, UC-12)", async ({ page }) => {
  await login(page, "OGR-1001");
  await expect(page).toHaveURL(/\/ogrenci\/dersler$/);
  await page.goto("/ogrenci/calisma-plani");
  // Her two topics under 60% in the mock portal: 45% and 56%.
  const topic = page.getByRole("article").filter({ hasText: "Mol Kavramı" });
  await expect(topic.getByText("Başarın %45")).toBeVisible();
  await expect(topic.getByText("2 saat", { exact: true })).toBeVisible();
  // The step of the AI, not the default step.
  await expect(
    topic.getByText("Test modeli: Mol Kavramı konusunu tekrar et."),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Kimyasal Tepkimelerde Hesaplamalar" }),
  ).toBeVisible();

  await test.step("the student can save and undo step completion (FR-47)", async () => {
    const step = topic.getByRole("checkbox", { name: /Mol Kavramı konusunu tekrar et/ });
    await expect(step).not.toBeChecked();
    await step.click();
    await expect(step).toBeChecked();
    await page.reload();
    await expect(step).toBeChecked();
    await step.click();
    await expect(step).not.toBeChecked();
    await page.reload();
    await expect(step).toBeVisible();
    await expect(step).not.toBeChecked();
  });
});

test("the teacher sees the results and the token usage of the student (UC-09)", async ({ page }) => {
  await activate(page, "OGT-2001", await activationCode(page, "Murat Ercan", "Öğretmenler"));
  await expect(page).toHaveURL(/\/ogretmen\/ogrenciler$/);
  const row = studentRow(page);
  await expect(row.getByText("Mol Kavramı")).toBeVisible();
  await expect(row.getByText("%45")).toBeVisible();

  await page
    .getByRole("navigation")
    .getByRole("link", { name: "AI Token Analitiği", exact: true })
    .click();
  // Three requests with 1,100 tokens each: the question, the summary and the quiz. The question
  // about another topic sends no request, and the study plan has no course.
  const usage = page
    .getByRole("table", { name: "Öğrenci token tablosu" })
    .getByRole("row", { name: /Elif Aksoy/ });
  await expect(usage.getByText("3.300", { exact: true })).toBeVisible();
});

test("a new teacher of the student gets the access (UC-02, UC-09)", async ({ page }) => {
  await login(page, "YON-3001");
  await expect(page).toHaveURL(/\/yonetici\//);
  await page.goto("/yonetici/hesaplar");
  const teacher = page.getByLabel("Öğretmen · Elif Aksoy · Kimya");
  await expect(teacher.locator("option:checked")).toHaveText("Murat Ercan");
  await teacher.selectOption({ label: "Gülşen Tekin" });
  await page.getByRole("button", { name: "Kaydet" }).click();
  await expect(page.getByText("Değişiklik kaydedildi.")).toBeVisible();
  await expect(teacher.locator("option:checked")).toHaveText("Gülşen Tekin");
  await logout(page);

  await activate(page, "OGT-2002", await activationCode(page, "Gülşen Tekin", "Öğretmenler"));
  await expect(page).toHaveURL(/\/ogretmen\/ogrenciler$/);
  await expect(studentRow(page)).toBeVisible();
  await logout(page);

  await login(page, "OGT-2001");
  await expect(page).toHaveURL(/\/ogretmen\/ogrenciler$/);
  const table = page.getByRole("table", { name: "Konu bazında başarı" });
  await expect(table.getByRole("row").nth(1)).toBeVisible(); // His other students.
  await expect(studentRow(page)).toHaveCount(0);
});

async function chooseChemistry(page: Page) {
  const course = page.getByRole("combobox", { name: "Ders", exact: true });
  const value = await course.locator("option", { hasText: "Kimya 10" }).getAttribute("value");
  await course.selectOption(value);
}

function studentRow(page: Page) {
  return page
    .getByRole("table", { name: "Konu bazında başarı" })
    .getByRole("row", { name: /Elif Aksoy/ });
}
