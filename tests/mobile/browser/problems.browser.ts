import { bookName, uploadName } from "./mockApi";
import { expect, expectFitsPhone, openFromMenu, test } from "./phone";

const sourcesPage = "/ogrenci/kaynaklar?course=chem-10";

test("a file with an unsupported format is refused before the upload", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto(sourcesPage);
  await page.getByLabel("Dosya seç").setInputFiles({
    name: "notlar.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("mock"),
  });
  await expect(page.getByRole("alert")).toHaveText(
    "Yalnızca PDF, DOCX veya PPTX dosyası yükleyebilirsin.",
  );
  await expect(
    page.getByRole("button", { name: "Yükle", exact: true }),
  ).toBeDisabled();
  await expectFitsPhone(page);
  expect(api.uploads).toEqual([]);
});

test("an expired session sends the user to the login page", async ({
  page,
  api,
}) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  // Wait for the last requests of the page. A late request also ends the session.
  await expect(page.getByText("Denklemler")).toBeVisible();
  await expect(
    page.getByText("Bu derse henüz kaynak yüklemedin."),
  ).toBeVisible();
  api.user = null;
  await page.getByRole("button", { name: "Menüyü aç" }).tap();
  await page.getByRole("link", { name: "Özetlerim" }).tap();
  await expect(page).toHaveURL(/\/giris$/);
  await expect(
    page.getByText("Oturumun sona erdi. Tekrar giriş yap."),
  ).toBeVisible();
  await expectFitsPhone(page);
});

test("a page loads after a lost connection returns", async ({ page, api }) => {
  api.signIn("student");
  await page.goto("/ogrenci/dersler");
  await expect(page.getByRole("button", { name: /Kimya 10/ })).toBeVisible();
  api.offline = true;
  await openFromMenu(page, "Çalışma planım", "Haftalık çalışma planım");
  await expect(page.getByRole("alert")).toContainText("Planına ulaşılamadı.");
  await expectFitsPhone(page);
  api.offline = false;
  await page.getByRole("button", { name: "Tekrar dene" }).tap();
  await expect(
    page.getByRole("link", { name: /Bağ türlerini karşılaştır/ }),
  ).toBeVisible();
});

test("an upload with a lost response is not sent twice", async ({
  page,
  api,
}) => {
  api.signIn("student");
  api.loseUploadResponse = true;
  await page.goto(sourcesPage);
  await expect(page.getByTitle(bookName)).toBeVisible();
  await page.getByLabel("Dosya seç").setInputFiles({
    name: uploadName,
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7"),
  });
  await page.getByRole("button", { name: "Yükle", exact: true }).tap();
  await expect(page.getByText(/^Yükleme sonucu alınamadı/)).toBeVisible();
  await expectFitsPhone(page);

  api.offline = false;
  await page.getByRole("button", { name: "Tekrar dene" }).tap();
  await expect(page.getByText(uploadName)).toHaveCount(1);
  await expect(
    page.getByRole("button", { name: "Yükle", exact: true }),
  ).toBeDisabled();
  expect(api.uploads).toHaveLength(1);
});
