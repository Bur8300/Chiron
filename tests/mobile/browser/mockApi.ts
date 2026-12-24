import type { Page, Route } from "@playwright/test";
import type { components } from "../../../frontend/src/api/generated/schema";

type Schema = components["schemas"];
type Json = <T>(body: T, status?: number) => Promise<void>;

// Synthetic data only (NFR-05). The types come from contracts/openapi.yaml,
// so `npm run typecheck:tests` fails when a mock does not match the contract.
const now = "2026-12-18T10:00:00Z";
const chemistry: Schema["Subject"] = { id: "chemistry", name: "Kimya" };
const mathematics: Schema["Subject"] = { id: "mathematics", name: "Matematik" };
const bonds: Schema["Topic"] = { id: "bonds", name: "Kimyasal bağlar" };
const mole: Schema["Topic"] = { id: "mole", name: "Mol kavramı" };
const equations: Schema["Topic"] = { id: "equations", name: "Denklemler" };

const courses: Schema["Course"][] = [
  {
    id: "math-10",
    name: "Matematik 10",
    subject: mathematics,
    class_name: "10-A",
    units: [{ id: "unit-m", name: "Cebir", topics: [equations] }],
  },
  {
    id: "chem-10",
    name: "Kimya 10",
    subject: chemistry,
    class_name: "10-A",
    units: [{ id: "unit-c", name: "Maddenin yapısı", topics: [bonds, mole] }],
  },
];

// A long name without spaces is the hardest case for a narrow screen.
export const bookName = "KimyaDersNotlariVeCozumluSorular".repeat(2) + ".pdf";
export const uploadName = "Yeni notlar.pdf";
export const passageText = "Bir mol, 6,02 × 10²³ tanecik içerir.";
const book: Schema["Source"] = {
  id: "book",
  course_id: "chem-10",
  file_name: bookName,
  format: "pdf",
  size_bytes: 2_400_000,
  status: "ready",
  created_at: now,
};
const citation: Schema["Citation"] = {
  marker: 1,
  passage_id: "passage",
  source_id: book.id,
  source_file_name: book.file_name,
  location: { page: 4 },
};

const elif: Schema["StudentRef"] = {
  id: "elif",
  full_name: "Elif Aksoy",
  class_name: "10-A",
};
const deniz: Schema["StudentRef"] = {
  id: "deniz",
  full_name: "Deniz Çelik",
  class_name: "10-B",
};

const users: Record<Schema["Role"], Schema["User"]> = {
  student: {
    id: "student",
    portal_id: "OGR-1001",
    full_name: "Örnek Öğrenci",
    role: "student",
  },
  teacher: {
    id: "teacher",
    portal_id: "OGT-2001",
    full_name: "Örnek Öğretmen",
    role: "teacher",
    subject: chemistry,
  },
  administrator: {
    id: "administrator",
    portal_id: "YON-3001",
    full_name: "Örnek Yönetici",
    role: "administrator",
  },
};

const plan: Schema["StudyPlan"] = {
  week_start: "2026-12-14",
  status: "ready",
  grades_read_at: now,
  created_at: now,
  items: [
    {
      topic: bonds,
      course_id: "chem-10",
      reason: "below_threshold",
      success_rate: 45,
      class_average: null,
      hours: 2,
      steps: [
        { kind: "review_topic", text: "Bağ türlerini karşılaştır." },
        { kind: "practice_questions", text: "Bağ sorularını çöz." },
      ],
    },
  ],
};

const questions: Schema["QuizQuestion"][] = [1, 2, 3, 4, 5].map((n) => ({
  id: "q" + n,
  text: `${n}. soru: Bir mol maddenin tanecik sayısı hangi sabitle ifade edilir?`,
  topic: mole,
  options: [
    { id: `q${n}-a`, text: "Avogadro sabiti" },
    { id: `q${n}-b`, text: "Planck sabiti" },
  ],
}));

function job(
  type: "summary" | "quiz",
  status: Schema["JobStatus"],
): Schema["Job"] {
  return {
    id: type + "-job",
    type,
    status,
    created_at: now,
    updated_at: now,
  };
}

// The first option of each question is the correct one.
function grade({ answers }: Schema["QuizSubmission"]): Schema["QuizResult"] {
  const graded = questions.map((q) => {
    const selected = answers.find((a) => a.question_id === q.id)?.option_id;
    return {
      question_id: q.id,
      selected_option_id: selected ?? null,
      correct_option_id: q.options[0].id,
      is_correct: selected === q.options[0].id,
      citation,
    };
  });
  const correct = graded.filter((q) => q.is_correct).length;
  return {
    score: (correct / questions.length) * 100,
    questions: graded,
    topic_scores: [{ topic: mole, correct, total: questions.length }],
  };
}

/** A small backend with state, for one test. */
export class MockApi {
  /** The signed-in user. `null` means no valid session. */
  user: Schema["User"] | null = null;
  /** `true` cuts the connection: each request fails without a response. */
  offline = false;
  /** `true` saves the next upload and then loses the connection. */
  loseUploadResponse = false;
  /** The content type of each upload that reached the API. */
  readonly uploads: string[] = [];
  readonly submissions: Schema["QuizSubmission"][] = [];
  readonly savedTeachers: string[] = [];
  /** Calls that have no mock for the role. */
  readonly unexpected: string[] = [];

  private sources = [book];
  private summaries: Schema["Summary"][] = [];
  private quizzes: Schema["Quiz"][] = [];
  private answers: Schema["QuestionAnswer"][] = [];
  private elifTeacher = "murat";

  async install(page: Page) {
    await page.route("**/api/v1/**", (route) => this.handle(route));
  }

  signIn(role: Schema["Role"]) {
    this.user = users[role];
  }

  private async handle(route: Route) {
    if (this.offline) return route.abort("internetdisconnected");
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1", "");
    const call = `${request.method()} ${path}`;
    const json: Json = (body, status = 200) =>
      route.fulfill({ status, json: body });
    const problem = (status: number, code: string) =>
      json<Schema["Problem"]>(
        { type: "about:blank", title: code, status, code },
        status,
      );
    const tokens = () =>
      json<Schema["TokenPair"]>({
        access_token: "mock",
        token_type: "bearer",
        expires_in: 900,
      });

    if (call === "POST /auth/login") {
      const { portal_id } = request.postDataJSON() as Schema["LoginRequest"];
      this.user =
        Object.values(users).find((u) => u.portal_id === portal_id) ?? null;
      return this.user ? tokens() : problem(401, "login_failed");
    }
    if (call === "POST /auth/logout") {
      this.user = null;
      return route.fulfill({ status: 204 });
    }
    if (!this.user) return problem(401, "unauthorized");
    if (call === "POST /auth/refresh") return tokens();
    if (call === "GET /me") return json(this.user);

    const { role } = this.user;
    const reply =
      role === "student"
        ? this.student(route, call, json)
        : this.staff(route, call, json, role);
    if (reply) return reply;
    this.unexpected.push(`${role}: ${call}`);
    return problem(404, "not_found");
  }

  private student(route: Route, call: string, json: Json) {
    const request = route.request();
    const courseId = /\/courses\/([^/]+)/.exec(call)?.[1] ?? "";
    const created = { course_id: courseId, created_at: now };

    switch (call.replace(`/courses/${courseId}`, "/courses/:id")) {
      case "GET /courses":
        return json<Schema["CourseSummary"][]>(courses);
      case "GET /courses/:id":
        return json(courses.find((c) => c.id === courseId));
      case "GET /courses/:id/sources":
        return json(this.sources.filter((s) => s.course_id === courseId));
      case "POST /courses/:id/sources": {
        this.uploads.push(request.headers()["content-type"] ?? "");
        const source: Schema["Source"] = {
          ...book,
          ...created,
          id: "upload",
          file_name: uploadName,
          status: "processing",
        };
        this.sources = [source, ...this.sources];
        if (!this.loseUploadResponse) return json(source, 202);
        this.offline = true;
        return route.abort("connectionreset");
      }
      case "GET /sources/book/file":
        return route.fulfill({ contentType: "application/pdf", body: "%PDF-1.7" });
      case "GET /sources/upload":
        this.sources = this.sources.map((s) => ({ ...s, status: "ready" }));
        return json(this.sources.find((s) => s.id === "upload"));
      case "GET /me/token-usage":
        return json({ used_tokens: 20, limit_tokens: 100, resets_at: now });
      case "GET /courses/:id/conversations":
        return json([]);
      case "GET /courses/:id/questions":
        return json<Schema["QuestionPage"]>({
          items: this.answers,
          next_cursor: null,
        });
      case "POST /courses/:id/questions": {
        const body = request.postDataJSON() as Schema["QuestionRequest"];
        const answer: Schema["QuestionAnswer"] = {
          ...body,
          id: `answer-${this.answers.length + 1}`,
          conversation_id: "conversation",
          has_answer: true,
          answer: "Mol, madde miktarının birimidir [1].",
          citations: [citation],
          // The page sorts the answers by time.
          created_at: new Date(
            Date.parse(now) + this.answers.length * 60_000,
          ).toISOString(),
        };
        this.answers = [...this.answers, answer];
        return route.fulfill({
          contentType: "text/event-stream",
          body:
            `event: answer.delta\ndata: ${JSON.stringify({ text: answer.answer })}\n\n` +
            `event: answer.done\ndata: ${JSON.stringify(answer)}\n\n`,
        });
      }
      case "GET /passages/passage":
        return json<Schema["Passage"]>({
          id: "passage",
          source_id: book.id,
          text: passageText,
          location: citation.location,
        });
      case "GET /courses/:id/summaries":
        return json(this.summaries);
      case "POST /courses/:id/summaries": {
        const body = request.postDataJSON() as Schema["SourceSelection"];
        const summary: Schema["Summary"] = {
          ...created,
          ...body,
          id: "summary",
          job: job("summary", "waiting"),
        };
        this.summaries = [summary];
        return json(summary, 202);
      }
      case "GET /jobs/summary-job":
        return json(job("summary", "done"));
      case "GET /summaries/summary/pdf":
        return route.fulfill({
          contentType: "application/pdf",
          body: "%PDF-1.7",
        });
      case "GET /courses/:id/quizzes":
        return json<Schema["QuizSummary"][]>(this.quizzes);
      case "POST /courses/:id/quizzes": {
        const body = request.postDataJSON() as Schema["SourceSelection"];
        const quiz: Schema["Quiz"] = {
          ...created,
          ...body,
          id: "quiz",
          job: job("quiz", "waiting"),
          submitted: false,
          questions: [],
        };
        this.quizzes = [quiz];
        return json(quiz, 202);
      }
      case "GET /jobs/quiz-job":
        this.quizzes = this.quizzes.map((quiz) => ({
          ...quiz,
          job: job("quiz", "done"),
          questions,
        }));
        return json(job("quiz", "done"));
      case "GET /quizzes/quiz":
        return json(this.quizzes[0]);
      case "POST /quizzes/quiz/submission": {
        const body = request.postDataJSON() as Schema["QuizSubmission"];
        this.submissions.push(body);
        return json(grade(body));
      }
      case "GET /study-plans/current":
        return json(plan);
      case "GET /study-plans":
        return json<Schema["StudyPlanPage"]>({
          items: [plan],
          next_cursor: null,
        });
      case "GET /me/study-preferences":
        return json<Schema["StudyPreferences"]>({ weekly_hour_cap: 10 });
      case "PUT /me/study-preferences": {
        const body = request.postDataJSON() as Schema["StudyPreferencesRequest"];
        return json<Schema["StudyPreferences"]>({
          weekly_hour_cap: body.weekly_hour_cap,
        });
      }
    }
    if (call.startsWith("PATCH /study-plans/steps/")) {
      const stepId = call.split("/").pop() ?? "step";
      const body = request.postDataJSON() as Schema["UpdateStudyStepRequest"];
      return json<Schema["StudyStep"]>({
        id: stepId,
        kind: "review_topic",
        text: "İyonik bağları tekrar et.",
        completed_at: body.completed ? now : null,
      });
    }
  }

  private staff(
    route: Route,
    call: string,
    json: Json,
    role: "teacher" | "administrator",
  ) {
    const administrator = role === "administrator";
    const rows: Schema["StudentPerformance"][] = [
      {
        student: elif,
        topics: [
          { topic: bonds, subject: chemistry, success_rate: 45 },
          // A teacher gets only the topics of their subject.
          ...(administrator
            ? [{ topic: equations, subject: mathematics, success_rate: 81 }]
            : []),
        ],
      },
      {
        student: deniz,
        topics: [{ topic: mole, subject: chemistry, success_rate: 92 }],
      },
    ];
    switch (call) {
      case "GET /dashboard/students":
        return json(rows);
      case "GET /dashboard/students/elif":
        return json(rows[0]);
      case "GET /teacher/courses":
        return json<Schema["TeacherCourse"][]>([
          {
            id: "kimya-10",
            name: "Kimya 10",
            subject: chemistry,
            classes: [{ id: "10-a", name: "10-A" }],
          },
        ]);
      case "GET /teacher/quiz-assignments":
        return json<Schema["QuizAssignmentSummary"][]>([]);
    }
    if (!administrator) return;
    switch (call) {
      case "GET /admin/assignments":
        return json<Schema["AssignmentTree"]>({
          administrators: [
            { id: "administrator", full_name: "Örnek Yönetici" },
          ],
          teachers: [
            { id: "murat", full_name: "Murat Ercan" },
            { id: "ayse", full_name: "Ayşe Tunç" },
          ].map((teacher) => ({
            ...teacher,
            subject: chemistry,
            students: teacher.id === this.elifTeacher ? [elif] : [],
          })),
          unassigned_students: [],
        });
      case "PUT /admin/students/elif/teacher":
        this.elifTeacher = (
          route.request().postDataJSON() as { teacher_id: string }
        ).teacher_id;
        this.savedTeachers.push(this.elifTeacher);
        return route.fulfill({ status: 204 });
    }
  }
}
