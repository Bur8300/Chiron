import Markdown from "react-markdown";
import math from "remark-math";
import katex from "rehype-katex";
import "katex/dist/katex.min.css";
import type { components } from "../api/generated/schema";

import { Citation } from "./Citation";
type Reference = components["schemas"]["Citation"];
export default function StudyMarkdown({
  text,
  citations = [],
}: {
  text: string;
  citations?: Reference[];
}) {
  const marked = text.replace(/\[(\d+)\](?!\()/g, (match, id) =>
    citations.some((c) => c.marker === Number(id))
      ? "[" + id + "](#cite-" + id + ")"
      : match,
  );

  return (
    <div className="study-text min-w-0 wrap-anywhere">
      <Markdown
        components={{
          a: ({ href, children }) => {
            const ref = citations.find((c) => href === "#cite-" + c.marker);
            return ref ? (
              <Citation inline citation={ref} />
            ) : (
              <span>{children}</span>
            );
          },
        }}
        skipHtml
        disallowedElements={["img", "iframe", "script"]}
        remarkPlugins={[math]}
        rehypePlugins={[[katex, { trust: false, strict: "ignore" }]]}
      >
        {marked
          .replaceAll("\\(", "$")
          .replaceAll("\\)", "$")
          .replaceAll("\\[", "$$$$")
          .replaceAll("\\]", "$$$$")}
      </Markdown>
    </div>
  );
}
