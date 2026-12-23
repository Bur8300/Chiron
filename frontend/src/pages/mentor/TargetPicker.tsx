import { tr } from "../../i18n/tr";
import {
  hasWeakTopic,
  type CourseClass,
  type StudentRow,
  type TargetValue,
} from "./target";

const copy = tr.mentor;

type TargetPickerProps = {
  classes: CourseClass[];
  students: StudentRow[];
  value: TargetValue;
  disabled?: boolean;
  onChange: (next: TargetValue) => void;
};

export function TargetPicker({
  classes,
  students,
  value,
  disabled = false,
  onChange,
}: TargetPickerProps) {
  const weakIds = students.filter(hasWeakTopic).map((row) => row.student.id);
  const allIds = students.map((row) => row.student.id);
  const allSelected =
    allIds.length > 0 && allIds.every((id) => value.studentIds.includes(id));

  return (
    <div className="grid min-w-0 max-w-full gap-3">
      <fieldset className="grid min-w-0 max-w-full gap-2">
        <legend className="mb-1 text-sm font-bold">{copy.targetMode}</legend>
        <div className="flex flex-wrap gap-2">
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-(--border) bg-(--canvas) px-3 text-sm font-semibold">
            <input
              type="radio"
              name="mentor-target-mode"
              checked={value.mode === "class"}
              disabled={disabled}
              onChange={() =>
                onChange({
                  ...value,
                  mode: "class",
                  classId: value.classId || classes[0]?.id || "",
                })
              }
            />
            {copy.targetClass}
          </label>
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-(--border) bg-(--canvas) px-3 text-sm font-semibold">
            <input
              type="radio"
              name="mentor-target-mode"
              checked={value.mode === "students"}
              disabled={disabled}
              onChange={() => onChange({ ...value, mode: "students" })}
            />
            {copy.targetStudents}
          </label>
        </div>
      </fieldset>

      {value.mode === "class" ? (
        classes.length ? (
          <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
            {copy.chooseClass}
            <select
              className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
              value={value.classId}
              disabled={disabled}
              onChange={(e) => onChange({ ...value, classId: e.target.value })}
            >
              <option value="">{copy.chooseClass}</option>
              {classes.map((cls) => (
                <option key={cls.id} value={cls.id}>
                  {cls.name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p className="text-sm text-(--muted)">{copy.noClasses}</p>
        )
      ) : (
        <div className="grid min-w-0 max-w-full gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-(--muted)">
              {copy.selectedStudents(value.studentIds.length)}
            </span>
            <div className="flex flex-wrap gap-3">
              {weakIds.length > 0 && (
                <button
                  type="button"
                  className="text-button text-xs"
                  disabled={disabled}
                  onClick={() => onChange({ ...value, studentIds: weakIds })}
                >
                  {copy.selectWeak}
                </button>
              )}
              <button
                type="button"
                className="text-button text-xs"
                disabled={disabled}
                onClick={() =>
                  onChange({
                    ...value,
                    studentIds: allSelected ? [] : allIds,
                  })
                }
              >
                {allSelected ? copy.clearSelection : copy.selectAll}
              </button>
            </div>
          </div>
          <ul className="grid max-h-48 min-w-0 max-w-full gap-1 overflow-x-hidden overflow-y-auto rounded-lg border border-(--border) p-2">
            {students.map((row) => {
              const id = row.student.id;
              const checked = value.studentIds.includes(id);
              const weak = hasWeakTopic(row);
              return (
                <li key={id} className="min-w-0 max-w-full">
                  <label className="flex min-h-11 min-w-0 max-w-full cursor-pointer items-center justify-between gap-2 overflow-hidden rounded-md px-2 py-1 text-sm hover:bg-(--canvas)">
                    <span className="flex min-w-0 flex-1 items-center gap-2.5">
                      <input
                        type="checkbox"
                        className="h-4 w-4 shrink-0"
                        checked={checked}
                        disabled={disabled}
                        onChange={() =>
                          onChange({
                            ...value,
                            studentIds: checked
                              ? value.studentIds.filter((s) => s !== id)
                              : [...value.studentIds, id],
                          })
                        }
                      />
                      <span className="min-w-0 flex-1 truncate font-medium">
                        {row.student.full_name}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2 text-xs text-(--muted)">
                      {weak && (
                        <span className="rounded-full bg-(--brand-soft) px-2 py-0.5 font-semibold text-(--brand-accent)">
                          &lt;%60
                        </span>
                      )}
                      {row.student.class_name}
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
