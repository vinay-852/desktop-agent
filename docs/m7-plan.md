# M7 - LangGraph assistants and long-term memory: plan

**Scope.** Multi-step assistants as durable LangGraph runs that survive interruption, can be
inspected, resumed, replayed and branched, plus long-term memory with provenance, confidence,
conflict records, cleanup and a readable "why do you believe this?".

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Running the same transcript twice creates duplicate tasks | High | High | Tasks carry a marker derived from the transcript and the action; an existing marker is skipped, so replay and re-runs are safe |
| A crash mid-presentation loses the work | Medium | High | Runs are LangGraph threads checkpointed in SQLite and executed as jobs; the next attempt resumes from the last completed node |
| One parallel extractor fails and the whole meeting fails | Medium | Medium | Each branch catches its own failure, records it, and the run continues as `partial` with the branch that worked |
| The assistant repeats a secret from an email | Medium | High | Sensitive patterns produce warnings, the draft is scrubbed, and the result is always `sent: false` |
| Memory fills with duplicates and stale guesses | High | Medium | Fingerprints confirm identical facts instead of duplicating; cleanup merges duplicates and archives stale low-confidence facts |
| The assistant cannot justify a memory | High | High | Every memory records source type, source reference, confidence and history; `explain` returns the chain and any conflict |
| Two memories contradict each other | Medium | High | A model judgement records the conflict for review; the user resolves or dismisses it, nothing is silently chosen |
| A critique loop runs forever | Low | Medium | The loop is bounded to two revisions and always ends in a final artifact |
| Branching makes runs impossible to compare | Medium | Medium | Every run keeps its input, result, parent and the step it branched from; compare reports the differing keys |

## Assumptions

1. Workflows are LangGraph state machines compiled with the SQLite checkpointer; a run's thread id is its run id, so resuming is invoking the same thread again.
2. A run executes as an M4 job (`workflow.run`), which gives retries, leases, progress and traces for free.
3. Every node appends a step to the run journal, so the API can show what happened even though the graph engine keeps its own checkpoints.
4. The meeting analyzer runs two extraction branches in parallel with list reducers; a failing branch contributes an error and the run is marked partial.
5. Commitments are tasks with a marker `[meeting:<transcript> action:<hash> owner:<name>]`; the marker is the idempotency key and the source of the trends view.
6. Presentations are one self-contained HTML file with inline CSS and SVG charts; templates are `minimal`, `bold` and `classic`, and the brand name comes from settings.
7. The presentation and email graphs critique their own output and revise at most twice and once respectively.
8. The email assistant never sends anything; it returns a draft, warnings and an analysis.
9. Memory keeps provenance (source type and reference), confidence, a fingerprint and status; identical facts are confirmed, not duplicated.
10. Conflicts are recorded by asking the model about related facts; the user resolves them.
11. Cleanup merges duplicate fingerprints and archives facts older than `memory_stale_days` below `memory_min_confidence`; nothing is hard-deleted without the user asking.
12. Replay creates a new run with the same input; branch seeds a new run from an earlier step with changes on top; compare shows both results.

## What the brief does not tell us

- **What does "survive interruption" mean here?** A checkpoint after each node and a job lease, so a restart re-enters the same thread and continues.
- **What happens when only some parallel steps fail?** The run succeeds as `partial` with the errors listed; the user sees which branch was lost.
- **How are commitments followed until closed?** They are ordinary tasks, so completing one in the task assistant updates the trend.
- **What is a branch?** A new run from a chosen step's state with changes applied; it keeps the parent and step so the two can be compared.
- **What makes a memory trustworthy?** Its recorded source, confidence and confirmation history, all visible through `explain`.
- **What is deleted on cleanup?** Nothing: duplicates and stale facts are archived, and the user can restore or forget them.
- **Does the email assistant send?** No. It prepares a draft and warnings; sending is out of scope by design.

## Definition of done

- [x] `uv run pytest` covers meeting analysis (idempotent tasks, partial parallel failure, trends), presentation artifacts and the critique loop, email warnings, pause/resume, replay/branch/compare, run streaming, memory provenance, dedupe, conflicts, cleanup and every endpoint, with fake models only.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant wf meeting --file transcript.txt` queues a run; `wf list`, `wf show`, `wf resume`, `wf replay`, `wf compare` work.
- [x] `uv run desktop-assistant wf presentation "Topic" --template bold` produces one HTML file that opens offline with an inline chart.
- [x] `uv run desktop-assistant wf email --file message.txt` returns a draft, warnings and `sent: false`.
- [x] Re-running the same transcript creates no duplicate tasks.
- [x] A paused run resumes; a replayed run is comparable; a branch records its parent and step.
- [x] `memory list`, `memory explain`, `memory cleanup` and `memory forget` behave as described.
- [x] `git status --short` shows no database, no artifacts and no key.

## Out of scope for M7

- Real email sending or mailbox integration.
- Image generation (charts are inline SVG).
- Multi-user memory sharing.
- Unbounded critique loops or fully autonomous agents.
