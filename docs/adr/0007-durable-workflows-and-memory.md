# ADR-0007 - Durable LangGraph workflows and memory with provenance

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M7

## Context

M7 asks for multi-step assistants that survive interruption, can be inspected, replayed and
branched, run some steps in parallel with partial-failure rules, critique their own output within a
limit, and remember the user with provenance, confidence, cleanup and a readable justification. The
project already has a job queue, a model gateway, services and a live progress feed; the new work is
the process shape and the memory.

## Decisions

1. **LangGraph state machines with the SQLite checkpointer.** Each workflow is a `StateGraph`
   compiled with `SqliteSaver`; the thread id is the run id. A restarted process re-enters the same
   thread and continues from the last completed node. No second database and no external runtime.
2. **Runs execute as M4 jobs.** `workflow.run` carries a run id; the job gives retries with backoff,
   a lease, cancellation and a trace. A transient model failure fails the attempt and the retry
   resumes; a permanent error (empty input, no workspace) marks the run failed without retrying.
3. **A run journal beside the engine's checkpoints.** Every node appends its state update to
   `workflow_steps`. That is what the API shows, what a branch is seeded from, and what makes a run
   inspectable without reading checkpoint internals.
4. **Meeting analysis fans out, then merges.** `segment` is deterministic; `extract_actions` and
   `extract_decisions` run in parallel with list reducers; `create_tasks` and `summarise` merge.
   Each extractor catches its own failure, so a lost branch yields a `partial` run instead of a
   failed one.
5. **Commitments are ordinary tasks with a marker.** The marker combines the transcript hash and the
   action hash, which makes re-runs and replays idempotent and gives the trends view a source of
   truth without a second table.
6. **Presentations are one self-contained HTML file.** Inline CSS and inline SVG charts, no fonts or
   scripts fetched, three small templates, and a brand name from settings. A critique step scores the
   outline and a revise step runs at most twice.
7. **The email assistant prepares, never sends.** It analyses intent, flags sensitive patterns,
   drafts, critiques once, scrubs the draft and returns `sent: false` with warnings.
8. **Memory records where a fact came from.** Source type and reference, confidence, fingerprint,
   status and a confirmation timestamp are columns; `explain` returns the memory, its provenance, its
   history and any conflict.
9. **Identical facts are confirmed, not duplicated.** The fingerprint is a normalised hash; a repeat
   raises confidence and refreshes `last_confirmed_at`.
10. **Conflicts are recorded, not resolved.** Related facts are compared by the model; a conflict row
    is created and the user resolves or dismisses it.
11. **Cleanup archives, it does not delete.** Duplicate fingerprints keep the strongest/newest and
    archive the rest; facts older than the stale window below the confidence floor are archived.
    Forgetting is an explicit user action.
12. **Replay, branch and compare are first-class.** Replay copies the input into a new run; branch
    seeds a new run from a step's state with changes on top; compare returns both results and the
    differing keys.

## Alternatives considered

### Process engine

| Option | Why not |
| --- | --- |
| Hand-rolled state machine | Reinvents checkpoints, resume and graph semantics the brief names explicitly |
| LangGraph in memory only | A restart loses the run, which the brief forbids |
| Temporal or another durable engine | A server and a dependency for a local tool; the job queue already exists |
| LangGraph + SQLite checkpointer | Chosen: durable, local, and the graph stays readable |

### Parallel steps

| Option | Why not |
| --- | --- |
| Sequential only | Simpler, but the brief asks for parallel steps and partial failure |
| Fail the run on any branch failure | One flaky extractor would lose the whole meeting |
| Parallel with per-branch error capture and a partial flag | Chosen: the useful half of the result survives, visibly |

### Memory

| Option | Why not |
| --- | --- |
| Overwrite on new facts | Loses the ability to explain or restore |
| Vector-only memory | Cannot show provenance or confidence, and is hard to audit |
| Rows with provenance, confidence, fingerprint and conflicts | Chosen: explainable, deduplicable, and the user can act on it |

## Consequences

**Positive**

- A crash during a presentation costs one node, not the deck.
- Re-running a transcript is safe, which is exactly the scenario the brief describes.
- A partial meeting still produces decisions and a note, with the lost branch named.
- Every remembered fact can be justified or removed by the user.
- Branches and replays are comparable, so a prompt or template change can be judged.

**Negative**

- The workflow layer adds a checkpoint database (inside the same SQLite file) and LangGraph's
  dependency surface.
- Node-level state snapshots are partial updates; a branch from a step is a best-effort seed, not a
  full graph replay from that instant.
- Critique quality depends on the model; the loops are bounded, so a bad critic costs revisions, not
  time.
- Conflict detection is one model judgement, so it can miss or over-report.
- Email safety is pattern-based plus model judgement; it warns, it does not guarantee.

## Follow-ups

- M8: the safety layer can require confirmation before a workflow writes artifacts or tasks.
- M9: workflows become the building blocks for multi-agent orchestration.
- Later: full graph time-travel from checkpoints, a UI for memory review, and OCR-backed presentation
  images.
