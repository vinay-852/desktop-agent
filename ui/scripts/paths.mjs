// Enumerate every simple path through the Connect machine with xstate/graph.
//
// getSimplePaths returns one entry per reachable state per simple path to it:
// { state, weight, steps }. That is the exhaustive layer — the suite runs every
// path instead of sampling. The output is deterministic, so a model change shows
// up as a changed path count rather than silently reducing coverage.
//
// The machine is imported from source, never copied: a second model would drift
// from the one the app actually runs. Node strips the TypeScript types itself.
import { getSimplePaths } from "xstate/graph";
import { connectMachine } from "../src/flows/connect/machine.ts";

const paths = getSimplePaths(connectMachine);

const describe = (path) => ({
  state: String(path.state.value),
  weight: path.weight,
  events: path.steps.map((step) => step.event.type).filter((t) => t !== "xstate.init"),
});

const rows = paths
  .map(describe)
  .sort((a, b) => a.state.localeCompare(b.state) || a.weight - b.weight);

const byState = {};
for (const row of rows) byState[row.state] = (byState[row.state] ?? 0) + 1;

if (process.argv.includes("--json")) {
  console.log(JSON.stringify({ byState, total: rows.length, paths: rows }, null, 2));
} else {
  for (const [state, count] of Object.entries(byState).sort()) {
    console.log(`${state.padEnd(14)} paths=${String(count).padStart(2)}`);
  }
  console.log(`\nstates=${Object.keys(byState).length}  total simple paths=${rows.length}`);
}
