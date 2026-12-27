// Assistants · Your Own, Plug-ins & Outside Tools.
//
// The tab is about assistants: what exists, what each may do, and the tools it
// has. Asking a question belongs to Chat, and building a deck belongs to
// Workflows, so neither is repeated here.
import { AssistantsPanel } from "../components/AssistantsPanel";

export function EntryPointScreen() {
  return (
    <section className="assistants-page">
      <header className="page-head">
        <div>
          <h2>Assistants</h2>
          <p className="muted">Who can help, what each one may do, and the tools it has.</p>
        </div>
      </header>

      <AssistantsPanel />
    </section>
  );
}
