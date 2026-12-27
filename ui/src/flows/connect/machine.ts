// The Connect flow as an explicit machine, so every reachable path can be
// enumerated in tests rather than sampled.
//
// Three failure modes, each with its own message and next step, from
// attachments/TRANSCRIPT.md "Connect · Address & Token":
//   first run · wrong token (amber) · backend unreachable (rose)
//
// Design constraint for testability: the machine's context must stay FINITE.
// `getSimplePaths` enumerates paths that never repeat a state, so an unbounded
// counter (or a timestamp) makes the state space infinite and the enumeration
// never terminates. Attempts are therefore tracked for display by the caller,
// not in context.

import { assign, fromPromise, setup } from "xstate";
import { api } from "../../lib/api.ts";

export type ConnectContext = {
  address: string;
  token: string;
  error: string | null;
};

export type ConnectEvent =
  | { type: "SUBMIT" }
  | { type: "EDIT" }
  | { type: "RETRY" }
  | { type: "DISCONNECT" };

export const connectMachine = setup({
  types: {
    context: {} as ConnectContext,
    events: {} as ConnectEvent,
  },
  actors: {
    // One attempt. The client owns the 8 s timeout, so a dead backend always
    // lands on `unreachable` rather than hanging.
    probe: fromPromise(async () => {
      await api.health();
      return true;
    }),
  },
  guards: {
    rejectedToken: ({ event }) => {
      const error = (event as { error?: { code?: string } }).error;
      return error?.code === "unauthorized" || error?.code === "401";
    },
  },
  actions: {
    setBadToken: assign({
      error: () => "The token was rejected. Check for a space at the end, or copy it again.",
    }),
    setUnreachable: assign({
      error: () => "Nothing answered. Is the backend running, and is the port right?",
    }),
    clearError: assign({ error: () => null }),
  },
}).createMachine({
  id: "connect",
  initial: "idle",
  context: { address: "127.0.0.1:8000", token: "", error: null },
  states: {
    // First run: the form is filled but nothing has been tried.
    idle: {
      on: { SUBMIT: { target: "connecting", actions: "clearError" } },
    },
    // Fields are locked and the button shows a spinner for at most 8 s.
    connecting: {
      invoke: {
        src: "probe",
        onDone: "connected",
        onError: [
          { guard: "rejectedToken", target: "badToken", actions: "setBadToken" },
          { target: "unreachable", actions: "setUnreachable" },
        ],
      },
    },
    badToken: {
      on: {
        EDIT: { target: "idle", actions: "clearError" },
        RETRY: { target: "connecting", actions: "clearError" },
      },
    },
    unreachable: {
      on: {
        RETRY: { target: "connecting", actions: "clearError" },
        EDIT: { target: "idle", actions: "clearError" },
      },
    },
    // Not final: the user can disconnect, which clears the token and returns to
    // the form. A final state here left the shell with no way out.
    connected: {
      on: { DISCONNECT: { target: "idle", actions: "clearError" } },
    },
  },
});
