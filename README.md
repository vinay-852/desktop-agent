# Local Desktop Assistant

A local-first backend for a desktop assistant. Everything runs on your machine: configuration,
logging, run traces and (from later milestones) storage and model calls stay in a local data
directory, and secrets are read from the environment only. This repository delivers milestone
**M1, foundation only**: a stdlib-only Python package with layered configuration, structured
logging, local observability and a CLI. M1 performs **no network activity at all** - no HTTP
server, no database, no LLM call.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/) for environment and dependency management

## Quickstart

```bash
uv sync                              # create .venv and install the dev dependencies
uv run desktop-assistant doctor      # check the environment and data directory
uv run desktop-assistant config show # print the resolved configuration
uv run desktop-assistant demo        # write one local run trace to the data directory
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
| `config_watch_interval_s`      | `2.0`     | Config re-read interval, seconds    |
| `llm_model`                    | `""`      | Provider model name, from M5        |
| `llm_base_url`                 | `""`      | Optional OpenAI-compatible base URL |

`log_level` accepts DEBUG, INFO, WARNING, ERROR or CRITICAL.

Two values are deliberately not file settings: `llm_api_key` is environment-only
(`DA_LLM_API_KEY`), and `data_dir` is chosen with `DA_DATA_DIR` or `--data-dir`. Validate a file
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
├── docs/                        # design notes and ADRs
├── src/desktop_assistant/       # the package (config/, observability/)
├── tests/                       # pytest suite
├── .env.example                 # documented environment placeholders
├── pyproject.toml               # packaging, pytest and ruff configuration
└── README.md
```

## Tests

```bash
uv run pytest
uv run ruff check .
```

The suite runs locally and needs no credentials or network access.

## Milestones

| Milestone | Status      |
| --------- | ----------- |
| M1        | done        |
| M2        | not started |
| M3        | not started |
| M4        | not started |
| M5        | not started |
| M6        | not started |
| M7        | not started |
| M8        | not started |
| M9        | not started |
| M10       | not started |

M1 covers configuration, logging, observability and the CLI. Later milestones are not started.
