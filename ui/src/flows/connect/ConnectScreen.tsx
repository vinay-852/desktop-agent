// Renders the Connect machine. It owns no state of its own: the machine lives in
// App so that the token probe and the shell share one truth.
import type { SnapshotFrom } from "xstate";
import { profile, tokenStore } from "../../lib/api";
import type { ConnectEvent, connectMachine } from "./machine";

type Snapshot = SnapshotFrom<typeof connectMachine>;

export function ConnectScreen({
  state,
  send,
}: {
  state: Snapshot;
  send: (event: ConnectEvent) => void;
}) {
  const busy = state.matches("connecting");
  const failed = state.matches("badToken") || state.matches("unreachable");

  return (
    <main className="connect">
      <form
        className="connect-card"
        onSubmit={(event) => {
          event.preventDefault();
          send({ type: failed ? "RETRY" : "SUBMIT" });
        }}
      >
        <img className="connect-mark" src="/assets/brand/logo-mark.svg" alt="" width={48} height={48} />
        <h1>Connect to Lumi</h1>
        <p className="muted">
          Lumi runs on this computer. Enter where your backend is running and your local access
          token.
        </p>

        <label htmlFor="name">What should Lumi call you?</label>
        <input
          id="name"
          name="name"
          defaultValue={profile.get()}
          disabled={busy}
          autoComplete="given-name"
          onChange={(event) => profile.set(event.target.value)}
        />
        <p className="hint">Used for the greeting and your profile. It stays on this computer.</p>

        <label htmlFor="address">Backend address *</label>
        <input
          id="address"
          name="address"
          value={state.context.address}
          disabled={busy}
          aria-invalid={state.matches("unreachable") ? true : undefined}
          readOnly
        />

        <label htmlFor="token">Access token *</label>
        <input
          id="token"
          name="token"
          type="password"
          autoComplete="off"
          defaultValue={state.context.token}
          disabled={busy}
          aria-invalid={state.matches("badToken") ? true : undefined}
          onChange={(event) => {
            tokenStore.set(event.target.value);
            send({ type: "EDIT" });
          }}
        />
        <p className="hint">
          Kept for this browser session only. It is never put in the address bar or in logs.
        </p>

        {state.context.error ? (
          <p className="field-error" role="alert">
            {state.context.error}
          </p>
        ) : null}

        {state.matches("unreachable") ? (
          <div className="try-this">
            <strong>Try this:</strong>
            <ol>
              <li>Start the backend from its folder</li>
              <li>Check the port in its settings</li>
              <li>Allow the address in its CORS list</li>
            </ol>
          </div>
        ) : null}

        {busy ? (
          <button type="submit" className="btn btn-primary" disabled>
            <span className="spinner" aria-hidden="true" /> Connecting…
          </button>
        ) : (
          <button type="submit" className="btn btn-primary">
            {failed ? "Try again" : "Connect"}
          </button>
        )}
      </form>
    </main>
  );
}
