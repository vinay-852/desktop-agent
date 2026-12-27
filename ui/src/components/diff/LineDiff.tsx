// A line diff that never relies on colour: added and removed lines carry a
// "+" or "−" and an accessible label. attachments/TRANSCRIPT.md requires
// changes be "also shown by + and −, not colour alone".
import { diffLines } from "diff";

export function LineDiff({ before, after }: { before: string; after: string }) {
  const parts = diffLines(before, after);
  return (
    <pre className="diff" aria-label="Comparison">
      {parts.flatMap((part, partIndex) => {
        const kind = part.added ? "added" : part.removed ? "removed" : "same";
        return part.value
          .replace(/\n$/, "")
          .split("\n")
          .map((line, lineIndex) => (
            <span key={`${partIndex}-${lineIndex}`} className={`diff-line diff-${kind}`}>
              <span className="diff-marker" aria-hidden="true">
                {kind === "added" ? "+" : kind === "removed" ? "−" : " "}
              </span>
              {kind !== "same" ? <span className="visually-hidden">{kind} line: </span> : null}
              {line}
              {"\n"}
            </span>
          ));
      })}
    </pre>
  );
}
