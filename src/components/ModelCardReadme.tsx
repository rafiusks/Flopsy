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

import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import rehypeRaw from "rehype-raw";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import remarkGfm from "remark-gfm";

const SCHEMA = {
  ...defaultSchema,
  tagNames: [
    ...(defaultSchema.tagNames ?? []),
    // Allow tables and code fences
    "div", "table", "thead", "tbody", "tr", "th", "td",
    "code", "pre",
  ],
  attributes: {
    ...defaultSchema.attributes,
    a: [...((defaultSchema.attributes as any)?.a ?? []), ["target", "_blank"], ["rel"]],
    div: [...((defaultSchema.attributes as any)?.div ?? []), ["align"]],
    img: [["src"], ["alt"], ["loading"], ["width"], ["height"]],
  },
  protocols: {
    ...defaultSchema.protocols,
    href: ["https", "mailto"],
    src: ["https", "data"],
  },
};

interface Props {
  markdown: string;
  modelId: string;
  source: string;
}

function resolveReadmeUrl(modelId: string, source: string, url: string, key: string): string {
  const safe = defaultUrlTransform(url);
  if (!safe || source !== "huggingface" || safe.startsWith("#")) {
    return safe;
  }
  if (/^[a-z][a-z0-9+.-]*:/i.test(safe) || safe.startsWith("//")) {
    return safe.startsWith("https://") || safe.startsWith("mailto:") ? safe : "";
  }

  const basePath = key === "href" ? "blob" : "resolve";
  return new URL(safe, `https://huggingface.co/${modelId}/${basePath}/main/`).toString();
}

export default function ModelCardReadme({ markdown, modelId, source }: Props) {
  return (
    <div className="model-card__readme">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeRaw, [rehypeSanitize, SCHEMA]]}
        urlTransform={(url, key) => resolveReadmeUrl(modelId, source, url, key)}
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
