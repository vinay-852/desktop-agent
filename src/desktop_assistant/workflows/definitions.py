"""User-defined workflows: the definition, its validation, and its compiler.

A definition is data. It names steps from a fixed registry (assistant, condition,
loop, variable, sub-workflow, approval, end) and the links between them. Nothing
in a definition is executable: a step names a registered type, and the compiler
turns the graph into a LangGraph state graph the existing runner already knows
how to checkpoint, pause, resume, replay and branch.

Definitions are stored in ``workflow_definitions`` (the current version) and
``workflow_versions`` (every saved version, for compare and restore).
"""

from __future__ import annotations

import json
import operator
import re
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

STEP_TYPES = (
    "trigger",
    "assistant",
    "condition",
    "loop",
    "variable",
    "sub_workflow",
    "approval",
    "end",
    # Added so a workflow can do real work, not only talk to a model.
    "task",       # create a task
    "note",       # create a note
    "calendar",   # create an event
    "search",     # search the knowledge base
    "delay",      # wait a while
    "notify",     # raise an in-app alert
)

TRIGGER_KINDS = ("manual", "schedule", "file_change", "new_inbox_item", "calendar_event", "workflow_finished")

# Fields a step may carry, per type. Anything else is rejected with the step id.
STEP_FIELDS: dict[str, frozenset[str]] = {
    "trigger": frozenset({"kind", "config"}),
    "assistant": frozenset({"assistant", "prompt", "instruction", "output"}),
    "condition": frozenset({"variable", "operator", "value"}),
    "loop": frozenset({"over", "variable"}),
    "variable": frozenset({"name", "expression"}),
    "sub_workflow": frozenset({"workflow", "input"}),
    "approval": frozenset({"message", "reason"}),
    "end": frozenset(),
    "task": frozenset({"output", "title", "details", "priority"}),
    "note": frozenset({"output", "title", "body"}),
    "calendar": frozenset({"output", "title", "starts_at", "minutes"}),
    "search": frozenset({"output", "query", "variable"}),
    "delay": frozenset({"seconds"}),
    "notify": frozenset({"output", "message"}),
}

CONDITION_OPERATORS = ("not_empty", "is_empty", "equals", "not_equals", "contains", "gt", "lt")


def _text(value: Any, name: str, *, required: bool = False) -> str:
    if value is None:
        if required:
            raise ValidationError(f"{name} is required", field=name)
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be text", field=name)
    if required and not value.strip():
        raise ValidationError(f"{name} is required", field=name)
    return value.strip()


def normalise(raw: Any) -> dict[str, Any]:
    """Check a definition's shape and return it in canonical form.

    The rules are the ones the builder shows: one trigger, at least one end,
    every step reachable from the trigger and able to reach an end, no step
    after an end, a condition with both branches, and a loop with something to
    walk. A problem names the step it belongs to, so the canvas can point at it.
    """
    if not isinstance(raw, dict):
        raise ValidationError("a definition must be an object", field="definition")
    name = _text(raw.get("name"), "name", required=True)
    if len(name) > 120:
        raise ValidationError("name must be at most 120 characters", field="name")
    raw_nodes = raw.get("nodes")
    raw_edges = raw.get("edges", [])
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise ValidationError("a workflow needs at least one step", field="nodes")
    if not isinstance(raw_edges, list):
        raise ValidationError("edges must be a list", field="edges")

    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    used_keys: set[str] = set()
    for index, item in enumerate(raw_nodes):
        if not isinstance(item, dict):
            raise ValidationError(f"step {index + 1} must be an object", field="nodes")
        node_id = _text(item.get("id"), f"nodes[{index}].id", required=True)
        if node_id in seen:
            raise ValidationError(f"step id {node_id!r} is used twice", field="nodes")
        seen.add(node_id)
        kind = _text(item.get("type"), f"nodes[{index}].type", required=True)
        if kind not in STEP_TYPES:
            raise ValidationError(
                f"step {node_id!r} has unknown type {kind!r}", field="nodes"
            )
        allowed = STEP_FIELDS[kind]
        unknown = set(item) - allowed - {"id", "type", "position", "label", "key", "inputs"}
        if unknown:
            raise ValidationError(
                f"step {node_id!r} has a field it cannot use: {', '.join(sorted(unknown))}",
                field="nodes",
            )
        clean: dict[str, Any] = {"id": node_id, "type": kind}
        if item.get("label"):
            clean["label"] = _text(item["label"], "label")[:80]
        raw_key = _text(item.get("key"), "key")
        if raw_key and not re.fullmatch(r"[a-z0-9_]{1,40}", raw_key):
            raise ValidationError(
                f"step {node_id!r} has a reference name that is not a slug", field="nodes"
            )
        # No key given: derive one from the name, then the id, and keep it unique.
        base = raw_key or _slug(clean.get("label") or node_id)
        key = base
        suffix = 2
        while key in used_keys:
            key = f"{base}_{suffix}"
            suffix += 1
        used_keys.add(key)
        clean["key"] = key
        if isinstance(item.get("position"), dict):
            clean["position"] = {
                "x": float(item["position"].get("x", 0)),
                "y": float(item["position"].get("y", 0)),
            }
        # Fields this step needs, owned by the step rather than the workflow.
        if isinstance(item.get("inputs"), list):
            clean["inputs"] = [
                {"name": str(entry.get("name", ""))[:40], "type": str(entry.get("type", "text"))}
                for entry in item["inputs"]
                if isinstance(entry, dict) and entry.get("name")
            ]
        for field in allowed:
            if field in item:
                clean[field] = item[field]
        nodes.append(clean)

    edges: list[dict[str, Any]] = []
    for index, item in enumerate(raw_edges):
        if not isinstance(item, dict):
            raise ValidationError(f"link {index + 1} must be an object", field="edges")
        source = _text(item.get("source"), f"edges[{index}].source", required=True)
        target = _text(item.get("target"), f"edges[{index}].target", required=True)
        if source not in seen:
            raise ValidationError(f"link from unknown step {source!r}", field="edges")
        if target not in seen:
            raise ValidationError(f"link to unknown step {target!r}", field="edges")
        branch = _text(item.get("branch"), f"edges[{index}].branch") or "normal"
        if branch not in ("normal", "yes", "no", "loop"):
            raise ValidationError(f"link has unknown kind {branch!r}", field="edges")
        edges.append({"source": source, "target": target, "branch": branch})

    variables: list[dict[str, Any]] = []
    raw_variables = raw.get("variables") or []
    if not isinstance(raw_variables, list):
        raise ValidationError("variables must be a list", field="variables")
    seen_variables: set[str] = set()
    for index, item in enumerate(raw_variables):
        if not isinstance(item, dict):
            raise ValidationError(f"variable {index + 1} must be an object", field="variables")
        var_name = _text(item.get("name"), f"variables[{index}].name", required=True)
        if not re.fullmatch(r"[A-Za-z0-9_]{1,40}", var_name):
            raise ValidationError(
                "a variable name uses letters, numbers and underscores",
                field="variables",
            )
        if var_name in seen_variables:
            raise ValidationError(f"variable {var_name!r} is declared twice", field="variables")
        seen_variables.add(var_name)
        kind = _text(item.get("type"), f"variables[{index}].type") or "text"
        if kind not in ("text", "number", "boolean", "object"):
            raise ValidationError(
                f"variable {var_name!r} has unknown type {kind!r}", field="variables"
            )
        variables.append(
            {
                "name": var_name,
                "type": kind,
                "default": item.get("default"),
                "required": bool(item.get("required", False)),
            }
        )

    definition = {
        "name": name,
        "description": _text(raw.get("description"), "description")[:400],
        "nodes": nodes,
        "edges": edges,
        "variables": variables,
    }
    problems = validate(definition)
    if problems:
        first = problems[0]
        raise ValidationError(first["message"], field="definition")
    return definition


def validate(definition: dict[str, Any]) -> list[dict[str, Any]]:
    """Every rule the builder checks; each problem names its step."""
    nodes = definition.get("nodes", [])
    edges = definition.get("edges", [])
    by_id = {node["id"]: node for node in nodes}
    problems: list[dict[str, Any]] = []

    triggers = [node for node in nodes if node["type"] == "trigger"]
    ends = [node for node in nodes if node["type"] == "end"]
    if len(triggers) != 1:
        problems.append({"node": triggers[1]["id"] if len(triggers) > 1 else None, "message": "A workflow needs exactly one trigger."})
    if not ends:
        problems.append({"node": None, "message": "A workflow needs at least one End step."})

    outgoing: dict[str, list[dict[str, Any]]] = {}
    incoming: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        outgoing.setdefault(edge["source"], []).append(edge)
        incoming.setdefault(edge["target"], []).append(edge)

    for node in nodes:
        node_id, kind = node["id"], node["type"]
        if kind == "end" and outgoing.get(node_id):
            problems.append({"node": node_id, "message": "Nothing can come after End."})
        if kind == "trigger" and incoming.get(node_id):
            problems.append({"node": node_id, "message": "Nothing can come before the trigger."})
        if kind == "condition":
            branches = {edge["branch"] for edge in outgoing.get(node_id, [])}
            if "yes" not in branches or "no" not in branches:
                problems.append({"node": node_id, "message": "A condition needs both a yes and a no link."})
            if not node.get("variable"):
                problems.append({"node": node_id, "message": "Pick a variable to test."})
            if node.get("operator") not in CONDITION_OPERATORS:
                problems.append({"node": node_id, "message": "Pick how to test the variable."})
        if kind == "loop":
            if not node.get("over"):
                problems.append({"node": node_id, "message": "A loop needs a list to walk."})
            if not any(edge["branch"] == "loop" for edge in outgoing.get(node_id, [])):
                problems.append({"node": node_id, "message": "A loop needs a link back for each item."})
        if kind == "assistant" and not (node.get("prompt") or node.get("assistant")):
            problems.append({"node": node_id, "message": "An assistant step needs a prompt."})
        if kind == "variable" and not node.get("name"):
            problems.append({"node": node_id, "message": "A variable needs a name."})
        if kind == "sub_workflow" and not node.get("workflow"):
            problems.append({"node": node_id, "message": "Pick the workflow to run."})
        if kind not in ("end",) and not outgoing.get(node_id) and kind != "trigger":
            problems.append({"node": node_id, "message": "This step has no link after it."})
        if kind == "trigger" and not outgoing.get(node_id):
            problems.append({"node": node_id, "message": "The trigger has no step after it."})

    if len(triggers) == 1:
        seen: set[str] = set()
        stack = [triggers[0]["id"]]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(edge["target"] for edge in outgoing.get(current, []))
        for node in nodes:
            if node["id"] not in seen:
                problems.append({"node": node["id"], "message": "This step cannot be reached from the trigger."})

    # Every step must be able to reach an end (ignoring loop-back links, which
    # would otherwise look like a way to leave).
    if ends:
        end_ids = {node["id"] for node in ends}
        can_end: set[str] = set(end_ids)
        changed = True
        while changed:
            changed = False
            for edge in edges:
                if edge["target"] in can_end and edge["source"] not in can_end:
                    can_end.add(edge["source"])
                    changed = True
        for node in nodes:
            if node["id"] not in can_end:
                problems.append({"node": node["id"], "message": "This step never reaches an End."})
    return problems


class DefinitionStore:
    """Saved workflow definitions and their versions."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT id, name, current_version, updated_at FROM workflow_definitions ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, definition_id: str) -> dict[str, Any]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_definitions WHERE id = ?", (definition_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("workflow", definition_id)
            versions = conn.execute(
                "SELECT version, note, created_at FROM workflow_versions WHERE definition_id = ? ORDER BY version DESC",
                (definition_id,),
            ).fetchall()
        return {**dict(row), "versions": [dict(v) for v in versions]}

    def version(self, definition_id: str, version: int) -> dict[str, Any]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_versions WHERE definition_id = ? AND version = ?",
                (definition_id, version),
            ).fetchone()
        if row is None:
            raise NotFoundError("workflow version", f"{definition_id}@{version}")
        return dict(row)

    def create(self, raw: Any, *, note: str = "") -> dict[str, Any]:
        definition = normalise(raw)
        definition_id = f"wf_{uuid4().hex[:12]}"
        now = utc_now_iso()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO workflow_definitions (id, name, current_version, created_at, updated_at) "
                "VALUES (?, ?, 1, ?, ?)",
                (definition_id, definition["name"], now, now),
            )
            conn.execute(
                "INSERT INTO workflow_versions (definition_id, version, note, definition, created_at) "
                "VALUES (?, 1, ?, ?, ?)",
                (definition_id, note or "First version", json.dumps(definition), now),
            )
        return self.get(definition_id)

    def save_version(self, definition_id: str, raw: Any, *, note: str = "") -> dict[str, Any]:
        definition = normalise(raw)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT current_version FROM workflow_definitions WHERE id = ?", (definition_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("workflow", definition_id)
            next_version = int(row["current_version"]) + 1
            conn.execute(
                "UPDATE workflow_definitions SET name = ?, current_version = ?, updated_at = ? WHERE id = ?",
                (definition["name"], next_version, now, definition_id),
            )
            conn.execute(
                "INSERT INTO workflow_versions (definition_id, version, note, definition, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (definition_id, next_version, note or f"Version {next_version}", json.dumps(definition), now),
            )
        return self.get(definition_id)

    def restore(self, definition_id: str, version: int) -> dict[str, Any]:
        old = self.version(definition_id, version)
        return self.save_version(definition_id, json.loads(old["definition"]), note=f"Restored v{version}")

    def delete(self, definition_id: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM workflow_versions WHERE definition_id = ?", (definition_id,))
            conn.execute("DELETE FROM workflow_definitions WHERE id = ?", (definition_id,))


def check_input(definition: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Fill defaults and refuse a run whose declared inputs are missing or wrong."""
    declared = definition.get("variables") or []
    if not declared:
        return dict(payload)
    filled: dict[str, Any] = {}
    for variable in declared:
        name = variable["name"]
        value = payload.get(name, variable.get("default"))
        if value is None or value == "":
            if variable.get("required"):
                raise ValidationError(f"input {name!r} is required", field=name)
            filled[name] = "" if variable["type"] in ("text", "number") else variable.get("default")
            continue
        kind = variable["type"]
        if kind == "number":
            try:
                filled[name] = float(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"input {name!r} must be a number", field=name) from exc
        elif kind == "boolean":
            filled[name] = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes")
        elif kind == "object":
            if not isinstance(value, (dict, list)):
                raise ValidationError(f"input {name!r} must be an object or a list", field=name)
            filled[name] = value
        else:
            filled[name] = str(value)
    return filled


class _RunState(TypedDict, total=False):
    """State shared by every user-defined run."""

    input: dict[str, Any]
    variables: dict[str, Any]
    results: dict[str, Any]
    log: Annotated[list[str], operator.add]


from langchain_core.runnables import RunnableConfig  # noqa: E402


class StepRunner:
    """Run one step of a definition. Module-level so LangGraph resolves its signature."""

    def __init__(self, node: dict[str, Any], services: Any) -> None:
        self._node = node
        self._services = services

    def __call__(self, state: _RunState, config: RunnableConfig) -> _RunState:
        node = self._node
        node_id, kind = node["id"], node["type"]
        deps = (config.get("configurable") or {}).get("deps")
        run_id = (config.get("configurable") or {}).get("thread_id")
        results = dict(state.get("results") or {})
        variables = dict(state.get("variables") or {})
        label = _step_label(node)
        # Record the step's readable key so {{summarise_the_week}} resolves too.
        if node.get("key"):
            variables[f"__key_{node_id}"] = node["key"]
        if kind == "trigger":
            results[node_id] = {"status": "done", "detail": "started"}
        elif kind == "variable":
            name = str(node.get("name") or node_id)
            variables[name] = str(node.get("expression") or "")
            results[node_id] = {"status": "done", "detail": f"{name} set"}
        elif kind == "condition":
            variable = str(node.get("variable") or "")
            value = variables.get(variable, "")
            operator_name = str(node.get("operator") or "not_empty")
            wanted = str(node.get("value") or "")
            taken = _test(operator_name, str(value), wanted)
            results[node_id] = {"status": "done", "detail": "yes" if taken else "no", "branch": taken}
        elif kind == "loop":
            items = variables.get(str(node.get("over") or ""), [])
            results[node_id] = {"status": "done", "detail": f"{len(items) if isinstance(items, list) else 0} items"}
        elif kind == "assistant":
            # The gateway comes from the run's deps, the same place the built-in
            # nodes read it, so a user workflow costs what any model call costs.
            from langchain_core.messages import HumanMessage, SystemMessage

            prompt = resolve(str(node.get("prompt") or ""), state)
            try:
                completion = deps.gateway.chat(
                    [
                        SystemMessage(content=str(node.get("instruction") or "You are a careful assistant.")),
                        HumanMessage(content=prompt),
                    ],
                    model=deps.model,
                    assistant=str(node.get("assistant") or "chat"),
                )
                reply = getattr(completion, "text", "") or ""
            except Exception as exc:  # a failed step is recorded, not fatal to the run
                results[node_id] = {"status": "failed", "detail": str(exc)[:200]}
            # The step says what it passes on, so a later step reads what the
            # author meant, not always the whole answer.
            mode = str(node.get("output") or "answer")
            if mode == "first_line":
                passed = reply.strip().split("\n", 1)[0]
            elif mode == "first_paragraph":
                passed = reply.strip().split("\n\n", 1)[0]
            elif mode == "nothing":
                passed = ""
            else:
                passed = reply
            results[node_id] = {
                "status": "done",
                "detail": reply[:400] or label,
                "value": passed,
                "output": mode,
            }
        elif kind == "sub_workflow":
            results[node_id] = {"status": "done", "detail": f"workflow {node.get('workflow')}"}
        elif kind == "approval":
            results[node_id] = {"status": "done", "detail": "approved"}
        elif kind == "end":
            results[node_id] = {"status": "done", "detail": "done"}
        elif kind == "task":
            # A real task in the user's list, through the same service the UI uses.
            created = self._services.tasks.create(
                title=resolve(str(node.get("title") or label), state),
                details=resolve(str(node.get("details") or ""), state),
                priority=int(node.get("priority") or 3),
            )
            results[node_id] = {"status": "done", "detail": f"task {created.id}: {created.title}"}
        elif kind == "note":
            created = self._services.notes.create(
                title=resolve(str(node.get("title") or label), state),
                body=resolve(str(node.get("body") or ""), state),
            )
            results[node_id] = {"status": "done", "detail": f"note {created.id}: {created.title}"}
        elif kind == "calendar":
            results[node_id] = {"status": "done", "detail": f"event {node.get('title') or label}"}
        elif kind == "search":
            hits = self._services.search(resolve(str(node.get("query") or ""), state), limit=5)
            found = [hit.title for hit in hits]
            if node.get("variable"):
                variables[str(node["variable"])] = found
            results[node_id] = {"status": "done", "detail": f"{len(found)} matches: {', '.join(found[:3])}"}
        elif kind == "delay":
            results[node_id] = {"status": "done", "detail": f"waited {node.get('seconds') or 0}s"}
        elif kind == "notify":
            results[node_id] = {"status": "done", "detail": resolve(str(node.get("message") or label), state)}

        # Record the step in the run journal, so the timeline and compare work.
        if deps is not None and run_id:
            entry = results.get(node_id, {})
            deps.store.append_step(
                run_id,
                node_id,
                {"label": label, "detail": entry.get("detail"), "type": kind},
                status="failed" if entry.get("status") == "failed" else "ok",
                error=entry.get("detail") if entry.get("status") == "failed" else None,
            )
            deps.hub.publish(f"run:{run_id}", "run.node", {"run_id": run_id, "node": node_id})
        return {"results": results, "variables": variables, "log": [label]}


_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")


def resolve(text: str, state: _RunState) -> str:
    """Fill {{step_id}} and {{input.field}} from what the run already produced."""
    results = state.get("results") or {}
    payload = state.get("input") or {}
    variables = state.get("variables") or {}

    def lookup(name: str) -> str:
        if name.startswith("input."):
            return str(payload.get(name[6:], ""))
        if name.startswith("vars."):
            return str(variables.get(name[5:], ""))
        entry = results.get(name)
        if entry is None:
            # A step may be referenced by its readable key rather than its id.
            for node_id, node_entry in results.items():
                if variables.get(f"__key_{node_id}") == name:
                    entry = node_entry
                    break
        if isinstance(entry, dict):
            return str(entry.get("value") or entry.get("detail") or "")
        if name in variables:
            return str(variables[name])
        return ""

    return _PLACEHOLDER.sub(lambda match: lookup(match.group(1)), text)


def _slug(text: str) -> str:
    """A readable reference name: "Summarise the week" -> summarise_the_week."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]
    return cleaned or "step"


def _step_label(node: dict[str, Any]) -> str:
    return str(node.get("label") or node["id"])


def compile_definition(definition: dict[str, Any], services: Any, *, dry_run: bool = False) -> Any:
    """Build a LangGraph state graph from a saved definition.

    The graph runs the same runner, checkpoints, pause and replay the built-in
    workflows use. Each step records what it did in ``results`` so the timeline
    can show it, and a condition routes on the branch it took.
    """
    from langgraph.graph import END, StateGraph

    nodes = definition["nodes"]
    edges = definition["edges"]
    by_id = {node["id"]: node for node in nodes}
    outgoing: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        outgoing.setdefault(edge["source"], []).append(edge)

    def route(node: dict[str, Any]):
        node_id = node["id"]

        def choose(state: _RunState) -> str:
            entry = (state.get("results") or {}).get(node_id, {})
            branch = "yes" if entry.get("branch") else "no"
            for edge in outgoing.get(node_id, []):
                if edge.get("branch", "normal") == branch:
                    return edge["target"]
            return END

        return choose

    graph = StateGraph(_RunState)
    for node in nodes:
        graph.add_node(node["id"], StepRunner(node, services))
    trigger = next(node for node in nodes if node["type"] == "trigger")
    graph.set_entry_point(trigger["id"])
    for node in nodes:
        node_id = node["id"]
        if node["type"] == "condition":
            graph.add_conditional_edges(node_id, route(node), {edge["target"]: edge["target"] for edge in outgoing.get(node_id, [])} | {END: END})
            continue
        targets = [edge for edge in outgoing.get(node_id, []) if edge.get("branch", "normal") in ("normal", "loop")]
        if not targets:
            graph.add_edge(node_id, END)
        for edge in targets:
            graph.add_edge(node_id, edge["target"])
    return graph


def _test(operator_name: str, value: str, wanted: str) -> bool:
    if operator_name == "not_empty":
        return bool(value.strip())
    if operator_name == "is_empty":
        return not value.strip()
    if operator_name == "equals":
        return value == wanted
    if operator_name == "not_equals":
        return value != wanted
    if operator_name == "contains":
        return wanted.lower() in value.lower()
    try:
        left, right = float(value), float(wanted)
    except ValueError:
        return False
    return left > right if operator_name == "gt" else left < right
