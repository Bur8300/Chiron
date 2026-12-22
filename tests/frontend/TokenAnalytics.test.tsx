// UI-10 AI Token Analitiği (#194, FR-34, FR-07, NFR-15).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, beforeEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";

const chem = { id: "chem", name: "Kimya" };
const derya = { id: "d", full_name: "Derya Kaya", class_name: "10-A" };
const elif = { id: "e", full_name: "Elif Aksoy", class_name: "10-A" };
const irmak = { id: "i", full_name: "Irmak Yıldız", class_name: "10-B" };
const report = {
  from: "2026-12-01",
  to: "2026-12-21",
  total_tokens: 6500,
  request_count: 4,
  global_average_tokens: null as number | null,
  by_course: [
    { course_id: "k", course_name: "Kimya 10", total_tokens: 4000, average_tokens: 2000, request_count: 2 },
    { course_id: "m", course_name: "Matematik 10", total_tokens: 2000, average_tokens: 2000, request_count: 1 },
    { course_id: null, course_name: "Derse bağlı değil", total_tokens: 500, average_tokens: 500, request_count: 1 },
  ],
  by_class: [
    { class_id: "a", class_name: "10-A", total_tokens: 3500, average_tokens: 3500, student_count: 1 },
    { class_id: "b", class_name: "10-B", total_tokens: 3000, average_tokens: 3000, student_count: 1 },
  ],
  by_student: [
    { student: derya, total_tokens: 0, request_count: 0, monthly_quota_percent: 0, top_course_name: null },
    { student: elif, total_tokens: 3500, request_count: 3, monthly_quota_percent: 84, top_course_name: "Matematik 10" },
    { student: irmak, total_tokens: 3000, request_count: 1, monthly_quota_percent: 12.5, top_course_name: "Kimya 10" },
  ],
  by_purpose: [
    { purpose: "question", total_tokens: 3000, request_count: 2 },
    { purpose: "quiz", total_tokens: 3000, request_count: 1 },
    { purpose: "study_plan", total_tokens: 500, request_count: 1 },
  ],
  daily_series: [
    { date: "2026-12-20", total_tokens: 3000, request_count: 2, by_course: [{ course_id: "k", total_tokens: 1000 }, { course_id: "m", total_tokens: 2000 }] },
    { date: "2026-12-21", total_tokens: 3500, request_count: 2, by_course: [{ course_id: "k", total_tokens: 3000 }, { course_id: null, total_tokens: 500 }] },
  ],
};

// The page is loaded on demand; load it once so the first test does not wait for it.
beforeAll(() => import("../../frontend/src/pages/TokenAnalyticsPage"));
beforeEach(() => {
  // Recharts measures its container; jsdom has no layout.
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mount(role: "administrator" | "teacher" = "administrator", handle?: (url: URL) => Response | undefined) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => {
    const url = new URL(r.url);
    if (url.pathname.endsWith("/refresh"))
      return Response.json({ access_token: "test", token_type: "bearer", expires_in: 900 });
    if (url.pathname.endsWith("/me"))
      return Response.json({ id: "staff", portal_id: "mock", role, full_name: "Test", subject: role === "teacher" ? chem : undefined });
    const response = handle?.(url);
    if (response) return response;
    if (url.searchParams.get("format") === "csv")
      return new Response("\ufeffÖğrenci\n", { headers: { "content-type": "text/csv" } });
    return Response.json(report);
  });
  render(
    <MemoryRouter initialEntries={[role === "teacher" ? "/ogretmen/token-analitigi" : "/yonetici/token-analitigi"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  const requests = () =>
    fetch.mock.calls.map(([r]) => new URL(r.url)).filter((u) => u.pathname.endsWith("/token-analytics"));
  return { fetch, requests };
}

const days = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 86_400_000;

test("administrator sees the page in the navigation with the cards", async () => {
  mount();
  expect(await screen.findByRole("heading", { name: "AI Token Analitiği", level: 1 })).toBeDefined();
  within(screen.getByRole("navigation")).getByRole("link", { name: "AI Token Analitiği" });
  const cards = await screen.findByRole("list", { name: "Özet" });
  expect(within(cards).getByText("Toplam token").parentElement?.textContent).toContain("6.500");
  // Average of the students with usage, like the API averages: 6500 / 2.
  expect(within(cards).getByText("Öğrenci başına ort.").parentElement?.textContent).toContain("3.250");
  within(cards).getByText(/en az 15 öğrenci/);
  expect(within(cards).getByText("Kota uyarısı (≥%80)").parentElement?.textContent).toContain("1 öğrenci");
  expect(within(cards).getByText("Aktif kullanıcı").parentElement?.textContent).toContain("2 / 3");
});

test("school average is shown when the API returns it", async () => {
  mount("administrator", (url) =>
    url.pathname.endsWith("/token-analytics") ? Response.json({ ...report, global_average_tokens: 2875.5 }) : undefined,
  );
  await screen.findByText(/Okul ort\.: 2\.875,5/);
});

test("purpose split gives each purpose with its percent", async () => {
  mount();
  const split = await screen.findByRole("list", { name: "Kullanım amacı dağılımı" });
  expect(within(split).getByText("Soru-Cevap").parentElement?.textContent).toContain("%46");
  expect(within(split).getByText("Kısa sınav").parentElement?.textContent).toContain("%46");
  expect(within(split).getByText("Çalışma planı").parentElement?.textContent).toContain("%8");
});

test("table view gives the chart data as tables (NFR-15)", async () => {
  mount();
  await userEvent.click(await screen.findByRole("button", { name: "Tablo görünümü" }));
  const daily = screen.getByRole("table", { name: "Günlük token kullanımı" });
  const header = within(daily).getAllByRole("columnheader").map((th) => th.textContent);
  expect(header).toEqual(["Gün", "Kimya 10", "Matematik 10", "Derse bağlı değil", "Toplam"]);
  const rows = within(daily).getAllByRole("row").slice(1).map((tr) => tr.textContent);
  expect(rows[0]).toContain("1.000");
  expect(rows[1]).toContain("3.500");
  // The administrator compares the classes too: the bars and the school line both cover all
  // courses (review of #210).
  const compare = screen.getByRole("table", { name: "Ortalama token karşılaştırması" });
  expect(within(compare).getByText("10-A").closest("tr")?.textContent).toContain("3.500");
  expect(within(compare).queryByText("Matematik 10")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Grafik görünümü" }));
  expect(screen.queryByRole("table", { name: "Günlük token kullanımı" })).toBeNull();
});

test("student table sorts and shows the quota with text", async () => {
  mount();
  const table = await screen.findByRole("table", { name: "Öğrenci token tablosu" });
  const names = () => within(table).getAllByRole("rowheader").map((th) => th.textContent);
  // Default: most tokens first.
  expect(names()[0]).toContain("Elif Aksoy");
  expect(within(table).getByText("Elif Aksoy").closest("tr")?.textContent).toContain("Matematik 10");
  expect(within(table).getByText("Elif Aksoy").closest("tr")?.textContent).toContain("%84 · Sınıra yakın");
  expect(within(table).getByText("Irmak Yıldız").closest("tr")?.textContent).toContain("%12,5");
  expect(within(table).getByText("Derya Kaya").closest("tr")?.textContent).toContain("—");
  await userEvent.click(within(table).getByRole("button", { name: "Öğrenci" }));
  expect(names()[0]).toContain("Derya Kaya");
  expect(within(table).getByRole("columnheader", { name: "Öğrenci" }).getAttribute("aria-sort")).toBe("ascending");
});

test("presets and the custom range set the period; a reversed range sends nothing", async () => {
  const { requests } = mount();
  await waitFor(() => expect(requests()).toHaveLength(1));
  const first = requests()[0].searchParams;
  expect(days(first.get("from")!, first.get("to")!)).toBe(29); // Son 30 gün
  await userEvent.click(screen.getByRole("button", { name: "Son 7 gün" }));
  await waitFor(() => expect(requests()).toHaveLength(2));
  const week = requests()[1].searchParams;
  expect(days(week.get("from")!, week.get("to")!)).toBe(6);
  expect(screen.getByRole("button", { name: "Son 7 gün" }).getAttribute("aria-pressed")).toBe("true");

  await userEvent.click(screen.getByRole("button", { name: "Özel aralık" }));
  fireEvent.change(screen.getByLabelText("Başlangıç tarihi"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Bitiş tarihi"), { target: { value: "2026-10-01" } });
  await userEvent.click(screen.getByRole("button", { name: "Uygula" }));
  await screen.findByText(/Başlangıç tarihi bitiş/);
  expect(requests()).toHaveLength(2);
  fireEvent.change(screen.getByLabelText("Bitiş tarihi"), { target: { value: "2026-10-31" } });
  await userEvent.click(screen.getByRole("button", { name: "Uygula" }));
  await waitFor(() => expect(requests().at(-1)?.search).toContain("from=2026-10-31&to=2026-10-31"));
});

test("filters are sent and the options stay after filtering", async () => {
  const { requests } = mount();
  await screen.findByRole("table", { name: "Öğrenci token tablosu" });
  const course = screen.getByRole("combobox", { name: "Ders" });
  // Usage without a course cannot be a filter.
  expect(within(course).queryByRole("option", { name: "Derse bağlı değil" })).toBeNull();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Sınıf" }), "b");
  await waitFor(() => expect(requests().at(-1)?.searchParams.get("class_id")).toBe("b"));
  await userEvent.selectOptions(course, "m");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Amaç" }), "quiz");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Öğrenci" }), "e");
  await waitFor(() => {
    const query = requests().at(-1)!.searchParams;
    expect([query.get("course_id"), query.get("purpose"), query.get("student_id")]).toEqual(["m", "quiz", "e"]);
  });
  expect(within(screen.getByRole("combobox", { name: "Sınıf" })).getAllByRole("option")).toHaveLength(3);
});

test("administrator role filter shows teachers with their quota and no class filter", async () => {
  const { requests } = mount();
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Rol" }), "teacher");
  await waitFor(() => expect(requests().at(-1)?.searchParams.get("role")).toBe("teacher"));
  const table = await screen.findByRole("table", { name: "Öğretmen token tablosu" });
  // #215, decision 3: a teacher has the same monthly limit as a student.
  expect(within(table).getByRole("columnheader", { name: /Aylık kota/ })).toBeTruthy();
  const cards = screen.getByRole("list", { name: "Özet" });
  expect(within(cards).getByText("Kota uyarısı (≥%80)").parentElement?.textContent).toContain("1 öğretmen");
  // Teachers have no class, so the API ignores class_id.
  expect(screen.queryByRole("combobox", { name: "Sınıf" })).toBeNull();
  // The comparison is by class, so it would be empty for teachers.
  expect(screen.queryByRole("heading", { name: "Ortalama token karşılaştırması" })).toBeNull();
});

test("teacher has no role filter and sees the own subject", async () => {
  const { requests } = mount("teacher");
  await screen.findByRole("heading", { name: "AI Token Analitiği", level: 1 });
  await screen.findByText(/Kimya/, { selector: "p" });
  expect(screen.queryByRole("combobox", { name: "Rol" })).toBeNull();
  // The report of a teacher has only student usage with a course.
  const purposes = within(screen.getByRole("combobox", { name: "Amaç" })).getAllByRole("option");
  expect(purposes.map((o) => o.textContent)).toEqual(["Tüm amaçlar", "Soru-Cevap", "Özet", "Kısa sınav"]);
  await waitFor(() => expect(requests()).toHaveLength(1));
  expect(requests()[0].searchParams.has("role")).toBe(false);
});

test("CSV download uses the current filters", async () => {
  const createObjectURL = vi.fn(() => "blob:csv");
  Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const { requests } = mount();
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Amaç" }), "summary");
  await userEvent.click(screen.getByRole("button", { name: "CSV indir" }));
  await waitFor(() => expect(createObjectURL).toHaveBeenCalled());
  const csv = requests().find((u) => u.searchParams.get("format") === "csv")!;
  expect(csv.searchParams.get("purpose")).toBe("summary");
  expect((click.mock.contexts[0] as HTMLAnchorElement).download).toMatch(/^token-analitigi-.*\.csv$/);
  click.mockRestore();
});

test("a failed report can be retried", async () => {
  let failed = false;
  mount("administrator", (url) => {
    if (url.pathname.endsWith("/token-analytics") && !failed) {
      failed = true;
      return new Response(null, { status: 503 });
    }
  });
  await userEvent.click(await screen.findByRole("button", { name: "Tekrar dene" }));
  await screen.findByRole("table", { name: "Öğrenci token tablosu" });
});
