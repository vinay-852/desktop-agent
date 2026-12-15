"""One live progress feed for everything the assistant is doing.

Publishers (jobs, uploads, schedules) write an event with a monotonic id. Subscribers
receive them as Server-Sent Events, either for one topic or for everything. A small
ring buffer lets a reconnecting client resume with ``Last-Event-ID`` without missing
the events it has not seen yet.
"""

from __future__ import annotations

import contextlib
import json
import queue
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any

from desktop_assistant.observability.events import utc_now_iso

MAX_BUFFER = 500
SUBSCRIPTION_BACKLOG = 200
CLOSE = object()


@dataclass(frozen=True)
class StreamEvent:
    """One event on the feed."""

    id: int
    topic: str
    event: str
    data: dict[str, Any]
    ts: str

    def to_sse(self) -> bytes:
        """Render the event in the Server-Sent Events wire format."""
        payload = json.dumps(self.data, separators=(",", ":"), default=str)
        return f"id: {self.id}\nevent: {self.event}\ndata: {payload}\n\n".encode()


def keepalive() -> bytes:
    """Return an SSE comment that keeps an idle connection alive."""
    return b": ping\n\n"


class Subscription:
    """A bounded mailbox for one connected client."""

    def __init__(self, topics: set[str] | None) -> None:
        """Create a mailbox; ``None`` means every topic."""
        self.topics = topics
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=SUBSCRIPTION_BACKLOG)
        self._closed = False

    def offer(self, event: StreamEvent) -> None:
        """Deliver an event, dropping the oldest when the client falls behind."""
        if self._closed:
            return
        if self._queue.full():
            with contextlib.suppress(queue.Empty):
                self._queue.get_nowait()
        self._queue.put_nowait(event)

    def get(self, timeout: float) -> StreamEvent | None:
        """Wait for the next event, or return ``None`` on timeout or close."""
        try:
            item = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
        if item is CLOSE:
            self._closed = True
            return None
        return item

    def close(self) -> None:
        """Stop delivery and wake any waiter."""
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(queue.Full):
            self._queue.put_nowait(CLOSE)


class EventHub:
    """Fan out progress events to any number of live clients."""

    def __init__(self, max_buffer: int = MAX_BUFFER) -> None:
        """Keep the last ``max_buffer`` events for reconnecting clients."""
        self._buffer: deque[StreamEvent] = deque(maxlen=max_buffer)
        self._subscribers: set[Subscription] = set()
        self._lock = threading.Lock()
        self._next_id = 1

    def publish(self, topic: str, event: str, data: dict[str, Any] | None = None) -> StreamEvent:
        """Publish one event and deliver it to matching subscribers."""
        with self._lock:
            stream_event = StreamEvent(
                id=self._next_id,
                topic=topic,
                event=event,
                data=dict(data or {}),
                ts=utc_now_iso(),
            )
            self._next_id += 1
            self._buffer.append(stream_event)
            subscribers = list(self._subscribers)
        for subscriber in subscribers:
            if subscriber.topics is None or topic in subscriber.topics:
                subscriber.offer(stream_event)
        return stream_event

    def subscribe(self, topics: set[str] | None = None, last_id: int | None = None) -> Subscription:
        """Create a subscription, replaying buffered events after ``last_id``."""
        subscription = Subscription(topics)
        with self._lock:
            replay = (
                list(self._buffer)
                if last_id is None
                else [event for event in self._buffer if event.id > last_id]
            )
            self._subscribers.add(subscription)
        for event in replay:
            if topics is None or event.topic in topics:
                subscription.offer(event)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        """Remove a subscription and wake its waiter."""
        with self._lock:
            self._subscribers.discard(subscription)
        subscription.close()

    def latest_id(self) -> int:
        """Return the id of the most recent event."""
        with self._lock:
            return self._next_id - 1

    def close(self) -> None:
        """Close every subscription."""
        with self._lock:
            subscribers = list(self._subscribers)
            self._subscribers.clear()
        for subscriber in subscribers:
            subscriber.close()
