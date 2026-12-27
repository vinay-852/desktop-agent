"""Everything a running assistant needs: services, queue, workers and schedules.

The API server, the CLI and the tests all build a :class:`Runtime` instead of wiring
the pieces themselves, so there is one place where the background machinery starts
and stops in a defined order.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from desktop_assistant.assistants import build_assistants
from desktop_assistant.config import Settings
from desktop_assistant.jobs.cache import CacheStore
from desktop_assistant.jobs.queue import JobQueue
from desktop_assistant.jobs.runner import JobRunner
from desktop_assistant.jobs.scheduler import Scheduler
from desktop_assistant.jobs.streams import EventHub
from desktop_assistant.jobs.uploads import UploadService
from desktop_assistant.knowledge.embeddings import GatewayEmbedder, HashingEmbedder
from desktop_assistant.knowledge.indexer import Indexer
from desktop_assistant.knowledge.retrieval import Retriever
from desktop_assistant.knowledge.service import KnowledgeService
from desktop_assistant.knowledge.store import KnowledgeStore
from desktop_assistant.llm import CallLog, Gateway, ModelRegistry
from desktop_assistant.safety import (
    AlertService,
    ApprovalService,
    AuditLog,
    DataManager,
    PIIRedactor,
    Policy,
    SafetyMonitor,
)
from desktop_assistant.services import Services
from desktop_assistant.workflows.runner import WorkflowRunner
from desktop_assistant.workflows.store import WorkflowStore


class Runtime:
    """One assistant process: services, durable queue, workers and schedules."""

    def __init__(
        self,
        services: Services,
        recorder: Any,
        settings_provider: Callable[[], Settings],
        data_dir: Path,
    ) -> None:
        """Wire the pieces; nothing runs until :meth:`start`."""
        self.services = services
        self.recorder = recorder
        self.settings_provider = settings_provider
        self.data_dir = Path(data_dir)
        self.hub = EventHub()
        self.queue = JobQueue(services.storage.db, recorder, settings_provider, hub=self.hub)
        self.cache = CacheStore(services.storage.db, settings_provider)
        self.uploads = UploadService(
            services.storage,
            services.files,
            self.queue,
            self.data_dir,
            settings_provider,
            hub=self.hub,
        )
        self.runner = JobRunner(self.queue, services, self.hub, recorder, settings_provider)
        self.scheduler = Scheduler(services.storage, self.queue, self.hub, settings_provider)
        self.audit = AuditLog(services.storage.db)
        self.alerts = AlertService(services.storage.db, self.hub)
        self.monitor = SafetyMonitor(services.storage.db, self.alerts, settings_provider)
        settings_now = settings_provider()
        self.pii = PIIRedactor(
            services.storage.db,
            enabled=bool(getattr(settings_now, "pii_redaction_enabled", True)),
        )
        self.policy = Policy(settings_provider)
        self.models = ModelRegistry(services.storage.db, settings_provider)
        self.call_log = CallLog(services.storage.db)
        self.gateway = Gateway(
            self.models,
            self.call_log,
            settings_provider,
            recorder=recorder,
            pii=self.pii,
            on_call=lambda assistant, cost: self.monitor.after_call(assistant, cost),
        )
        settings = settings_provider()
        self.embedder = (
            GatewayEmbedder(self.gateway, settings.embedding_model)
            if settings.embedding_model
            else HashingEmbedder()
        )
        self.knowledge_store = KnowledgeStore(services.storage.db)
        self.knowledge = KnowledgeService(
            self.knowledge_store,
            Indexer(self.knowledge_store, services.files, self.embedder, settings_provider),
            Retriever(self.knowledge_store, self.embedder, settings_provider),
            self.gateway,
            settings_provider,
        )
        services.knowledge = self.knowledge
        services.policy = self.policy
        services.audit = self.audit
        services.alerts = self.alerts
        services.monitor = self.monitor
        services.pii = self.pii
        services.spend_today = self.monitor.spend_today
        self.approvals = ApprovalService(services.storage.db, services, self.audit)
        services.approvals = self.approvals
        self.data = DataManager(
            services.storage.db,
            self.data_dir,
            lambda: services.files.roots(),
            self.audit,
        )
        services.data = self.data
        self.workflow_store = WorkflowStore(services.storage.db)
        self.workflows = WorkflowRunner(
            self.queue,
            self.workflow_store,
            services,
            self.gateway,
            self.hub,
            settings_provider,
        )
        services.workflows = self.workflows
        from desktop_assistant.assistants.custom import AssistantStore

        self.custom_assistants = AssistantStore(services.storage.db)
        services.custom_assistants = self.custom_assistants
        self.assistants = build_assistants(
            self.gateway, services, settings_provider, self.knowledge
        )
        self.refresh_custom_assistants()
        services.bus.subscribe(self._on_change)

    @classmethod
    def open(
        cls,
        data_dir: Path,
        settings_provider: Callable[[], Settings],
        recorder: Any = None,
    ) -> Runtime:
        """Open storage and build the runtime without starting workers."""
        services = Services.open(data_dir, settings_provider())
        return cls(services, recorder, settings_provider, data_dir)

    def start(self) -> Runtime:
        """Recover abandoned jobs, then start workers and the scheduler."""
        self.queue.recover_expired()
        self.runner.start()
        self.scheduler.start()
        return self

    def stop(self) -> None:
        """Stop the scheduler and workers in the reverse order they started."""
        self.scheduler.stop()
        self.runner.stop()

    def close(self) -> None:
        """Stop everything and close storage."""
        self.stop()
        self.hub.close()
        self.services.close()

    def refresh_custom_assistants(self) -> None:
        """Rebuild the custom assistants from storage, so a save takes effect at once."""
        from desktop_assistant.assistants.base import custom_assistant

        settings_provider = self.settings_provider
        services = self.services
        for row in self.custom_assistants.list():
            if not row.enabled:
                self.assistants.pop(row.name, None)
                continue
            self.assistants[row.name] = custom_assistant(
                row, self.gateway, services, settings_provider
            )

    def _on_change(self, name: str, payload: Any) -> None:
        if name.startswith(("task.", "note.", "event.")):
            self.cache.invalidate(namespace="briefing")
            self.hub.publish("changes", "data.changed", {"event": name})

    def __enter__(self) -> Runtime:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()
