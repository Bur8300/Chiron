import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

type Role = "student" | "teacher" | "administrator";
async function mockSession(page: Page, initial: Role | null = "student") {
  const state = { role: initial };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/logout")) {
      state.role = null;
      await route.fulfill({ status: 204 });
      return;
    }
    if (path.endsWith("/login") || path.endsWith("/activate"))
      state.role = "student";
    if (!state.role) {
      await route.fulfill({
        status: 401,
        json: { status: 401, code: "login_failed", title: "Unauthorized" },
      });
      return;
    }
    if (path.endsWith("/courses")) return route.fulfill({ json: [] });
    if (path.endsWith("/me"))
      await route.fulfill({
        json: {
          id: "mock-user",
          portal_id: "OGR-1001",
          full_name: "Örnek Kullanıcı",
          role: state.role,
          ...(state.role === "teacher"
            ? { subject: { id: "chemistry", name: "Kimya" } }
            : {}),
        },
      });
    else
      await route.fulfill({
        json: {
          access_token: "test-access",
          token_type: "bearer",
          expires_in: 900,
        },
      });
  });
  return state;
}

const pages = [
  "/giris",
  "/hesap-etkinlestir",
  "/ogrenci/dersler",
  "/ogrenci/kaynaklar",
  "/ogrenci/soru-cevap",
  "/ogrenci/ozetler",
  "/ogrenci/sinavlar",
  "/ogrenci/calisma-plani",
  "/ogretmen/ogrenciler",
  "/yonetici/ogrenciler",
  "/yonetici/hesaplar",
  "/hesabim",
  "/not-found",
];

for (const width of [360, 768, 1440]) {
  test(`all pages: no overflow or automated WCAG A/AA violations at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const state = await mockSession(page);
    for (const path of pages) {
      state.role =
        path === "/giris" || path === "/hesap-etkinlestir"
          ? null
          : path.startsWith("/ogretmen")
            ? "teacher"
            : path.startsWith("/yonetici")
              ? "administrator"
              : "student";

      await page.goto(path);
      await expect(page.locator("h1")).toBeVisible();
      if (path === "/giris" || path === "/hesap-etkinlestir") {
        const submit = page.getByRole("button", {
          name: path === "/giris" ? "Giriş yap" : "Hesabını etkinleştir",
          exact: true,
        });
        await expect(submit).toBeEnabled();
        await submit.click();
        await expect(page.getByRole("alert").first()).toBeVisible();
      }

      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();
      expect(results.violations, `${path} at ${width}px`).toEqual([]);
    }
  });
}

test("phone menu supports keyboard, Escape and route changes", async ({
  page,
}) => {
  await mockSession(page);
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/ogrenci/dersler");
  const menu = page.getByRole("button", { name: "Menüyü aç" });
  await menu.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("navigation")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
  await expect(page.getByRole("navigation")).toBeHidden();
  await menu.press("Enter");
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Soru sor" })
    .click();
  await expect(page.locator("h1")).toBeFocused();
  await expect(page.getByRole("navigation")).toBeHidden();
  await expect(page).toHaveURL(/soru-cevap$/);
  await menu.click();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Soru sor" })
    .click();
  await expect(page.getByRole("navigation")).toBeHidden();
  await expect(page.locator("h1")).toBeFocused();
  await menu.click();
  // Browser history navigation must also reset an open disclosure.
  await page.goBack();
  await expect(page).toHaveURL(/dersler$/);
  await expect(page.getByRole("navigation")).toBeHidden();
  await page.goForward();
  await expect(page).toHaveURL(/soru-cevap$/);
  await expect(page.getByRole("navigation")).toBeHidden();
  await page.goBack();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Derslerim" })).toBeVisible();
});

test("skip link targets content and enlarged text remains usable", async ({
  page,
}) => {
  await mockSession(page);
  await page.setViewportSize({ width: 360, height: 800 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/ogrenci/dersler");
  await page.getByRole("link", { name: "İçeriğe geç" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
  // 720 / 2 leaves the supported minimum of 360 CSS pixels.
  await page.setViewportSize({ width: 720, height: 900 });
  await page.addStyleTag({ content: "body { zoom: 2; }" });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("capture the reviewed desktop and phone layouts", async ({
  page,
}, testInfo) => {
  const state = await mockSession(page);
  for (const [name, width, height, route] of [
    ["login-desktop", 1440, 1000, "/giris"],
    ["login-phone", 360, 800, "/giris"],
    ["student-desktop", 1440, 1100, "/ogrenci/dersler"],
    ["student-phone", 360, 800, "/ogrenci/dersler"],
    ["activation-phone", 360, 1000, "/hesap-etkinlestir"],
    ["account-desktop", 1440, 1000, "/hesabim"],
    ["account-phone", 360, 800, "/hesabim"],
  ] as const) {
    state.role =
      route === "/giris" || route === "/hesap-etkinlestir" ? null : "student";
    await page.setViewportSize({ width, height });
    await page.goto(route);
    await expect(page.locator("h1")).toBeVisible();
    if (route === "/giris" || route === "/hesap-etkinlestir") {
      await expect(
        page.getByRole("button", {
          name: route === "/giris" ? "Giriş yap" : "Hesabını etkinleştir",
          exact: true,
        }),
      ).toBeEnabled();
    }
    await page.screenshot({
      path: testInfo.outputPath(`${name}.png`),
      fullPage: true,
    });
  }
});

test("login, account, logout and browser history never reopen a revoked session", async ({
  page,
}) => {
  await mockSession(page, null);
  await page.goto("/hesabim");
  await expect(page).toHaveURL(/giris$/);
  await page.getByLabel("Portal kimliği").fill("OGR-1001");
  await page.getByLabel("Şifre", { exact: true }).fill("test-password");
  await page.getByRole("button", { name: "Giriş yap", exact: true }).click();
  await expect(page).toHaveURL(/ogrenci\/dersler$/);
  await page.getByRole("link", { name: "Hesabım" }).click();
  await expect(page.getByText("Örnek Kullanıcı")).toBeVisible();
  await page.getByRole("button", { name: "Çıkış yap", exact: true }).click();
  await expect(page).toHaveURL(/giris$/);
  await page.goBack();
  await expect(page).toHaveURL(/giris$/);
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Giriş yap", exact: true }),
  ).toBeEnabled();
  await expect(page.getByText("Örnek Kullanıcı")).toHaveCount(0);
  await page.goto("/onizleme/yonetici/hesaplar");
  await expect(page).toHaveURL(/giris$/);
});

test("validation links move keyboard focus to the invalid field", async ({
  page,
}) => {
  await mockSession(page, null);
  await page.goto("/giris");
  await page.getByRole("button", { name: "Giriş yap", exact: true }).click();
  await expect(page.locator(".error-summary")).toBeFocused();
  await page
    .getByRole("link", { name: "Portal kimliğini yaz." })
    .press("Enter");
  await expect(page.getByLabel("Portal kimliği")).toBeFocused();
});

test("session recovery waits for a pending login and retries after rejection", async ({
  page,
}) => {
  let refreshes = 0;
  let finishLogin!: () => void;
  const pendingLogin = new Promise<void>((resolve) => {
    finishLogin = resolve;
  });
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/login")) {
      await pendingLogin;
      await route.fulfill({
        status: 401,
        json: { code: "login_failed", status: 401 },
      });
    } else if (path.endsWith("/refresh")) {
      refreshes += 1;
      if (refreshes === 1) {
        await route.fulfill({
          status: 503,
          json: { code: "unavailable", status: 503 },
        });
      } else {
        await route.fulfill({
          json: {
            access_token: "mock-access",
            token_type: "bearer",
            expires_in: 900,
          },
        });
      }
    } else if (path.endsWith("/me")) {
      await route.fulfill({
        json: {
          id: "mock-user",
          portal_id: "OGR-1001",
          full_name: "Örnek Kullanıcı",
          role: "student",
        },
      });
    } else {
      await route.abort();
    }
  });
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/giris");
  const retry = page.getByRole("button", { name: "Tekrar dene" });
  await expect(retry).toBeVisible();
  await page.getByLabel("Portal kimliği").fill("OGR-1001");
  await page.getByLabel("Şifre", { exact: true }).fill("wrong-password");
  await page.getByRole("button", { name: "Giriş yap", exact: true }).click();
  try {
    await expect(retry).toBeDisabled({ timeout: 2000 });
  } finally {
    finishLogin();
  }
  await expect(
    page.getByText("Portal kimliği veya şifre hatalı."),
  ).toBeVisible();
  await retry.click();
  await expect(page).toHaveURL(/ogrenci\/dersler$/);
  expect(refreshes).toBe(2);
});

test("students upload a PDF at 360 px and see the processing result", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await mockSession(page);
  const name = "Kimya".repeat(15) + ".pdf";
  const source = { id: "s", course_id: "a", file_name: name, size_bytes: 4200 };
  await page.route("**/api/v1/courses", (route) =>
    route.fulfill({ json: [{ id: "a", name: "Kimya", class_name: "10-A" }] }),
  );
  await page.route("**/courses/a/sources", async (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: [] });
    expect(route.request().headers()["content-type"]).toContain(
      "multipart/form-data",
    );
    expect(route.request().postDataBuffer()?.toString()).toContain(
      'name="file"; filename="' + name + '"',
    );
    await route.fulfill({
      status: 202,
      json: { ...source, status: "processing" },
    });
  });
  await page.route("**/sources/s", (route) =>
    route.fulfill({ json: { ...source, status: "ready" } }),
  );
  await page.goto("/ogrenci/kaynaklar");
  const picker = page.locator("label").filter({ hasText: "Dosya seç" });
  await expect(picker).toHaveCSS("border-top-style", "solid");
  await expect(picker).toHaveCSS("border-top-width", "1px");
  await expect(picker).toHaveCSS("background-color", "rgb(255, 255, 255)");
  await page.getByLabel("Dosya seç").setInputFiles({
    name,
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7"),
  });
  await page.getByRole("button", { name: "Yükle" }).click();
  await expect(page.getByText("Hazır")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(result.violations).toEqual([]);
});

test("course selection carries over to the PDF library", async ({
  page,
}, info) => {
  await mockSession(page);
  await page.setViewportSize({ width: 1280, height: 840 });
  const courses = ["Fizik", "Kimya", "Matematik"].map((name, i) => ({
    name,
    id: String(i),
    class_name: "10-A",
  }));
  await page.route("**/api/v1/courses", (route) =>
    route.fulfill({ json: courses }),
  );
  await page.route("**/api/v1/courses/*", (route) =>
    route.fulfill({
      json: {
        ...courses[1],
        units: [
          {
            id: "u",
            name: "Kimyanın Temel Kanunları",
            topics: [
              { id: "t1", name: "Kütlenin korunumu" },
              { id: "t2", name: "Sabit oranlar" },
            ],
          },
          {
            id: "v",
            name: "Mol Kavramı",
            topics: [{ id: "t3", name: "Mol hesaplamaları" }],
          },
        ],
      },
    }),
  );
  await page.route("**/courses/*/sources", (route) =>
    route.fulfill({
      json: route.request().url().endsWith("/1/sources")
        ? [
            {
              id: "s",
              course_id: "1",
              status: "ready",
              file_name: "Kimya ders notları.pdf",
              size_bytes: 3200000,
            },
          ]
        : [],
    }),
  );
  await page.goto("/ogrenci/dersler");
  await page.getByRole("button", { name: /Kimya/ }).click();
  await expect(page.getByText("Mol hesaplamaları")).toBeVisible();
  await expect(page.getByText("Kimya ders notları.pdf")).toBeVisible();
  await page.screenshot({
    animations: "disabled",
    path: info.outputPath("courses.png"),
    fullPage: true,
  });
  await page.getByRole("link", { name: "Kaynakları yönet" }).click();
  await expect(
    page.getByRole("combobox", { name: "Ders", exact: true }),
  ).toHaveValue("1");
  await expect(page.getByText("Hazır")).toBeVisible();
  await page.screenshot({
    animations: "disabled",
    path: info.outputPath("sources.png"),
    fullPage: true,
  });
  await page.route("**/sources/s/file", (route) =>
    route.fulfill({ contentType: "application/pdf", body: "%PDF-1.7" }),
  );
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "İndir" }).click();
  expect((await download).suggestedFilename()).toBe("Kimya ders notları.pdf");
  await page.getByRole("button", { name: /dosyasını sil/ }).click();
  await page.getByRole("button", { name: "Vazgeç" }).click();
  await page
    .getByRole("combobox", { name: "Ders", exact: true })
    .selectOption("0");
  await expect(
    page.getByText("Bu derse henüz kaynak yüklemedin."),
  ).toBeVisible();
  await expect(page.getByText("Kimya ders notları.pdf")).toHaveCount(0);
});

test("phone question, source passage and no horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await mockSession(page);
  const fileName = "KimyanınTemelKanunlarıVeHesaplamalar".repeat(2) + ".pdf";
  const citation = {
    marker: 1,
    passage_id: "p",
    source_id: "s",
    source_file_name: fileName,
    location: { page: 4 },
  };
  await page.route("**/api/v1/courses**", (r) =>
    r.fulfill({ json: [{ id: "c", name: "Kimya 10" }] }),
  );
  await page.route("**/api/v1/courses/c/sources", (r) =>
    r.fulfill({ json: [{ id: "s", file_name: fileName, status: "ready" }] }),
  );
  await page.route("**/api/v1/courses/c/questions", (r) => {
    if (r.request().method() === "GET")
      return r.fulfill({ json: { items: [], next_cursor: null } });
    const answer = {
      id: "a",
      question: "Mol nedir?",
      answer: "Madde miktarı [1].",
      has_answer: true,
      citations: [citation],
      source_ids: ["s"],
      created_at: "2026-12-01",
    };
    return r.fulfill({
      contentType: "text/event-stream",
      body: "event: answer.done\ndata: " + JSON.stringify(answer) + "\n\n",
    });
  });
  await page.route("**/api/v1/passages/p", (r) =>
    r.fulfill({ json: { id: "p", source_id: "s", text: "Kitaptan alıntı." } }),
  );
  await page.goto("/ogrenci/soru-cevap");
  const rail = page.getByRole("button", { name: /^Kaynaklar/ });
  await rail.click();
  const dialog = page.getByRole("dialog");
  const file = dialog.getByRole("checkbox", { name: /Kimyanın/ });
  await expect(file).toBeChecked();
  await file.uncheck();
  await dialog.getByText("Tamam").click();
  const question = page.getByRole("textbox", { name: "Sorun" });
  await question.fill("Mol nedir?");
  await expect(page.getByRole("button", { name: "Gönder" })).toBeDisabled();
  await rail.click();
  await file.check();
  await dialog.getByText("Tamam").click();
  await question.press("End");
  await question.press("Shift+Enter");
  await expect(question).toHaveValue("Mol nedir?\n");
  await question.press("Enter");
  await page.getByRole("button", { name: /Sayfa 4/ }).press("Enter");
  await expect(page.getByText("Kitaptan alıntı.")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(results.violations).toEqual([]);
});

for (const [role, path, label] of [
  ["student", "/ogrenci/dersler", "Öğrenci"],
  ["teacher", "/ogretmen/ogrenciler", "Öğretmen"],
  ["administrator", "/yonetici/ogrenciler", "Yönetici"],
] as const) {
  test(`phone navigation for ${role} survives rotation`, async ({ page }) => {
    await mockSession(page, role);
    await page.setViewportSize({ width: 360, height: 740 });
    await page.goto(path);
    const toggle = page.getByRole("button", { name: "Menüyü aç" });
    await toggle.click();
    const nav = page.getByRole("navigation");
    await expect(nav).toBeVisible();
    for (const link of await nav.getByRole("link").all()) {
      const rect = await link.boundingBox();
      expect(rect?.height).toBeGreaterThanOrEqual(44);
      expect(rect?.width).toBeGreaterThanOrEqual(44);
    }
    await page.setViewportSize({ width: 800, height: 360 });
    await expect(page.locator(".menu-toggle")).toBeHidden();
    await expect(nav).toBeVisible();
    await nav.getByRole("link").last().focus();
    await page.setViewportSize({ width: 360, height: 740 });
    await expect(nav).toBeHidden();
    await expect(toggle).toBeFocused();
    await toggle.press("Enter");
    await expect(
      page.locator("#workspace-navigation").getByText(label, { exact: true }),
    ).toBeVisible();
    await nav.getByRole("link", { name: "Hesabım" }).click();
    await expect(page).toHaveURL(/\/hesabim$/);
    await expect(nav).toBeHidden();
    await expect(page.locator("h1")).toBeFocused();
  });
}

for (const width of [360, 1360]) {
  test(`study workspace switches conversations and opens math citations at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await mockSession(page);
    const course = { id: "c", name: "Fizik 10", class_name: "10-A" };
    const source = {
      id: "s",
      file_name: "Hareket ve enerji.pdf",
      status: "ready",
    };
    await page.route("**/api/v1/courses", (r) => r.fulfill({ json: [course] }));
    await page.route("**/courses/c/sources", (r) =>
      r.fulfill({
        json: [
          source,
          {
            ...source,
            id: "t",
            file_name: "Ders kitabı.pdf",
            shared_by: { id: "t", full_name: "Örnek Öğretmen" },
          },
        ],
      }),
    );
    await page.route("**/courses/c/conversations", (r) =>
      r.fulfill({
        json: [
          { id: "a", title: "Kinetik enerji" },
          { id: "b", title: "İş ve güç" },
        ],
      }),
    );
    await page.route("**/conversations/*/questions", (r) =>
      r.fulfill({
        json: {
          items: [
            {
              id: "q",
              created_at: "2026-12-20T12:00:00Z",
              question: r.request().url().includes("/a/")
                ? "Hız iki katına çıkarsa enerji nasıl değişir?"
                : "Güç nedir?",
              answer:
                "Kinetik enerji hızın karesiyle orantılıdır. [1]\n\n$$E_k = \\frac{1}{2}mv^2$$",
              has_answer: true,
              citations: [
                {
                  marker: 1,
                  source_id: "s",
                  source_file_name: source.file_name,
                  passage_id: "p",
                  location: { page: 4 },
                },
              ],
            },
            ...Array.from({ length: 12 }, (_, i) => ({
              id: "old" + i,
              question: "Önceki soru " + i,
              answer: "Önceki yanıt",
              has_answer: true,
              citations: [],
              created_at: "2026-12-19T12:00:00Z",
            })),
          ],
          next_cursor: null,
        },
      }),
    );
    await page.route("**/sources/s/file", (r) =>
      r.fulfill({ contentType: "application/octet-stream", body: "%PDF-1.7" }),
    );
    await page.route("**/passages/p", (r) =>
      r.fulfill({
        json: {
          source_id: "s",
          id: "p",
          text: "Kinetik enerji hareketten kaynaklanır.",
        },
      }),
    );
    await page.goto("/ogrenci/soru-cevap");
    for (const title of ["Kinetik enerji", "İş ve güç"]) {
      if (width === 360)
        await page.getByRole("button", { name: /^Kaynaklar ·/ }).click();
      await page
        .getByRole("button", { name: "Sohbetler", exact: true })
        .click();
      for (const name of ["Adını değiştir", "Sohbeti sil"]) {
        const buttons = page.getByRole("button", { name, exact: true });
        await expect(buttons).toHaveCount(2);
        for (const button of await buttons.all())
          expect(
            await button.evaluate((el) => el.getBoundingClientRect().height),
          ).toBeGreaterThanOrEqual(44);
      }
      await page.getByRole("button", { name: title, exact: true }).click();
      await expect(
        page.getByText(title === "Kinetik enerji" ? /Hız iki/ : /Güç nedir/),
      ).toBeVisible();
      await expect(page.locator(".katex")).toBeVisible();
      await expect(page.locator(".katex")).toBeInViewport();
      const copy = page.getByRole("button", { name: "Kopyala", exact: true });
      expect(
        await copy.last().evaluate((el) => el.getBoundingClientRect().height),
      ).toBeGreaterThanOrEqual(44);
      await expect
        .poll(() =>
          page
            .locator(".katex")
            .evaluate(
              (el) =>
                el.getBoundingClientRect().bottom <=
                document.querySelector("form.sticky")!.getBoundingClientRect()
                  .top,
            ),
        )
        .toBe(true);
      await page.getByRole("button", { name: /Sayfa 4/ }).click();
      await expect(
        page.getByText("Kinetik enerji hareketten kaynaklanır."),
      ).toBeVisible();
      await expect(page.getByRole("link", { name: "PDF sayfasını aç" })).toHaveAttribute("href", /^blob:.*#page=4$/);
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
    }
  });
}

test("retired preview links and history cannot cross roles", async ({ page }) => {
  const session = await mockSession(page, null);
  for (const path of ["ogrenci/dersler", "ogretmen/ogrenciler", "yonetici/hesaplar"]) {
    await page.goto("/onizleme/" + path);
    await expect(page).toHaveURL(/\/giris$/);
    await expect(page.getByRole("button", { name: "Giriş yap" })).toBeVisible();
    await expect(page.getByRole("navigation")).toHaveCount(0);
  }
  session.role = "student";
  for (const path of ["/ogretmen/ogrenciler", "/yonetici/hesaplar"]) {
    await page.goto(path);
    const denied = page.getByRole("heading", { name: "Bu sayfaya erişimin yok." });
    await expect(denied).toBeVisible();
    await page.goto("/hesabim");
    await expect(page.getByText("Örnek Kullanıcı")).toBeVisible();
    await page.goBack();
    await expect(denied).toBeVisible();
    await expect(page.getByRole("navigation")).toHaveCount(0);
  }
});
