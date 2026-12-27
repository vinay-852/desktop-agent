// Model output is untrusted: it is influenced by every document the assistant
// read. So it is rendered to React elements, never to HTML, and raw HTML stays
// off. A link whose scheme is not allow-listed is shown as a blocked chip
// instead of an anchor, which is what the design draws.
//
// attachments/TRANSCRIPT.md: "Model text is rendered as safe markdown:
// headings, lists, tables, bold and code. Raw HTML, scripts and unsafe links are
// removed."
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";

const SAFE_SCHEMES = /^(https?:|mailto:)/i;

// Tighten the default schema: no images from remote hosts, no raw style.
const schema = {
  ...defaultSchema,
  tagNames: (defaultSchema.tagNames ?? []).filter(
    (tag) => !["img", "style", "script", "iframe", "object", "embed", "form"].includes(tag),
  ),
  attributes: {
    ...defaultSchema.attributes,
    a: ["href", "title"],
    code: ["className"],
  },
};

export function isSafeHref(href: string | undefined): boolean {
  if (!href) return false;
  // A relative link stays inside the app; a scheme must be http(s) or mailto.
  if (href.startsWith("/") || href.startsWith("#")) return true;
  return SAFE_SCHEMES.test(href);
}

export function SafeMarkdown({ children }: { children: string }) {
  return (
    <div className="markdown">
      <Markdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeSanitize, schema]]}
        components={{
          a({ href, children: label }) {
            if (!isSafeHref(href)) {
              return (
                <span className="link-blocked" role="note" title="this type of link is not allowed">
                  <span aria-hidden="true">🔒</span> {label}
                  <span className="visually-hidden"> — link blocked, this type of link is not allowed</span>
                </span>
              );
            }
            return (
              <a href={href} rel="noreferrer noopener" target="_blank">
                {label}
              </a>
            );
          },
          code({ className, children: code }) {
            const isBlock = Boolean(className);
            if (!isBlock) return <code>{code}</code>;
            return (
              <CodeBlock className={className ?? ""}>{String(code).replace(/\n$/, "")}</CodeBlock>
            );
          },
        }}
      >
        {children}
      </Markdown>
    </div>
  );
}

function CodeBlock({ children, className }: { children: string; className: string }) {
  const copy = () => {
    void navigator.clipboard?.writeText(children);
  };
  return (
    <figure className="code-block">
      <figcaption>
        <span className="muted">{className.replace("language-", "") || "text"}</span>
        <span className="muted">code is shown as text, never run</span>
        <button type="button" className="btn btn-ghost" onClick={copy}>
          Copy
        </button>
      </figcaption>
      <pre tabIndex={0}>
        <code>{children}</code>
      </pre>
    </figure>
  );
}
