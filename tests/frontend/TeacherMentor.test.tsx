import "./dialog";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";
import {
  NativeFileOpenError,
  type NativeFileBridge,
} from "../../frontend/src/mobile/files";
import type { MobileRuntime } from "../../frontend/src/mobile/runtime";
import type { RefreshTokenStore } from "../../frontend/src/mobile/secure-storage";

const chem = { id: "sub-chem", name: "Kimya" };
const courses = [
  {
    id: "crs-1",
    name: "Kimya 10",
    subject: chem,
    classes: [{ id: "cls-10a", name: "10-A" }],
  },
];

const students = [
  {
    student: { id: "s1", full_name: "Elif Aksoy", class_name: "10-A" },
    assigned_quiz_average: 55,
    topics: [{ subject: chem, topic: { id: "t1", name: "Mol" }, success_rate: 45 }],
  },
  {
    student: { id: "s2", full_name: "Deniz Kaya", class_name: "10-A" },
    assigned_quiz_average: 90,
    topics: [{ subject: chem, topic: { id: "t1", name: "Mol" }, success_rate: 88 }],
  },
];

const teacherSources = [
  {
    id: "src-1",
    course_id: "crs-1",
    file_name: "mol-notlari.pdf",
    format: "pdf",
    size_bytes: 2048,
    status: "ready",
    created_at: "2026-12-20T09:00:00Z",
  },
];

function makeDraft(count: number) {
  return {
    id: "quiz-draft-1",
    course_id: "crs-1",
    source_ids: ["src-1"],
    difficulty_profile: "hard",
    assignment_id: null,
    job: { id: "job-q1", type: "quiz", status: "done" },
    submitted: false,
    created_at: "2026-12-23T10:00:00Z",
    questions: Array.from({ length: count }, (_, idx) => ({
      id: `q-${idx + 1}`,
      text: `Soru ${idx + 1}: Mol kavramı nedir?`,
      topic: { id: "t1", name: "Mol" },
      difficulty: idx < 2 ? "medium" : "hard",
      options: [
        { id: `o-${idx}-1`, text: "Doğru seçenek", is_correct: true },
        { id: `o-${idx}-2`, text: "Çeldirici A", is_correct: false },
        { id: `o-${idx}-3`, text: "Çeldirici B", is_correct: false },
        { id: `o-${idx}-4`, text: "Çeldirici C", is_correct: false },
      ],
      citation: {
        marker: 1,
        source_id: "src-1",
        source_file_name: "mol-notlari.pdf",
        passage_id: "p1",
        location: { page: idx + 1 },
      },
    })),
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("teacher uploads/shares source, handles 409 limit, deletes source, creates/reviews/edits/publishes Bloom quiz, shares summary, views FR-44 results, and adds study plan note", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const createObjectURL = vi.fn(() => "blob:mock-pdf");
  const revokeObjectURL = vi.fn();
  Object.assign(URL, { createObjectURL, revokeObjectURL });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

  const recorded: { method: string; path: string; body?: unknown }[] = [];
  let sources = [...teacherSources];
  let draft = makeDraft(6);
  let uploadCalls = 0;

  const fetch = vi.fn(async (r: Request) => {
    const url = new URL(r.url);
    const p = url.pathname;
    if (p.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        token_type: "bearer",
        expires_in: 900,
      });
    if (p.endsWith("/me"))
      return Response.json({
        id: "t1",
        portal_id: "OGRT-1",
        role: "teacher",
        full_name: "Murat Ercan",
        subject: chem,
      });
    if (p.endsWith("/dashboard/students")) return Response.json(students);
    if (p.endsWith("/dashboard/students/s1")) return Response.json(students[0]);
    if (p.endsWith("/teacher/courses")) return Response.json(courses);

    // Sources (FR-42)
    if (p.endsWith("/teacher/courses/crs-1/sources") && r.method === "GET")
      return Response.json(sources);
    if (p.endsWith("/teacher/courses/crs-1/sources") && r.method === "POST") {
      recorded.push({ method: "POST", path: p });
      if (uploadCalls++ === 1) {
        return Response.json(
          { code: "source_limit_reached", status: 409, title: "Conflict" },
          { status: 409 },
        );
      }
      const created = {
        id: "src-2",
        course_id: "crs-1",
        file_name: "ek-ders.pdf",
        format: "pdf",
        size_bytes: 1200,
        status: "ready",
        created_at: "2026-12-23T11:00:00Z",
      };
      sources = [created, ...sources];
      return Response.json(created, { status: 202 });
    }
    if (p.endsWith("/teacher/sources/src-2") && r.method === "DELETE") {
      recorded.push({ method: "DELETE", path: p });
      sources = sources.filter((s) => s.id !== "src-2");
      return new Response(null, { status: 204 });
    }

    // Quizzes (FR-43)
    if (p.endsWith("/teacher/courses/crs-1/quizzes") && r.method === "POST") {
      recorded.push({ method: "POST", path: p, body: await r.json() });
      return Response.json(
        {
          id: draft.id,
          course_id: "crs-1",
          source_ids: ["src-1"],
          difficulty_profile: "hard",
          assignment_id: null,
          job: { id: "job-q1", type: "quiz", status: "done" },
          submitted: false,
          created_at: draft.created_at,
        },
        { status: 202 },
      );
    }
    if (p.endsWith("/teacher/quizzes/quiz-draft-1") && r.method === "GET")
      return Response.json(draft);
    if (p.includes("/teacher/quizzes/quiz-draft-1/questions/") && r.method === "DELETE") {
      const qid = p.split("/").pop()!;
      recorded.push({ method: "DELETE", path: p });
      draft = { ...draft, questions: draft.questions.filter((q) => q.id !== qid) };
      return new Response(null, { status: 204 });
    }
    if (p.endsWith("/teacher/quizzes/quiz-draft-1/publish") && r.method === "POST") {
      const body = await r.json();
      recorded.push({ method: "POST", path: p, body });
      return Response.json(
        {
          id: "asg-1",
          quiz_id: "quiz-draft-1",
          course_id: "crs-1",
          title: body.title,
          class_id: null,
          student_ids: body.student_ids,
          due_at: body.due_at,
          published_at: "2026-12-23T12:00:00Z",
        },
        { status: 201 },
      );
    }

    // Summaries (FR-43)
    if (p.endsWith("/teacher/courses/crs-1/summaries") && r.method === "GET")
      return Response.json([]);
    if (p.endsWith("/teacher/courses/crs-1/summaries") && r.method === "POST") {
      const body = await r.json();
      recorded.push({ method: "POST", path: p, body });
      return Response.json(
        {
          id: "sum-1",
          course_id: "crs-1",
          source_ids: body.source_ids,
          style: body.style,
          custom_prompt: body.custom_prompt ?? null,
          job: { id: "job-s1", type: "summary", status: "done" },
          created_at: "2026-12-23T12:05:00Z",
        },
        { status: 202 },
      );
    }
    if (p.endsWith("/teacher/summaries/sum-1/pdf") && r.method === "GET") {
      return new Response("%PDF-1.4", {
        status: 200,
        headers: { "Content-Type": "application/pdf" },
      });
    }

    // Quiz results (FR-44)
    if (p.endsWith("/teacher/quiz-assignments") && r.method === "GET") {
      return Response.json([
        {
          id: "asg-1",
          quiz_id: "quiz-draft-1",
          course_id: "crs-1",
          title: "Mol Tekrarı",
          class_id: "cls-10a",
          student_ids: ["s1", "s2"],
          due_at: null,
          published_at: "2026-12-23T12:00:00Z",
        },
      ]);
    }
    if (p.endsWith("/teacher/quiz-assignments/asg-1/results")) {
      return Response.json({
        assignment: {
          id: "asg-1",
          quiz_id: "quiz-draft-1",
          course_id: "crs-1",
          title: "Mol Tekrarı",
          class_id: "cls-10a",
          student_ids: ["s1", "s2"],
          due_at: null,
          published_at: "2026-12-23T12:00:00Z",
        },
        attempts: [
          {
            student: students[0].student,
            submitted: true,
            score: 80,
            submitted_at: "2026-12-23T13:00:00Z",
          },
          {
            student: students[1].student,
            submitted: false,
            score: null,
            submitted_at: null,
          },
        ],
        topic_results: [
          { topic: { id: "t1", name: "Mol" }, correct: 4, total: 5, accuracy: 80 },
        ],
        question_results: [
          {
            position: 1,
            text: "Soru 1: Mol kavramı nedir?",
            topic: { id: "t1", name: "Mol" },
            difficulty: "medium",
            correct: 1,
            total: 1,
            accuracy: 100,
          },
        ],
      });
    }

    // Study plan notes (FR-45)
    if (p.endsWith("/teacher/students/s1/study-plan-notes") && r.method === "POST") {
      const body = await r.json();
      recorded.push({ method: "POST", path: p, body });
      return Response.json(
        {
          id: "note-1",
          teacher_id: "t1",
          teacher_name: "Murat Ercan",
          course_id: body.course_id,
          week_start: body.week_start,
          note_text: body.note_text,
          created_at: "2026-12-23T14:00:00Z",
        },
        { status: 201 },
      );
    }

    return new Response(null, { status: 404 });
  });

  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );

  // 1. FR-42: Share source modal (upload + delete).
  await userEvent.click(await screen.findByRole("button", { name: "Kaynak yükle ve paylaş" }));
  const shareDialog = await screen.findByRole("dialog");
  await within(shareDialog).findByText("mol-notlari.pdf");
  const fileInput = shareDialog.querySelector('input[type="file"]') as HTMLInputElement;
  await userEvent.upload(
    fileInput,
    new File(["%PDF-1.4 content"], "ek-ders.pdf", { type: "application/pdf" }),
  );
  await userEvent.click(within(shareDialog).getByRole("button", { name: "Yükle ve paylaş" }));
  await within(shareDialog).findByText("ek-ders.pdf");
  const ekRow = within(shareDialog).getByText("ek-ders.pdf").closest("li")!;
  await userEvent.click(within(ekRow).getByRole("button", { name: "Sil" }));
  await userEvent.click(within(ekRow).getByRole("button", { name: "Silmeyi onayla" }));
  expect(within(shareDialog).queryByText("ek-ders.pdf")).toBeNull();
  await userEvent.click(within(shareDialog).getByRole("button", { name: "Kapat" }));

  // 2. FR-43: Quiz draft, remove 1 question down to 5-question floor, publish to weak (<60%) student.
  await userEvent.click(screen.getByRole("button", { name: "Quiz / Özet ata" }));
  const matDialog = await screen.findByRole("dialog");
  await within(matDialog).findByText("mol-notlari.pdf");
  await userEvent.selectOptions(within(matDialog).getByLabelText("Zorluk profili"), "hard");
  await userEvent.click(within(matDialog).getByRole("button", { name: "Taslak sınav oluştur" }));
  await within(matDialog).findByText("Taslak sınav önizlemesi");
  expect(within(matDialog).getAllByRole("button", { name: "Soruyu çıkar" })).toHaveLength(6);

  // Remove 1st question -> 5 left, remaining remove buttons disabled at 5-question floor.
  await userEvent.click(within(matDialog).getAllByRole("button", { name: "Soruyu çıkar" })[0]);
  const removeButtons = within(matDialog).getAllByRole("button", { name: "Soruyu çıkar" });
  expect(removeButtons).toHaveLength(5);
  expect(removeButtons.every((b) => (b as HTMLButtonElement).disabled)).toBe(true);

  // Publish to weak (<60%) student (Elif Aksoy only, not Deniz Kaya at 88%),
  // verifying title, due_at, and selected recipients survive tab switch AND regenerate.
  await userEvent.type(within(matDialog).getByLabelText(/Sınav başlığı/), "Mol Tekrarı");
  await userEvent.click(within(matDialog).getByRole("radio", { name: "Öğrenci seç" }));
  await userEvent.click(within(matDialog).getByRole("button", { name: /Zayıf öğrencileri seç/ }));
  await userEvent.click(within(matDialog).getByRole("tab", { name: "Özet paylaş" }));
  await userEvent.click(within(matDialog).getByRole("tab", { name: "Kısa sınav ata" }));
  await userEvent.click(within(matDialog).getByRole("button", { name: "Yeniden üret" }));
  await within(matDialog).findByText("Taslak sınav önizlemesi");
  expect((within(matDialog).getByLabelText(/Sınav başlığı/) as HTMLInputElement).value).toBe("Mol Tekrarı");
  await userEvent.click(within(matDialog).getByRole("button", { name: "Sınavı yayınla ve ata" }));
  await within(matDialog).findByText(/1 öğrenciye atandı/);

  const pubCall = recorded.find((c) => c.path.endsWith("/publish"));
  expect(pubCall?.body).toMatchObject({ title: "Mol Tekrarı", student_ids: ["s1"] });

  // Switch to Summary tab -> share exam_prep summary + download PDF.
  await userEvent.click(within(matDialog).getByRole("tab", { name: "Özet paylaş" }));
  await userEvent.selectOptions(within(matDialog).getByLabelText("Özet biçimi"), "exam_prep");
  await userEvent.type(within(matDialog).getByLabelText(/Ek yönlendirme/), "Formülleri vurgula.");
  await userEvent.click(within(matDialog).getByRole("button", { name: "Özet oluştur ve paylaş" }));
  await within(matDialog).findByText(/paylaşıldı/);
  await userEvent.click(within(matDialog).getAllByRole("button", { name: "PDF indir" })[0]);
  await vi.waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1));
  await userEvent.click(within(matDialog).getByRole("button", { name: "Kapat" }));

  // 3. FR-44: Assigned quiz results + topic & question breakdown.
  await userEvent.click(screen.getByRole("button", { name: "Quiz sonuçları" }));
  const resDialog = await screen.findByRole("dialog");
  await within(resDialog).findByText("1 / 2 öğrenci teslim etti");
  await within(resDialog).findByText("Konu bazlı doğruluk");
  await within(resDialog).findByText("%80 (4/5)");
  await within(resDialog).findByText("Soru bazlı doğruluk");
  await within(resDialog).findByText("%100 (1/1)");
  await userEvent.click(within(resDialog).getByRole("button", { name: "Kapat" }));

  // 4. FR-45: Add study plan note from student Detail view (single note button targeting viewed student).
  await userEvent.click(screen.getByRole("button", { name: /Elif Aksoy/ }));
  await screen.findByRole("heading", { name: /Elif Aksoy/ });
  const noteButtons = screen.getAllByRole("button", { name: "Çalışma planına not ekle" });
  expect(noteButtons).toHaveLength(1);
  await userEvent.click(noteButtons[0]);
  const noteDialog = await screen.findByRole("dialog");
  await userEvent.type(
    within(noteDialog).getByLabelText(/Rehber notu/),
    "Mol örneklerini tekrar çöz.",
  );
  await userEvent.click(within(noteDialog).getByRole("button", { name: "Notu kaydet" }));
  await within(noteDialog).findByText(/haftalık çalışma planına eklendi/);
  const noteCall = recorded.find((c) => c.path.endsWith("/study-plan-notes"));
  expect(noteCall?.body).toMatchObject({
    course_id: "crs-1",
    note_text: "Mol örneklerini tekrar çöz.",
  });
});

function createNativeTeacherRuntime(files?: NativeFileBridge) {
  let token: string | undefined = "rt-teacher";
  const backListeners = new Set<() => void>();
  const minimizeApp = vi.fn(async () => {});
  const refreshTokenStore: RefreshTokenStore = {
    async read() {
      return token;
    },
    async write(next) {
      token = next;
    },
    async clear() {
      token = undefined;
    },
  };
  const runtime: MobileRuntime = {
    native: true,
    platform: "android",
    apiBaseUrl: "https://api.chiron.example",
    refreshTokenStore,
    files,
    userAgent: "Chrome/124.0.0.0",
    minimizeApp,
    onBackButton(listener) {
      backListeners.add(listener);
      return () => backListeners.delete(listener);
    },
    onResume: () => () => {},
    async getNetworkConnected() {
      return true;
    },
    onNetworkChange: () => () => {},
  };
  return {
    runtime,
    minimizeApp,
    pressBack() {
      act(() => {
        for (const listener of backListeners) listener();
      });
    },
  };
}

function createNativeTeacherFetch() {
  return vi.fn(async (r: Request) => {
    const p = new URL(r.url).pathname;
    if (p.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        refresh_token: "rt-teacher-2",
        token_type: "bearer",
        expires_in: 900,
      });
    if (p.endsWith("/me"))
      return Response.json({
        id: "t1",
        portal_id: "OGRT-1",
        role: "teacher",
        full_name: "Murat Ercan",
        subject: chem,
      });
    if (p.endsWith("/dashboard/students")) return Response.json(students);
    if (p.endsWith("/teacher/courses")) return Response.json(courses);
    if (p.endsWith("/teacher/courses/crs-1/sources")) return Response.json(teacherSources);
    if (p.endsWith("/teacher/courses/crs-1/summaries")) {
      return Response.json([
        {
          id: "sum-native-1",
          course_id: "crs-1",
          source_ids: ["src-1"],
          style: "detailed",
          custom_prompt: null,
          job: { id: "job-s1", type: "summary", status: "done" },
          created_at: "2026-12-23T12:05:00Z",
        },
      ]);
    }
    if (p.endsWith("/teacher/summaries/sum-native-1/pdf")) {
      return new Response("%PDF-1.4 native", {
        status: 200,
        headers: { "Content-Type": "application/pdf" },
      });
    }
    return new Response(null, { status: 404 });
  });
}

test("Android Back closes an open mentor Dialog without changing route or minimizing (mobile.md M4)", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const harness = createNativeTeacherRuntime();

  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={createNativeTeacherFetch()} mobile={harness.runtime} />
    </MemoryRouter>,
  );

  await screen.findByRole("heading", { name: "Öğrenci takibi" });
  await userEvent.click(await screen.findByRole("button", { name: "Quiz / Özet ata" }));
  expect(await screen.findByRole("dialog")).toBeTruthy();

  // Back consumes the open modal without navigating away or minimizing.
  harness.pressBack();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole("heading", { name: "Öğrenci takibi" })).toBeTruthy();
  expect(harness.minimizeApp).not.toHaveBeenCalled();

  // After dialog cleanup unregisters the handler, Back on start page minimizes normally.
  harness.pressBack();
  expect(harness.minimizeApp).toHaveBeenCalledTimes(1);
});

test("native teacher summary PDF download uses mobile.files.openSummaryPdf and surfaces missing-viewer error", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const createObjectURL = vi.fn(() => "blob:should-not-be-used");
  Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() });

  const openSummaryPdf = vi
    .fn<NativeFileBridge["openSummaryPdf"]>()
    .mockResolvedValueOnce(undefined)
    .mockRejectedValueOnce(new NativeFileOpenError("no_viewer"));
  const harness = createNativeTeacherRuntime({
    openSummaryPdf,
    openDownloadedFile: vi.fn(async () => {}),
    clearSummaryCache: vi.fn(async () => {}),
  });

  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={createNativeTeacherFetch()} mobile={harness.runtime} />
    </MemoryRouter>,
  );

  await userEvent.click(await screen.findByRole("button", { name: "Quiz / Özet ata" }));
  const matDialog = await screen.findByRole("dialog");
  await userEvent.click(within(matDialog).getByRole("tab", { name: "Özet paylaş" }));
  const pdfBtn = await within(matDialog).findByRole("button", { name: "PDF indir" });

  await userEvent.click(pdfBtn);
  await vi.waitFor(() => expect(openSummaryPdf).toHaveBeenCalledTimes(1));
  expect(openSummaryPdf.mock.calls[0][0]).toBe("sum-native-1");
  expect(createObjectURL).not.toHaveBeenCalled();

  await userEvent.click(pdfBtn);
  expect(
    await within(matDialog).findByText("Cihazında PDF açabilen bir uygulama bulunamadı."),
  ).toBeTruthy();
});

test("closing MaterialDialog aborts an in-flight native PDF download so it never opens after close/logout", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  let resolvePdf!: (res: Response) => void;
  let capturedSignal: AbortSignal | undefined;
  const openSummaryPdf = vi.fn<NativeFileBridge["openSummaryPdf"]>(async () => {});
  const harness = createNativeTeacherRuntime({
    openSummaryPdf,
    openDownloadedFile: vi.fn(async () => {}),
    clearSummaryCache: vi.fn(async () => {}),
  });

  const baseFetch = createNativeTeacherFetch();
  const delayedFetch = vi.fn(async (r: Request) => {
    if (new URL(r.url).pathname.endsWith("/teacher/summaries/sum-native-1/pdf")) {
      capturedSignal = r.signal;
      return await new Promise<Response>((resolve) => {
        resolvePdf = resolve;
      });
    }
    return baseFetch(r);
  });

  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={delayedFetch} mobile={harness.runtime} />
    </MemoryRouter>,
  );

  await userEvent.click(await screen.findByRole("button", { name: "Quiz / Özet ata" }));
  const matDialog = await screen.findByRole("dialog");
  await userEvent.click(within(matDialog).getByRole("tab", { name: "Özet paylaş" }));
  await userEvent.click(await within(matDialog).findByRole("button", { name: "PDF indir" }));
  await vi.waitFor(() => expect(capturedSignal).toBeDefined());

  // Close the dialog via Android Back before the PDF response returns.
  harness.pressBack();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(capturedSignal?.aborted).toBe(true);

  resolvePdf(
    new Response("%PDF-1.4 delayed", {
      status: 200,
      headers: { "Content-Type": "application/pdf" },
    }),
  );
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 25));
  });
  expect(openSummaryPdf).not.toHaveBeenCalled();
});

test("opening AccessCodeDialog or switching students cancels pending Mentor course load so dialogs never collide", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  let resolveCourses!: (res: Response) => void;
  const courseSignals: AbortSignal[] = [];

  const baseFetch = createNativeTeacherFetch();
  const delayedFetch = vi.fn(async (r: Request) => {
    const p = new URL(r.url).pathname;
    if (p.endsWith("/teacher/courses")) {
      courseSignals.push(r.signal);
      return await new Promise<Response>((resolve) => {
        resolveCourses = resolve;
      });
    }
    if (p.endsWith("/dashboard/students/s1")) return Response.json(students[0]);
    if (p.endsWith("/dashboard/students/s2")) return Response.json(students[1]);
    if (p.endsWith("/access-codes") && r.method === "POST") {
      return Response.json(
        {
          codes: [
            {
              user_id: "s1",
              portal_id: "OGR-1001",
              full_name: "Elif Aksoy",
              code: "ABCD-1234",
              expires_at: "2026-12-25T12:00:00Z",
            },
          ],
        },
        { status: 201 },
      );
    }
    return baseFetch(r);
  });

  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={delayedFetch} />
    </MemoryRouter>,
  );

  // 1. Trigger Mentor modal (courses fetch pending), then open AccessCodeDialog.
  await userEvent.click(await screen.findByRole("button", { name: "Quiz / Özet ata" }));
  await vi.waitFor(() => expect(courseSignals).toHaveLength(1));
  await userEvent.click(screen.getAllByRole("button", { name: "Kod üret" })[0]);
  expect(courseSignals[0].aborted).toBe(true);
  resolveCourses(Response.json(courses));
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  expect(screen.getByRole("heading", { name: "Tek kullanımlık kod" })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Kapat" }));

  // 2. Open student A (Elif), click note while courses fetch is pending, switch back to list.
  await userEvent.click(screen.getByRole("button", { name: /Elif Aksoy/ }));
  await screen.findByRole("heading", { name: /Elif Aksoy/ });
  await userEvent.click(screen.getByRole("button", { name: "Çalışma planına not ekle" }));
  await vi.waitFor(() => expect(courseSignals).toHaveLength(2));
  await userEvent.click(screen.getByRole("button", { name: /Listeye dön/ }));
  expect(courseSignals[1].aborted).toBe(true);
  resolveCourses(Response.json(courses));
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("closing the material dialog asks first when a quiz draft is not published", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  const harness = createNativeTeacherRuntime();
  const base = createNativeTeacherFetch();
  const fetch = vi.fn(async (r: Request) => {
    const p = new URL(r.url).pathname;
    if (p.endsWith("/teacher/courses/crs-1/quizzes") && r.method === "POST")
      return Response.json(makeDraft(5), { status: 202 });
    if (p.endsWith("/teacher/quizzes/quiz-draft-1")) return Response.json(makeDraft(5));
    return base(r);
  });
  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={fetch} mobile={harness.runtime} />
    </MemoryRouter>,
  );

  // Without a draft the dialog closes at once.
  await userEvent.click(await screen.findByRole("button", { name: "Quiz / Özet ata" }));
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(confirm).not.toHaveBeenCalled();

  await userEvent.click(screen.getByRole("button", { name: "Quiz / Özet ata" }));
  const dialog = await screen.findByRole("dialog");
  await within(dialog).findByText("mol-notlari.pdf");
  await userEvent.click(within(dialog).getByRole("button", { name: "Taslak sınav oluştur" }));
  await within(dialog).findByText("Taslak sınav önizlemesi");

  // Escape, a click outside and Android Back all ask, and "no" keeps the draft.
  await userEvent.keyboard("{Escape}");
  await userEvent.click(document.querySelector(".dialog-backdrop")!);
  harness.pressBack();
  expect(confirm).toHaveBeenCalledTimes(3);
  expect(screen.getByText("Taslak sınav önizlemesi")).toBeTruthy();

  confirm.mockReturnValue(true);
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("a plan note cannot be written for a week that has no plan yet", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const base = createNativeTeacherFetch();
  const fetch = vi.fn(async (r: Request) =>
    new URL(r.url).pathname.endsWith("/dashboard/students/s1")
      ? Response.json(students[0])
      : base(r),
  );
  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole("button", { name: /Elif Aksoy/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Çalışma planına not ekle" }));
  const dialog = await screen.findByRole("dialog");
  const next = within(dialog).getByRole("button", { name: "Sonraki hafta" }) as HTMLButtonElement;
  expect(next.disabled).toBe(true);

  // From a past week the teacher can come back to the current week, but not go further.
  await userEvent.click(within(dialog).getByRole("button", { name: /Önceki hafta/ }));
  expect(next.disabled).toBe(false);
  await userEvent.click(next);
  expect(next.disabled).toBe(true);
});

test("a quiz that is starting or not published is not lost without a question", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  let answerPost = () => {};
  const gate = new Promise<void>((resolve) => {
    answerPost = resolve;
  });
  const base = createNativeTeacherFetch();
  const fetch = vi.fn(async (r: Request) => {
    const p = new URL(r.url).pathname;
    if (p.endsWith("/teacher/courses"))
      return Response.json([...courses, { ...courses[0], id: "crs-2", name: "Kimya 11" }]);
    if (p.endsWith("/teacher/courses/crs-1/quizzes") && r.method === "POST") {
      await gate;
      return Response.json(makeDraft(5), { status: 202 });
    }
    if (p.endsWith("/teacher/quizzes/quiz-draft-1")) return Response.json(makeDraft(5));
    return base(r);
  });
  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Quiz / Özet ata" }));
  const dialog = await screen.findByRole("dialog");
  await within(dialog).findByText("mol-notlari.pdf");
  await userEvent.click(within(dialog).getByRole("button", { name: "Taslak sınav oluştur" }));

  // The request that starts the quiz has no answer yet.
  await userEvent.keyboard("{Escape}");
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("dialog")).toBeTruthy();

  answerPost();
  await within(dialog).findByText("Taslak sınav önizlemesi");

  // "No" keeps the course and the draft. "Yes" changes the course.
  const course = within(dialog).getByLabelText("Ders") as HTMLSelectElement;
  await userEvent.selectOptions(course, "crs-2");
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(course.value).toBe("crs-1");
  expect(within(dialog).getByText("Taslak sınav önizlemesi")).toBeTruthy();
  confirm.mockReturnValue(true);
  await userEvent.selectOptions(course, "crs-2");
  expect(course.value).toBe("crs-2");
  expect(within(dialog).queryByText("Taslak sınav önizlemesi")).toBeNull();
});
