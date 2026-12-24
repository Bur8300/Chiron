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

test("v2 study plan supports course badges, step checkboxes, live adherence, hour cap, teacher notes, deferred backlog and week history", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const patchCalls: { url: string; body: unknown }[] = [];
  const capCalls: unknown[] = [];
  const v2Plan = {
    week_start: "2026-12-28",
    grades_read_at: "2026-12-27T22:30:00Z",
    created_at: "2026-12-28T03:00:00Z",
    status: "ready",
    plan_mode: "remediation",
    weekly_hour_cap: 10,
    adherence_rate: 0,
    notes: [
      {
        id: "n1",
        teacher_id: "t1",
        teacher_name: "Murat Ercan",
        course_id: "chem",
        week_start: "2026-12-28",
        note_text: "İyonik bağ örneklerine odaklan.",
        created_at: "2026-12-28T09:00:00Z",
      },
    ],
    items: [
      {
        topic: { id: "a", name: "Kimyasal bağlar" },
        course_id: "chem",
        reason: "below_threshold",
        success_rate: 45,
        class_average: null,
        hours: 2,
        is_deferred: false,
        steps: [
          {
            id: "step-1",
            kind: "review_topic",
            text: "İyonik bağları tekrar et.",
            completed_at: null,
          },
          {
            id: "step-2",
            kind: "practice_questions",
            text: "İki örnek çöz.",
            completed_at: null,
          },
        ],
      },
      {
        topic: { id: "def", name: "Karışımlar" },
        course_id: "chem",
        reason: "below_threshold",
        success_rate: 52,
        class_average: null,
        hours: 3,
        is_deferred: true,
        steps: [
          {
            id: "step-def",
            kind: "review_topic",
            text: "Karışımları özetle.",
            completed_at: null,
          },
        ],
      },
    ],
  };
  const pastPlan = {
    ...v2Plan,
    week_start: "2026-12-21",
    adherence_rate: 100,
    notes: [],
    items: [
      {
        topic: { id: "old", name: "Mol Kavramı" },
        course_id: "chem",
        reason: "below_threshold",
        success_rate: 40,
        class_average: null,
        hours: 2,
        is_deferred: false,
        steps: [
          {
            id: "step-old",
            kind: "review_topic",
            text: "Mol özetini oku.",
            completed_at: "2026-12-22T10:00:00Z",
          },
        ],
      },
    ],
  };

  const fetch = vi.fn(async (r: Request) => {
    const url = new URL(r.url);
    if (url.pathname.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        token_type: "bearer",
        expires_in: 900,
      });
    if (url.pathname.endsWith("/me"))
      return Response.json({
        id: "1",
        portal_id: "mock",
        role: "student",
        full_name: "Elif",
      });
    if (url.pathname.endsWith("/courses"))
      return Response.json([{ id: "chem", name: "Kimya 10", subject: { id: "s", name: "Kimya" } }]);
    if (url.pathname.endsWith("/study-plans/current")) return Response.json(v2Plan);
    if (url.pathname.endsWith("/study-plans") && r.method === "GET") {
      return Response.json({ items: [v2Plan, pastPlan], next_cursor: null });
    }
    if (url.pathname.includes("/study-plans/steps/") && r.method === "PATCH") {
      const body = (await r.json()) as { completed: boolean };
      patchCalls.push({ url: url.pathname, body });
      return Response.json({
        id: "step-1",
        kind: "review_topic",
        text: "İyonik bağları tekrar et.",
        completed_at: body.completed ? "2026-12-28T11:00:00Z" : null,
      });
    }
    if (url.pathname.endsWith("/me/study-preferences") && r.method === "GET")
      return Response.json({ weekly_hour_cap: 6 });
    if (url.pathname.endsWith("/me/study-preferences") && r.method === "PUT") {
      const body = (await r.json()) as { weekly_hour_cap: number };
      capCalls.push(body);
      return Response.json(body);
    }
    throw new Error("Unexpected: " + url.pathname);
  });

  render(
    <MemoryRouter initialEntries={["/ogrenci/calisma-plani"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );

  // Course badge, teacher note, active hours (2 saat — excludes 3h deferred topic).
  await screen.findByText("Murat Ercan");
  await screen.findByText("İyonik bağ örneklerine odaklan.");
  expect(screen.getAllByText("Kimya 10").length).toBeGreaterThan(0);
  expect(screen.getByText(/1 konu · 2 saat/)).toBeTruthy();
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("0");

  // Toggle first step checkbox -> live adherence jumps from 0% to 50%.
  const checkbox = screen.getByRole("checkbox", { name: /İyonik bağları/ });
  await userEvent.click(checkbox);
  expect(patchCalls).toEqual([
    { url: "/api/v1/study-plans/steps/step-1", body: { completed: true } },
  ]);
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("50");

  // The saved choice (6) is shown, not the cap of this week's plan (10).
  expect((screen.getByLabelText(/Haftalık süre hedefi/) as HTMLSelectElement).value).toBe("6");

  // Update weekly hour cap to 14h.
  await userEvent.selectOptions(screen.getByLabelText(/Haftalık süre hedefi/), "14");
  await userEvent.click(screen.getByRole("button", { name: "Kaydet" }));
  await screen.findByText(/Haftalık süre hedefi kaydedildi/);
  expect(capCalls).toEqual([{ weekly_hour_cap: 14 }]);

  // Expand deferred backlog.
  await userEvent.click(screen.getByRole("button", { name: "Göster" }));
  await screen.findByText("Karışımlar");

  // Switch to past weeks and view previous week's plan.
  await userEvent.click(screen.getByRole("tab", { name: "Önceki haftalar" }));
  await screen.findByText("Mol Kavramı");
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
});

test("maintenance mode renders review topics even when status is no_weak_topics", async () => {
  mount(() =>
    Response.json({
      ...plan,
      status: "no_weak_topics",
      plan_mode: "maintenance",
      items: [
        {
          topic: { id: "m1", name: "Atom Modelleri" },
          course_id: "chem",
          reason: "maintenance",
          success_rate: 88,
          class_average: null,
          hours: 2,
          is_deferred: false,
          steps: [
            {
              id: "ms1",
              kind: "review_topic",
              text: "Atom modellerini gözden geçir.",
              completed_at: null,
            },
          ],
        },
      ],
    }),
  );

  await screen.findByText("Atom Modelleri");
  expect(screen.getAllByText("Pekiştirme modu").length).toBeGreaterThan(0);
  expect(screen.getByText("Pekiştirme tekrarı")).toBeTruthy();
  expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
});

test("history load error keeps week tabs visible and allows retry", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  let historyRuns = 0;
  const fetch = vi.fn(async (r: Request) => {
    const url = new URL(r.url);
    if (url.pathname.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        token_type: "bearer",
        expires_in: 900,
      });
    if (url.pathname.endsWith("/me"))
      return Response.json({
        id: "1",
        portal_id: "mock",
        role: "student",
        full_name: "Elif",
      });
    if (url.pathname.endsWith("/courses")) return Response.json([]);
    if (url.pathname.endsWith("/study-plans/current")) return Response.json(plan);
    if (url.pathname.endsWith("/study-plans")) {
      if (historyRuns++ === 0) return new Response(null, { status: 500 });
      return Response.json({ items: [plan], next_cursor: null });
    }
    return new Response(null, { status: 404 });
  });

  render(
    <MemoryRouter initialEntries={["/ogrenci/calisma-plani"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );

  await screen.findByText("Kimyasal bağlar");
  await userEvent.click(screen.getByRole("tab", { name: "Önceki haftalar" }));
  await screen.findByText(/Geçmiş planlar yüklenemedi/);
  expect(screen.getByRole("tab", { name: "Bu hafta" })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Tekrar dene" }));
  await screen.findByText("Kimyasal bağlar");
});

test("a slow answer with the old hour cap does not replace the cap that was just saved", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  let answerOldCap = () => {};
  const gate = new Promise<void>((resolve) => {
    answerOldCap = resolve;
  });
  const fetch = vi.fn(async (r: Request) => {
    const path = new URL(r.url).pathname;
    if (path.endsWith("/refresh"))
      return Response.json({ access_token: "token", token_type: "bearer", expires_in: 900 });
    if (path.endsWith("/me"))
      return Response.json({ id: "1", portal_id: "mock", role: "student", full_name: "Elif" });
    if (path.endsWith("/courses")) return Response.json([]);
    if (path.endsWith("/study-plans/current"))
      return Response.json({ ...plan, weekly_hour_cap: 10 });
    if (path.endsWith("/me/study-preferences")) {
      if (r.method === "PUT") return Response.json(await r.json());
      await gate;
      return Response.json({ weekly_hour_cap: 6 });
    }
    throw new Error("Unexpected: " + path);
  });
  render(
    <MemoryRouter initialEntries={["/ogrenci/calisma-plani"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  const cap = (await screen.findByLabelText(/Haftalık süre hedefi/)) as HTMLSelectElement;
  await userEvent.selectOptions(cap, "14");
  await userEvent.click(screen.getByRole("button", { name: "Kaydet" }));
  await screen.findByText(/Haftalık süre hedefi kaydedildi/);
  answerOldCap();
  await new Promise((done) => setTimeout(done, 50));
  expect(cap.value).toBe("14");
});
