"""Background work: durable queue, worker pool, schedules, uploads and the feed."""

from __future__ import annotations

from desktop_assistant.jobs.cache import CacheStore
from desktop_assistant.jobs.handlers import DEFAULT_HANDLERS, compose_briefing
from desktop_assistant.jobs.models import Job, JobRun, Schedule, Upload
from desktop_assistant.jobs.queue import JobQueue
from desktop_assistant.jobs.runner import JobCancelled, JobContext, JobRunner
from desktop_assistant.jobs.scheduler import Scheduler
from desktop_assistant.jobs.streams import EventHub, StreamEvent, Subscription, keepalive
from desktop_assistant.jobs.uploads import UploadService

__all__ = [
    "DEFAULT_HANDLERS",
    "CacheStore",
    "EventHub",
    "Job",
    "JobCancelled",
    "JobContext",
    "JobQueue",
    "JobRun",
    "JobRunner",
    "Schedule",
    "Scheduler",
    "StreamEvent",
    "Subscription",
    "Upload",
    "UploadService",
    "compose_briefing",
    "keepalive",
]
