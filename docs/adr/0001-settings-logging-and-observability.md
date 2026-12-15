# ADR-0001: Settings, logging and observability foundation

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M1 (Foundation and Python core)
- **Supersedes:** none

## Context

The Local Desktop Assistant is a local-first backend for a single user's machine. The brief
requires that configuration, logs and run traces stay on the device, that secrets never reach a
file, and that no external service, agent or collector is part of the design. M1 is the
foundation every later milestone builds on: M2 adds SQLite storage, M3 an HTTP API, M5 model
calls. Each of those will read settings, write logs and emit events through the interfaces
defined here, so the choices below are expensive to reverse once M2 starts.

Constraints that shape the decision:

- Python 3.11+ with a **stdlib-only runtime**. Dependencies are development-only (`pytest`, `ruff`).
- **No network activity at all** in M1, and no reliance on anything that needs a daemon.
- One **data directory** owns all local state and is created with tight permissions.
- Settings arrive from several places, and a user must be able to see which one won.

## Decisions

1. **Layered settings with fail-fast aggregate validation.** Precedence is built-in defaults <
   TOML config file < environment (`DA_` prefix) < CLI flags. All layers are merged, then the
   result is validated once; every problem is collected and raised as a single `ConfigError` that
   names the offending setting and the layer it came from. Unknown keys are rejected with a "did
   you mean" suggestion. The config file is found by first match in `--config`, `$DA_CONFIG`,
   `<data_dir>/config.toml`, `./config/config.toml`.
2. **TOML via `tomllib` rather than YAML or JSON.** It is in the standard library from 3.11, has
   comments, and maps onto typed values without a parser dependency or an indentation trap.
3. **Secrets are environment-only.** `llm_api_key` (`DA_LLM_API_KEY`) is never a file setting and
   is never printed, logged or recorded. Redaction runs on both log sinks and on every
   observability write, so a key cannot reach disk through a trace either. Its non-secret
   companions, `llm_model` and `llm_base_url`, are ordinary file settings reserved for M5 and are
   inert in M1.
4. **Runtime reload limited to a declared safe set.** A watcher thread polls the config file
   modification time every `config_watch_interval_s`. Reload-safe: every setting except
   `data_dir` and `llm_api_key` (the set is derived as `all settings - restart-required`).
   Restart-required: `data_dir`, `llm_api_key`. A reload re-validates the whole stack and applies
   only on success; a failed reload keeps the last good settings and reports the problems.
5. **Stdlib `logging` with dual sinks and a redaction filter.** The console gets human-readable
   text (or JSON when `log_format=json`); the file at `<data_dir>/logs/app.log` always gets JSON
   lines, rotated by size with a bounded backup count. Every line carries the run id.
6. **First-party JSONL observability recorder, not an external tool.** Each run writes
   `<data_dir>/observability/runs/<run_id>/{run.json,events.jsonl,summary.json}` plus a `latest`
   pointer. Events carry `seq`, ISO-8601 UTC timestamp, `run_id`, `name`, `status`, `level`,
   `duration_ms`, `cost_usd` and `attrs`; a `span` context manager records duration and marks
   `status=error` with the exception type when something raises. A `NullRecorder` keeps callers
   free of `None` checks when recording is disabled.
7. **File permissions `0700` for the data directory and `0600` for files in it.** Local state is
   per-user by construction, so the filesystem is the first access control.

## Alternatives considered

**Settings**

| Option | Rejected because |
| --- | --- |
| `pydantic-settings` | Pulls pydantic and its validation machinery into the runtime for eleven settings, against a stdlib-only runtime. |
| `Dynaconf` | Powerful layering, but a large dependency whose own file/env/CLI merge would duplicate and obscure the precedence this project must document exactly. |
| `environs` / `python-decouple` | Handle environment parsing only; the file layer, source attribution and aggregate error report would still be hand-written, so the dependency buys almost nothing. |
| Hand-rolled stdlib loader (chosen) | Small, testable, and the only way to produce one aggregated `ConfigError` with per-setting source attribution. |

**Logging**

| Option | Rejected because |
| --- | --- |
| `structlog` | A dependency for processor chaining the project does not need; the stdlib already gives levels, handlers, rotation and filters. |
| `loguru` | Convenient, but an extra dependency with its own sink model that would sit beside, not replace, stdlib logging used by libraries. |
| Hand-written file writer | Would reimplement rotation, level filtering and thread safety that `logging.handlers` provides and tests for free. |
| Stdlib `logging` (chosen) | Zero dependencies, dual sinks, `RotatingFileHandler` and a filter hook for redaction. |

**Observability**

| Option | Rejected because |
| --- | --- |
| OpenTelemetry SDK + local collector | Needs a collector process and an OTLP endpoint, i.e. an external tool and a network hop, both forbidden by the brief. |
| Prometheus client | Its pull model implies a listening HTTP endpoint and a scraper; M1 has no server and M3 owns the HTTP surface. |
| SQLite table | M2 owns storage; a schema now would need migrating before it is used, and runs are easier to inspect as files. |
| JSONL files per run (chosen) | Local, greppable, append-only, no dependency, and one folder per run is a natural unit for retention. |

## Consequences

**Positive**

- Zero runtime dependencies; the package installs and runs offline with no daemon, agent or
  collector.
- Precedence is explicit and visible: `config show` reports each value with its source, which
  makes configuration disputes diagnosable rather than mysterious.
- A broken config file cannot stop a running process, and a bad start-up config fails with every
  problem at once instead of one per run.
- Traces are plain files, so tests need no fixtures and a user can inspect a run with `cat`.
- Secrets have no path to disk: not in the config file, not in logs, not in traces.

**Negative**

- Validation, suggestion and redaction logic are ours to keep correct. Regex-based redaction is
  best-effort: it catches known secret shapes, not a novel one.
- TOML carries no schema, so the key registry, the example config and this document must be kept
  in sync by hand; a new setting touches three places.
- JSONL grows without bound until M2 adds pruning; `observability_retention_days` is a promise
  M1 records but does not keep.
- Polling the modification time is stale by up to `config_watch_interval_s` and can miss an edit
  that leaves the timestamp unchanged; a notification-based watcher is deliberately not used.
- Append-only writes are not crash-atomic beyond a single line, and there is no cross-process
  coordination because M1 assumes one process.

**Follow-ups for M2+**

- M2: SQLite storage plus a retention pruning job that honours `observability_retention_days`, and
  a `schema_version` in `run.json` before the event shape changes.
- M3: the HTTP API reads settings through the same loader so precedence stays single-sourced, and
  reload behaviour must be defined for in-flight requests.
- M5: `cost_usd` starts carrying real values; redaction moves to a shared helper once more secret
  types exist, and provider errors must be recorded as `status=error` spans rather than logged
  twice.
- Revisit the single-process assumption, with a lock file, when a second process becomes possible.
