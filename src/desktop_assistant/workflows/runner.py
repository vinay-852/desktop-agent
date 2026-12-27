"""Execute, resume, replay and branch workflow runs on the job queue.

LangGraph's SQLite checkpointer makes a run durable: a restarted process picks up the
same thread where it stopped. The run journal records every node, which is what the API
shows and what a branch is seeded from.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from desktop_assistant.errors import NotFoundError
from desktop_assistant.jobs.queue import JobQueue
from desktop_assistant.workflows.graphs import (
    GRAPHS,
    MEETING_MARKER,
    PermanentWorkflowError,
    WorkflowDeps,
    WorkflowPaused,
)
from desktop_assistant.workflows.store import WorkflowRun, WorkflowStore

WORKFLOW_KINDS = ("meeting", "presentation", "email")


class WorkflowRunner:
    """Own the lifecycle of multi-step runs."""

    def __init__(
        self,
        queue: JobQueue,
        store: WorkflowStore,
        services: Any,
        gateway: Any,
        hub: Any,
        settings_provider: Callable[[], Any],
    ) -> None:
        """Wire the runner to the queue, storage, services and gateway."""
        self._queue = queue
        self._store = store
        self._services = services
        self._gateway = gateway
        self._hub = hub
        self._settings = settings_provider

    def submit(self, kind: str, payload: dict[str, Any]) -> WorkflowRun:
        """Create a run and queue it."""
        if kind not in WORKFLOW_KINDS:
            raise ValueError(f"unknown workflow kind {kind!r}")
        run = self._store.create(kind, payload)
        self._enqueue(run.id)
        return run

    def submit_definition(
        self, definition_id: str, definition: dict[str, Any], payload: dict[str, Any]
    ) -> WorkflowRun:
        """Queue a run of a saved workflow, pinned to the version it started from."""
        run = self._store.create(
            f"user:{definition_id}",
            {"_input": payload, "_definition": definition},
        )
        self._enqueue(run.id)
        return run

    def _enqueue(self, run_id: str) -> None:
        self._queue.enqueue(
            "workflow.run",
            {"run_id": run_id},
            priority=8,
            idempotency_key=f"workflow:{run_id}:{self._store.require(run_id).status}",
        )

    def execute(self, run_id: str) -> dict[str, Any]:
        """Run or resume a workflow, checkpointing every node."""
        run = self._store.require(run_id)
        definition = run.input.get("_definition")
        if definition is None and run.kind not in GRAPHS:
            raise PermanentWorkflowError(f"unknown workflow kind {run.kind!r}")
        self._store.mark_running(run_id)
        deps = WorkflowDeps(
            gateway=self._gateway,
            services=self._services,
            store=self._store,
            hub=self._hub,
            settings=self._settings(),
            model=run.input.get("model"),
        )
        connection = sqlite3.connect(
            str(self._services.storage.db.path), check_same_thread=False, timeout=10
        )
        try:
            saver = SqliteSaver(connection)
            config = {"configurable": {"thread_id": run.thread_id, "deps": deps}}
            if definition is not None:
                from desktop_assistant.workflows.definitions import compile_definition

                graph = compile_definition(definition, self._services).compile(checkpointer=saver)
                state = graph.invoke({"input": dict(run.input.get("_input") or {})}, config)
            else:
                graph = GRAPHS[run.kind]().compile(checkpointer=saver)
                seed = run.input.get("_seed")
                if seed:
                    graph.update_state(config, seed)
                    state = graph.invoke(None, config)
                elif self._store.steps(run_id):
                    state = graph.invoke(None, config)
                else:
                    state = graph.invoke(run.input, config)
        except WorkflowPaused:
            self._store.finish(run_id, status="paused")
            return {"paused": True}
        except PermanentWorkflowError as exc:
            self._store.finish(run_id, status="failed", error=str(exc))
            return {"error": str(exc)}
        except Exception as exc:
            self._store.finish(run_id, status="failed", error=str(exc))
            raise
        finally:
            connection.close()
        result = state.get("result") or {
            "summary": state.get("summary"),
            "artifact_path": state.get("artifact_path"),
        }
        if definition is not None:
            # A user-defined run's result is what its steps produced.
            result = {
                "results": state.get("results") or {},
                "variables": state.get("variables") or {},
                "log": state.get("log") or [],
            }
        self._store.finish(
            run_id,
            status="succeeded",
            result=result,
            partial=bool(state.get("partial")),
        )
        return result

    def resume(self, run_id: str) -> WorkflowRun:
        """Requeue a paused or failed run; the checkpoint continues where it stopped."""
        run = self._store.require(run_id)
        if run.status not in ("paused", "failed", "queued"):
            raise ValueError(f"run {run_id} is {run.status}, not resumable")
        self._store.clear_pause(run_id)
        self._store._update(run_id, status="queued")
        self._queue.enqueue(
            "workflow.run",
            {"run_id": run_id},
            priority=8,
            idempotency_key=f"workflow:{run_id}:resume:{run.updated_at}",
        )
        return self._store.require(run_id)

    def pause(self, run_id: str) -> WorkflowRun:
        """Ask a running workflow to stop at the next node boundary."""
        return self._store.request_pause(run_id)

    def replay(self, run_id: str) -> WorkflowRun:
        """Run the same input again as a new run, linked to the original."""
        original = self._store.require(run_id)
        payload = {key: value for key, value in original.input.items() if key != "_seed"}
        run = self._store.create(original.kind, payload, parent_id=original.id)
        self._enqueue(run.id)
        return run

    def branch(
        self, run_id: str, changes: dict[str, Any], *, step: int | None = None
    ) -> WorkflowRun:
        """Start a new run from an earlier step, with changes applied on top."""
        original = self._store.require(run_id)
        seed: dict[str, Any] = {}
        branch_step = step
        steps = self._store.steps(run_id)
        if steps:
            chosen = next((item for item in steps if item["seq"] == step), steps[-1])
            seed = chosen["state"]
            branch_step = chosen["seq"]
        payload = {**original.input, **changes, "_seed": seed}
        run = self._store.create(
            original.kind, payload, parent_id=original.id, branch_of_step=branch_step
        )
        self._enqueue(run.id)
        return run

    def compare(self, left_id: str, right_id: str) -> dict[str, Any]:
        """Compare two runs side by side."""
        left = self._store.require(left_id)
        right = self._store.require(right_id)
        left_result = left.result or {}
        right_result = right.result or {}
        differing = sorted(
            key
            for key in set(left_result) | set(right_result)
            if left_result.get(key) != right_result.get(key)
        )
        return {
            "left": {
                "id": left.id,
                "status": left.status,
                "result": left_result,
                "partial": left.partial,
            },
            "right": {
                "id": right.id,
                "status": right.status,
                "result": right_result,
                "partial": right.partial,
            },
            "differing_keys": differing,
        }

    def meeting_trends(self) -> list[dict[str, Any]]:
        """Count commitments by owner and status across analysed meetings."""
        tasks = self._services.tasks.list(limit=1000)
        trends: dict[str, dict[str, int]] = {}
        for task in tasks:
            match = MEETING_MARKER.search(task.details or "")
            if not match:
                continue
            owner = match.group(3).strip() or "unknown"
            bucket = trends.setdefault(owner, {"open": 0, "done": 0, "total": 0})
            bucket["total"] += 1
            bucket["done" if task.status == "done" else "open"] += 1
        return [{"owner": owner, **counts} for owner, counts in sorted(trends.items())]

    def require(self, run_id: str) -> WorkflowRun:
        """Return a run or raise ``NotFoundError``."""
        run = self._store.get(run_id)
        if run is None:
            raise NotFoundError("workflow run", run_id)
        return run


__all__ = ["WORKFLOW_KINDS", "WorkflowRunner", "json", "re"]
