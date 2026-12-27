// A generated page runs in an isolated frame, so it cannot read Lumi's data or
// open other pages.
//
// The frame is rendered from `srcdoc` with a bare `sandbox` attribute: no
// allow-same-origin, so the content is a unique opaque origin with no access to
// this document's storage, cookies or the loopback API. `allow-scripts` is added
// only when the page needs its own interaction, and never together with
// allow-same-origin, which would let the frame remove its own sandbox.
//
// See the WHATWG HTML sandbox rules and MDN's warning about that combination.
import { useMemo } from "react";

export type SandboxMode = "static" | "interactive";

export function SandboxedFrame({
  html,
  title,
  mode = "static",
}: {
  html: string;
  title: string;
  mode?: SandboxMode;
}) {
  const sandbox = mode === "interactive" ? "allow-scripts" : "";
  // A CSP on the framed document stops it reaching the network even if it runs.
  const srcDoc = useMemo(
    () =>
      html.includes("<head")
        ? html.replace(
            "<head>",
            `<head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'">`,
          )
        : html,
    [html],
  );

  return (
    <iframe
      className="sandbox-frame"
      title={title}
      sandbox={sandbox}
      srcDoc={srcDoc}
      referrerPolicy="no-referrer"
    />
  );
}

/** Download generated HTML as a file, without a server round trip. */
export function downloadHtml(html: string, filename: string): void {
  const blob = new Blob([html], { type: "text/html" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
