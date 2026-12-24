import {
  act,
  cleanup,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";
import { runBackHandlers } from "../../frontend/src/mobile/back-stack";

const chem = { id: "c", name: "Kimya" };
const math = { id: "m", name: "Matematik" };
const first = { id: "1", full_name: "Örnek Bir", class_name: "10-A" };
const second = { id: "2", full_name: "Örnek İki", class_name: "10-B" };
const a = {
  student: first,
  assigned_quiz_average: 72.5,
  topics: [
    { subject: chem, topic: { id: "t", name: "Mol" }, success_rate: 45.5, trend: "down" },
    {
      subject: math,
      topic: { id: "u", name: "Üslü sayılar" },
      success_rate: 80,
    },
  ],
};
const rows = [a, { student: second, assigned_quiz_average: null, topics: [] }];
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mount(
  role = "administrator",
  handle?: (url: URL) => Response | undefined,
) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => {
    const url = new URL(r.url);
    if (url.pathname.endsWith("/refresh"))
      return Response.json({
        access_token: "test",
        token_type: "bearer",
        expires_in: 900,
      });
    if (url.pathname.endsWith("/me"))
      return Response.json({
        id: "staff",
        portal_id: "mock",
        role,
        full_name: "Test",
        subject: role === "teacher" ? chem : undefined,
      });
    const response = handle?.(url);
    if (response) return response;
    if (url.pathname.endsWith("/students/1")) return Response.json(a);
    return Response.json(rows);
  });
  render(
    <MemoryRouter
      initialEntries={[
        role === "teacher" ? "/ogretmen/ogrenciler" : "/yonetici/ogrenciler",
      ]}
    >
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  return fetch;
}
test("teacher shows only their subject, the trend and the assigned quiz success", async () => {
  const fetch = mount("teacher");
  await screen.findByText("%45,5");
  expect(screen.queryByText("Üslü sayılar")).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Ders" })).toBeNull();
  await screen.findByText("Başarı verisi yok");
  const table = screen.getByRole("table", { name: "Konu bazında başarı" });
  within(table).getByRole("columnheader", { name: "Atanan quiz başarısı" });
  const row = within(table).getByRole("button", { name: /Örnek Bir/ }).closest("tr")!;
  // The arrow has text for screen readers (NFR-15).
  expect(row.textContent).toContain("↓");
  expect(within(row).getByText("Düşüş").className).toContain("sr-only");
  expect(row.textContent).toContain("%72,5");
  const empty = within(table).getByRole("button", { name: /Örnek İki/ }).closest("tr")!;
  expect(empty.textContent).toContain("—");
  // The token usage moved to UI-10 (#194).
  expect(screen.queryByRole("table", { name: "AI token kullanımı" })).toBeNull();
  expect(fetch.mock.calls.some(([r]) => r.url.includes("token-usage"))).toBe(false);
});
test("a topic without a trend has no arrow", async () => {
  mount("administrator");
  await screen.findByText("%80");
  const row = screen.getByText("Üslü sayılar").closest("li")!;
  expect(row.textContent).not.toMatch(/[↑↓→]/);
});
test("subject filters grades only, class filters both, detail preserves filters", async () => {
  mount();
  await screen.findByText("Üslü sayılar");
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Ders" }),
    "c",
  );
  expect(screen.queryByText("Üslü sayılar")).toBeNull();
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Sınıf" }),
    "10-A",
  );
  expect(screen.queryByText(second.full_name)).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /Örnek Bir/ }));
  await screen.findByText("%45,5");
  expect(screen.queryByText("Üslü sayılar")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Listeye dön" }));
  expect(
    (screen.getByRole("combobox", { name: "Ders" }) as HTMLSelectElement).value,
  ).toBe("c");
});
test.each(["teacher", "administrator"])(
  "the back button returns the %s from the detail to the same student (FR-41)",
  async (role) => {
    mount(role);
    await userEvent.click(await screen.findByRole("button", { name: /Örnek Bir/ }));
    expect(document.activeElement).toBe(
      await screen.findByRole("button", { name: "Listeye dön" }),
    );
    // Two fast presses go back only one step.
    act(() => {
      expect(runBackHandlers()).toBe(true);
      expect(runBackHandlers()).toBe(true);
    });
    const student = await screen.findByRole("button", { name: /Örnek Bir/ });
    expect(screen.queryByRole("button", { name: "Listeye dön" })).toBeNull();
    expect(document.activeElement).toBe(student);
    // The list has nothing to close.
    expect(runBackHandlers()).toBe(false);
  },
);
test("two fast taps on a student open the detail only one time", async () => {
  mount("teacher");
  const student = await screen.findByRole("button", { name: /Örnek Bir/ });
  // Both taps arrive before the page shows the detail.
  act(() => {
    student.click();
    student.click();
  });
  await userEvent.click(await screen.findByRole("button", { name: "Listeye dön" }));
  await screen.findByRole("button", { name: /Örnek Bir/ });
  expect(screen.queryByRole("button", { name: "Listeye dön" })).toBeNull();
});
test("the back button closes an open dialog before the detail", async () => {
  mount("teacher");
  await userEvent.click(await screen.findByRole("button", { name: /Örnek Bir/ }));
  await userEvent.click(
    await screen.findByRole("button", { name: "Çalışma planına not ekle" }),
  );
  await screen.findByRole("dialog");
  act(() => expect(runBackHandlers()).toBe(true));
  expect(screen.queryByRole("dialog")).toBeNull();
  screen.getByRole("button", { name: "Listeye dön" });
});
test("unassigned detail does not fall back to a cached grade", async () => {
  mount("teacher", (url) =>
    url.pathname.endsWith("/students/1")
      ? new Response(null, { status: 404 })
      : undefined,
  );
  await userEvent.click(
    await screen.findByRole("button", { name: /Örnek Bir/ }),
  );
  await screen.findByText(/öğrenciye erişilemiyor/);
  expect(screen.queryByText("%45,5")).toBeNull();
});
test("no students gives the administrator handoff", async () => {
  mount("teacher", () => Response.json([]));
  await screen.findByText(/yöneticinle iletişime geç/);
});
test("the filters keep a readable width on a phone and the button goes to the next line", async () => {
  mount();
  const filters = [
    await screen.findByRole("combobox", { name: "Ders" }),
    screen.getByRole("combobox", { name: "Sınıf" }),
  ];
  for (const filter of filters)
    expect(filter.closest("label")!.classList.contains("max-sm:basis-32")).toBe(true);
  expect(
    filters[0].closest("label")!.parentElement!.classList.contains("flex-wrap"),
  ).toBe(true);
});
