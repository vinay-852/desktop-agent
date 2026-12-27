// The Chat welcome: an empty state, not a chat. attachments/TRANSCRIPT.md
// "App Shell · Navigation & Banners".
import { ReadStateView } from "../components/states/ReadStateView";
import type { ReadState } from "../lib/state";

const SUGGESTIONS = [
  "What is on my calendar tomorrow?",
  "Add a task: send the Alpha budget",
  "Summarise the Beacon meeting",
];

export function ChatWelcome({ state }: { state: ReadState<never[]> }) {
  return (
    <ReadStateView
      state={state}
      errorTitle="Could not load your week"
      empty={{
        title: "Good evening, Meera",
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
