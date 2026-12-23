import "./dialog";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";
import * as platform from "../../frontend/src/mobile/platform";
import { runBackHandlers } from "../../frontend/src/mobile/back-stack";

// One-time codes for students and teachers (FR-02, FR-07, UI-08, UI-09, #195).
const chem = { id: "c", name: "Kimya" };
const elif = { id: "s1", full_name: "Elif Aksoy", class_name: "10-A" };
const can = { id: "s2", full_name: "Can Demir", class_name: "10-B" };
const code = (id: string, name: string, value: string, purpose = "activation") => ({
  user_id: id,
  portal_id: "OGR-" + id,
  full_name: name,
  purpose,
  code: value,
  expires_at: "2027-01-06T09:00:00Z",
});
const tree = {
  administrators: [],
  teachers: [{ id: "t1", full_name: "Murat Ercan", subject: chem, students: [elif] }],
  unassigned_students: [{ ...can, subjects: [] }],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function mount(role: "teacher" | "administrator", path: string, answer: (request: Request) => Response | Promise<Response>) {
  const writes: Request[] = [];
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => {
    const url = new URL(r.url);
    if (url.pathname.endsWith("/refresh"))
      return Response.json({ access_token: "test", token_type: "bearer", expires_in: 900 });
    if (url.pathname.endsWith("/me"))
      return Response.json({
        id: "staff",
        portal_id: "mock",
        role,
        full_name: "Test",
        subject: role === "teacher" ? chem : undefined,
      });
    if (r.method === "POST") {
      writes.push(r.clone());
      return answer(r);
    }
    if (url.pathname.endsWith("/assignments")) return Response.json(tree);
    return Response.json([elif, can].map((student) => ({ student, topics: [] })));
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  return writes;
}
const students = "/ogretmen/ogrenciler";
const accounts = "/yonetici/hesaplar";
const problem = (status: number, error: string, detail: string) => () =>
  new Response(JSON.stringify({ type: "about:blank", title: "x", status, code: error, detail }), {
    status,
    headers: { "Content-Type": "application/problem+json" },
  });

async function openFor(name: string) {
  const row = (await screen.findByRole("button", { name: new RegExp(name) })).closest("tr")!;
  await userEvent.click(within(row).getByRole("button", { name: "Kod üret" }));
  return screen.getByRole("dialog", { name: "Tek kullanımlık kod" });
}

test("a teacher issues an activation code for one student", async () => {
  const writes = mount("teacher", students, () =>
    Response.json(code("s1", "Elif Aksoy", "K7M2-QX9P"), { status: 201 }),
  );
  const dialog = await openFor("Elif Aksoy");
  within(dialog).getByText(/Elif Aksoy/);
  // Nothing is sent before the teacher confirms: a new code stops the old one.
  within(dialog).getByText(/kullanılmamış eski kodlar geçersiz olur/);
  expect(writes).toHaveLength(0);

  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  await within(dialog).findByText("K7M2-QX9P");
  within(dialog).getByText("OGR-s1");
  within(dialog).getByText(/yalnızca şimdi gösterilir/);
  // The code stops at this time, not at the end of the day.
  within(dialog).getByText(/6 Ocak 2027.*12:00/);
  expect(writes).toHaveLength(1);
  expect(writes[0].url).toMatch(/\/api\/v1\/users\/s1\/access-codes$/);
  expect(await writes[0].json()).toEqual({ purpose: "activation" });
});

test("a teacher issues a password reset code", async () => {
  const writes = mount("teacher", students, () =>
    Response.json(code("s1", "Elif Aksoy", "AAAA-2222", "password_reset"), { status: 201 }),
  );
  const dialog = await openFor("Elif Aksoy");
  await userEvent.click(within(dialog).getByRole("radio", { name: /Şifre sıfırlama/ }));
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  await within(dialog).findByText("AAAA-2222");
  expect(await writes[0].json()).toEqual({ purpose: "password_reset" });
});

test("the wrong purpose shows the reason and the other purpose still works", async () => {
  let first = true;
  const writes = mount("teacher", students, () => {
    if (!first)
      return Response.json(code("s1", "Elif Aksoy", "BBBB-3333", "password_reset"), { status: 201 });
    first = false;
    return problem(409, "account_already_active", "Bu hesap zaten etkin.")();
  });
  const dialog = await openFor("Elif Aksoy");
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  expect((await within(dialog).findByRole("alert")).textContent).toContain("Bu hesap zaten etkin.");
  await userEvent.click(within(dialog).getByRole("radio", { name: /Şifre sıfırlama/ }));
  expect(within(dialog).queryByRole("alert")).toBeNull();
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  await within(dialog).findByText("BBBB-3333");
  expect(writes).toHaveLength(2);
});

test("a lost answer tells that a code can exist", async () => {
  mount("teacher", students, () => {
    throw new TypeError("network");
  });
  const dialog = await openFor("Elif Aksoy");
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  expect((await within(dialog).findByRole("alert")).textContent).toMatch(/Yanıt alınamadı/);
});

test("a teacher issues codes only for the selected class", async () => {
  const writes = mount("teacher", students, () =>
    Response.json([code("s2", "Can Demir", "CCCC-4444")], { status: 201 }),
  );
  await userEvent.selectOptions(await screen.findByLabelText("Sınıf"), "10-B");
  await userEvent.click(screen.getByRole("button", { name: "Toplu aktivasyon kodu üret" }));
  const dialog = screen.getByRole("dialog", { name: "Toplu aktivasyon kodu" });
  within(dialog).getByText(/10-B/);
  expect(within(dialog).queryByRole("radio")).toBeNull();
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodları üret" }));
  await within(dialog).findByText("CCCC-4444");
  within(dialog).getByText(/Kod üretilen: 1 \/ 1 kişi/);
  expect(writes[0].url).toMatch(/\/api\/v1\/users\/access-codes\/bulk$/);
  expect(await writes[0].json()).toEqual({ purpose: "activation", user_ids: ["s2"] });
});

test("a class without inactive accounts gets a clear answer", async () => {
  mount("teacher", students, () => Response.json([], { status: 201 }));
  await userEvent.click(await screen.findByRole("button", { name: "Toplu aktivasyon kodu üret" }));
  const dialog = screen.getByRole("dialog", { name: "Toplu aktivasyon kodu" });
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodları üret" }));
  await within(dialog).findByText(/etkinleştirilmeyi bekleyen hesap yok/);
  expect(within(dialog).queryByRole("table")).toBeNull();
  expect(within(dialog).queryByRole("button", { name: "Yazdır" })).toBeNull();
});

test("the codes can be copied and printed, and closing removes them", async () => {
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  const print = vi.fn();
  vi.stubGlobal("print", print);
  mount("teacher", students, () =>
    Response.json(
      [code("s1", "Elif Aksoy", "DDDD-5555"), code("s2", "Can Demir", "EEEE-6666")],
      { status: 201 },
    ),
  );
  await user.click(await screen.findByRole("button", { name: "Toplu aktivasyon kodu üret" }));
  await user.click(screen.getByRole("button", { name: "Kodları üret" }));
  await screen.findByText("DDDD-5555");
  await user.click(screen.getByRole("button", { name: "Kopyala" }));
  await screen.findByText("Kopyalandı");
  expect(write).toHaveBeenCalledWith(
    "Elif Aksoy\tOGR-s1\tDDDD-5555\nCan Demir\tOGR-s2\tEEEE-6666",
  );
  write.mockRejectedValueOnce(new Error("denied"));
  await user.click(screen.getByRole("button", { name: "Kopyala" }));
  await screen.findByText(/Kopyalanamadı/);
  await user.click(screen.getByRole("button", { name: "Yazdır" }));
  expect(print).toHaveBeenCalledOnce();
  await user.click(screen.getByRole("button", { name: "Kapat" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByText("DDDD-5555")).toBeNull();
});

test("an administrator issues codes for a teacher and for all students", async () => {
  const writes = mount("administrator", accounts, () =>
    Response.json([code("s1", "Elif Aksoy", "FFFF-7777")], { status: 201 }),
  );
  await userEvent.click(await screen.findByRole("button", { name: "Toplu aktivasyon kodu üret" }));
  await userEvent.click(screen.getByRole("button", { name: "Kodları üret" }));
  await screen.findByText("FFFF-7777");
  // One of the two accounts was left out, and the administrator can see it.
  screen.getByText(/Kod üretilen: 1 \/ 2 kişi/);
  screen.getByText(/Etkin hesaplara aktivasyon kodu üretilmez/);
  expect(await writes[0].json()).toEqual({ purpose: "activation", user_ids: ["s1", "s2"] });
  await userEvent.click(screen.getByRole("button", { name: "Kapat" }));

  await userEvent.click(screen.getByRole("tab", { name: "Öğretmenler" }));
  await userEvent.click(screen.getByRole("button", { name: "Kod üret" }));
  const dialog = screen.getByRole("dialog", { name: "Tek kullanımlık kod" });
  within(dialog).getByText(/Murat Ercan/);
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  expect(writes[1].url).toMatch(/\/users\/t1\/access-codes$/);
});

test("the dialog stays open until the answer arrives", async () => {
  let send!: (response: Response) => void;
  mount("teacher", students, () => new Promise<Response>((resolve) => (send = resolve)));
  const dialog = (await openFor("Elif Aksoy")) as HTMLDialogElement;
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  // The server makes the code also when the user leaves, and the old code stops.
  const close = within(dialog).getByRole("button", { name: "Kapat" }) as HTMLButtonElement;
  expect(close.disabled).toBe(true);
  const cancel = new Event("cancel", { cancelable: true });
  act(() => void dialog.dispatchEvent(cancel));
  expect(cancel.defaultPrevented).toBe(true);
  act(() => expect(runBackHandlers()).toBe(true));
  expect(dialog.open).toBe(true);
  // A browser can close the dialog by force after a second Escape.
  act(() => dialog.close());
  expect(dialog.open).toBe(true);

  send(Response.json(code("s1", "Elif Aksoy", "GGGG-8888"), { status: 201 }));
  await within(dialog).findByText("GGGG-8888");
  expect(document.activeElement?.textContent).toBe("Tek kullanımlık kod");
  await userEvent.click(close);
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("only Kapat closes the dialog when it shows codes", async () => {
  mount("teacher", students, () =>
    Response.json(code("s1", "Elif Aksoy", "HHHH-9999"), { status: 201 }),
  );
  const dialog = (await openFor("Elif Aksoy")) as HTMLDialogElement;
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  await within(dialog).findByText("HHHH-9999");
  // Escape and the back button of the phone would lose the codes.
  const cancel = new Event("cancel", { cancelable: true });
  act(() => void dialog.dispatchEvent(cancel));
  expect(cancel.defaultPrevented).toBe(true);
  act(() => expect(runBackHandlers()).toBe(true));
  act(() => dialog.close());
  expect(dialog.open).toBe(true);
  within(dialog).getByText("HHHH-9999");
  await userEvent.click(within(dialog).getByRole("button", { name: "Kapat" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("the back button closes the dialog when there are no codes to lose", async () => {
  mount("teacher", students, () => Response.json([], { status: 201 }));
  await openFor("Elif Aksoy");
  act(() => expect(runBackHandlers()).toBe(true));
  expect(screen.queryByRole("dialog")).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Toplu aktivasyon kodu üret" }));
  await userEvent.click(screen.getByRole("button", { name: "Kodları üret" }));
  await screen.findByText(/etkinleştirilmeyi bekleyen hesap yok/);
  act(() => expect(runBackHandlers()).toBe(true));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("the native application has no print button", async () => {
  mount("teacher", students, () =>
    Response.json(code("s1", "Elif Aksoy", "JJJJ-2222"), { status: 201 }),
  );
  const dialog = await openFor("Elif Aksoy");
  // From here only: the sign-in of the native application is different.
  vi.spyOn(platform, "isNativePlatform").mockReturnValue(true);
  await userEvent.click(within(dialog).getByRole("button", { name: "Kodu üret" }));
  await within(dialog).findByText("JJJJ-2222");
  within(dialog).getByRole("button", { name: "Kopyala" });
  expect(within(dialog).queryByRole("button", { name: "Yazdır" })).toBeNull();
  // The text must not tell the user to print.
  expect(dialog.textContent).not.toMatch(/yazdır/i);
});

test.each([
  ["one student", "Kod üret", "Kodu üret"],
  ["a group", "Toplu aktivasyon kodu üret", "Kodları üret"],
])("a request that stalls for %s ends with a message", async (_, open, send) => {
  const limit = new AbortController();
  const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(limit.signal);
  mount(
    "teacher",
    students,
    (request) =>
      new Promise<Response>((_, reject) =>
        request.signal.addEventListener("abort", () => reject(request.signal.reason)),
      ),
  );
  await userEvent.click((await screen.findAllByRole("button", { name: open }))[0]);
  const dialog = screen.getByRole("dialog");
  await userEvent.click(within(dialog).getByRole("button", { name: send }));
  expect(timeout).toHaveBeenCalledWith(60_000);
  act(() => limit.abort(new DOMException("time", "TimeoutError")));
  expect((await within(dialog).findByRole("alert")).textContent).toMatch(/Yanıt alınamadı/);
  await userEvent.click(within(dialog).getByRole("button", { name: "Kapat" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});
