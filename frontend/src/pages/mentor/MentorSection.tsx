import { useEffect, useState } from "react";
import type { components } from "../../api/generated/schema";
import { useAuth } from "../../app/auth-context";
import { tr } from "../../i18n/tr";
import { MaterialDialog } from "./MaterialDialog";
import { PlanNoteDialog } from "./PlanNoteDialog";
import { QuizResultsDialog } from "./QuizResultsDialog";
import { ShareSourceDialog } from "./ShareSourceDialog";
import type { StudentRow } from "./target";

type TeacherCourse = components["schemas"]["TeacherCourse"];
export type MentorModal =
  | null
  | { kind: "share" }
  | { kind: "material" }
  | { kind: "results" }
  | { kind: "note"; studentId?: string };

const copy = tr.mentor;

type MentorSectionProps = {
  students: StudentRow[];
  modal: MentorModal;
  hideToolbar?: boolean;
  onOpen: (next: Exclude<MentorModal, null>) => void;
  onClose: () => void;
};

export function MentorSection({
  students,
  modal,
  hideToolbar = false,
  onOpen,
  onClose,
}: MentorSectionProps) {
  const { api } = useAuth();
  const [courses, setCourses] = useState<TeacherCourse[] | null>(null);
  const [courseError, setCourseError] = useState("");
  const [courseAttempt, setCourseAttempt] = useState(0);

  const needsCourses =
    modal !== null && modal.kind !== "results" && courses === null;

  useEffect(() => {
    if (!needsCourses) return;
    const controller = new AbortController();
    api.client
      .GET("/api/v1/teacher/courses", { signal: controller.signal })
      .then(({ data }) => {
        if (controller.signal.aborted) return;
        if (Array.isArray(data)) {
          setCourses(data);
          setCourseError("");
        } else {
          setCourseError(copy.loadError);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setCourseError(copy.loadError);
      });
    return () => controller.abort();
  }, [api, needsCourses, courseAttempt]);

  return (
    <>
      {!hideToolbar && (
        <div className="mb-5 flex flex-wrap gap-2">
          <button
            type="button"
            className="min-h-11 rounded-lg border border-(--border) bg-(--surface) px-4 text-sm font-semibold hover:bg-(--soft)"
            onClick={() => {
              setCourseError("");
              onOpen({ kind: "share" });
            }}
          >
            {copy.shareSourceBtn}
          </button>
          <button
            type="button"
            className="primary-button"
            onClick={() => {
              setCourseError("");
              onOpen({ kind: "material" });
            }}
          >
            {copy.materialBtn}
          </button>
          <button
            type="button"
            className="min-h-11 rounded-lg border border-(--border) bg-(--surface) px-4 text-sm font-semibold hover:bg-(--soft)"
            onClick={() => onOpen({ kind: "results" })}
          >
            {copy.resultsBtn}
          </button>
          <button
            type="button"
            className="min-h-11 rounded-lg border border-(--border) bg-(--surface) px-4 text-sm font-semibold hover:bg-(--soft)"
            onClick={() => {
              setCourseError("");
              onOpen({ kind: "note" });
            }}
          >
            {copy.planNoteBtn}
          </button>
        </div>
      )}

      {courseError && modal && modal.kind !== "results" && (
        <p role="alert" className="mb-3 text-sm font-semibold text-(--error)">
          {courseError}{" "}
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setCourseError("");
              setCourseAttempt((n) => n + 1);
            }}
          >
            {copy.retry}
          </button>
        </p>
      )}

      <ShareSourceDialog
        open={modal?.kind === "share" && courses !== null}
        courses={courses ?? []}
        students={students}
        onClose={onClose}
      />

      <MaterialDialog
        open={modal?.kind === "material" && courses !== null}
        courses={courses ?? []}
        students={students}
        onClose={onClose}
      />

      <QuizResultsDialog
        open={modal?.kind === "results"}
        onClose={onClose}
      />

      <PlanNoteDialog
        open={modal?.kind === "note" && courses !== null}
        courses={courses ?? []}
        students={students}
        initialStudentId={modal?.kind === "note" ? modal.studentId : undefined}
        onClose={onClose}
      />
    </>
  );
}
