import { useState } from "react";
import type { components } from "../../api/generated/schema";
import { tr } from "../../i18n/tr";
import { TargetPicker } from "./TargetPicker";
import {
  resolveTarget,
  type CourseClass,
  type StudentRow,
  type TargetValue,
} from "./target";

type TeacherQuizDraft = components["schemas"]["TeacherQuizDraft"];
type QuizAssignmentSummary = components["schemas"]["QuizAssignmentSummary"];

const copy = tr.mentor;
const MIN_QUESTIONS = 5;

const DIFFICULTY_STYLES: Record<string, string> = {
  easy: "bg-[#e8eee2] text-[#173e32]",
  medium: "bg-(--academic-blue-soft) text-(--primary-dark)",
  hard: "bg-(--brand-soft) text-(--brand-accent)",
};

type QuizPreviewProps = {
  draft: TeacherQuizDraft;
  classes: CourseClass[];
  students: StudentRow[];
  title: string;
  dueAtLocal: string;
  target: TargetValue;
  busy: boolean;
  published: QuizAssignmentSummary | null;
  onTitleChange: (value: string) => void;
  onDueAtChange: (value: string) => void;
  onTargetChange: (value: TargetValue) => void;
  onRemoveQuestion: (questionId: string) => void;
  onRegenerate: () => void;
  onPublish: (payload: {
    title: string | null;
    due_at: string | null;
    class_id?: string;
    student_ids?: string[];
  }) => void;
};

export function QuizPreview({
  draft,
  classes,
  students,
  title,
  dueAtLocal,
  target,
  busy,
  published,
  onTitleChange,
  onDueAtChange,
  onTargetChange,
  onRemoveQuestion,
  onRegenerate,
  onPublish,
}: QuizPreviewProps) {
  const [formError, setFormError] = useState("");

  const canRemove = !published && draft.questions.length > MIN_QUESTIONS;

  function handlePublishClick() {
    setFormError("");
    const resolved = resolveTarget(target);
    if (!resolved) {
      setFormError(copy.targetRequired);
      return;
    }
    let dueIso: string | null = null;
    if (dueAtLocal.trim()) {
      const parsed = new Date(dueAtLocal);
      if (Number.isNaN(parsed.getTime())) {
        setFormError(copy.loadError);
        return;
      }
      dueIso = parsed.toISOString();
    }
    onPublish({
      title: title.trim() || null,
      due_at: dueIso,
      ...resolved,
    });
  }

  return (
    <div className="grid min-w-0 max-w-full gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid min-w-0 gap-0.5">
          <h3 className="text-base font-bold">{copy.previewTitle}</h3>
          <p className="text-xs text-(--muted)">
            {draft.questions.length} soru ·{" "}
            {draft.questions.length <= MIN_QUESTIONS
              ? copy.minQuestionsFloor
              : `${copy.removeQuestion} (en az ${MIN_QUESTIONS})`}
          </p>
        </div>
        {!published && (
          <button
            type="button"
            className="min-h-11 rounded-lg border border-(--border) bg-(--canvas) px-4 text-sm font-semibold hover:bg-(--soft)"
            disabled={busy}
            onClick={onRegenerate}
          >
            {copy.regenerateQuiz}
          </button>
        )}
      </div>

      <ol className="grid min-w-0 max-w-full gap-3">
        {draft.questions.map((question, idx) => {
          const diff = question.difficulty ?? undefined;
          const citation = question.citation;
          const loc = citation?.location;
          const locText = loc?.page
            ? `s. ${loc.page}`
            : loc?.slide
              ? `Slayt ${loc.slide}`
              : loc?.heading || "";

          return (
            <li
              key={question.id}
              className="grid min-w-0 max-w-full gap-2.5 rounded-xl border border-(--border) bg-(--canvas) p-4 text-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-bold text-(--primary-dark)">
                    {idx + 1}.
                  </span>
                  <span className="max-w-full break-words rounded-full bg-(--soft) px-2.5 py-0.5 text-xs font-semibold text-(--primary-dark)">
                    {question.topic.name}
                  </span>
                  {diff && (
                    <span
                      className={
                        "rounded-full px-2.5 py-0.5 text-xs font-semibold " +
                        (DIFFICULTY_STYLES[diff] ?? "bg-(--soft)")
                      }
                    >
                      {copy.difficultyBadge[diff]}
                    </span>
                  )}
                </div>
                {!published && (
                  <button
                    type="button"
                    className="text-button text-xs text-(--error) disabled:opacity-45"
                    disabled={busy || !canRemove}
                    title={canRemove ? copy.removeQuestion : copy.minQuestionsFloor}
                    onClick={() => onRemoveQuestion(question.id)}
                  >
                    {copy.removeQuestion}
                  </button>
                )}
              </div>

              <p className="min-w-0 break-words font-semibold leading-snug">
                {question.text}
              </p>

              <ul className="grid min-w-0 max-w-full gap-1.5">
                {question.options.map((opt, optIdx) => (
                  <li
                    key={opt.id}
                    className={
                      "flex min-w-0 items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs " +
                      (opt.is_correct
                        ? "border-[#173e32]/30 bg-[#e8eee2] font-semibold text-[#173e32]"
                        : "border-(--border) bg-(--surface)")
                    }
                  >
                    <span className="min-w-0 break-words">
                      {String.fromCharCode(65 + optIdx)}) {opt.text}
                    </span>
                    {opt.is_correct && (
                      <span className="shrink-0 font-bold">
                        {copy.correctOption}
                      </span>
                    )}
                  </li>
                ))}
              </ul>

              {citation && (
                <p className="min-w-0 break-all text-xs text-(--muted)">
                  Kaynak: {citation.source_file_name}
                  {locText ? ` · ${locText}` : ""}
                </p>
              )}
            </li>
          );
        })}
      </ol>

      {published ? (
        <div
          role="status"
          className="rounded-xl border border-[#173e32]/30 bg-[#e8eee2] p-4 text-sm font-semibold text-[#173e32]"
        >
          {copy.publishedNotice(published.student_ids.length)}
        </div>
      ) : (
        <div className="grid min-w-0 max-w-full gap-4 rounded-xl border border-(--border) bg-(--surface) p-4">
          <div className="grid min-w-0 max-w-full gap-3 sm:grid-cols-2">
            <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
              {copy.quizTitleLabel}
              <input
                type="text"
                maxLength={200}
                className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                placeholder={copy.quizTitlePlaceholder}
                value={title}
                disabled={busy}
                onChange={(e) => onTitleChange(e.target.value)}
              />
            </label>
            <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
              {copy.dueAtLabel}
              <input
                type="datetime-local"
                className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                value={dueAtLocal}
                disabled={busy}
                onChange={(e) => onDueAtChange(e.target.value)}
              />
            </label>
          </div>

          <TargetPicker
            classes={classes}
            students={students}
            value={target}
            disabled={busy}
            onChange={onTargetChange}
          />

          {formError && (
            <p role="alert" className="text-sm font-semibold text-(--error)">
              {formError}
            </p>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              className="primary-button"
              disabled={busy}
              onClick={handlePublishClick}
            >
              {busy ? copy.publishing : copy.publishQuiz}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
