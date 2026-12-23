import { render } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import StudyMarkdown from "../../frontend/src/components/StudyMarkdown";

vi.mock("../../frontend/src/app/auth-context", () => ({
  useAuth: () => ({ api: {} }),
}));

test("renders math-wrapped citations as buttons and preserves real formulas", () => {
  const citations = [1, 2, 4].map((marker) => ({
    marker,
    passage_id: String(marker),
    source_id: "s",
    source_file_name: "Physics.pdf",
    location: { page: marker },
  }));
  const formula = "-1,6022 \\times 10^{-19}";
  const { container } = render(
    <StudyMarkdown
      text={"$[2][4]$ $" + formula + "$ $[1]$ $x[2]$"}
      citations={citations}
    />,
  );
  expect(
    Array.from(
      container.querySelectorAll("button"),
      (button) => button.textContent,
    ),
  ).toEqual(["[2]", "[4]", "[1]"]);
  expect(
    Array.from(
      container.querySelectorAll("annotation"),
      (el) => el.textContent,
    ),
  ).toEqual([formula, "x[2]"]);
});

test("keeps code, math and prices intact and shows missing citation buttons", () => {
  const citations = [1, 2].map((marker) => ({
    marker,
    passage_id: String(marker),
    source_id: "s",
    source_file_name: "Physics.pdf",
    location: { page: marker },
  }));
  const { container } = render(
    <StudyMarkdown
      text={"$a[1]+b$ `dizi[2]` 5$ ... 10$"}
      citations={citations}
    />,
  );
  expect(container.querySelector("code")?.textContent).toBe("dizi[2]");
  expect(container.querySelectorAll("annotation")).toHaveLength(1);
  expect(container.textContent).toContain("5$ ... 10$");
  expect(container.querySelectorAll("button")).toHaveLength(2);
});
