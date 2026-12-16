# Local Desktop Assistant

A local-first backend for a desktop assistant. Everything runs on your machine: configuration,
logging, run traces, stored records and (from later milestones) model calls stay in a local data
directory, and secrets are read from the environment only. This repository delivers milestones
**M1 (foundation)**, **M2 (data layer)**, **M3 (service layer and local API)**, **M4 (concurrent
work, streaming and background jobs)**, **M5 (LLM gateway and first agents)**, **M6 (knowledge and
RAG)**, **M7 (LangGraph assistants and long-term memory)** and **M8 (safety, control and trust)**:
layered configuration, structured logging, local observability, a SQLite data layer with history and
search, a service layer, a loopback HTTP API with an offline explorer, a durable job queue, a model
gateway with LangChain/LangGraph assistants, a local document index with hybrid retrieval and cited
answers, durable multi-step workflows with explainable long-term memory, and a safety layer with
policy, approvals, audit, PII redaction and checked data deletion. The runtime is standard library except for
`langchain-core` and `langgraph`; the only network calls are to the model provider the user
configures, from the gateway, and every key is read from the environment.

## Libraries

Hand-rolled code is kept for the parts that are specific to this project (settings layering,
repositories, the policy, the audit chain). Everything with a mature, well-tested equivalent is
delegated:

| Concern | Library |
| --- | --- |
| Recurrence rules and ISO parsing | `python-dateutil` (`rrule`, `isoparse`) |
| Text splitting for the index | `langchain-text-splitters` (`RecursiveCharacterTextSplitter`) |
| Presentation HTML | `jinja2` with autoescaping |
| Model validation | `pydantic` (`Field`, validators) |
| Agent graphs and checkpoints | `langgraph` + `langgraph-checkpoint-sqlite` |
| Chat model interface | `langchain-core` |
| Full-text search, JSON, CSV, HTML parsing, HTTP server, CLI | Python standard library |

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/) for environment and dependency management

## Quickstart

```bash
uv sync                              # create .venv and install the dev dependencies
uv run desktop-assistant doctor      # check the environment and data directory
uv run desktop-assistant config show # print the resolved configuration
uv run desktop-assistant demo        # write one local run trace to the data directory
uv run desktop-assistant db status   # show the schema version and migrations
uv run desktop-assistant db migrate  # apply pending schema migrations
export DA_API_TOKEN="$(uv run desktop-assistant api token)"
uv run desktop-assistant api serve   # local API + explorer at http://127.0.0.1:8765/
uv run pytest                        # run the test suite
```

After installation `python -m desktop_assistant <command>` works as well.

## Configuration

Settings are layered. Each layer overrides the one above it:

| Precedence  | Layer                 | Notes                                        |
| ----------- | --------------------- | -------------------------------------------- |
| 1 (lowest)  | Built-in defaults     | Defined in code; always valid                |
| 2           | TOML config file      | First file found in the search order below   |
| 3           | Environment variables | `DA_`-prefixed names, e.g. `DA_LOG_LEVEL`    |
| 4 (highest) | CLI flags             | `--config`, `--data-dir`, `--log-level`, `--set KEY=VALUE` |

The config file is searched in this order, first match wins:

1. the path given by `--config`
2. the path in `$DA_CONFIG`
3. `<data_dir>/config.toml`
4. `./config/config.toml`

| Setting                        | Default   | Meaning                             |
| ------------------------------ | --------- | ----------------------------------- |
| `log_level`                    | `INFO`    | Console and file log level          |
| `log_format`                   | `text`    | Console format: `text` or `json`    |
| `log_rotate_bytes`             | `5000000` | Rotate the file log at this size    |
| `log_backup_count`             | `3`       | Rotated file logs to keep           |
| `observability_enabled`        | `true`    | Record local run traces and events  |
| `observability_retention_days` | `30`      | Delete runs older than this         |
| `trash_retention_days`         | `30`      | Erase records deleted this long ago |
| `history_retention_days`       | `365`     | Prune change history older than this |
| `config_watch_interval_s`      | `2.0`     | Config re-read interval, seconds    |
| `api_host`                     | `127.0.0.1` | Loopback name only                |
| `api_port`                     | `8765`    | Local API port                      |
| `rate_limit_per_minute`        | `600`     | Requests per minute per token       |
| `max_request_bytes`            | `1048576` | Largest accepted request body       |
| `workspaces`                   | `{workspace = <data_dir>/workspace}` | Folders the assistant may touch |
| `hook_urls`                    | `[]`      | Loopback URLs told about changes    |
| `workers`                      | `2`       | Job worker threads                  |
| `job_max_attempts`             | `5`       | Attempts before a job is dead       |
| `job_backoff_base_s`           | `5.0`     | First retry wait, doubled each time |
| `job_backoff_max_s`            | `3600.0`  | Longest retry wait                  |
| `job_lease_s`                  | `60`      | Worker lease on a running job       |
| `max_upload_bytes`             | `104857600` | Largest resumable upload         |
| `scheduler_interval_s`         | `30.0`    | How often schedules are checked     |
| `cache_ttl_s`                  | `300`     | Lifetime of a cached result         |
| `stream_keepalive_s`           | `15.0`    | Keep-alive on a live stream         |
| `default_model`                | `""`      | Model used unless a request names one |
| `model_fallbacks`              | `[]`      | Order tried when a model fails      |
| `llm_retries`                  | `2`       | Attempts per model before fallback  |
| `llm_retry_base_s`             | `1.0`     | First retry wait, doubled each time |
| `llm_timeout_s`                | `60.0`    | Timeout for one model call          |
| `llm_fallback_on`              | `timeout, rate_limit, server_error, auth, connection` | Failures that trigger a fallback |
| `llm_max_steps`                | `4`       | Think/act steps per assistant turn  |
| `embedding_model`              | `""`      | Registered embedding model; empty = local hashing |
| `knowledge_chunk_size`         | `1200`    | Characters per passage              |
| `knowledge_chunk_overlap`      | `200`     | Overlap between passages            |
| `knowledge_top_k`              | `6`       | Passages retrieved per question     |
| `knowledge_min_score`          | `0.01`    | Below this an answer is "not found" |
| `knowledge_max_file_bytes`     | `5000000` | Largest file indexed                |
| `knowledge_allowed_workspaces` | `[]`      | Workspaces document assistants may read |
| `brand_name`                   | `""`      | Name shown on generated presentations |
| `presentation_template`        | `minimal` | `minimal`, `bold` or `classic`      |
| `memory_stale_days`            | `180`     | Age at which weak facts are archived |
| `memory_min_confidence`        | `0.4`     | Confidence below which stale facts go |
| `safety_enabled`               | `true`    | Policy engine on                    |
| `require_approval`             | `[]`      | Actions needing approval (see example config) |
| `assistant_limits`             | `{}`      | Per-assistant tools, workspaces, daily spend |
| `spend_alert_usd`              | `5.0`     | Alert above this daily spend        |
| `file_access_alert_threshold`  | `200`     | Alert above this many files per run |
| `pii_redaction_enabled`        | `true`    | Tokenise personal data before model calls |
| `llm_model`                    | `""`      | Provider model name, from M5        |
| `llm_base_url`                 | `""`      | Optional OpenAI-compatible base URL |

`log_level` accepts DEBUG, INFO, WARNING, ERROR or CRITICAL.

Three values are deliberately not file settings: `llm_api_key` (`DA_LLM_API_KEY`) and
`api_token` (`DA_API_TOKEN`) are environment-only secrets, and `data_dir` is chosen with
`DA_DATA_DIR` or `--data-dir`. Validate a file
with `uv run desktop-assistant config check` and see which one would be used with
`config path`. `config/config.example.toml` documents every key.

Every setting reloads live while the process runs, except `data_dir` and `llm_api_key`: a path
and a credential are bound at start-up, so changing either needs a restart. Watch a config file
with `uv run desktop-assistant config watch`. A reload that fails validation keeps the last good
settings and reports the problems instead of applying a broken configuration.

## Data directory

All local state lives in one directory, created on first use with `0700` permissions:

| Platform | Default location                                                         |
| -------- | ------------------------------------------------------------------------ |
| Linux    | `$XDG_DATA_HOME/desktop-assistant` or `~/.local/share/desktop-assistant` |
| macOS    | `~/Library/Application Support/desktop-assistant`                        |
| Windows  | `%LOCALAPPDATA%/desktop-assistant`                                       |

Override it with `DA_DATA_DIR` or `--data-dir`. For a single run, `--set KEY=VALUE` overrides any
setting without editing a file, for example `--set log_level=debug`.

## Local API

`desktop-assistant api serve` starts a single-user HTTP API on loopback, protected by one bearer
token. It refuses to start without `DA_API_TOKEN` and refuses a non-loopback host. The full
contract - auth, error envelope, limits, ETags, idempotency, versioning and endpoints - is in
[`docs/API.md`](docs/API.md); the explorer at `/` can call every endpoint from the browser, and
`/api/openapi.json` describes them for tools.

```bash
export DA_API_TOKEN="$(desktop-assistant api token)"
desktop-assistant api serve
curl -H "Authorization: Bearer $DA_API_TOKEN" http://127.0.0.1:8765/api/v1/health
```

Safety properties, all tested: loopback binding, Host allow-list, no CORS, constant-time token
comparison, 600 requests/minute and 1 MiB bodies by default, and every file operation confined to
a named workspace (absolute paths, `..` and escaping symlinks are refused).

Change hooks let local scripts react: set `hook_urls` to loopback endpoints and every task or
calendar change is POSTed to them, with the last 50 delivery results visible at `/api/v1/hooks`.

## Models and assistants

Every model call goes through one gateway. Models are rows, so prices and providers change without
a release; keys are environment-only (`DA_OPENAI_API_KEY`, `DA_GROQ_API_KEY`, ..., with
`DA_LLM_API_KEY` as a fallback) and are never stored or returned.

```bash
desktop-assistant models add fast --provider openai --model-id gpt-4o-mini \
    --input-price 0.15 --output-price 0.60
desktop-assistant models default fast
desktop-assistant models list          # prices and whether a key is configured
desktop-assistant models costs         # calls, tokens and the total
desktop-assistant chat "what is on my plate today?"
```

A call tries the requested or default model, retries transient failures with backoff, then falls
back through `model_fallbacks`; an unusable model is skipped with a recorded reason, and when
everything is exhausted the error lists every attempt. Changing the default is refused for a
disabled or keyless model and needs confirmation when the new model is stronger or more than 1.5x
the output price.

Four assistants share the gateway: `chat` (no side effects), `personal` (remembers preferences),
`calendar` (creates, moves and cancels events) and `task` (creates and completes tasks). They are
LangGraph state machines: think, act through the M3 services, answer within `llm_max_steps`.
Conversations and memories live in SQLite, so a restart resumes where the user left off.

```bash
curl -X POST -H "Authorization: Bearer $DA_API_TOKEN" -H 'Content-Type: application/json' \
     -d '{"message": "move my 10am to Friday"}' \
     http://127.0.0.1:8765/api/v1/assistants/calendar/messages
```

Every attempt — including failed and abandoned ones — is a row in the call log with tokens, cost and
duration; `GET /api/v1/costs` sums them, `GET /api/v1/llm/calls` shows the detail.

## Knowledge and RAG

Point the assistant at a workspace and it indexes the text, Markdown, JSON, CSV/TSV and HTML inside
it, one document at a time, in the background. Files are hashed, so a second run only processes what
changed; a deleted file is removed from the index; a crash costs one document, not the folder.

```bash
desktop-assistant kb index workspace
desktop-assistant kb status                 # documents, chunks, FTS health
desktop-assistant kb search "van booked"    # ranked passages with the reasons
desktop-assistant kb ask "when is the van booked?"   # answer with numbered sources
desktop-assistant kb eval-add "when is the van booked?" --path notes/van.md
desktop-assistant kb eval                   # recall@k and MRR, stored per run
```

Retrieval fuses FTS5 keyword search with vector similarity (local hashing by default, a registered
embedding model when configured), re-ranks with deterministic bonuses, and explains every result:
keyword rank, semantic rank, similarity, phrase and title bonuses. Semantic candidates below a floor
are discarded, so a keyword miss cannot become a fake hit.

The workspace boundary is enforced twice: indexing never leaves the configured folders, and every
query filters by an allow-list. If nothing clears the score gate, the answer is "not found" and no
model is called. Answers cite passages by number and return them as structured sources.

Two documents that disagree are surfaced, not silently resolved: the top passages from different
files are compared, and a contradiction is stored for review at `/api/v1/contradictions`. PDFs and
images are recorded as skipped with a reason; OCR is out of scope.

## Workflows and long-term memory

Three multi-step assistants run as durable LangGraph graphs, checkpointed in SQLite and executed as
jobs, so a restart continues where the run stopped. Every node is recorded in a run journal, and
runs can be inspected, resumed, replayed, branched and compared.

```bash
desktop-assistant wf meeting --file transcript.txt     # decisions, actions, tasks, meeting note
desktop-assistant wf presentation "Quarterly review" --template bold
desktop-assistant wf email --file message.txt          # a draft, warnings, never sent
desktop-assistant wf list --kind meeting
desktop-assistant wf show <run-id>
desktop-assistant wf resume <run-id>
desktop-assistant wf replay <run-id>
desktop-assistant wf compare <run-id> <other-run-id>
```

The meeting analyzer extracts actions and decisions in parallel; if one branch fails the run
succeeds as `partial` with the error named. Commitments become tasks carrying a marker derived from
the transcript and the action, so re-running the same meeting creates nothing twice and `GET
/api/v1/meetings/trends` counts them by owner.

Presentations are a single self-contained HTML file (inline CSS and SVG charts) written into a
workspace, with a bounded critique/revise loop and three templates. The email assistant analyses
intent, flags sensitive content, drafts a reply, critiques it once and returns `sent: false`.

Long-term memory keeps provenance, confidence, a fingerprint and a status for every fact. Identical
facts are confirmed rather than duplicated; contradictions are recorded for review; cleanup merges
duplicates and archives stale weak facts; and `memory explain` answers "why do you believe this?"
with the source, the history and any conflict.

```bash
desktop-assistant memory list
desktop-assistant memory explain <memory-id>
desktop-assistant memory cleanup
```

## Safety and control

Every tool call passes a policy built from settings, not code. Mutating actions wait for approval,
dry-run previews them, and a hash-chained audit log records what happened and why.

```bash
desktop-assistant approvals              # what is waiting
desktop-assistant approve <id>
desktop-assistant reject <id>
desktop-assistant audit --verify         # is the record intact?
desktop-assistant alerts
desktop-assistant data summary
desktop-assistant data export backup.json --files
desktop-assistant data delete --yes      # permanent, verified, includes the audit
```

- **Untrusted content**: documents, emails and tool output are scanned for instruction-like text,
  wrapped as data, and reported in warnings; content can never silently drive a write.
- **Policy**: per-assistant allowed tools, workspaces and daily spend; actions listed in
  `require_approval` wait for the user, and a write proposed after reading untrusted content always
  needs approval.
- **Dry-run**: `POST /api/v1/assistants/task/messages {"message": "...", "dry_run": true}` returns
  the exact action and arguments without executing.
- **Audit**: append-only hash chain; `/api/v1/audit/verify` names the first altered entry.
- **PII**: emails, phones, IBANs, cards and postcodes become stable conversation-scoped tokens
  before any model call and are restored locally.
- **Alerts**: unusual spend and unusually large indexing runs raise an alert once per day.
- **Data control**: JSON export; permanent deletion of every table, trace, log, upload and artifact,
  followed by VACUUM and a verification report. The threat review is in
  [`docs/API-THREAT-REVIEW.md`](docs/API-THREAT-REVIEW.md).

## Background work

`desktop-assistant api serve` also starts a small worker pool and the scheduler. Jobs live in
SQLite, so a queued or running job survives a restart: an expired lease is reclaimed and counts as
a failed attempt. Retries use exponential backoff with jitter and a maximum attempt count; a job
that keeps failing becomes `dead`, stays visible, and can be requeued.

```bash
desktop-assistant jobs stats                 # counts, oldest ready job
desktop-assistant jobs list --status dead    # what needs attention
desktop-assistant jobs retry <job-id>
desktop-assistant jobs cancel <job-id>
```

Work that arrives while the process was off follows each schedule's policy: `run_late` (reminders),
`drop`, or `merge` (the daily briefing). Schedules reuse the calendar's local-time rules, so a
07:00 briefing stays at 07:00 across a clock change.

Streaming is Server-Sent Events: `POST /api/v1/streams` returns a job and an events URL,
`GET /api/v1/jobs/{id}/events` sends chunks as they appear, and closing the connection cancels the
job. `GET /api/v1/events` is one feed for all background work. Uploads resume by offset, are checked
for size, checksum and content type, and can be cancelled; a finished upload is imported by a job.

The queue can be paused globally or per kind (`POST /api/v1/queue/pause`), and every job state
change is recorded in the run trace and in the job's attempt history.

## Storage

Records live in `<data_dir>/assistant.db` (SQLite, `0600`, inside the `0700` data directory). The
database is opened through repositories, so callers work with record objects and never write SQL.
There are eight record kinds: projects, tasks, events, notes, conversations, messages, workflows
and long-term memories.

Every record has `version`, `created_at`, `updated_at` and `deleted_at`. Deleting is soft: the row
is hidden, recoverable for `trash_retention_days`, then erased by retention.

### Links and deletion

| Link | Rule |
| --- | --- |
| conversation -> messages | Deleting a conversation hides its messages with it and restoring brings back exactly those. Messages deleted separately stay deleted. Purging cascades (`ON DELETE CASCADE`) |
| project -> tasks, events, notes | Deleting a project changes nothing for its items: they stay visible and linked. Purging the project sets their `project_id` to NULL (`ON DELETE SET NULL`) |
| workflow, memory | No outgoing links |

### History and restore

Every create, update, delete and restore appends a row to `record_history` in the same transaction,
with before and after snapshots. History is append-only: restoring an earlier version applies it as
a new version, so the restore itself is auditable.

```bash
uv run desktop-assistant db history note <id>
uv run desktop-assistant db restore note <id> --from-version 2
```

### Search

Full-text search covers notes (title and body), tasks (title and details) and messages (content)
through SQLite FTS5, kept in sync by triggers. Soft-deleted records never appear.

```bash
uv run desktop-assistant db search "flight midnight" --kind note --limit 5
```

### Two writers

Writes are optimistic: an update states the version it read, and a stale version raises a conflict
instead of overwriting. Notes also offer a three-way merge that combines edits to different lines
and refuses overlapping edits with `<<<<<<< ours` markers. SQLite runs in WAL mode with a 5 second
busy timeout, so a background writer queues rather than failing.

### Schema changes

Migrations are ordered, recorded in `schema_migrations` with a checksum, and verified on open:
editing an applied migration is refused. Reversal is available where it is honest, and refuses
without `--yes` because dropping a table erases its rows.

```bash
uv run desktop-assistant db status
uv run desktop-assistant db migrate
uv run desktop-assistant db downgrade --to 1 --yes
```

### Retention

Three things expire; live user content never does. Preview first, erase with `--apply`.

| Category | Default window |
| --- | --- |
| Records deleted by the user | `trash_retention_days` (30) |
| Change history entries | `history_retention_days` (365) |
| Observability run traces | `observability_retention_days` (30) |

```bash
uv run desktop-assistant db retention          # what would be erased
uv run desktop-assistant db retention --apply  # erase it
```

## Observability

Each run is recorded under `<data_dir>/observability/runs/<run_id>/` as `run.json` (run metadata),
`events.jsonl` (one JSON event per line) and `summary.json` (aggregates). A `latest` pointer file
names the most recent run, so tooling does not have to scan directories.

Every event carries a timestamp, run id, sequence number, event name, status, `duration_ms`,
`cost_usd` and an `attrs` map. `uv run desktop-assistant demo` writes one real run with four
events - including a deliberate failure recorded as `status: error` - so the layout can be
inspected without a model or a network connection. Values that look like secrets are redacted before they are
written, so credentials never reach a trace. No external tracing or telemetry tool is used.

## Logging

The console shows human-readable lines. The file log at `<data_dir>/logs/app.log` holds JSON lines
and rotates by size. Known secrets are scrubbed from both sinks, so an API key passed in the
environment cannot appear in a log line.

## Secrets policy

- Keys come from environment variables only; they are never written to a config file.
- `.env` is ignored by git, and only `.env.example` with empty placeholders is committed.
- Nothing sensitive is written to logs or observability records.
- `git status` must stay clean of secrets and of the local data directory before every commit.

## Project layout

```
desktop-agent/
├── config/config.example.toml   # documented example configuration
├── docs/                        # milestone plans and ADRs
├── src/desktop_assistant/       # the package (config/, observability/, storage/,
│                                # services/, api/, jobs/, llm/, assistants/,
│                                # knowledge/, workflows/, safety/) + runtime.py
├── tests/                       # pytest suite, all against temporary data
├── .env.example                 # documented environment placeholders
├── pyproject.toml               # packaging, pytest and ruff configuration
└── README.md
```

## Tests

```bash
uv run pytest
uv run ruff check .
```

The suite runs locally and needs no credentials or network access. Every test uses a temporary
data directory and a temporary database; no test touches real user data.

## Milestones

| Milestone | Status      |
| --------- | ----------- |
| M1        | done        |
| M2        | done        |
| M3        | done        |
| M4        | done        |
| M5        | done        |
| M6        | done        |
| M7        | done        |
| M8        | done        |
| M9        | not started |
| M10       | not started |

M1 covers configuration, logging, observability and the CLI. M2 covers SQLite storage, migrations,
history, search and retention. M3 covers the service layer, the loopback API, auth, workspaces,
idempotency, recurrence, limits, hooks and request traces. M4 covers the job queue, workers,
schedules, streaming, resumable uploads, caching and job traces. M5 covers the model registry, the
gateway with retries, fallback and cost accounting, and the chat, personal, calendar and task
assistants. M6 covers folder indexing, hybrid retrieval, cited answers, contradictions and the
retrieval evaluation. M7 covers durable workflows (meeting, presentation, email) and long-term
memory with provenance, conflicts and cleanup. M8 covers injection defence, the policy engine,
approvals, dry-run, the audit chain, PII redaction, alerts and checked data deletion. Later
milestones are not started.
