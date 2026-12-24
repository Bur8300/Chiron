import { useState } from "react";
import type { components } from "../../api/generated/schema";
import { useAuth } from "../../app/auth-context";
import { Dialog } from "../../components/Dialog";
import { tr } from "../../i18n/tr";
import type { StudentRow } from "./target";

type TeacherCourse = components["schemas"]["TeacherCourse"];

const copy = tr.mentor;

function currentMondayIso(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Istanbul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const y = Number(parts.find((p) => p.type === "year")?.value ?? 2026);
  const m = Number(parts.find((p) => p.type === "month")?.value ?? 1);
  const d = Number(parts.find((p) => p.type === "day")?.value ?? 1);
  const utc = new Date(Date.UTC(y, m - 1, d));
  const dow = (utc.getUTCDay() + 6) % 7; // Monday = 0
  utc.setUTCDate(utc.getUTCDate() - dow);
  return utc.toISOString().slice(0, 10);
}

function shiftWeek(mondayIso: string, deltaWeeks: number): string {
  const utc = new Date(mondayIso + "T00:00:00Z");
  utc.setUTCDate(utc.getUTCDate() + deltaWeeks * 7);
  return utc.toISOString().slice(0, 10);
}

type PlanNoteDialogProps = {
  open: boolean;
  courses: TeacherCourse[];
  students: StudentRow[];
  initialStudentId?: string;
  onClose: () => void;
};

export function PlanNoteDialog(props: PlanNoteDialogProps) {
  if (!props.open) return null;
  return <PlanNoteContent {...props} />;
}

function PlanNoteContent({
  open,
  courses,
  students,
  initialStudentId,
  onClose,
}: PlanNoteDialogProps) {
  const { api } = useAuth();
  const [studentId, setStudentId] = useState(
    initialStudentId || students[0]?.student.id || "",
  );
  const [courseId, setCourseId] = useState(courses[0]?.id ?? "");
  const [weekStart, setWeekStart] = useState(currentMondayIso);
  const [noteText, setNoteText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function handleSubmit() {
    setError("");
    setSaved(false);
    const trimmed = noteText.trim();
    if (!trimmed) {
      setError(copy.noteRequired);
      return;
    }
    if (!studentId || !courseId) {
      setError(copy.loadError);
      return;
    }
    setBusy(true);
    try {
      const { data, error: err, response } = await api.client.POST(
        "/api/v1/teacher/students/{student_id}/study-plan-notes",
        {
          params: { path: { student_id: studentId } },
          body: {
            course_id: courseId,
            week_start: weekStart,
            note_text: trimmed,
          },
        },
      );
      if (data) {
        setSaved(true);
        setNoteText("");
      } else if (response.status === 404) {
        setError(err?.detail || copy.noteNotFound);
      } else {
        setError(err?.detail || copy.loadError);
      }
    } catch {
      setError(copy.loadError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      title={copy.planNoteTitle}
      closeLabel={copy.close}
      onClose={onClose}
    >
      {!courses.length ? (
        <p className="text-sm text-(--muted)">{copy.noCourses}</p>
      ) : (
        <div className="grid min-w-0 max-w-full gap-4">
          <div className="grid min-w-0 max-w-full gap-3 sm:grid-cols-2">
            <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
              {copy.student}
              <select
                className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                value={studentId}
                disabled={busy}
                onChange={(e) => {
                  setStudentId(e.target.value);
                  setSaved(false);
                }}
              >
                {students.map((row) => (
                  <option key={row.student.id} value={row.student.id}>
                    {row.student.full_name}
                    {row.student.class_name ? ` (${row.student.class_name})` : ""}
                  </option>
                ))}
              </select>
            </label>

            <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
              {copy.course}
              <select
                className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                value={courseId}
                disabled={busy}
                onChange={(e) => {
                  setCourseId(e.target.value);
                  setSaved(false);
                }}
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="grid min-w-0 max-w-full gap-1">
            <span className="text-sm font-semibold">{copy.weekLabel}</span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="min-h-11 rounded-lg border border-(--border) bg-(--canvas) px-3 text-sm font-semibold hover:bg-(--soft)"
                disabled={busy}
                onClick={() => setWeekStart((w) => shiftWeek(w, -1))}
              >
                {copy.prevWeek}
              </button>
              <code className="rounded-lg border border-(--border) bg-(--surface) px-3 py-2 text-sm font-bold tabular-nums">
                {weekStart}
              </code>
              <button
                type="button"
                className="min-h-11 rounded-lg border border-(--border) bg-(--canvas) px-3 text-sm font-semibold hover:bg-(--soft)"
                disabled={busy || weekStart >= currentMondayIso()}
                onClick={() => setWeekStart((w) => shiftWeek(w, 1))}
              >
                {copy.nextWeek}
              </button>
            </div>
          </div>

          <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
            {copy.noteTextLabel}
            <textarea
              rows={4}
              maxLength={500}
              className="study-control w-full min-w-0 max-w-full min-h-28 border border-(--input-border) p-3 font-normal"
              placeholder={copy.notePlaceholder}
              value={noteText}
              disabled={busy}
              onChange={(e) => {
                setNoteText(e.target.value);
                setSaved(false);
              }}
            />
            <span className="text-right text-xs font-normal text-(--muted)">
              {[...noteText].length} / 500
            </span>
          </label>

          {error && (
            <p role="alert" className="text-sm font-semibold text-(--error)">
              {error}
            </p>
          )}
          {saved && (
            <p
              role="status"
              className="rounded-lg border border-[#173e32]/30 bg-[#e8eee2] p-3 text-sm font-semibold text-[#173e32]"
            >
              {copy.noteSaved}
            </p>
          )}

          <div className="flex justify-end gap-3">
            <button
              type="button"
              className="min-h-11 rounded-lg border border-(--border) bg-(--canvas) px-4 text-sm font-semibold hover:bg-(--soft)"
              disabled={busy}
              onClick={onClose}
            >
              {copy.close}
            </button>
            <button
              type="button"
              className="primary-button"
              disabled={busy}
              onClick={handleSubmit}
            >
              {busy ? copy.savingNote : copy.saveNote}
            </button>
          </div>
        </div>
      )}
    </Dialog>
  );
}
