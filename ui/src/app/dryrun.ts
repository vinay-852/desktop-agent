// Dry run is a mode the whole UI honours: every result reads "Would do" and a
// banner is on every screen while it is on. The flag is held in one store so a
// single component owns the wording rather than each screen inventing it.
import { useSyncExternalStore } from "react";

let dryRun = false;
const listeners = new Set<() => void>();

export const dryRunStore = {
  get: () => dryRun,
  set(value: boolean) {
    dryRun = value;
    for (const listener of listeners) listener();
  },
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function useDryRun(): boolean {
  return useSyncExternalStore(dryRunStore.subscribe, dryRunStore.get, () => false);
}

/** The one place a result word is chosen. */
export function resultWord(done: boolean, dryRunOn: boolean): string {
  if (done) return "Done";
  return dryRunOn ? "Would do" : "Pending";
}
