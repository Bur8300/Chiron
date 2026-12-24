import { act, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { QuizPanel } from "../../frontend/src/pages/QuizPanel";

const renderer = vi.hoisted(() => {
  let resolve!: () => void;
  const ready = new Promise<void>((done) => {
    resolve = done;
  });
  return { requested: vi.fn(), ready, resolve };
});

vi.mock("../../frontend/src/components/StudyMarkdown", async () => {
  renderer.requested();
  await renderer.ready;
  return { default: ({ text }: { text: string }) => <p>{text}</p> };
});

vi.mock("../../frontend/src/app/auth-context", () => ({
  useAuth: () => ({ api }),
}));

const api = {
  client: {
    GET: async () => ({
      data: {
        job: { status: "done" },
        submitted: false,
        questions: [
          {
            id: "q",
            text: "Question",
            topic: { id: "t", name: "Topic" },
            options: [{ id: "a", text: "Answer" }],
          },
        ],
      },
    }),
  },
};

test("quiz choices stay hidden until the question renderer loads", async () => {
  const view = render(<QuizPanel id="quiz" close={() => {}} />);
  await waitFor(() => expect(renderer.requested).toHaveBeenCalled());
  expect(screen.queryByRole("radio")).toBeNull();
  await act(async () => renderer.resolve());
  expect(await screen.findByRole("radio", { name: "Answer" })).toBeTruthy();
  view.unmount();
});
