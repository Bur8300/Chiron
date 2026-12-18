import { expect, expectFitsPhone, openFromMenu, test } from "./phone";

test("teacher filters the dashboard and opens a student", async ({
  page,
  api,
}) => {
  api.signIn("teacher");
  await page.goto("/");
  await expect(page).toHaveURL(/\/ogretmen\/ogrenciler$/);
  const results = page.getByRole("table", { name: "Konu bazında başarı" });
  const usage = page.getByRole("table", { name: "AI token kullanımı" });
  await expect(results.getByText("Deniz Çelik")).toBeVisible();
  await expect(usage.getByText("12.400")).toBeVisible();
  await expectFitsPhone(page);

  await page
    .getByRole("combobox", { name: "Sınıf", exact: true })
    .selectOption("10-A");
  await expect(results.getByText("Deniz Çelik")).toHaveCount(0);
  await expect(usage.getByText("Deniz Çelik")).toHaveCount(0);

  await results.getByRole("button", { name: /Elif Aksoy/ }).tap();
  await expect(
    page.getByRole("heading", { name: "Elif Aksoy · 10-A" }),
  ).toBeVisible();
  await expect(page.getByText("%45")).toBeVisible();
  await expectFitsPhone(page);
  await page.getByRole("button", { name: "Listeye dön" }).tap();
  await expect(results.getByText("Elif Aksoy")).toBeVisible();
});

test("administrator filters by subject and opens a student", async ({
  page,
  api,
}) => {
  api.signIn("administrator");
  await page.goto("/");
  await expect(page).toHaveURL(/\/yonetici\/ogrenciler$/);
  const results = page.getByRole("table", { name: "Konu bazında başarı" });
  await expect(results.getByText("Deniz Çelik")).toBeVisible();
  await expectFitsPhone(page);

  await page
    .getByRole("combobox", { name: "Ders", exact: true })
    .selectOption("mathematics");
  await expect(results.getByText("Deniz Çelik")).toHaveCount(0);
  await expect(results.getByText("Denklemler")).toBeVisible();
  await results.getByRole("button", { name: /Elif Aksoy/ }).tap();
  await expect(page.getByText("%81")).toBeVisible();
  await expectFitsPhone(page);
});

test("administrator moves a student to another teacher", async ({
  page,
  api,
}) => {
  api.signIn("administrator");
  await page.goto("/yonetici/ogrenciler");
  await openFromMenu(page, "Hesap yönetimi", "Hesap ve atama yönetimi");
  const teacher = page.getByLabel("Öğretmen · Elif Aksoy · Kimya");
  await expect(teacher).toHaveValue("murat");
  await teacher.selectOption("ayse");
  await expectFitsPhone(page);
  await page.getByRole("button", { name: "Kaydet" }).tap();
  await expect(page.getByText("Değişiklik kaydedildi.")).toBeVisible();
  await expect(teacher).toHaveValue("ayse");
  expect(api.savedTeachers).toEqual(["ayse"]);
});
