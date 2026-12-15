"""Command line interface for the local desktop assistant.

The CLI is the human entry point to the foundation layer: it prints the resolved
configuration with the source of every value, validates it, applies live reloads,
checks the environment and writes one local observability trace.

:func:`main` never exits the process itself - it returns an exit code, so tests can
call it directly. Expected failures are reported as ``error:`` lines on stderr: ``2``
for configuration and usage problems, ``1`` for any other assistant error.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import secrets
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Any

from desktop_assistant import __version__
from desktop_assistant.api.app import Application
from desktop_assistant.api.routes import build_router
from desktop_assistant.api.server import ApiServer
from desktop_assistant.config import (
    ENV_PREFIX,
    RELOAD_SAFE,
    SOURCE_CLI,
    SOURCE_DEFAULTS,
    ConfigError,
    MissingSecretError,
    ReloadResult,
    Settings,
    SettingsManager,
    SettingsWatcher,
    configure_settings_manager,
)
from desktop_assistant.config.validation import unknown_key_problem
from desktop_assistant.errors import AssistantError, SchemaError, StorageError
from desktop_assistant.logging_setup import configure_logging, get_logger
from desktop_assistant.observability import Recorder, configure_recorder, latest_run_id
from desktop_assistant.observability.run import EVENTS_FILE, SUMMARY_FILE
from desktop_assistant.paths import ensure_data_dir, logs_dir, observability_root, resolve_data_dir
from desktop_assistant.runtime import Runtime
from desktop_assistant.services import Services
from desktop_assistant.storage import Storage
from desktop_assistant.storage.retention import RetentionPolicy

ENTITY_TYPES = (
    "project",
    "task",
    "event",
    "note",
    "conversation",
    "message",
    "workflow",
    "memory",
)


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command from ``argv`` (default: the process arguments) and return its code."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits for --help, --version and usage errors
        return exc.code if isinstance(exc.code, int) else 0
    try:
        return _dispatch(args)
    except ConfigError as exc:
        _print_problems(exc.problems)
        return 2
    except AssistantError as exc:
        _print_problems([str(exc)])
        return 2 if isinstance(exc, MissingSecretError) else 1


def _build_parser() -> argparse.ArgumentParser:
    """Build the command tree; the global flags are accepted at every level."""
    global_flags = _global_parser()
    parser = argparse.ArgumentParser(
        prog="desktop-assistant",
        description="Local-first desktop assistant: configuration, logging and run traces.",
        parents=[global_flags],
    )
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)

    config = commands.add_parser(
        "config",
        parents=[global_flags],
        help="inspect, validate and watch the configuration",
    )
    config_commands = config.add_subparsers(dest="config_command", metavar="command", required=True)
    show = config_commands.add_parser(
        "show",
        parents=[global_flags],
        help="print every resolved setting with the layer that supplied it",
    )
    show.add_argument(
        "--json", action="store_true", help="print one JSON object instead of columns"
    )
    show.add_argument(
        "--origins",
        action="store_true",
        help="accepted for symmetry: the source of every setting is always shown",
    )
    config_commands.add_parser(
        "check",
        parents=[global_flags],
        help="validate the configuration and report every problem",
    )
    config_commands.add_parser(
        "path",
        parents=[global_flags],
        help="print the config file path that would be used",
    )
    watch = config_commands.add_parser(
        "watch",
        parents=[global_flags],
        help="apply configuration changes live until Ctrl-C",
    )
    watch.add_argument(
        "--interval",
        type=float,
        metavar="SECONDS",
        help="poll interval in seconds (default: config_watch_interval_s)",
    )
    commands.add_parser(
        "doctor",
        parents=[global_flags],
        help="check python, configuration, data directory and git hygiene",
    )
    commands.add_parser(
        "demo",
        parents=[global_flags],
        help="write one local observability run trace",
    )
    _add_db_commands(commands, global_flags)
    _add_api_commands(commands, global_flags)
    _add_jobs_commands(commands, global_flags)
    _add_models_commands(commands, global_flags)
    _add_kb_commands(commands, global_flags)
    _add_workflow_commands(commands, global_flags)
    _add_safety_commands(commands, global_flags)
    return parser


def _add_safety_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register approvals, audit, alerts and data commands."""
    approvals = commands.add_parser(
        "approvals", parents=[global_flags], help="actions waiting for your approval"
    )
    approvals.add_argument("--status", default="pending")
    approve = commands.add_parser(
        "approve", parents=[global_flags], help="approve and run a pending action"
    )
    approve.add_argument("approval_id")
    reject = commands.add_parser("reject", parents=[global_flags], help="reject a pending action")
    reject.add_argument("approval_id")
    audit = commands.add_parser(
        "audit", parents=[global_flags], help="what the system did, and whether it was altered"
    )
    audit.add_argument("--limit", type=int, default=50)
    audit.add_argument("--action")
    audit.add_argument("--verify", action="store_true")
    alerts = commands.add_parser(
        "alerts", parents=[global_flags], help="unusual spend or file access"
    )
    alerts.add_argument("--status", default="open")
    alerts.add_argument("--ack", type=int, default=None)
    data = commands.add_parser(
        "data", parents=[global_flags], help="take your data out, or erase it"
    )
    data_commands = data.add_subparsers(dest="data_command", metavar="command", required=True)
    data_commands.add_parser("summary", parents=[global_flags], help="what exists")
    export = data_commands.add_parser(
        "export", parents=[global_flags], help="write a JSON export to a file"
    )
    export.add_argument("path")
    export.add_argument("--files", action="store_true", help="include workspace files")
    delete = data_commands.add_parser(
        "delete", parents=[global_flags], help="permanently erase everything"
    )
    delete.add_argument("--yes", action="store_true", help="confirm the deletion")
    delete.add_argument("--files", action="store_true", help="also delete workspace files")


def _add_workflow_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register the ``wf`` and ``memory`` groups."""
    wf = commands.add_parser("wf", parents=[global_flags], help="run multi-step workflows")
    wf_commands = wf.add_subparsers(dest="wf_command", metavar="command", required=True)
    meeting = wf_commands.add_parser(
        "meeting", parents=[global_flags], help="analyse a meeting transcript"
    )
    meeting.add_argument("--file", required=True)
    meeting.add_argument("--title", default="Meeting")
    presentation = wf_commands.add_parser(
        "presentation", parents=[global_flags], help="build an HTML presentation"
    )
    presentation.add_argument("topic")
    presentation.add_argument("--workspace")
    presentation.add_argument("--template", default=None)
    email = wf_commands.add_parser(
        "email", parents=[global_flags], help="draft a reply to an email"
    )
    email.add_argument("--file", required=True)
    listing = wf_commands.add_parser("list", parents=[global_flags], help="list runs")
    listing.add_argument("--kind")
    listing.add_argument("--status")
    show = wf_commands.add_parser("show", parents=[global_flags], help="show one run")
    show.add_argument("run_id")
    resume = wf_commands.add_parser("resume", parents=[global_flags], help="resume a run")
    resume.add_argument("run_id")
    replay = wf_commands.add_parser("replay", parents=[global_flags], help="replay a run")
    replay.add_argument("run_id")
    compare = wf_commands.add_parser("compare", parents=[global_flags], help="compare two runs")
    compare.add_argument("left")
    compare.add_argument("right")

    memory = commands.add_parser(
        "memory", parents=[global_flags], help="inspect and clean long-term memory"
    )
    memory_commands = memory.add_subparsers(dest="memory_command", metavar="command", required=True)
    memory_list = memory_commands.add_parser(
        "list", parents=[global_flags], help="list remembered facts"
    )
    memory_list.add_argument("--archived", action="store_true")
    explain = memory_commands.add_parser(
        "explain", parents=[global_flags], help="why does the assistant believe a fact?"
    )
    explain.add_argument("memory_id")
    memory_commands.add_parser(
        "cleanup", parents=[global_flags], help="merge duplicates and archive stale facts"
    )
    forget = memory_commands.add_parser("forget", parents=[global_flags], help="delete a fact")
    forget.add_argument("memory_id")


def _add_kb_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register the ``kb`` command group for the document index."""
    kb = commands.add_parser(
        "kb",
        parents=[global_flags],
        help="index and search the documents in your workspaces",
    )
    kb_commands = kb.add_subparsers(dest="kb_command", metavar="command", required=True)
    index = kb_commands.add_parser(
        "index", parents=[global_flags], help="index a workspace, or a path inside it"
    )
    index.add_argument("workspace")
    index.add_argument("--path", default="")
    kb_commands.add_parser(
        "status", parents=[global_flags], help="show documents, chunks and index health"
    )
    search = kb_commands.add_parser(
        "search", parents=[global_flags], help="show ranked passages with the reasons"
    )
    search.add_argument("question")
    search.add_argument("--workspace")
    search.add_argument("--k", type=int, default=None)
    ask = kb_commands.add_parser(
        "ask", parents=[global_flags], help="answer from documents, with sources"
    )
    ask.add_argument("question")
    ask.add_argument("--workspace")
    ask.add_argument("--k", type=int, default=None)
    ask.add_argument("--conflicts", action="store_true", help="also surface contradictions")
    rebuild = kb_commands.add_parser(
        "rebuild", parents=[global_flags], help="drop and rebuild one workspace's index"
    )
    rebuild.add_argument("workspace")
    eval_add = kb_commands.add_parser(
        "eval-add", parents=[global_flags], help="add a question to the retrieval evaluation"
    )
    eval_add.add_argument("question")
    eval_add.add_argument(
        "--path", action="append", required=True, help="expected document path; repeatable"
    )
    eval_run = kb_commands.add_parser(
        "eval", parents=[global_flags], help="measure recall and MRR on the question set"
    )
    eval_run.add_argument("--k", type=int, default=None)
    kb_commands.add_parser("eval-runs", parents=[global_flags], help="show past retrieval scores")


def _add_models_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register the ``models`` group and the ``chat`` command."""
    models = commands.add_parser(
        "models",
        parents=[global_flags],
        help="manage the models the assistant may call",
    )
    model_commands = models.add_subparsers(dest="models_command", metavar="command", required=True)
    model_commands.add_parser(
        "list", parents=[global_flags], help="list models, prices and the default"
    )
    add = model_commands.add_parser("add", parents=[global_flags], help="register a model")
    add.add_argument("name")
    add.add_argument("--provider", required=True)
    add.add_argument("--model-id", required=True)
    add.add_argument("--base-url", default="")
    add.add_argument("--input-price", type=float, default=0.0)
    add.add_argument("--output-price", type=float, default=0.0)
    add.add_argument("--context-window", type=int, default=0)
    add.add_argument("--strength", type=int, default=3)
    add.add_argument("--disabled", action="store_true")
    default = model_commands.add_parser(
        "default", parents=[global_flags], help="choose the default model"
    )
    default.add_argument("name")
    default.add_argument("--yes", action="store_true", help="accept warnings")
    model_commands.add_parser("providers", parents=[global_flags], help="providers and key status")
    costs = model_commands.add_parser(
        "costs", parents=[global_flags], help="total spend and per-model breakdown"
    )
    costs.add_argument("--since", help="ISO-8601 start of the window")
    chat = commands.add_parser(
        "chat",
        parents=[global_flags],
        help="send one message through an assistant",
    )
    chat.add_argument("message")
    chat.add_argument("--assistant", default="chat")
    chat.add_argument("--conversation")
    chat.add_argument("--model")


def _add_jobs_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register the ``jobs`` command group."""
    jobs = commands.add_parser(
        "jobs",
        parents=[global_flags],
        help="inspect and drive the background job queue",
    )
    job_commands = jobs.add_subparsers(dest="jobs_command", metavar="command", required=True)
    listing = job_commands.add_parser(
        "list", parents=[global_flags], help="list jobs, newest first"
    )
    listing.add_argument(
        "--status", choices=["queued", "running", "succeeded", "failed", "dead", "cancelled"]
    )
    listing.add_argument("--kind")
    listing.add_argument("--limit", type=int, default=50)
    job_commands.add_parser(
        "stats", parents=[global_flags], help="counts per status and the oldest ready job"
    )
    retry = job_commands.add_parser(
        "retry", parents=[global_flags], help="put a dead or failed job back in the queue"
    )
    retry.add_argument("job_id")
    cancel = job_commands.add_parser(
        "cancel", parents=[global_flags], help="cancel a queued or running job"
    )
    cancel.add_argument("job_id")
    run = job_commands.add_parser(
        "run", parents=[global_flags], help="run workers in the foreground until Ctrl-C"
    )
    run.add_argument("--with-scheduler", action="store_true", help="also fire scheduled jobs")


def _add_api_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register the ``api`` command group."""
    api = commands.add_parser(
        "api",
        parents=[global_flags],
        help="run and inspect the local HTTP API",
    )
    api_commands = api.add_subparsers(dest="api_command", metavar="command", required=True)
    api_commands.add_parser(
        "token",
        parents=[global_flags],
        help="print a fresh local API token to export as DA_API_TOKEN",
    )
    api_commands.add_parser(
        "routes",
        parents=[global_flags],
        help="list the HTTP routes the API serves",
    )
    serve = api_commands.add_parser(
        "serve",
        parents=[global_flags],
        help="serve the local API on loopback until Ctrl-C",
    )
    serve.add_argument("--port", type=int, metavar="PORT", help="override api_port")


def _add_db_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    global_flags: argparse.ArgumentParser,
) -> None:
    """Register the ``db`` command group."""
    db = commands.add_parser(
        "db",
        parents=[global_flags],
        help="inspect and maintain the local SQLite database",
    )
    db_commands = db.add_subparsers(dest="db_command", metavar="command", required=True)
    db_commands.add_parser(
        "status", parents=[global_flags], help="show applied and pending schema versions"
    )
    migrate = db_commands.add_parser(
        "migrate", parents=[global_flags], help="apply pending schema migrations"
    )
    migrate.add_argument("--to", type=int, metavar="VERSION", help="stop at this version")
    downgrade = db_commands.add_parser(
        "downgrade", parents=[global_flags], help="reverse migrations above a version"
    )
    downgrade.add_argument("--to", type=int, metavar="VERSION", required=True)
    downgrade.add_argument(
        "--yes",
        action="store_true",
        help="confirm the reversal; dropping a table erases the rows in it",
    )
    search = db_commands.add_parser(
        "search", parents=[global_flags], help="full-text search notes, tasks and messages"
    )
    search.add_argument("query")
    search.add_argument(
        "--kind",
        action="append",
        choices=["note", "task", "message"],
        help="restrict to one kind; repeatable",
    )
    search.add_argument("--limit", type=int, default=20, metavar="N")
    history = db_commands.add_parser(
        "history", parents=[global_flags], help="print the change history of one record"
    )
    history.add_argument("entity_type", choices=ENTITY_TYPES)
    history.add_argument("entity_id")
    restore = db_commands.add_parser(
        "restore", parents=[global_flags], help="reapply an earlier version of a record"
    )
    restore.add_argument("entity_type", choices=ENTITY_TYPES)
    restore.add_argument("entity_id")
    restore.add_argument(
        "--from-version",
        type=int,
        required=True,
        metavar="VERSION",
        help="the version to reapply",
    )
    retention = db_commands.add_parser(
        "retention", parents=[global_flags], help="show what retention would erase"
    )
    retention.add_argument(
        "--apply", action="store_true", help="erase the expired items instead of only listing them"
    )


def _global_parser() -> argparse.ArgumentParser:
    """Return the parent parser holding the flags accepted before and after a command."""
    # SUPPRESS defaults keep a flag set before the command from being reset by the
    # subparser, which shares these action objects but never sees the flag itself.
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--config",
        metavar="PATH",
        default=argparse.SUPPRESS,
        help="use this config file instead of the search order",
    )
    parser.add_argument(
        "--data-dir",
        metavar="PATH",
        default=argparse.SUPPRESS,
        help="use this data directory instead of the platform default",
    )
    parser.add_argument(
        "--log-level",
        metavar="LEVEL",
        default=argparse.SUPPRESS,
        help="override log_level for this run",
    )
    parser.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        default=argparse.SUPPRESS,
        help="override any setting for this run; repeatable, e.g. --set log_format=json",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"desktop-assistant {__version__}",
        help="print the version and exit",
    )
    return parser


def _dispatch(args: argparse.Namespace) -> int:
    """Run the command named by ``args``."""
    overrides = _cli_overrides(args)
    config_file = _config_file(args)
    if args.command == "doctor":
        return _cmd_doctor(config_file, overrides)
    if args.command == "demo":
        return _cmd_demo(config_file, overrides)
    manager = configure_settings_manager(config_file=config_file, cli_overrides=overrides)
    if args.command == "api":
        return _cmd_api(manager, args)
    if args.command == "jobs":
        return _cmd_jobs(manager, args)
    if args.command == "models":
        return _cmd_models(manager, args)
    if args.command == "chat":
        return _cmd_chat(manager, args)
    if args.command == "kb":
        return _cmd_kb(manager, args)
    if args.command == "wf":
        return _cmd_wf(manager, args)
    if args.command == "memory":
        return _cmd_memory(manager, args)
    if args.command in ("approvals", "approve", "reject", "audit", "alerts", "data"):
        return _cmd_safety(manager, args)
    if args.command == "db":
        return _cmd_db(manager, args)
    if args.config_command == "show":
        return _cmd_config_show(manager, as_json=args.json)
    if args.config_command == "check":
        return _cmd_config_check(manager)
    if args.config_command == "path":
        return _cmd_config_path(manager)
    return _cmd_config_watch(manager, args.interval)


def _config_file(args: argparse.Namespace) -> Path | None:
    """Return the explicit config file given on the command line, if any."""
    raw = getattr(args, "config", None)
    return Path(raw).expanduser() if raw else None


def _cli_overrides(args: argparse.Namespace) -> dict[str, Any]:
    """Merge ``--data-dir``, ``--log-level`` and ``--set`` pairs into the CLI overrides.

    Values stay strings: the settings validators coerce them, so a bad value is
    reported by the same code that validates the file and the environment.
    """
    overrides: dict[str, Any] = {}
    for item in getattr(args, "set", None) or ():
        name, separator, value = item.partition("=")
        name = name.strip()
        if not separator or not name:
            raise ConfigError([f"--set expects KEY=VALUE; got {item!r}"])
        if name not in Settings.field_names():
            raise ConfigError([unknown_key_problem(name, SOURCE_CLI, Settings.field_names())])
        overrides[name] = value
    # --data-dir is a flag of its own, but it is the same layer as --set, so it must
    # reach the manager as an override or DA_DATA_DIR would outrank it.
    data_dir = getattr(args, "data_dir", None)
    if data_dir:
        overrides["data_dir"] = data_dir
    log_level = getattr(args, "log_level", None)
    if log_level is not None:
        overrides["log_level"] = log_level
    return overrides


def _resolved_data_dir(overrides: Mapping[str, Any]) -> Path:
    """Resolve the data directory without settings, mirroring the manager's precedence."""
    raw = overrides.get("data_dir") or os.environ.get(f"{ENV_PREFIX}DATA_DIR")
    return resolve_data_dir(raw)


def _print_problems(problems: Sequence[str]) -> None:
    """Report each problem on its own line on stderr."""
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)


def _text_value(value: Any) -> str:
    """Render one setting for the aligned text view, without embedded spaces."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    if value == "":
        return '""'
    return str(value)


def _cmd_config_show(manager: SettingsManager, as_json: bool) -> int:
    """Print every resolved setting, redacted, with the layer that supplied it."""
    values = manager.settings.as_dict()
    origins = dict(manager.origins)
    if as_json:
        payload = {
            "config_file": str(manager.config_file) if manager.config_file else None,
            "data_dir": str(manager.data_dir),
            "settings": values,
            "origins": origins,
        }
        print(json.dumps(payload, indent=2))
        return 0
    name_width = max(len(name) for name in values)
    value_width = max(len(_text_value(value)) for value in values.values())
    for name, value in values.items():
        source = origins.get(name, SOURCE_DEFAULTS)
        print(f"{name:<{name_width}}  {_text_value(value):<{value_width}}  {source}")
    return 0


def _cmd_config_check(manager: SettingsManager) -> int:
    """Report that the whole configuration validated, naming the file in use."""
    # A broken configuration never reaches this function: building the manager raises
    # ConfigError with every problem, which main reports before returning 2.
    print("configuration OK")
    if manager.config_file is not None:
        print(f"config file: {manager.config_file}")
    else:
        print("no config file found (using defaults, environment and flags)")
    return 0


def _cmd_config_path(manager: SettingsManager) -> int:
    """Print the config file in use, or say that none was found."""
    print(
        manager.config_file
        if manager.config_file is not None
        else "none (using defaults, environment and flags)"
    )
    return 0


def _cmd_config_watch(manager: SettingsManager, interval: float | None) -> int:
    """Apply configuration changes live until Ctrl-C."""
    if interval is not None and interval <= 0:
        raise ConfigError([f"--interval must be greater than zero; got {interval}"])
    configure_logging(manager.settings)
    print(f"watching {_watch_target(manager)} (Ctrl-C to stop)", flush=True)
    idle_s = 0.5  # a sleep loop keeps this thread able to receive Ctrl-C
    watcher = SettingsWatcher(
        manager, interval_s=interval, on_change=partial(_report_reload, manager)
    )
    watcher.start()
    try:
        while True:
            time.sleep(idle_s)
    except KeyboardInterrupt:
        pass
    finally:
        watcher.stop()
    return 0


def _watch_target(manager: SettingsManager) -> str:
    """Describe what is being polled: the config file, or the locations searched for one."""
    if manager.config_file is not None:
        return str(manager.config_file)
    return ", ".join(str(path) for path in manager.config_candidates())


def _report_reload(manager: SettingsManager, result: ReloadResult) -> None:
    """Print one line per change, or the problems that kept the last good settings."""
    if result.problems:
        _print_problems(result.problems)
        return
    logging_changed = False
    for name, (old, new) in result.changed.items():
        if name in result.requires_restart:
            print(f"restart required: {name}", flush=True)
        elif name in RELOAD_SAFE:
            print(f"applied: {name} {_text_value(old)} -> {_text_value(new)}", flush=True)
            if name.startswith("log_"):
                logging_changed = True
    if logging_changed:
        # Re-install the handlers so the new level, format and rotation take effect now.
        configure_logging(manager.settings)


def _cmd_doctor(config_file: Path | None, overrides: Mapping[str, Any]) -> int:
    """Run every environment, configuration and data-directory check."""
    checks: list[tuple[str, str, str | None]] = []
    # platform rather than sys.version_info: the check is the point, not the interpreter
    # that is running it, and it reports the version it tested in the same place.
    major, minor, *rest = platform.python_version_tuple()
    python_version = ".".join((major, minor, *rest))
    if (int(major), int(minor)) >= (3, 11):
        checks.append(("ok", f"python {python_version}", None))
    else:
        checks.append(("fail", "python", f"3.11 or newer is required; found {python_version}"))

    manager: SettingsManager | None = None
    try:
        manager = configure_settings_manager(config_file=config_file, cli_overrides=overrides)
    except ConfigError as exc:
        for problem in exc.problems:
            checks.append(("fail", "configuration", problem))
    else:
        found = str(manager.config_file) if manager.config_file else "no config file found"
        checks.append(("ok", "configuration valid", found))

    data_dir = manager.data_dir if manager is not None else _resolved_data_dir(overrides)
    data_dir_ok = False
    try:
        ensure_data_dir(data_dir)
    except ConfigError as exc:
        for problem in exc.problems:
            checks.append(("fail", "data directory", problem))
    else:
        data_dir_ok = True
        checks.append(("ok", f"data directory {data_dir} ({_mode(data_dir)})", None))

    if manager is not None and data_dir_ok:
        try:
            configure_logging(manager.settings)
        except (ConfigError, OSError) as exc:
            checks.append(("fail", "logging", str(exc)))
        checks.extend(_check_database(manager))

    checks.append(_check_writable_dir("log directory", logs_dir(data_dir)))

    observability = observability_root(data_dir)
    status, label, detail = _check_writable_dir("observability", observability)
    if status == "ok":
        latest = latest_run_id(data_dir)
        detail = f"latest run {latest}" if latest else "no runs recorded yet"
    checks.append((status, label, detail))

    if manager is not None:
        key_set = bool(manager.settings.llm_api_key)
    else:
        key_set = bool(os.environ.get(f"{ENV_PREFIX}LLM_API_KEY", "").strip())
    if key_set:
        checks.append(("ok", "llm api key set (DA_LLM_API_KEY)", None))
    else:
        checks.append(
            ("note", "llm api key", "DA_LLM_API_KEY is not set; no key is needed before M5")
        )

    checks.append(_check_git_hygiene())

    for status, label, detail in checks:
        print(_render_check(status, label, detail))
    counts = Counter(status for status, _, _ in checks)
    print(
        f"summary: {counts['ok']} ok, {counts['note']} note, "
        f"{counts['skipped']} skipped, {counts['fail']} failed"
    )
    return 1 if counts["fail"] else 0


def _check_workspaces(manager: SettingsManager) -> list[tuple[str, str, str | None]]:
    """Report each configured workspace and whether it is usable."""
    checks: list[tuple[str, str, str | None]] = []
    for name, raw_path in sorted(manager.settings.workspaces.items()):
        root = Path(raw_path).expanduser()
        if not root.exists():
            checks.append(("note", f"workspace {name}", f"{root} does not exist yet"))
        elif not os.access(root, os.W_OK):
            checks.append(("fail", f"workspace {name}", f"{root} is not writable"))
        else:
            checks.append(("ok", f"workspace {name} {root}", None))
    return checks


def _cmd_api(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Generate a token, list routes, or serve the local API."""
    if args.api_command == "token":
        print(secrets.token_urlsafe(32))
        print("export DA_API_TOKEN=<the token above>", file=sys.stderr)
        return 0
    if args.api_command == "routes":
        return _api_routes(manager)
    return _api_serve(manager, args.port)


def _api_routes(manager: SettingsManager) -> int:
    """Print every route the API serves."""
    with Services.open(manager.data_dir, manager.settings) as services:
        router = build_router(services, manager.settings)
        for method, path in router.routes():
            print(f"{method:<7} {path}")
    return 0


def _api_serve(manager: SettingsManager, port: int | None) -> int:
    """Serve the local API until Ctrl-C, on loopback only."""
    settings = manager.settings
    if not settings.api_token:
        raise ConfigError(
            [
                "the API needs a token: run 'desktop-assistant api token', then "
                "export DA_API_TOKEN=<token>"
            ]
        )
    if port is not None and not 1 <= port <= 65535:
        raise ConfigError([f"--port must be between 1 and 65535; got {port}"])
    recorder = configure_recorder(
        settings.data_dir,
        enabled=settings.observability_enabled,
        meta={"component": "api"},
    )
    configure_logging(settings, recorder.run.run_id)
    runtime = Runtime.open(settings.data_dir, lambda: manager.settings, recorder=recorder)
    application = Application(
        runtime.services,
        settings,
        build_router(runtime.services, settings),
        recorder=recorder,
        runtime=runtime,
        settings_provider=lambda: manager.settings,
    )
    server = ApiServer(application, settings.api_host, port or settings.api_port)
    runtime.start()
    print(f"listening on {server.url} (loopback only)")
    print(f"explorer: {server.url}/")
    print(f"workers: {settings.workers}; queue: {runtime.queue.stats()['total']} job(s)")
    print("token: export DA_API_TOKEN=<token>  (run 'desktop-assistant api token')")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        runtime.close()
        recorder.close()
    return 0


def _check_database(manager: SettingsManager) -> list[tuple[str, str, str | None]]:
    """Open the local database and report schema version, pending work and integrity."""
    try:
        storage = Storage.open(manager.data_dir)
    except (SchemaError, StorageError, OSError) as exc:
        return [("fail", "database", str(exc))]
    try:
        pending = storage.db.pending()
        version = max(
            (entry.version for entry in storage.schema_status() if not entry.pending), default=0
        )
        if pending:
            return [("fail", f"database {storage.db.path}", f"{len(pending)} migration(s) pending")]
        integrity = storage.db.integrity()
        if integrity != "ok":
            return [("fail", "database integrity", integrity)]
        counts = ", ".join(
            f"{name} {repository.count()}"
            for name, repository in (
                ("tasks", storage.tasks),
                ("notes", storage.notes),
                ("events", storage.events),
                ("conversations", storage.conversations),
            )
        )
        return [("ok", f"database {storage.db.path}", f"schema {version}; {counts}")]
    finally:
        storage.close()


def _mode(path: Path) -> str:
    """Return the permission bits of ``path`` as an octal string."""
    try:
        return oct(path.stat().st_mode & 0o777)
    except OSError:
        return "unknown"


def _check_writable_dir(label: str, path: Path) -> tuple[str, str, str | None]:
    """Create ``path`` if needed and report whether it is writable."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return ("fail", label, f"cannot create {path}: {exc.strerror or exc}")
    if not os.access(path, os.W_OK):
        return ("fail", label, f"{path} is not writable")
    return ("ok", f"{label} {path}", None)


def _check_git_hygiene() -> tuple[str, str, str | None]:
    """Report whether the local data directory or ``.env`` is tracked by git."""
    try:
        completed = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "data", ".env"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return ("skipped", "git hygiene", "git is not available")
    if completed.returncode not in (0, 1):
        # 128 and friends mean "not a repository" (or another fatal error), not a match.
        return ("skipped", "git hygiene", "the working directory is not a git repository")
    tracked = completed.stdout.split()
    if tracked:
        # --error-unmatch still lists the paths it did match, so trust stdout over the code.
        return ("fail", "git hygiene", f"tracked by git: {', '.join(tracked)}")
    return ("ok", "git hygiene", "data/ and .env are not tracked")


def _render_check(status: str, label: str, detail: str | None) -> str:
    """Render one doctor line as ``ok   <check>`` or ``FAIL <check>: <detail>``."""
    prefix = {"ok": "ok  ", "note": "note", "fail": "FAIL", "skipped": "skipped"}[status]
    line = f"{prefix} {label}"
    return f"{line}: {detail}" if detail else line


def _cmd_demo(config_file: Path | None, overrides: Mapping[str, Any]) -> int:
    """Record one local observability run and report where it was written."""
    manager = configure_settings_manager(config_file=config_file, cli_overrides=overrides)
    recorder = configure_recorder(
        manager.data_dir,
        enabled=manager.settings.observability_enabled,
        meta={"command": "demo"},
    )
    # Reading .run materialises the run, so the log lines carry its id.
    configure_logging(manager.settings, recorder.run.run_id)
    log = get_logger(__name__)
    with recorder.span("demo.workflow") as workflow:
        workflow.set_attr("steps", 3)
        log.info("demo: configuration resolved", extra={"log_level": manager.settings.log_level})
        with recorder.span("demo.model-call") as call:
            # Illustrative figure only: M1 makes no model calls, so nothing is billed.
            call.add_cost(0.0004)
        try:
            with recorder.span("demo.failure"):
                raise RuntimeError("demonstration failure")
        except RuntimeError:
            pass  # the span already recorded status=error; the demo carries on
    recorder.close()
    return _report_demo(manager, recorder)


def _report_demo(manager: SettingsManager, recorder: Recorder) -> int:
    """Print where the demo run was written and what it recorded."""
    run_dir = recorder.run_dir
    # A disabled recorder still knows the run id but never creates the directory, so
    # the setting, not run_dir, decides whether there is anything to report.
    if not manager.settings.observability_enabled or run_dir is None:
        print("observability is disabled (observability_enabled=false): no run was written")
        return 0
    print(f"run directory: {run_dir}")
    print(f"events: {recorder.event_count}")
    print(f"total cost: ${recorder.total_cost_usd:.6f}")
    print(f"latest run: {latest_run_id(manager.data_dir)}")
    print(f"inspect: {run_dir / EVENTS_FILE} and {run_dir / SUMMARY_FILE}")
    return 0


def _cmd_db(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Open the local database and run one maintenance or inspection command."""
    # Schema commands must see the database as it is; data commands need it migrated.
    auto_migrate = args.db_command not in {"status", "migrate", "downgrade"}
    with Storage.open(manager.data_dir, migrate=auto_migrate) as storage:
        command = args.db_command
        if command == "status":
            return _db_status(storage)
        if command == "migrate":
            return _db_migrate(storage, args.to)
        if command == "downgrade":
            return _db_downgrade(storage, args.to, args.yes)
        if command == "search":
            return _db_search(storage, args.query, args.kind, args.limit)
        if command == "history":
            return _db_history(storage, args.entity_type, args.entity_id)
        if command == "restore":
            return _db_restore(storage, args.entity_type, args.entity_id, args.from_version)
        return _db_retention(manager, storage, apply=args.apply)


def _db_status(storage: Storage) -> int:
    """Print the schema ledger with applied and pending versions."""
    status = storage.schema_status()
    applied = max((entry.version for entry in status if not entry.pending), default=0)
    print(f"database: {storage.db.path}")
    print(f"schema version: {applied} (latest {status[-1].version})")
    for entry in status:
        state = "pending" if entry.pending else f"applied {entry.applied_at}"
        print(f"  {entry.version}  {entry.name:<20} {state}")
    return 0


def _db_migrate(storage: Storage, target: int | None) -> int:
    """Apply pending migrations and report each one."""
    ran = storage.migrate(target)
    if not ran:
        print("schema is up to date")
        return 0
    for migration in ran:
        print(f"applied {migration.version} {migration.name}")
    return 0


def _db_downgrade(storage: Storage, target: int, confirmed: bool) -> int:
    """Reverse migrations above ``target``; refuses without ``--yes``."""
    if not confirmed:
        _print_problems([f"downgrading to version {target} can erase data; pass --yes to confirm"])
        return 2
    undone = storage.downgrade(target)
    if not undone:
        print(f"already at schema version {target}")
        return 0
    for migration in undone:
        print(f"reversed {migration.version} {migration.name}")
    return 0


def _db_search(storage: Storage, query: str, kinds: list[str] | None, limit: int) -> int:
    """Print full-text matches with a snippet of the matching text."""
    hits = storage.search(query, kinds=kinds, limit=limit)
    if not hits:
        print(f"no matches for {query!r}")
        return 0
    for hit in hits:
        print(f"{hit.kind:<8} {hit.id}  {hit.title}")
        if hit.snippet:
            print(f"         {hit.snippet}")
    return 0


def _db_history(storage: Storage, entity_type: str, entity_id: str) -> int:
    """Print every recorded version of one record, oldest first."""
    records = storage.history(entity_type, entity_id)
    if not records:
        print(f"no history for {entity_type} {entity_id}")
        return 0
    for entry in records:
        changed = _changed_fields(entry.before, entry.after)
        print(f"v{entry.version:<3} {entry.change_kind:<8} {entry.changed_at}  {changed}")
    return 0


def _changed_fields(before: Mapping[str, Any] | None, after: Mapping[str, Any] | None) -> str:
    """Describe which fields a history entry changed."""
    if before is None:
        return "created"
    if after is None:
        return "deleted"
    names = sorted(
        name
        for name in set(before) | set(after)
        if name not in {"updated_at", "version"} and before.get(name) != after.get(name)
    )
    return ", ".join(names) or "no field changed"


def _db_restore(storage: Storage, entity_type: str, entity_id: str, version: int) -> int:
    """Reapply an earlier version as a new version and report the result."""
    record = storage.restore_version(entity_type, entity_id, version)
    print(
        f"restored {entity_type} {entity_id} from version {version} "
        f"as version {getattr(record, 'version', '?')}"
    )
    return 0


def _db_retention(manager: SettingsManager, storage: Storage, *, apply: bool) -> int:
    """Show what retention covers, and erase it only when asked."""
    policy = RetentionPolicy(
        trash_days=manager.settings.trash_retention_days,
        history_days=manager.settings.history_retention_days,
        run_days=manager.settings.observability_retention_days,
    )
    actions = storage.apply_retention(policy) if apply else storage.retention_plan(policy)
    verb = "erased" if apply else "would erase"
    for action in actions:
        print(f"{verb} {action.count} {action.description}")
    if not apply:
        print("nothing was erased; run with --apply to erase")
    return 0


def _cmd_jobs(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Inspect the queue, retry or cancel a job, or run workers in the foreground."""
    command = args.jobs_command
    if command == "run":
        return _jobs_run(manager, with_scheduler=args.with_scheduler)
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        if command == "list":
            jobs = runtime.queue.list(status=args.status, kind=args.kind, limit=max(1, args.limit))
            for job in jobs:
                print(
                    f"{job.id}  {job.status:<9} {job.kind:<15} "
                    f"attempt {job.attempts}/{job.max_attempts}  {job.created_at}"
                )
            if not jobs:
                print("no jobs")
            return 0
        if command == "stats":
            stats = runtime.queue.stats()
            print(f"total: {stats['total']}")
            for status, count in stats["counts"].items():
                print(f"  {status:<9} {count}")
            print(f"oldest ready: {stats['oldest_ready'] or 'none'}")
            return 0
        if command == "retry":
            job = runtime.queue.retry(args.job_id)
            print(f"requeued {job.id} ({job.kind})")
            return 0
        job = runtime.queue.cancel(args.job_id)
        print(f"cancel requested for {job.id} ({job.status})")
        return 0
    finally:
        runtime.close()


def _jobs_run(manager: SettingsManager, *, with_scheduler: bool) -> int:
    """Run workers in the foreground so their output and traces are visible."""
    recorder = configure_recorder(
        manager.data_dir,
        enabled=manager.settings.observability_enabled,
        meta={"component": "jobs"},
    )
    configure_logging(manager.settings, recorder.run.run_id)
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings, recorder=recorder)
    runtime.queue.recover_expired()
    runtime.runner.start()
    if with_scheduler:
        runtime.scheduler.start()
    print(f"workers: {manager.settings.workers} (Ctrl-C to stop)")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        runtime.close()
        recorder.close()
    return 0


def _cmd_models(manager: SettingsManager, args: argparse.Namespace) -> int:
    """List, add and choose models, or show what has been spent."""
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        command = args.models_command
        if command == "list":
            default = runtime.models.default()
            for model in runtime.models.list():
                marker = "*" if model.name == default else " "
                key = "key" if runtime.models.key_for(model) is not None else "no key"
                print(
                    f"{marker} {model.name:<20} {model.provider:<10} {model.model_id:<24} "
                    f"in ${model.input_price:.2f}/M out ${model.output_price:.2f}/M "
                    f"strength {model.strength}/5 {key}"
                )
            return 0
        if command == "add":
            model = runtime.models.add(
                name=args.name,
                provider=args.provider,
                model_id=args.model_id,
                base_url=args.base_url,
                input_price=args.input_price,
                output_price=args.output_price,
                context_window=args.context_window,
                strength=args.strength,
                enabled=not args.disabled,
            )
            print(f"added {model.name} ({model.provider}/{model.model_id})")
            return 0
        if command == "default":
            record = runtime.models.require(args.name)
            if not record.enabled:
                raise ConfigError([f"model {record.name!r} is disabled"])
            if runtime.models.key_for(record) is None:
                raise ConfigError([f"model {record.name!r} has no API key configured"])
            current = runtime.models.get(runtime.models.default())
            warnings: list[str] = []
            if current is not None and current.name != record.name:
                if record.strength > current.strength:
                    warnings.append(f"stronger than {current.name}")
                if record.output_price > current.output_price * 1.5:
                    warnings.append(f"more expensive than {current.name}")
            if warnings and not args.yes:
                raise ConfigError([*warnings, "pass --yes to accept the change"])
            runtime.models.set_default(record.name)
            print(f"default model: {record.name}")
            return 0
        if command == "providers":
            for provider in runtime.models.providers():
                key = "key set" if provider["key_configured"] else "no key"
                print(
                    f"{provider['provider']:<12} {key:<9} {provider['key_variable']:<28} "
                    f"{', '.join(provider['models']) or '-'}"
                )
            return 0
        totals = runtime.call_log.totals(since=args.since)
        print(f"calls: {totals['calls']} ({totals['failed']} failed)")
        print(f"tokens: {totals['tokens_in']} in, {totals['tokens_out']} out")
        print(f"total: ${totals['cost_usd']:.6f}")
        for row in totals["by_model"]:
            print(f"  {row['model']:<24} ${row['cost_usd']:.6f} ({row['calls']} calls)")
        return 0
    finally:
        runtime.close()


def _cmd_chat(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Send one message through an assistant and print the answer and cost."""
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        assistant = runtime.assistants.get(args.assistant)
        if assistant is None:
            raise ConfigError([f"unknown assistant {args.assistant!r}"])
        reply = assistant.reply(args.message, conversation_id=args.conversation, model=args.model)
        print(reply.reply)
        print(
            f"\n[{reply.model} | {reply.tokens_in} in, {reply.tokens_out} out | "
            f"${reply.cost_usd:.6f} | conversation {reply.conversation_id}]",
            file=sys.stderr,
        )
        return 0
    finally:
        runtime.close()


def _cmd_kb(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Index, search, answer and evaluate over the document store."""
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        command = args.kb_command
        if command == "index":
            summary = runtime.knowledge.index(args.workspace, args.path)
            print(
                f"indexed {summary['indexed']}, unchanged {summary['unchanged']}, "
                f"skipped {summary['skipped']}, removed {summary['removed']}, "
                f"chunks {summary['chunks']}"
            )
            for error in summary["errors"][:5]:
                print(f"error: {error['path']}: {error['error']}", file=sys.stderr)
            return 0
        if command == "status":
            status = runtime.knowledge.status()
            print(
                f"documents: {status['documents']}  chunks: {status['chunks']}  "
                f"fts rows: {status['fts_rows']}  consistent: {status['consistent']}"
            )
            for state, count in sorted(status["by_status"].items()):
                print(f"  {state:<9} {count}")
            for document in status["documents_detail"][:20]:
                print(
                    f"  {document['status']:<8} {document['workspace']}/{document['path']} "
                    f"({document['chunks']} chunks)"
                )
            return 0
        if command == "search":
            results = runtime.knowledge.search(args.question, workspace=args.workspace, k=args.k)
            if not results:
                print("no passages matched")
                return 0
            for item in results:
                why = item.why
                print(
                    f"{item.score:.4f}  {item.path}  "
                    f"[keyword {why.get('keyword_rank')}, semantic {why.get('semantic_rank')}, "
                    f"phrase {why.get('phrase_bonus')}, title {why.get('title_bonus')}]"
                )
                print(f"    {item.text[:160].replace(chr(10), ' ')}")
            return 0
        if command == "ask":
            answer = runtime.knowledge.ask(
                args.question,
                workspace=args.workspace,
                k=args.k,
                check_conflicts=args.conflicts,
            )
            print(answer.text)
            if answer.sources:
                print("\nsources:")
                for source in answer.sources:
                    print(f"  [{source['n']}] {source['path']} (score {source['score']:.4f})")
            for conflict in answer.conflicts:
                print(
                    f"conflict: {conflict['document_a']} vs {conflict['document_b']}: "
                    f"{conflict['explanation']}"
                )
            return 0
        if command == "rebuild":
            summary = runtime.knowledge.rebuild(args.workspace)
            print(
                f"rebuilt {args.workspace}: {summary['indexed']} documents, "
                f"{summary['chunks']} chunks"
            )
            return 0
        if command == "eval-add":
            question_id = runtime.knowledge.add_eval_question(args.question, args.path)
            print(f"added evaluation question {question_id}")
            return 0
        if command == "eval":
            result = runtime.knowledge.eval_run(k=args.k)
            print(
                f"questions {result['questions']} at k={result['k']}: "
                f"recall {result['recall']:.3f}, MRR {result['mrr']:.3f}"
            )
            return 0
        runs = runtime.knowledge.eval_runs()
        if not runs:
            print("no evaluation runs yet")
            return 0
        for run in runs:
            print(
                f"{run['ran_at']}  k={run['k']}  questions={run['questions']}  "
                f"recall={run['recall']:.3f}  mrr={run['mrr']:.3f}"
            )
        return 0
    finally:
        runtime.close()


def _cmd_wf(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Submit, inspect and compare durable workflow runs."""
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        command = args.wf_command
        if command in ("meeting", "email"):
            text = Path(args.file).expanduser().read_text(encoding="utf-8")
            payload = (
                {"transcript": text, "title": args.title}
                if command == "meeting"
                else {"message": text}
            )
            run = runtime.workflows.submit(command, payload)
            print(f"run {run.id} queued ({command})")
            return 0
        if command == "presentation":
            payload = {
                "topic": args.topic,
                "workspace": args.workspace or next(iter(manager.settings.workspaces), ""),
                "template": args.template or manager.settings.presentation_template,
            }
            run = runtime.workflows.submit("presentation", payload)
            print(f"run {run.id} queued (presentation)")
            return 0
        if command == "list":
            for run in runtime.workflow_store.list(kind=args.kind, status=args.status, limit=50):
                print(
                    f"{run.id}  {run.kind:<12} {run.status:<9} "
                    f"{'partial' if run.partial else ''} {run.created_at}"
                )
            return 0
        if command == "show":
            run = runtime.workflows.require(args.run_id)
            print(
                json.dumps(
                    {
                        "id": run.id,
                        "kind": run.kind,
                        "status": run.status,
                        "result": run.result,
                        "error": run.error,
                        "steps": [step["node"] for step in runtime.workflow_store.steps(run.id)],
                    },
                    indent=2,
                    default=str,
                )
            )
            return 0
        if command == "resume":
            run = runtime.workflows.resume(args.run_id)
            print(f"resumed {run.id} ({run.status})")
            return 0
        if command == "replay":
            run = runtime.workflows.replay(args.run_id)
            print(f"replaying as {run.id}")
            return 0
        comparison = runtime.workflows.compare(args.left, args.right)
        print(json.dumps(comparison["differing_keys"], indent=2))
        return 0
    finally:
        runtime.close()


def _cmd_memory(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Inspect, explain and clean long-term memory."""
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        command = args.memory_command
        if command == "list":
            memories = runtime.services.memories.list(limit=200, include_archived=args.archived)
            for memory in memories:
                print(
                    f"{memory.id}  {memory.status:<8} conf {memory.confidence:.2f}  "
                    f"{memory.kind}/{memory.subject or '-'}: {memory.content[:80]}"
                )
            if not memories:
                print("no memories")
            return 0
        if command == "explain":
            print(
                json.dumps(runtime.services.memories.explain(args.memory_id), indent=2, default=str)
            )
            return 0
        if command == "cleanup":
            print(json.dumps(runtime.services.memories.cleanup()))
            return 0
        runtime.services.memories.forget(args.memory_id)
        print(f"forgot {args.memory_id}")
        return 0
    finally:
        runtime.close()


def _cmd_safety(manager: SettingsManager, args: argparse.Namespace) -> int:
    """Approvals, audit, alerts and data control."""
    runtime = Runtime.open(manager.data_dir, lambda: manager.settings)
    try:
        command = args.command
        if command == "approvals":
            approvals = runtime.approvals.list(args.status)
            for approval in approvals:
                print(
                    f"{approval.id}  {approval.status:<9} {approval.assistant:<10} "
                    f"{approval.action}  {approval.reason}"
                )
            if not approvals:
                print("no pending approvals")
            return 0
        if command == "approve":
            approval, result = runtime.approvals.approve(args.approval_id)
            print(json.dumps(result, indent=2, default=str))
            return 0
        if command == "reject":
            approval = runtime.approvals.reject(args.approval_id)
            print(f"rejected {approval.id}")
            return 0
        if command == "audit":
            if args.verify:
                print(json.dumps(runtime.audit.verify()))
                return 0
            for entry in runtime.audit.entries(limit=args.limit, action=args.action):
                print(
                    f"{entry['seq']:>4} {entry['at']} {entry['actor']:<10} "
                    f"{entry['action']:<20} {entry['outcome']:<6} {entry['target']}"
                )
            return 0
        if command == "alerts":
            if args.ack is not None:
                runtime.alerts.acknowledge(args.ack)
                print(f"acknowledged {args.ack}")
                return 0
            for alert in runtime.alerts.list(args.status):
                print(f"{alert['id']}  {alert['kind']:<12} {alert['message']}")
            return 0
        if args.data_command == "summary":
            print(json.dumps(runtime.data.summary(), indent=2, default=str))
            return 0
        if args.data_command == "export":
            bundle = runtime.data.export(include_files=args.files)
            Path(args.path).expanduser().write_text(
                json.dumps(bundle, indent=2, default=str), encoding="utf-8"
            )
            print(f"exported {sum(len(rows) for rows in bundle['tables'].values())} rows")
            return 0
        if not args.yes:
            raise ConfigError(["pass --yes to confirm permanent deletion"])
        result = runtime.data.purge("DELETE EVERYTHING", include_workspace_files=args.files)
        print(json.dumps(result["verification"], indent=2, default=str))
        return 0
    finally:
        runtime.close()
