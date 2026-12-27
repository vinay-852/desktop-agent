"""The first assistants: conversation, memory, tools and the step budget."""

from __future__ import annotations

import json
from dataclasses import replace

from desktop_assistant.assistants import build_assistants
from desktop_assistant.llm import Gateway
from desktop_assistant.runtime import Runtime
from support.fakes import FakeChatModel


def make(runtime: Runtime, name: str, responses: list[str], *, steps: int = 4):
    settings = replace(
        runtime.settings_provider(),
        llm_retries=0,
        model_fallbacks=[],
        default_model="primary",
        llm_max_steps=steps,
    )
    if runtime.models.get("primary") is None:
        runtime.models.add("primary", "openai", "fake-primary", input_price=1.0, output_price=2.0)
    runtime.models.set_default("primary")
    fake = FakeChatModel(responses=responses, usage_in=100, usage_out=50)
    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: fake,
        sleep=lambda _seconds: None,
        require_keys=False,
    )
    assistants = build_assistants(gateway, runtime.services, lambda: settings)
    return assistants[name], fake


def test_chat_replies_and_persists_the_conversation(runtime: Runtime) -> None:
    assistant, _fake = make(runtime, "chat", ['{"reply": "Hello Diego"}'])
    result = assistant.reply("Hi there")
    assert result.reply == "Hello Diego"
    assert result.model == "primary"
    assert result.cost_usd > 0
    messages = runtime.services.conversations.messages(result.conversation_id)
    assert [(m.role, m.content) for m in messages] == [
        ("user", "Hi there"),
        ("assistant", "Hello Diego"),
    ]


def test_conversation_continues_with_the_same_id(runtime: Runtime) -> None:
    assistant, _fake = make(runtime, "chat", ['{"reply": "first"}', '{"reply": "second"}'])
    first = assistant.reply("one")
    second = assistant.reply("two", conversation_id=first.conversation_id)
    assert second.conversation_id == first.conversation_id
    messages = runtime.services.conversations.messages(first.conversation_id)
    assert [m.content for m in messages] == ["one", "first", "two", "second"]


def test_conversation_survives_a_restart(runtime: Runtime, data_dir) -> None:
    assistant, _fake = make(runtime, "chat", ['{"reply": "kept"}'])
    result = assistant.reply("remember this")
    settings = runtime.settings_provider()
    reopened = Runtime.open(data_dir, lambda: settings, runtime.recorder)
    try:
        messages = reopened.services.conversations.messages(result.conversation_id)
        assert [m.content for m in messages] == ["remember this", "kept"]
    finally:
        reopened.close()


def test_personal_assistant_remembers_a_preference(runtime: Runtime) -> None:
    assistant, _fake = make(
        runtime,
        "personal",
        [
            json.dumps({"action": "remember", "args": {"content": "prefers short answers"}}),
            json.dumps({"reply": "Noted."}),
        ],
    )
    result = assistant.reply("I prefer short answers")
    assert result.tools_used == ["remember"]
    memories = runtime.services.memories.list()
    assert [memory.content for memory in memories] == ["prefers short answers"]


def test_memories_are_in_the_system_prompt(runtime: Runtime) -> None:
    runtime.services.memories.remember(content="never schedule Fridays", kind="preference")
    assistant, fake = make(runtime, "personal", ['{"reply": "ok"}'])
    assistant.reply("hello")
    assert "never schedule Fridays" in fake.seen_system[0]


def test_calendar_assistant_creates_an_event(runtime: Runtime) -> None:
    assistant, _fake = make(
        runtime,
        "calendar",
        [
            json.dumps(
                {
                    "action": "create_event",
                    "args": {
                        "title": "Move meeting",
                        "starts_at": "2026-12-18T10:00:00Z",
                        "ends_at": "2026-12-18T11:00:00Z",
                    },
                }
            ),
            json.dumps({"reply": "Moved to Friday at 10:00."}),
        ],
    )
    result = assistant.reply("move my meeting to Friday")
    assert result.tools_used == ["create_event"]
    # A write asks first: nothing exists until the approval is given.
    assert runtime.services.calendar.list() == []
    pending = runtime.approvals.list(status="pending")
    assert [item.action for item in pending] == ["create_event"]
    runtime.approvals.approve(pending[0].id)
    events = runtime.services.calendar.list()
    assert [event.title for event in events] == ["Move meeting"]


def test_task_assistant_creates_and_completes(runtime: Runtime) -> None:
    assistant, _fake = make(
        runtime,
        "task",
        [
            json.dumps({"action": "create_task", "args": {"title": "Write the report"}}),
            json.dumps({"reply": "Added."}),
        ],
    )
    result = assistant.reply("add a task to write the report")
    assert result.tools_used == ["create_task"]
    # The task waits for approval before it is created.
    assert runtime.services.tasks.list() == []
    pending = runtime.approvals.list(status="pending")
    assert [item.action for item in pending] == ["create_task"]
    runtime.approvals.approve(pending[0].id)
    tasks = runtime.services.tasks.list()
    assert [task.title for task in tasks] == ["Write the report"]

    assistant, _fake = make(
        runtime,
        "task",
        [
            json.dumps({"action": "complete_task", "args": {"task_id": tasks[0].id}}),
            json.dumps({"reply": "Done."}),
        ],
    )
    assistant.reply("mark it done")
    # Completing a task asks too, so approve the second request.
    second = runtime.approvals.list(status="pending")
    assert [item.action for item in second] == ["complete_task"]
    runtime.approvals.approve(second[0].id)
    assert runtime.services.tasks.get(tasks[0].id).status == "done"


def test_step_budget_forces_an_answer(runtime: Runtime) -> None:
    action = json.dumps({"action": "list_tasks", "args": {}})
    assistant, _fake = make(
        runtime, "task", [action, action, '{"reply": "here is what I found"}'], steps=2
    )
    result = assistant.reply("what is on my list?")
    assert result.reply == "here is what I found"
    assert len(result.tools_used) == 2


def test_plain_text_answer_is_accepted(runtime: Runtime) -> None:
    assistant, _fake = make(runtime, "chat", ["Just a normal answer."])
    assert assistant.reply("hi").reply == "Just a normal answer."


def test_unknown_tool_falls_back_to_a_reply(runtime: Runtime) -> None:
    assistant, _fake = make(
        runtime,
        "task",
        [json.dumps({"action": "delete_everything", "args": {}}), json.dumps({"reply": "no"})],
    )
    result = assistant.reply("do something odd")
    assert result.tools_used == []
    assert "delete_everything" in result.reply
