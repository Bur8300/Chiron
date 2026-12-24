import type { components } from "../../api/generated/schema";

export type StudentRow = components["schemas"]["StudentPerformance"];
export type CourseClass =
  components["schemas"]["TeacherCourse"]["classes"][number];

export type TargetValue = {
  mode: "class" | "students";
  classId: string;
  studentIds: string[];
};

export function hasWeakTopic(row: StudentRow): boolean {
  return row.topics.some((topic) => topic.success_rate < 60);
}

export function resolveTarget(
  value: TargetValue,
): { class_id?: string; student_ids?: string[] } | null {
  if (value.mode === "class") {
    return value.classId ? { class_id: value.classId } : null;
  }
  const unique = [...new Set(value.studentIds)];
  return unique.length ? { student_ids: unique } : null;
}
