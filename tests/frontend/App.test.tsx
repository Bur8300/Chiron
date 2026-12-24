import "./dialog";
import { StrictMode } from "react";
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useNavigate } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";

const token = () =>
  Response.json({
    access_token: "test-access",
    token_type: "bearer",
    expires_in: 900,
  });
const problem = (status = 401, code = "login_failed", headers = {}) =>
  Response.json(
    { type: "about:blank", title: "Failure", status, code },
    { status, headers },
  );
const account = (role = "student") =>
  Response.json({
    id: "mock-user",
    portal_id: "OGR-1001",
    full_name: "Örnek Kullanıcı",
    role,
    ...(role === "teacher"
      ? { subject: { id: "chemistry", name: "Kimya" } }
      : {}),
  });
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
function History() {
  const go = useNavigate();
  return <button onClick={() => go(-1)}>Test back</button>;
}
function open(
  path = "/giris",
  handler: (r: Request) => Response | Promise<Response> = () => problem(),
  strict = false,
) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => handler(r));
  const app = (
    <MemoryRouter initialEntries={[path]}>
      <App fetch={fetch} />
      <History />
    </MemoryRouter>
  );
  render(strict ? <StrictMode>{app}</StrictMode> : app);
  return fetch;
}
async function credentials(activation = false) {
  await userEvent.type(
    await screen.findByLabelText("Portal kimliği"),
    "OGR-1001",
  );
  if (activation)
    await userEvent.type(
      screen.getByLabelText("Aktivasyon kodu"),
      " abcd-2345 ",
    );
  await userEvent.type(
    screen.getByLabelText(activation ? "Yeni şifre" : "Şifre", { exact: true }),
    "test-password",
  );
  if (activation)
    await userEvent.type(
      screen.getByLabelText("Şifreyi tekrar yaz"),
      "test-password",
    );
  await userEvent.click(
    screen.getByRole("button", {
      name: activation ? "Hesabını etkinleştir" : "Giriş yap",
    }),
  );
}

test("public login has enabled fields and no role-preview shortcuts", async () => {
  open();
  expect(await screen.findByLabelText("Portal kimliği")).toBeDefined();
  expect(
    (screen.getByRole("button", { name: "Giriş yap" }) as HTMLButtonElement)
      .disabled,
  ).toBe(false);
  expect(screen.queryByText("Öğrenci görünümünü incele")).toBeNull();
});
test("empty submit focuses an error summary with field links without a login request", async () => {
  const fetch = open();
  await screen.findByLabelText("Portal kimliği");
  await userEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
  expect(document.activeElement?.getAttribute("role")).toBe("alert");
  expect(
    screen
      .getByRole("link", { name: "Portal kimliğini yaz." })
      .getAttribute("href"),
  ).toBe("#portal-id");
  expect(fetch.mock.calls.some(([r]) => r.url.endsWith("/login"))).toBe(false);
});
test.each(["student", "teacher", "administrator"])(
  "login resolves %s from /me and shows read-only account data",
  async (role) => {
    const fetch = open("/giris", (r) =>
      r.url.endsWith("/refresh")
        ? problem()
        : r.url.endsWith("/login")
          ? token()
          : account(role),
    );
    await credentials();
    await screen.findByRole("link", { name: "Hesabım" });
    await userEvent.click(screen.getByRole("link", { name: "Hesabım" }));
    expect(await screen.findByText("Örnek Kullanıcı")).toBeDefined();
    if (role === "teacher") expect(screen.getByText("Kimya")).toBeDefined();
    const login = fetch.mock.calls.find(([r]) => r.url.endsWith("/login"))![0];
    expect(await login.clone().json()).toEqual({
      portal_id: "OGR-1001",
      password: "test-password",
      client: "web",
    });
    expect(
      fetch.mock.calls
        .find(([r]) => r.url.endsWith("/me"))![0]
        .headers.get("Authorization"),
    ).toBe("Bearer test-access");
  },
);
test("activation validates confirmation and uses the imported-account endpoint", async () => {
  const fetch = open("/hesap-etkinlestir", (r) =>
    r.url.endsWith("/refresh")
      ? problem()
      : r.url.endsWith("/activate")
        ? token()
        : account(),
  );
  await credentials(true);
  await screen.findByRole("link", { name: "Hesabım" });
  const calls = fetch.mock.calls.filter(([r]) => r.url.endsWith("/activate"));
  expect(calls).toHaveLength(1);
  expect(await calls[0][0].clone().json()).toEqual({
    portal_id: "OGR-1001",
    activation_code: "abcd-2345",
    password: "test-password",
    client: "web",
  });
  expect(screen.queryByText("Kayıt ol")).toBeNull();
});
test("activation asks for the one-time code before it sends a request", async () => {
  const fetch = open("/hesap-etkinlestir");
  await userEvent.type(
    await screen.findByLabelText("Portal kimliği"),
    "OGR-1001",
  );
  await userEvent.type(screen.getByLabelText("Yeni şifre"), "test-password");
  await userEvent.type(
    screen.getByLabelText("Şifreyi tekrar yaz"),
    "test-password",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Hesabını etkinleştir" }),
  );
  expect(
    screen
      .getByRole("link", { name: "Aktivasyon kodunu yaz." })
      .getAttribute("href"),
  ).toBe("#activation-code");
  expect(fetch.mock.calls.some(([r]) => r.url.endsWith("/activate"))).toBe(
    false,
  );
});
test("login has no activation code field", async () => {
  open();
  await screen.findByLabelText("Portal kimliği");
  expect(screen.queryByLabelText("Aktivasyon kodu")).toBeNull();
});
test("activation refuses mismatched passwords locally", async () => {
  const fetch = open("/hesap-etkinlestir");
  await screen.findByLabelText("Portal kimliği");
  await userEvent.type(screen.getByLabelText("Portal kimliği"), "OGR-1001");
  await userEvent.type(screen.getByLabelText("Yeni şifre"), "test-password");
  await userEvent.type(
    screen.getByLabelText("Şifreyi tekrar yaz"),
    "different",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Hesabını etkinleştir" }),
  );
  expect(screen.getAllByText("Şifreler aynı olmalı.").length).toBeGreaterThan(
    0,
  );
  expect(fetch.mock.calls.some(([r]) => r.url.endsWith("/activate"))).toBe(
    false,
  );
});
test("failed login is generic and preserves portal ID", async () => {
  open();
  await credentials();
  expect(
    await screen.findByText("Portal kimliği veya şifre hatalı."),
  ).toBeDefined();
  expect(
    (screen.getByLabelText("Portal kimliği") as HTMLInputElement).value,
  ).toBe("OGR-1001");
});
test("rate limit shows Retry-After and blocks repeated submission", async () => {
  const fetch = open("/giris", (r) =>
    r.url.endsWith("/login")
      ? problem(429, "too_many_attempts", { "Retry-After": "60" })
      : problem(),
  );
  await credentials();
  expect(await screen.findByText(/60 saniye sonra/)).toBeDefined();
  await userEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
  expect(
    fetch.mock.calls.filter(([r]) => r.url.endsWith("/login")),
  ).toHaveLength(1);
});
test.each([
  "/ogrenci/dersler",
  "/ogretmen/ogrenciler",
  "/yonetici/hesaplar",
  "/hesabim",
  "/onizleme/ogrenci/dersler",
])("anonymous direct route %s does not expose a workspace", async (path) => {
  open(path);
  await screen.findByRole("button", { name: "Giriş yap" });
  expect(screen.queryByRole("navigation")).toBeNull();
});
test("wrong-role direct URL is refused, with safe navigation to the own home", async () => {
  open("/yonetici/hesaplar", (r) =>
    r.url.endsWith("/refresh") ? token() : account(),
  );
  await screen.findByRole("heading", { name: "Bu sayfaya erişimin yok." });
  expect(
    screen.queryByRole("heading", { name: "Hesap ve atama yönetimi" }),
  ).toBeNull();
});
test("StrictMode session restoration shares refresh and does not write tokens to storage", async () => {
  const local = vi.spyOn(Storage.prototype, "setItem");
  const fetch = open(
    "/hesabim",
    (r) => (r.url.endsWith("/refresh") ? token() : account()),
    true,
  );
  await screen.findByText("Örnek Kullanıcı");
  expect(
    fetch.mock.calls.filter(([r]) => r.url.endsWith("/refresh")),
  ).toHaveLength(1);
  expect(local).not.toHaveBeenCalled();
});
test("network failure during restoration is retryable and does not show cached user data", async () => {
  let offline = true;
  open("/hesabim", (r) => {
    if (offline) throw new TypeError("offline");
    return r.url.endsWith("/refresh") ? token() : account();
  });
  await screen.findByRole("button", { name: "Tekrar dene" });
  expect(screen.queryByText("Örnek Kullanıcı")).toBeNull();
  offline = false;
  await userEvent.click(screen.getByRole("button", { name: "Tekrar dene" }));
  expect(await screen.findByText("Örnek Kullanıcı")).toBeDefined();
});
test("logout failure clears the user, blocks history and allows revocation retry", async () => {
  let logoutFails = true;
  open("/ogrenci/dersler", (r) =>
    r.url.endsWith("/refresh")
      ? token()
      : r.url.endsWith("/logout")
        ? logoutFails
          ? problem(500, "failure")
          : new Response(null, { status: 204 })
        : account(),
  );
  await userEvent.click(await screen.findByRole("link", { name: "Hesabım" }));
  await screen.findByText("Örnek Kullanıcı");
  await userEvent.click(screen.getByRole("button", { name: "Çıkış yap" }));
  await screen.findByRole("button", { name: "Çıkışı tekrar dene" });
  expect(screen.queryByText("Örnek Kullanıcı")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Test back" }));
  expect(screen.queryByRole("navigation")).toBeNull();
  logoutFails = false;
  await userEvent.click(
    screen.getByRole("button", { name: "Çıkışı tekrar dene" }),
  );
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "Çıkışı tekrar dene" }),
    ).toBeNull(),
  );
});
test("navigation updates title, focus and mobile menu state", async () => {
  open("/ogrenci/dersler", (r) =>
    r.url.endsWith("/refresh") ? token() : account(),
  );
  const menu = await screen.findByRole("button", { name: "Menüyü aç" });
  await userEvent.click(menu);
  await userEvent.click(
    within(screen.getByRole("navigation")).getByRole("link", {
      name: "Soru sor",
    }),
  );
  const heading = await screen.findByRole("heading", {
    name: "Soru sor",
  });
  expect(document.activeElement).toBe(heading);
  expect(document.title).toBe("Soru sor · Chiron");
  expect(menu.getAttribute("aria-expanded")).toBe("false");
});

test("a refresh 503 offers recovery instead of showing the login form", async () => {
  open("/hesabim", () => problem(503, "unavailable"));
  await screen.findByRole("button", { name: "Tekrar dene" });
  expect(screen.queryByLabelText("Şifre")).toBeNull();
});
test("an unknown server role never grants access", async () => {
  open("/hesabim", (r) =>
    r.url.endsWith("/refresh") ? token() : account("unknown"),
  );
  await screen.findByRole("button", { name: "Tekrar dene" });
  expect(screen.queryByText("Örnek Kullanıcı")).toBeNull();
});
test("expired profile after refresh clears the user and asks for login", async () => {
  open("/hesabim", (r) => (r.url.endsWith("/refresh") ? token() : problem()));
  await screen.findByText("Oturumun sona erdi. Tekrar giriş yap.");
  expect(screen.queryByRole("navigation")).toBeNull();
});
test("password managers can paste credentials and toggle visibility", async () => {
  open();
  const user = userEvent.setup();
  const field = await screen.findByLabelText("Şifre", { exact: true });
  await user.click(field);
  await user.paste("pasted-password");
  expect((field as HTMLInputElement).value).toBe("pasted-password");
  await user.click(screen.getByRole("button", { name: "Şifreyi göster" }));
  expect(field.getAttribute("type")).toBe("text");
  // The phone keyboard must not correct a visible password.
  expect(field.getAttribute("autocorrect")).toBe("off");
  expect(field.getAttribute("autocapitalize")).toBe("none");
  await user.click(screen.getByRole("button", { name: "Şifreyi gizle" }));
  expect(field.getAttribute("type")).toBe("password");
});
test("activation surfaces server weak-password feedback without disclosing account existence", async () => {
  open("/hesap-etkinlestir", (r) =>
    r.url.endsWith("/activate") ? problem(422, "weak_password") : problem(),
  );
  await credentials(true);
  expect(
    (
      await screen.findAllByText(
        "Daha güçlü bir şifre seç. Sık kullanılan şifreleri kullanma.",
      )
    ).length,
  ).toBeGreaterThan(0);
});
test("pending login prevents duplicate submissions", async () => {
  let complete!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    complete = resolve;
  });
  const fetch = open("/giris", (r) =>
    r.url.endsWith("/login") ? pending : problem(),
  );
  await credentials();
  const button = screen.getByRole("button", { name: "Devam ediliyor…" });
  await userEvent.click(button);
  expect(
    fetch.mock.calls.filter(([r]) => r.url.endsWith("/login")),
  ).toHaveLength(1);
  complete(problem());
  await screen.findByText("Portal kimliği veya şifre hatalı.");
});

test("retry after a failed restore and wrong password checks the cookie again", async () => {
  let attempts = 0;
  const fetch = open("/giris", (request) => {
    if (request.url.endsWith("/refresh")) {
      attempts += 1;
      return attempts === 1 ? problem(503, "unavailable") : token();
    }
    if (request.url.endsWith("/login")) return problem();
    if (request.url.endsWith("/me")) return account("teacher");
    throw new Error("Unexpected request");
  });
  await screen.findByRole("button", { name: "Tekrar dene" });
  await credentials();
  await screen.findByText("Portal kimliği veya şifre hatalı.");
  expect(attempts).toBe(1);
  await userEvent.click(screen.getByRole("button", { name: "Tekrar dene" }));
  expect(attempts).toBe(2);
  await screen.findByRole("heading", { name: "Öğrenci takibi" });
  expect(
    fetch.mock.calls.filter(([r]) => r.url.endsWith("/login")),
  ).toHaveLength(1);
});

const citation = {
  marker: 1,
  passage_id: "p",
  source_id: "s",
  source_file_name: "Kimya.pdf",
  location: { page: 4 },
};
const reply = {
  id: "a",
  question: "Mol nedir?",
  answer: "Madde miktarı [1].",
  has_answer: true,
  citations: [citation],
  source_ids: ["s"],
  created_at: "2026-12-01",
};
function questions(send: (r: Request) => Response, history = false) {
  return open("/ogrenci/soru-cevap", (r) => {
    const url = new URL(r.url);
    const path = url.pathname;
    if (path.endsWith("/refresh")) return token();
    if (path.endsWith("/me")) return account();
    if (path.endsWith("/courses"))
      return Response.json([
        { id: "c", name: "Kimya" },
        { id: "d", name: "Fizik" },
      ]);
    if (path.endsWith("/sources"))
      return Response.json([
        { id: "s", file_name: "Kimya.pdf", status: "ready" },
        { id: "t", file_name: "Bekliyor.pdf", status: "processing" },
      ]);
    if (path.endsWith("/passages/p"))
      return Response.json({
        id: "p",
        source_id: "s",
        text: "Kitaptan alıntı.",
      });
    if (r.method === "POST") return send(r);
    if (path.endsWith("/conversations"))
      return new Response(null, { status: 404 });
    const first = history && path.includes("/c/") && !url.search;
    return Response.json({
      items: first ? [reply] : [],
      next_cursor: first ? "older" : null,
    });
  });
}
async function submitQuestion() {
  await screen.findByRole("checkbox", { name: /Kimya.pdf/ });
  await userEvent.type(screen.getByLabelText("Sorun"), "Mol nedir?");
  await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
}
test("only selected ready sources are sent and the citation opens the passage", async () => {
  const fetch = questions(
    () =>
      new Response(
        'event: answer.delta\ndata: {"text":"Ön yanıt"}\n\nevent: answer.done\ndata: ' +
          JSON.stringify(reply) +
          "\n\n",
        { headers: { "Content-Type": "text/event-stream" } },
      ),
  );
  await submitQuestion();
  expect(screen.queryByLabelText("Bekliyor.pdf")).toBeNull();
  const request = fetch.mock.calls
    .map(([r]) => r)
    .find((r) => r.method === "POST" && r.url.endsWith("/questions"));
  expect(await request?.json()).toEqual({
    question: "Mol nedir?",
    source_ids: ["s"],
  });
  await userEvent.click(
    await screen.findByRole("button", { name: /Kimya.pdf.*4/ }),
  );
  await screen.findByText("Kitaptan alıntı.");
  expect(screen.queryByText("Ön yanıt")).toBeNull();
});
test("no-answer events discard provisional text", async () => {
  const empty = { ...reply, has_answer: false, answer: "", citations: [] };
  questions(
    () =>
      new Response(
        'event: answer.delta\ndata: {"text":"Geçici"}\n\nevent: answer.done\ndata: ' +
          JSON.stringify(empty) +
          "\n\n",
        { headers: { "Content-Type": "text/event-stream" } },
      ),
  );
  await submitQuestion();
  await screen.findByText("Seçtiğin kaynaklarda bu sorunun yanıtı bulunamadı.");
  expect(screen.queryByText("Geçici")).toBeNull();
});
test("course changes clear history and selected passages", async () => {
  questions(() => problem(), true);
  await userEvent.click(
    await screen.findByRole("button", { name: /Kimya.pdf.*4/ }),
  );
  await screen.findByText("Kitaptan alıntı.");
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Ders" }),
    "d",
  );
  expect(screen.queryByText("Kitaptan alıntı.")).toBeNull();
  expect(screen.queryByText("Mol nedir?")).toBeNull();
});
test("an interrupted stream keeps the draft without replay", async () => {
  const send = vi.fn(
    () =>
      new Response('event: answer.delta\ndata: {"text":"Yarım"}\n\n', {
        headers: { "Content-Type": "text/event-stream" },
      }),
  );
  questions(send);
  await submitQuestion();
  await screen.findByText(
    "Yanıt tamamlanamadı. Sorunu tekrar gönderebilirsin.",
  );
  expect(screen.getByDisplayValue("Mol nedir?")).toBeTruthy();
  expect(send).toHaveBeenCalledTimes(1);
});
test("the monthly limit shows the reset date and preserves the question", async () => {
  questions(() =>
    Response.json(
      {
        type: "about:blank",
        title: "Limit",
        status: 429,
        code: "token_limit_reached",
        resets_at: "2027-01-01T00:00:00+03:00",
      },
      { status: 429 },
    ),
  );
  await submitQuestion();
  await screen.findByText(/1 Ocak 2027/);
  expect(screen.getByDisplayValue("Mol nedir?")).toBeTruthy();
});
test("older questions use the course cursor and retain the current page", async () => {
  const fetch = questions(() => problem(), true);
  await userEvent.click(
    await screen.findByRole("button", { name: "Daha eski sorular" }),
  );
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "Daha eski sorular" }),
    ).toBeNull(),
  );
  expect(
    fetch.mock.calls.some(([r]) => r.url.endsWith("/c/questions?cursor=older")),
  ).toBe(true);
  expect(screen.getByText("Mol nedir?")).toBeTruthy();
});

test("password reset sends only the reset code and opens the account", async () => {
  const fetch = open("/giris", (r) =>
    r.url.endsWith("/refresh")
      ? problem()
      : r.url.endsWith("/reset-password")
        ? token()
        : account(),
  );
  const user = userEvent.setup();
  await user.click(await screen.findByText("Şifremi unuttum"));
  const code = screen.getByLabelText("Şifre sıfırlama kodu");
  await user.click(code);
  await user.paste("  ABCD-1234  ");
  expect((code as HTMLInputElement).value).toBe("ABCD-1234");
  for (const [field, value] of [
    ["Portal kimliği", "OGR-1001"],

    ["Yeni şifre", "test-password"],
    ["Şifreyi tekrar yaz", "test-password"],
  ] as const) {
    await userEvent.type(screen.getByLabelText(field), value);
  }
  await userEvent.click(
    screen.getByRole("button", { name: "Kod ile sıfırla" }),
  );
  await screen.findByRole("link", { name: "Hesabım" });
  const request = fetch.mock.calls.find(([r]) =>
    r.url.endsWith("/reset-password"),
  )?.[0];
  expect(await request?.clone().json()).toEqual({
    portal_id: "OGR-1001",
    client: "web",
    reset_code: "ABCD-1234",
    password: "test-password",
  });
});

test("Android back dismisses the passage before leaving the conversation", async () => {
  const { runBackHandlers } = await import(
    "../../frontend/src/mobile/back-stack"
  );
  questions(() => problem(), true);
  await userEvent.click(
    await screen.findByRole("button", { name: /Kimya.pdf.*4/ }),
  );
  await screen.findByText("Kitaptan alıntı.");
  expect(runBackHandlers()).toBe(true);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(runBackHandlers()).toBe(false);
});
