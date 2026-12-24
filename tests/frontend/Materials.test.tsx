import "./dialog";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";

const item = {
  id: "i",
  course_id: "c",
  source_ids: ["a"],
  created_at: "2026-12-01T10:00:00Z",
  job: { id: "j", status: "done" },
};
const topic = { id: "t", name: "Mol" };
const quiz = {
  ...item,
  submitted: false,
  questions: Array.from({ length: 5 }, (_, i) => ({
    id: String(i),
    text: "Soru " + (i + 1),
    topic,
    options: [
      { id: "x", text: "A" + i },
      { id: "y", text: "B" + i },
    ],
  })),
};
const result = {
  score: 20,
  topic_scores: [{ topic, correct: 1, total: 5 }],
  questions: quiz.questions.map((q) => ({
    question_id: q.id,
    selected_option_id: q.id === "0" ? "x" : null,
    correct_option_id: "x",
    is_correct: q.id === "0",
    citation: {
      passage_id: "p",
      source_id: "a",
      marker: 1,
      source_file_name: "Not.pdf",
      location: { page: 4 },
    },
  })),
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mount(path: string, respond: (req: Request) => unknown) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (req: Request) => {
    const url = req.url;
    if (url.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        token_type: "bearer",
        expires_in: 900,
      });
    if (url.endsWith("/me"))
      return Response.json({
        id: "1",
        portal_id: "mock",
        role: "student",
        full_name: "Test",
      });
    if (url.endsWith("/courses"))
      return Response.json([{ id: "c", name: "Kimya", class_name: "10-A" }]);
    if (url.endsWith("/sources"))
      return Response.json([
        { id: "a", file_name: "Not.pdf", status: "ready" },
        { id: "b", file_name: "Bekle.pdf", status: "processing" },
      ]);
    const reply = await respond(req);
    return reply instanceof Response ? reply : Response.json(reply);
  });
  render(
    <MemoryRouter initialEntries={["/ogrenci/" + path]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  return fetch;
}
test("summary creation uses ready sources and polls to completion", async () => {
  let body;
  mount("ozetler", async (r) => {
    if (r.method === "POST") {
      body = await r.json();
      return { ...item, job: { id: "j", status: "waiting" } };
    }
    if (r.url.endsWith("/jobs/j")) return item.job;
    return [];
  });
  const send = await screen.findByRole("button", { name: "Özet oluştur" });
  expect((send as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole("checkbox", { name: /Bekle/ })).toBeNull();
  await userEvent.click(screen.getByLabelText("Not.pdf"));
  await userEvent.click(send);
  await screen.findByText("Sırada");
  expect(body).toEqual({ source_ids: ["a"], style: "detailed" });
  await screen.findByText("PDF indir", {}, { timeout: 5000 });
});
test("retry targets the failed job", async () => {
  let retry = "";
  mount("ozetler", (r) => {
    if (r.method === "POST") {
      retry = r.url;
      return { id: "j", status: "waiting" };
    }
    return [
      {
        ...item,
        job: { id: "j", status: "failed", error_message: "PDF hatası" },
      },
    ];
  });
  await screen.findByText("PDF hatası");
  await userEvent.click(screen.getByText("Yeniden dene"));
  await screen.findByText("Sırada");
  expect(retry).toMatch(/jobs\/j\/retry$/);
});
test("submit once with blanks, display topic scores and open a passage", async () => {
  let body;
  mount("sinavlar", async (r) => {
    if (r.url.endsWith("/submission")) {
      body = await r.json();
      return result;
    }
    if (r.url.endsWith("/passages/p"))
      return { id: "p", source_id: "a", text: "Örnek pasaj" };
    return r.url.endsWith("/quizzes/i") ? quiz : [quiz];
  });
  await userEvent.click(await screen.findByText("Sınavı çöz"));
  await userEvent.click(await screen.findByLabelText("A0"));
  await userEvent.click(screen.getByText("Sınavı gönder"));
  // The score is above the questions, so the page moves to it.
  expect(document.activeElement).toBe(await screen.findByRole("heading", { name: /%20/ }));
  expect(body).toEqual({ answers: [{ question_id: "0", option_id: "x" }] });
  expect(screen.getAllByText("Doğru")).toHaveLength(1);
  expect(screen.getAllByText("Yanlış")).toHaveLength(4);
  expect(screen.queryByText("Sınavı gönder")).toBeNull();
  await screen.findByText(/Mol · 1\/5/);
  await userEvent.click(
    screen.getAllByRole("button", { name: /Not.pdf.*4/ })[0],
  );
  await screen.findByText("Örnek pasaj");
});
test("reopening a submitted quiz never shows the submit button", async () => {
  const saved = { ...quiz, submitted: true, result, score: 20 };
  mount("sinavlar", (r) => (r.url.endsWith("/quizzes/i") ? saved : [saved]));
  await userEvent.click(await screen.findByText("Sonucu gör"));
  await screen.findByText(/Mol · 1\/5/);
  expect(screen.queryByText("Sınavı gönder")).toBeNull();
});

test("a lost submission response reopens the saved attempt without another POST", async () => {
  let count = 0;
  mount("sinavlar", (r) => {
    if (r.url.endsWith("/submission")) {
      count++;
      throw new Error("offline");
    }
    if (r.url.endsWith("/quizzes/i"))
      return count ? { ...quiz, submitted: true, result } : quiz;
    return [quiz];
  });
  await userEvent.click(await screen.findByText("Sınavı çöz"));
  await userEvent.click(await screen.findByText("Sınavı gönder"));
  await userEvent.click(await screen.findByText("Sınavı yeniden aç"));
  await screen.findByText(/Mol · 1\/5/);
  expect(count).toBe(1);
  expect(screen.queryByText("Sınavı gönder")).toBeNull();
});

test("history keeps a heading when all summary sources have been deleted", async () => {
  mount("ozetler", () => [{ ...item, source_ids: [] }]);
  await screen.findByRole("heading", { level: 3, name: "Silinmiş kaynak" });
});

test("a saved result keeps its score and remaining citations after deletion", async () => {
  const saved = {
    ...quiz,
    submitted: true,
    score: 20,
    result: {
      ...result,
      questions: result.questions.map((q, index) =>
        index ? q : { ...q, citation: null },
      ),
    },
  };
  mount("sinavlar", (r) => (r.url.endsWith("/quizzes/i") ? saved : [saved]));
  await userEvent.click(await screen.findByText("Sonucu gör"));
  await screen.findByText(/Mol · 1\/5/);
  screen.getByText("Silinmiş kaynak");
  expect(screen.getAllByRole("button", { name: /Not.pdf.*4/ })).toHaveLength(4);
  expect(screen.queryByText("Sınavı gönder")).toBeNull();
});

test("a scoped summary sends the chosen topics, style and prompt", async () => {
  let body: unknown;
  mount("ozetler", async (r) => {
    if (r.url.endsWith("/courses/c"))
      return { units: [{ topics: [{ id: "t", name: "Mol" }] }] };
    if (r.method === "POST") {
      body = await r.json();
      return item;
    }
    return [];
  });
  await userEvent.click(await screen.findByLabelText("Not.pdf"));
  await userEvent.click(await screen.findByRole("button", { name: "Mol" }));
  await userEvent.click(screen.getByRole("button", { name: "Hızlı tekrar" }));
  await userEvent.type(
    screen.getByRole("textbox", { name: /Ek yönerge/ }),
    "Örnek ver",
  );
  await userEvent.click(screen.getByRole("button", { name: "Özet oluştur" }));
  await waitFor(() =>
    expect(body).toEqual({
      source_ids: ["a"],
      style: "quick_review",
      topic_ids: ["t"],
      custom_prompt: "Örnek ver",
    }),
  );
});

test("assigned quizzes come first and count only outstanding assignments", async () => {
  mount("sinavlar", () => [
    { ...quiz, assignment_id: "a" },
    { ...quiz, id: "j", assignment_id: "b", submitted: true },
    { ...quiz, id: "k" },
  ]);
  const assigned = await screen.findByRole("button", {
    name: /Öğretmenimin atadığı sınavlar.*1/,
  });
  expect(assigned.getAttribute("aria-pressed")).toBe("true");
  expect(assigned.parentElement?.firstElementChild).toBe(assigned);
  expect(screen.getAllByText("Sınavı çöz")).toHaveLength(1);
  await userEvent.click(screen.getByText("Kendi pratik sınavlarım"));
  expect(screen.queryByText("Sonucu gör")).toBeNull();
});

test("polls once right after a resume and then every 2 seconds", async () => {
  let polls = 0;
  const running = { ...item, job: { id: "j", status: "running" } };
  mount("ozetler", (r) => {
    const { pathname } = new URL(r.url);
    if (pathname.endsWith("/courses")) return [{ id: "c", name: "Kimya", units: [] }];
    if (pathname.endsWith("/sources")) return [];
    if (pathname.endsWith("/summaries")) return [running];
    if (pathname.endsWith("/quizzes")) return [];
    if (pathname.endsWith("/jobs/j")) {
      polls += 1;
      return running.job;
    }
    return [];
  });
  await waitFor(() => expect(polls).toBe(1), { timeout: 4000 });
  window.dispatchEvent(new Event("chiron:resume"));
  await new Promise((done) => setTimeout(done, 3000));
  expect(polls).toBe(3);
}, 10000);
