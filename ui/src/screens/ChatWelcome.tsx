// The Chat welcome: an empty state, not a chat. attachments/TRANSCRIPT.md
// "App Shell · Navigation & Banners".
import { ReadStateView } from "../components/states/ReadStateView";
import type { ReadState } from "../lib/state";

// Prompts that work against a fresh install, not names from the design document.
const SUGGESTIONS = [
  "What is on my calendar tomorrow?",
  "Add a task to call the dentist",
  "What can you help me with?",
];

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export function ChatWelcome({ state }: { state: ReadState<never[]> }) {
  return (
    <ReadStateView
      state={state}
      errorTitle="Could not load your week"
      empty={{
        title: greeting(),
        hint: "Ask about your week, your notes or your documents.",
        action: (
          <div className="chips">
            {SUGGESTIONS.map((text) => (
              <button type="button" className="chip" key={text}>
                {text}
              </button>
            ))}
          </div>
        ),
      }}
    >
      {() => null}
    </ReadStateView>
  );
}
