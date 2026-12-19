import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";

const plan = {
  week_start: "2026-12-28",
  grades_read_at: "2026-12-27T22:30:00Z",
  created_at: "2026-12-28T03:00:00Z",
  status: "ready",
  items: [
    {
      topic: { id: "a", name: "Kimyasal bağlar" },
      course_id: "chem",
      reason: "below_threshold",
      success_rate: 45.5,
      class_average: null,
      hours: 2,
      steps: [
        { kind: "review_topic", text: "İyonik bağları tekrar et." },
        { kind: "practice_questions", text: "İki örnek çöz." },
      ],
    },
    {
      topic: { id: "b", name: "Atomlar" },
      course_id: "other",
      reason: "below_class_average",
      success_rate: 70,
      class_average: 90,
      hours: 1,
      steps: [],
    },
  ],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mount(reply: () => Response) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => {
    if (r.url.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        token_type: "bearer",
        expires_in: 900,
      });
    if (r.url.endsWith("/me"))
      return Response.json({
        id: "1",
        portal_id: "mock",
        role: "student",
        full_name: "Test",
      });
    if (r.url.endsWith("/study-plans/current")) return reply();
    throw new Error("Unexpected route");
  });
  render(
    <MemoryRouter initialEntries={["/ogrenci/calisma-plani"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
}
test("uses the plan week, snapshot, reasons, hours and course links", async () => {
  mount(() => Response.json(plan));
  const [first, second] = await screen.findAllByRole("article");
  await screen.findByText(/28 Aralık 2026.*3 Ocak 2027/);
  await screen.findByText(/28 Aralık 2026.*01:30/);
  await screen.findByText(/3 saat/);
  expect(first.textContent).toContain("%45,5");
  expect(first.textContent).toContain("2 saat");
  expect(first.textContent).not.toContain("Sınıf ortalaması");
  expect(second.textContent).toContain("Sınıf ortalaması %90");
  expect(
    within(first)
      .getByRole("link", { name: /İyonik bağları/ })
      .getAttribute("href"),
  ).toBe("/ogrenci/kaynaklar?course=chem");
  expect(
    within(second)
      .getByRole("link", { name: /Kısa sınav/ })
      .getAttribute("href"),
  ).toBe("/ogrenci/sinavlar?course=other");
  expect(second.textContent).toContain("Konuyu tekrar et");
});
test("no weak topics suggests a quiz", async () => {
  mount(() => Response.json({ ...plan, status: "no_weak_topics", items: [] }));
  await screen.findByText(/Ek çalışma gerektiren konu yok/);
  expect(
    screen
      .getByRole("link", { name: "Kısa sınav oluştur" })
      .getAttribute("href"),
  ).toBe("/ogrenci/sinavlar");
});
test("missing grades do not imply a strong performance", async () => {
  mount(() =>
    Response.json({
      ...plan,
      status: "no_grades",
      grades_read_at: null,
      items: [],
    }),
  );
  await screen.findByText(/Henüz notun yok/);
  expect(screen.queryByRole("article")).toBeNull();
  expect(screen.queryByText(/Ek çalışma/)).toBeNull();
});
test("a missing weekly run can be refreshed", async () => {
  let runs = 0;
  mount(() =>
    runs++
      ? Response.json(plan)
      : Response.json(
          { code: "plan_not_created", status: 404 },
          { status: 404 },
        ),
  );
  await screen.findByText(/Bu haftanın planı henüz hazırlanmadı/);
  await userEvent.click(screen.getByRole("button", { name: "Yenile" }));
  await screen.findByText("Atomlar");
});
test("network errors can be retried without inventing a plan", async () => {
  let runs = 0;
  mount(() => {
    if (!runs++) throw new Error("offline");
    return Response.json(plan);
  });
  await screen.findByRole("alert");
  await userEvent.click(screen.getByRole("button", { name: "Tekrar dene" }));
  await screen.findByText("Kimyasal bağlar");
});
