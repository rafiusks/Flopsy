/**
 * Wrapper around react-markdown with a strict rehype-sanitize schema.
 *
 * This is its own file (not inlined in ModelCard) for two reasons:
 *   1. React.lazy() requires a default export. ModelCard imports this via
 *      React.lazy(() => import("./ModelCardReadme")) so the ~60 KB min+gzip
 *      of react-markdown + sanitizer only ships when a user opens a card.
 *   2. The sanitize schema is encapsulated here so callers can't accidentally
 *      bypass it.
 *
 * HuggingFace READMEs frequently contain raw HTML (iframes, <script>,
 * tracking pixels, remote images). The Tauri webview has access to the
 * local IPC bridge — unsanitized README HTML is an XSS vector.
 */

import ReactMarkdown from "react-markdown";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";

const SCHEMA = {
  ...defaultSchema,
  tagNames: [
    ...(defaultSchema.tagNames ?? []),
    // Allow tables and code fences
    "table", "thead", "tbody", "tr", "th", "td",
    "code", "pre",
  ],
  attributes: {
    ...defaultSchema.attributes,
    a: [...((defaultSchema.attributes as any)?.a ?? []), ["target", "_blank"], ["rel"]],
    img: [["src"], ["alt"], ["loading"]],
  },
  protocols: {
    ...defaultSchema.protocols,
    href: ["https", "mailto"],
    src: ["https", "data"],
  },
};

interface Props {
  markdown: string;
}

export default function ModelCardReadme({ markdown }: Props) {
  return (
    <div className="model-card__readme">
      <ReactMarkdown
        rehypePlugins={[[rehypeSanitize, SCHEMA]]}
        components={{
          a: ({ node, ...props }) => (
            <a {...props} target="_blank" rel="noreferrer noopener" />
          ),
          img: ({ node, ...props }) => (
            <img {...props} loading="lazy" />
          ),
        }}
      >
        {markdown}
      </ReactMarkdown>
    </div>
  );
}
