# M1 - Foundation and Python core: plan

**Scope.** M1 delivers the offline foundation of the assistant: layered settings, structured
logging, a local observability recorder, the data directory and a CLI to inspect them. It is not
the product: no database, no HTTP surface, no model call and no network activity of any kind.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A secret reaches a log line, a trace or the repository | Medium | High | Redaction filter on both log sinks and on every observability write; `llm_api_key` is environment-only and never a file setting; `.env` ignored, `.env.example` holds empty placeholders; `git status` reviewed before commit |
| One bad setting crashes start-up or a running app | High | High | The whole layer stack is validated once and every problem is reported together in one `ConfigError` naming the setting and its source; a reload validates before it applies |
| Config drift: file, environment and CLI disagree and the user cannot tell which won | High | Medium | Fixed precedence, and `config show` prints each resolved value with the layer it came from |
| A misspelt TOML key is silently ignored, so an intended setting never takes effect | Medium | Medium | Unknown keys are rejected with a "did you mean" suggestion instead of being dropped |
| The data directory sits on a removable volume that is absent or read-only | Low | High | Path resolved per platform and created `0700` at start-up; `doctor` reports the resolved path and its writability so a bad location fails visibly |
| Log growth fills the disk | Medium | Medium | Size-based rotation (`log_rotate_bytes`) with a bounded `log_backup_count` |
| Observability slows the hot path | Low | Medium | One append per event to a local file, no network, no background exporter; `observability_enabled=false` removes it entirely |
| A later milestone breaks an M1 assumption | Medium | Medium | Reload-safe and restart-required sets are declared and tested; this ADR records the reasoning so M2-M10 can argue against it explicitly |

## Assumptions

1. Precedence is built-in defaults < TOML file < environment (`DA_` prefix) < CLI flags; the highest layer that sets a value wins, and every resolved value retains its source.
2. The config file is TOML, parsed with the standard-library `tomllib`. No YAML, no JSON.
3. CLI flags are `--config`, `--data-dir`, `--log-level` and repeatable `--set KEY=VALUE`; they win over the file and the environment for a single run without editing anything.
4. `llm_api_key` is environment-only (`DA_LLM_API_KEY`). It is never a file setting and is never printed, logged or recorded.
5. `data_dir` is environment/CLI only (`DA_DATA_DIR`, `--data-dir`) and defaults to the platform location: XDG on Linux, Application Support on macOS, `LOCALAPPDATA` on Windows.
6. The data directory is created `0700` and the files written inside it `0600`.
7. Every setting except `data_dir` and `llm_api_key` reloads live; those two require a restart because a path and a credential are bound at start-up. The reload-safe set is derived as `all settings - restart-required`, so a new setting cannot silently fall between the two.
8. Reload is a watcher thread polling the config file modification time every `config_watch_interval_s`. No filesystem-notification library.
9. An event is `seq`, ISO-8601 UTC timestamp, `run_id`, `name`, `status`, `level`, `duration_ms`, `cost_usd` and `attrs`. `duration_ms` and `cost_usd` are omitted when an event has none, so M5 can attach real model cost without a schema change.
10. A run is a folder `runs/<run_id>/` holding `run.json`, `events.jsonl` and `summary.json`, with a `latest` pointer file naming the newest run. Run ids are timestamp-sortable with a random suffix.
11. Retention is declared, not enforced: `observability_retention_days` is validated and recorded in M1, and pruning arrives with storage in M2.
12. Single process, single user. The only concurrency is the watcher thread; there is no lock file and no IPC.
13. M1 performs no network activity: no HTTP server, no telemetry, no LLM call. Everything works offline.
14. The runtime is stdlib-only; `pytest` and `ruff` are development dependencies installed by `uv`.

## What the brief does not tell us

- **Is `data_dir` a file setting?** No. A setting that moves the directory cannot live in a file found inside that directory, so it is environment/CLI only.
- **How is cost represented when nothing is billed?** `cost_usd` is optional and omitted when there is no cost; the field exists so M5 can attach real model cost without a schema change.
- **What does "safe to reload" mean?** The value can be applied to the live process without rebinding a path, a credential or an open resource. Anything that would invalidate an open handle is restart-required.
- **What happens on a failed reload?** The last good settings stay in force, the failure is logged and recorded, and the process keeps running. A broken file never takes the app down.
- **Which file wins when several exist?** First match in `--config`, `$DA_CONFIG`, `<data_dir>/config.toml`, `./config/config.toml`.
- **Are unknown keys an error or a warning?** An error with a suggestion: a silently ignored key is a setting the user believes is active.
- **Is there an API to inspect runs?** Not in M1. Runs are inspected as files, or produced with `demo`. HTTP arrives in M3.

## Definition of done

- [x] `uv run pytest` covers precedence, aggregated validation, unknown-key suggestion, reload safety, data-directory resolution and permissions, secret redaction in both sinks, event/summary structure and CLI behaviour; it is the evidence for every line below.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant doctor` reports the resolved data directory, its permissions and whether it is writable, and fails visibly when it is not.
- [x] `uv run desktop-assistant config show` prints every resolved setting with its source and no secret value.
- [x] `uv run desktop-assistant config check` accepts `config/config.example.toml` and rejects an unknown key with a "did you mean" suggestion.
- [x] `uv run desktop-assistant demo` writes `<data_dir>/observability/runs/<run_id>/` with `run.json`, `events.jsonl` and `summary.json`; the `latest` pointer names that run, timestamps are ISO-8601 UTC, and no secret appears in any run file or in `<data_dir>/logs/app.log`.
- [x] Editing a reload-safe setting while the process runs applies without restart, and an invalid edit leaves the previous values in force.
- [x] `git status --short` shows no `.env`, no data directory and no secret material.

## Out of scope for M1

- SQLite or any storage beyond the run files (M2), including retention pruning (M2).
- HTTP API, sockets or any listening port (M3).
- LLM, provider clients, prompts or streaming (M5).
- UI, installers, container images and CI pipelines.
- Authentication, multi-user support and remote telemetry.
