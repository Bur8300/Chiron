import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { useAuth } from "../app/auth-context";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";
import { CourseSources } from "./CourseSources";

const copy = tr.library;

function Load<T>({
  load,
  children,
}: {
  load: (signal: AbortSignal) => Promise<{ data?: T }>;
  children: (data: T) => ReactNode;
}) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    load(signal)
      .then((result) => {
        if (signal.aborted) return;
        if (result.data === undefined) setError(true);
        else setData(result.data);
      })
      .catch(() => {
        if (!signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [load, attempt]);
  if (error)
    return (
      <div role="alert">
        {copy.unavailable}{" "}
        <button
          className="text-button"
          onClick={() => {
            setError(false);
            retry(attempt + 1);
          }}
        >
          {copy.retry}
        </button>
      </div>
    );
  return data === undefined ? (
    <p role="status">{copy.loading}</p>
  ) : (
    children(data)
  );
}

function Curriculum({ id }: { id: string }) {
  const { api } = useAuth();
  const load = useCallback(
    (signal: AbortSignal) =>
      api.client.GET("/api/v1/courses/{course_id}", {
        params: { path: { course_id: id } },
        signal,
      }),
    [api, id],
  );
  return (
    <section className="min-w-0 rounded-2xl border border-(--border) bg-(--surface) p-5">
      <h2 className="mb-4 text-xl font-bold">{copy.curriculum}</h2>
      <Load load={load}>
        {(course) =>
          course.units?.length ? (
            <ol className="divide-y divide-(--border)">
              {course.units.map((unit, index) => (
                <li key={unit.id} className="flex gap-4 py-4">
                  <span className="font-bold text-(--primary)">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div>
                    <h3 className="font-semibold">{unit.name}</h3>
                    <ul className="mt-2 grid gap-1 text-(--muted)">
                      {unit.topics.map((topic) => (
                        <li key={topic.id}>{topic.name}</li>
                      ))}
                    </ul>
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <p>{copy.noUnits}</p>
          )
        }
      </Load>
    </section>
  );
}

export function CoursesPage({ page }: { page: "courses" | "sources" }) {
  const { api } = useAuth();
  const [params, setParams] = useSearchParams();
  const load = useCallback(
    (signal: AbortSignal) => api.client.GET("/api/v1/courses", { signal }),
    [api],
  );
  const manage = page === "sources";
  const title = tr.pages[page];
  const select = (course: string) =>
    setParams({ course }, { replace: true, preventScrollReset: true });
  return (
    <div className="page-content wrap-anywhere">
      <div className="page-heading">
        <h1 tabIndex={-1}>{title.title}</h1>
        <p className="page-description">{title.description}</p>
      </div>
      <div className="mt-7 grid gap-6">
        <Load load={load}>
          {(courses) => {
            if (!courses.length) return <p role="status">{copy.unassigned}</p>;
            const current =
              courses.find((c) => c.id === params.get("course")) ?? courses[0];
            return (
              <>
                {manage ? (
                  <label className="grid max-w-md gap-2 font-semibold">
                    {copy.course}
                    <select
                      className="min-w-0 rounded-lg border border-(--input-border) bg-(--surface) p-3"
                      value={current.id}
                      onChange={(e) => select(e.target.value)}
                    >
                      {courses.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name} · {c.class_name}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : (
                  <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    {courses.map((c) => (
                      <button
                        key={c.id}
                        aria-pressed={current.id === c.id}
                        onClick={() => select(c.id)}
                        className="flex cursor-pointer items-center gap-4 rounded-xl border border-(--border) bg-(--surface) p-4 text-left hover:border-(--primary) aria-pressed:border-(--primary) aria-pressed:bg-(--soft) aria-pressed:ring-1 aria-pressed:ring-(--primary)"
                      >
                        <span className="text-(--primary)">
                          <Icon name="book" />
                        </span>
                        <span>
                          <strong className="block text-lg">{c.name}</strong>
                          <span className="text-sm text-(--muted)">
                            {c.class_name}
                          </span>
                        </span>
                      </button>
                    ))}
                  </div>
                )}
                <div
                  key={current.id}
                  className={
                    manage ? "" : "grid items-start gap-5 lg:grid-cols-2"
                  }
                >
                  {!manage && <Curriculum id={current.id} />}
                  <div className="grid min-w-0 gap-4">
                    <CourseSources courseId={current.id} manage={manage} />
                    {!manage && (
                      <Link
                        className="primary-button"
                        to={
                          "/ogrenci/kaynaklar?course=" +
                          encodeURIComponent(current.id)
                        }
                      >
                        {copy.manage}
                        <Icon name="arrow" />
                      </Link>
                    )}
                  </div>
                </div>
              </>
            );
          }}
        </Load>
      </div>
    </div>
  );
}
