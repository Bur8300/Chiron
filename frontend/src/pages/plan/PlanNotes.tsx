import { useState } from "react";
import { tr } from "../../i18n/tr";
import type { PlanItem, PlanNote } from "./useStudyPlan";

const copy = tr.plan;
const rateFmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });
const noteDateFmt = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "medium",
  timeZone: "Europe/Istanbul",
});

type PlanNotesProps = {
  notes: PlanNote[];
  courses: Record<string, string>;
};

export function TeacherNotesSection({ notes, courses }: PlanNotesProps) {
  if (!notes.length) return null;
  return (
    <section className="grid gap-3" aria-label={copy.teacherNotes}>
      <h2 className="text-lg font-bold">{copy.teacherNotes}</h2>
      <div className="grid gap-3 lg:grid-cols-2">
        {notes.map((note) => (
          <div
            key={note.id}
            className="teacher-note-callout grid gap-2 p-4 text-sm text-(--ink)"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <strong className="font-bold">{note.teacher_name}</strong>
                {courses[note.course_id] && (
                  <span className="rounded-full bg-white/80 px-2.5 py-0.5 text-xs font-semibold text-(--brand-accent)">
                    {courses[note.course_id]}
                  </span>
                )}
              </div>
              <time
                className="text-xs text-(--muted)"
                dateTime={note.created_at}
              >
                {noteDateFmt.format(new Date(note.created_at))}
              </time>
            </div>
            <p className="leading-relaxed">{note.note_text}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

type DeferredSectionProps = {
  items: PlanItem[];
  courses: Record<string, string>;
};

export function DeferredBacklog({ items, courses }: DeferredSectionProps) {
  const [expanded, setExpanded] = useState(false);
  if (!items.length) return null;

  return (
    <section className="study-panel grid gap-3 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-1">
          <h2 className="text-base font-bold">
            {copy.deferredTitle(items.length)}
          </h2>
          <p className="text-sm text-(--muted)">{copy.deferredNote}</p>
        </div>
        <button
          type="button"
          className="min-h-11 rounded-lg border border-(--border) bg-(--canvas) px-4 text-sm font-semibold hover:bg-(--soft)"
          aria-expanded={expanded}
          onClick={() => setExpanded((prev) => !prev)}
        >
          {expanded ? "Gizle" : "Göster"}
        </button>
      </div>
      {expanded && (
        <ul className="divide-y divide-(--border) border-t border-(--border)">
          {items.map((item) => (
            <li
              key={item.course_id + item.topic.id}
              className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"
            >
              <div className="grid gap-0.5">
                <span className="font-semibold">{item.topic.name}</span>
                <span className="text-(--muted)">
                  {courses[item.course_id] ? `${courses[item.course_id]} · ` : ""}
                  {copy.rate} %{rateFmt.format(item.success_rate)}
                </span>
              </div>
              <span className="rounded-full bg-(--canvas) px-3 py-1 font-semibold text-(--muted)">
                {item.hours} {copy.hours}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
