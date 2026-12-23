import { useEffect, useState } from "react";
import type { components } from "../../api/generated/schema";
import { useAuth } from "../../app/auth-context";
import { Dialog } from "../../components/Dialog";
import { tr } from "../../i18n/tr";

type QuizAssignmentSummary = components["schemas"]["QuizAssignmentSummary"];
type QuizAssignmentResults = components["schemas"]["QuizAssignmentResults"] & {
  topic_results?: {
    topic: components["schemas"]["Topic"];
    correct: number;
    total: number;
    accuracy: number | null;
  }[];
  question_results?: {
    position: number;
    text: string;
    topic: components["schemas"]["Topic"];
    difficulty: components["schemas"]["QuestionDifficulty"] | null;
    correct: number;
    total: number;
    accuracy: number | null;
  }[];
};

const copy = tr.mentor;
const pctFmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 });
const dateFmt = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});

type QuizResultsDialogProps = {
  open: boolean;
  onClose: () => void;
};

export function QuizResultsDialog(props: QuizResultsDialogProps) {
  if (!props.open) return null;
  return <QuizResultsContent {...props} />;
}

function QuizResultsContent({ open, onClose }: QuizResultsDialogProps) {
  const { api } = useAuth();
  const [assignments, setAssignments] = useState<QuizAssignmentSummary[] | null>(
    null,
  );
  const [selectedId, setSelectedId] = useState("");
  const [results, setResults] = useState<QuizAssignmentResults | null>(null);
  const [loadingResults, setLoadingResults] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api.client
      .GET("/api/v1/teacher/quiz-assignments", { signal: controller.signal })
      .then(({ data }) => {
        if (controller.signal.aborted) return;
        if (Array.isArray(data)) {
          setAssignments(data);
          if (data.length > 0) setSelectedId(data[0].id);
        } else {
          setError(copy.loadError);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(copy.loadError);
      });
    return () => controller.abort();
  }, [api]);

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    api.client
      .GET("/api/v1/teacher/quiz-assignments/{assignment_id}/results", {
        params: { path: { assignment_id: selectedId } },
        signal: controller.signal,
      })
      .then(({ data }) => {
        if (controller.signal.aborted) return;
        setLoadingResults(false);
        if (data) setResults(data as QuizAssignmentResults);
        else setError(copy.loadError);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setLoadingResults(false);
          setError(copy.loadError);
        }
      });
    return () => controller.abort();
  }, [api, selectedId]);

  const submittedAttempts =
    results?.attempts.filter((a) => a.submitted && a.score !== null) ?? [];
  const average = submittedAttempts.length
    ? submittedAttempts.reduce((sum, a) => sum + (a.score ?? 0), 0) /
      submittedAttempts.length
    : null;

  return (
    <Dialog
      open={open}
      title={copy.resultsTitle}
      closeLabel={copy.close}
      onClose={onClose}
    >
      {error && (
        <p role="alert" className="mb-3 text-sm font-semibold text-(--error)">
          {error}
        </p>
      )}
      {assignments === null ? (
        <p role="status" className="text-sm text-(--muted)">
          {copy.loading}
        </p>
      ) : !assignments.length ? (
        <p className="text-sm text-(--muted)">{copy.noAssignments}</p>
      ) : (
        <div className="grid min-w-0 max-w-full gap-5">
          <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
            {copy.chooseAssignment}
            <select
              className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
              value={selectedId}
              onChange={(e) => {
                setSelectedId(e.target.value);
                setResults(null);
                setError("");
                setLoadingResults(true);
              }}
            >
              {assignments.map((item) => (
                <option key={item.id} value={item.id}>
                  {(item.title || "Atanan kısa sınav") +
                    " · " +
                    dateFmt.format(new Date(item.published_at))}
                </option>
              ))}
            </select>
          </label>

          {loadingResults || !results ? (
            !error && (
              <p role="status" className="text-sm text-(--muted)">
                {copy.loading}
              </p>
            )
          ) : (
            <>
              <div className="grid min-w-0 max-w-full gap-3 rounded-xl bg-(--canvas) p-4 text-sm sm:grid-cols-3">
                <div className="min-w-0">
                  <span className="block text-xs text-(--muted)">
                    {copy.statusCol}
                  </span>
                  <strong className="font-bold">
                    {copy.submittedCount(
                      submittedAttempts.length,
                      results.attempts.length,
                    )}
                  </strong>
                </div>
                <div className="min-w-0">
                  <span className="block text-xs text-(--muted)">
                    {copy.averageScore}
                  </span>
                  <strong className="font-bold tabular-nums">
                    {average !== null ? `%${pctFmt.format(average)}` : "—"}
                  </strong>
                </div>
                {results.assignment.due_at && (
                  <div className="min-w-0">
                    <span className="block text-xs text-(--muted)">
                      {copy.dueDate}
                    </span>
                    <strong className="font-bold">
                      {dateFmt.format(new Date(results.assignment.due_at))}
                    </strong>
                  </div>
                )}
              </div>

              <div className="min-w-0 max-w-full overflow-x-auto rounded-lg border border-(--border)">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-(--border) bg-(--canvas) text-(--muted)">
                    <tr>
                      <th scope="col" className="p-2.5">
                        {copy.studentCol}
                      </th>
                      <th scope="col" className="p-2.5">
                        {copy.statusCol}
                      </th>
                      <th scope="col" className="p-2.5 text-right">
                        {copy.scoreCol}
                      </th>
                      <th scope="col" className="p-2.5">
                        {copy.submittedAtCol}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-(--border)">
                    {results.attempts.map((attempt) => (
                      <tr key={attempt.student.id}>
                        <td className="p-2.5 font-semibold">
                          {attempt.student.full_name}
                          {attempt.student.class_name && (
                            <span className="block text-xs font-normal text-(--muted)">
                              {attempt.student.class_name}
                            </span>
                          )}
                        </td>
                        <td className="p-2.5">
                          {attempt.submitted ? copy.submitted : copy.pending}
                        </td>
                        <td className="p-2.5 text-right font-bold tabular-nums">
                          {attempt.score !== null
                            ? `%${pctFmt.format(attempt.score)}`
                            : "—"}
                        </td>
                        <td className="p-2.5 text-xs text-(--muted)">
                          {attempt.submitted_at
                            ? dateFmt.format(new Date(attempt.submitted_at))
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {results.topic_results && results.topic_results.length > 0 && (
                <div className="grid min-w-0 max-w-full gap-2">
                  <h3 className="text-sm font-bold">{copy.topicBreakdown}</h3>
                  <ul className="grid min-w-0 max-w-full gap-2 rounded-lg border border-(--border) p-3 text-sm">
                    {results.topic_results.map((item) => (
                      <li
                        key={item.topic.id}
                        className="flex min-w-0 flex-wrap items-center justify-between gap-2"
                      >
                        <span className="min-w-0 break-words font-medium">
                          {item.topic.name}
                        </span>
                        <span className="shrink-0 tabular-nums text-xs font-semibold text-(--primary-dark)">
                          {item.total > 0 && item.accuracy !== null
                            ? `%${pctFmt.format(item.accuracy)} (${item.correct}/${item.total})`
                            : copy.noSubmissionsYet}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {results.question_results &&
                results.question_results.length > 0 && (
                  <div className="grid min-w-0 max-w-full gap-2">
                    <h3 className="text-sm font-bold">
                      {copy.questionBreakdown}
                    </h3>
                    <ol className="min-w-0 max-w-full divide-y divide-(--border) rounded-lg border border-(--border) text-sm">
                      {results.question_results.map((q) => (
                        <li
                          key={q.position}
                          className="grid min-w-0 max-w-full gap-1 p-3 sm:flex sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0 break-words">
                            <span className="font-semibold">
                              {q.position}. {q.text}
                            </span>
                            <span className="block text-xs text-(--muted)">
                              {q.topic.name}
                              {q.difficulty
                                ? ` · ${copy.difficultyBadge[q.difficulty]}`
                                : ""}
                            </span>
                          </div>
                          <span className="shrink-0 tabular-nums text-xs font-bold text-(--primary-dark)">
                            {q.total > 0 && q.accuracy !== null
                              ? `%${pctFmt.format(q.accuracy)} (${q.correct}/${q.total})`
                              : "—"}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
            </>
          )}
        </div>
      )}
    </Dialog>
  );
}
