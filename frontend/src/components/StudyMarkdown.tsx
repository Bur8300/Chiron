import type { Root, RootContent } from "mdast";
import Markdown from "react-markdown";
import math from "remark-math";
import katex from "rehype-katex";
import "katex/dist/katex.min.css";
import type { components } from "../api/generated/schema";

import { Citation } from "./Citation";
type Reference = components["schemas"]["Citation"];

function citationPlugin(citations: Reference[], input: string) {
  return () => (tree: Root) => {
    const remaining = new Set(citations.map((c) => c.marker));
    function transform(node: RootContent): RootContent[] {
      if (node.type === "link" || node.type === "linkReference") return [node];
      if ("children" in node) {
        node.children = node.children.flatMap(
          transform,
        ) as typeof node.children;
        return [node];
      }
      if (node.type !== "text" && node.type !== "inlineMath") return [node];
      if (node.type === "inlineMath" && node.position) {
        const start = node.position.start.offset;
        const end = node.position.end.offset;
        if (
          start &&
          end &&
          /\d/.test(input[start - 1]) &&
          /\s/.test(input[start + 1])
        ) {
          return [{ type: "text", value: input.slice(start, end) }];
        }
      }
      if (
        node.type === "inlineMath" &&
        !/^\s*(?:\[\d+\]\s*)+$/.test(node.value)
      )
        return [node];

      const parts: RootContent[] = [];
      let start = 0;
      for (const match of node.value.matchAll(/\[(\d+)\]/g)) {
        const marker = Number(match[1]);
        if (!citations.some((c) => c.marker === marker)) continue;
        remaining.delete(marker);
        parts.push({
          type: "text",
          value: node.value.slice(start, match.index),
        });
        parts.push({
          type: "link",
          url: "#cite-" + marker,
          children: [{ type: "text", value: match[0] }],
        });
        start = match.index + match[0].length;
      }
      if (!start) return [node];
      parts.push({ type: "text", value: node.value.slice(start) });
      return parts;
    }
    tree.children = tree.children.flatMap(transform);
    for (const marker of remaining) {
      tree.children.push({
        type: "paragraph",
        children: [
          {
            type: "link",
            url: "#source-" + marker,
            children: [{ type: "text", value: String(marker) }],
          },
        ],
      });
    }
  };
}

export default function StudyMarkdown({
  text,
  citations = [],
  ownedSourceIds,
}: {
  text: string;
  citations?: Reference[];
  ownedSourceIds?: string[];
}) {
  const marked = text
    .replaceAll("\\(", "$")
    .replaceAll("\\)", "$")
    .replaceAll("\\[", "$$$$")
    .replaceAll("\\]", "$$$$");
  return (
    <div className="study-text min-w-0 wrap-anywhere">
      <Markdown
        components={{
          a: ({ href, children }) => {
            const inline = href?.startsWith("#cite-");
            const ref = citations.find(
              (c) => href === (inline ? "#cite-" : "#source-") + c.marker,
            );
            return ref ? (
              <Citation
                inline={inline}
                citation={ref}
                allowDownload={ownedSourceIds?.includes(ref.source_id)}
              />
            ) : (
              <span>{children}</span>
            );
          },
        }}
        skipHtml
        disallowedElements={["img", "iframe", "script"]}
        remarkPlugins={[math, citationPlugin(citations, marked)]}
        rehypePlugins={[[katex, { trust: false, strict: "ignore" }]]}
      >
        {marked}
      </Markdown>
    </div>
  );
}
