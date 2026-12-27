// The four tool-card states the design draws, each with an icon and a word:
//   Done · Running · Needs approval · Would do · Blocked
// attachments/TRANSCRIPT.md "Organism · Chat Building Blocks".
import { Icon, type IconName } from "./Icon";

export type ToolState = "done" | "running" | "needs-approval" | "would-do" | "blocked";

const STATE: Record<ToolState, { word: string; icon: IconName; className: string }> = {
  done: { word: "Done", icon: "check", className: "tool-done" },
  running: { word: "Running", icon: "loader", className: "tool-running" },
  "needs-approval": { word: "Needs approval", icon: "shield-alert", className: "tool-approval" },
  "would-do": { word: "Would do", icon: "eye", className: "tool-would" },
  blocked: { word: "Blocked", icon: "circle-x", className: "tool-blocked" },
};

export function ToolCard({
  title,
  detail,
  state,
  action,
}: {
  title: string;
  detail?: string;
  state: ToolState;
  action?: string;
}) {
  const meta = STATE[state];
  return (
    <div className={`tool-card ${meta.className}`}>
      <Icon name="bot" size="sm" />
      <span className="tool-body">
        <strong>{title}</strong>
        {detail ? <span className="muted">{detail}</span> : null}
      </span>
      <span className={`badge tool-state`}>
        <Icon name={meta.icon} size="sm" /> {meta.word}
      </span>
      {action ? (
        <button type="button" className="btn btn-ghost">
          {action}
        </button>
      ) : null}
    </div>
  );
}
