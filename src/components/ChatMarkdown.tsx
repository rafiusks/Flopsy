/**
 * Markdown renderer for chat messages.
 *
 * Lazy-loaded via React.lazy() from ChatView so react-markdown +
 * rehype-sanitize + KaTeX (~250 KB total) only ship when the user opens
 * the Chat tab. Same pattern as ModelCardReadme.tsx.
 */

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import "katex/dist/katex.min.css";

// KaTeX emits <span class="katex">…</span> trees with className/style.
// Allow span+className everywhere and the math-related tags KaTeX uses.
const SCHEMA = {
  ...defaultSchema,
  tagNames: [
    ...(defaultSchema.tagNames ?? []),
    "table", "thead", "tbody", "tr", "th", "td",
    "code", "pre",
    "span", "math", "semantics", "mrow", "mi", "mn", "mo", "msup", "msub",
    "annotation", "mfrac", "msqrt", "mtext",
  ],
  attributes: {
    ...defaultSchema.attributes,
    code: [["className"]],
    span: [["className"], ["style"]],
    div: [["className"], ["style"]],
    th: [...(defaultSchema.attributes?.th ?? []), ["align"]],
    td: [...(defaultSchema.attributes?.td ?? []), ["align"]],
  },
  protocols: {
    ...defaultSchema.protocols,
    href: ["https", "mailto"],
  },
};

interface Props {
  content: string;
}

export default function ChatMarkdown({ content }: Props) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={[rehypeKatex, [rehypeSanitize, SCHEMA]]}
    >
      {content}
    </ReactMarkdown>
  );
}
