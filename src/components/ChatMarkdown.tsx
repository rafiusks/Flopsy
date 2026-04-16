/**
 * Markdown renderer for chat messages.
 *
 * Lazy-loaded via React.lazy() from ChatView so the ~60 KB min+gzip of
 * react-markdown + rehype-sanitize only ships when the user opens the
 * Chat tab. Follows the same pattern as ModelCardReadme.tsx.
 *
 * The sanitize schema is intentionally strict — chat messages may
 * eventually include pasted content or model output that could contain
 * unsafe HTML. The schema whitelists tables and code blocks.
 */

import ReactMarkdown from "react-markdown";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";

const SCHEMA = {
  ...defaultSchema,
  tagNames: [
    ...(defaultSchema.tagNames ?? []),
    "table", "thead", "tbody", "tr", "th", "td",
    "code", "pre",
  ],
  attributes: {
    ...defaultSchema.attributes,
    code: [["className"]],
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
    <ReactMarkdown rehypePlugins={[[rehypeSanitize, SCHEMA]]}>
      {content}
    </ReactMarkdown>
  );
}
