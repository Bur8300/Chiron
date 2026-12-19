import {
  cleanup,
  render,
  screen,
  within,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";

const chem = { id: "c", name: "Kimya" };
const math = { id: "m", name: "Matematik" };
const first = { id: "1", full_name: "Örnek Bir", class_name: "10-A" };
const second = { id: "2", full_name: "Örnek İki", class_name: "10-B" };
const a = {
  student: first,
  topics: [
    { subject: chem, topic: { id: "t", name: "Mol" }, success_rate: 45.5 },
    {
      subject: math,
      topic: { id: "u", name: "Üslü sayılar" },
      success_rate: 80,
    },
  ],
};
const rows = [a, { student: second, topics: [] }];
const tokens = [
  { student: second, total_tokens: 0, request_count: 0 },
  { student: first, total_tokens: 1200, request_count: 3 },
];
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
    return Response.json(url.pathname.endsWith("/students") ? rows : tokens);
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
test("teacher shows only their subject and distinguishes ungraded students from zero usage", async () => {
  mount("teacher");
  await screen.findByText("%45,5");
  expect(screen.queryByText("Üslü sayılar")).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Ders" })).toBeNull();
  await screen.findByText("Başarı verisi yok");
  const table = await screen.findByRole("table", {
    name: "AI token kullanımı",
  });
  expect(
    within(table).getByText(first.full_name).closest("tr")?.textContent,
  ).toContain("1.200");
  expect(
    within(table).getByText(second.full_name).closest("tr")?.textContent,
  ).toContain("0");
});
test("subject filters grades only, class filters both, detail preserves filters", async () => {
  mount();
  await screen.findByText("Üslü sayılar");
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Ders" }),
    "c",
  );
  expect(screen.queryByText("Üslü sayılar")).toBeNull();
  const table = await screen.findByRole("table", {
    name: "AI token kullanımı",
  });
  expect(within(table).getByText(second.full_name)).toBeDefined();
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
test("dates are inclusive and reversed periods do not send a request", async () => {
  const fetch = mount();
  await screen.findByText("1.200");
  const requests = () =>
    fetch.mock.calls
      .map(([r]) => r.url)
      .filter((url) => url.includes("token-usage"));
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  change("Başlangıç tarihi", "2026-10-31");
  change("Bitiş tarihi", "2026-10-01");
  await userEvent.click(screen.getByText("Kullanımı göster"));
  await screen.findByText(/Başlangıç tarihi bitiş/);
  expect(requests()).toHaveLength(1);
  change("Bitiş tarihi", "2026-10-31");
  await userEvent.click(screen.getByText("Kullanımı göster"));
  await waitFor(() =>
    expect(requests().at(-1)).toContain("from=2026-10-31&to=2026-10-31"),
  );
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
test("usage failure keeps grades visible and supports retry", async () => {
  let failed = false;
  mount("administrator", (url) => {
    if (url.pathname.endsWith("token-usage") && !failed) {
      failed = true;
      return new Response(null, { status: 503 });
    }
  });
  await screen.findByText("%45,5");
  await userEvent.click(
    await screen.findByRole("button", { name: "Tekrar dene" }),
  );
  await screen.findByText("1.200");
});
