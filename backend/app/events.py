"""Per-clinician SSE event broker.

Each clinician gets their own asyncio.Queue(s) (one per open browser tab /
connection) and a bounded replay ring buffer keyed by an incrementing event
id. Publishing is always scoped to a single clinician_id — there is no
broadcast-to-everyone primitive, so a handler cannot accidentally leak an
event to the wrong clinician by forgetting a filter. This mirrors the
store's approach to authorization: make the wrong thing structurally hard,
not just filtered after the fact.

Process-local by construction (see store.py's module docstring for the
scaling tradeoff this implies).
"""

from __future__ import annotations

import asyncio
import itertools
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.config import SSE_HISTORY_SIZE


@dataclass
class SseEvent:
    id: int
    event_type: str
    data: dict[str, Any]

    def format(self) -> str:
        payload = json.dumps(self.data, separators=(",", ":"))
        return f"id: {self.id}\nevent: {self.event_type}\ndata: {payload}\n\n"


class ClinicianBroker:
    def __init__(self) -> None:
        self._queues: dict[str, list[asyncio.Queue[SseEvent]]] = {}
        self._history: dict[str, deque[SseEvent]] = {}
        self._next_id: dict[str, itertools.count] = {}
        self._guard = asyncio.Lock()

    async def subscribe(self, clinician_id: str) -> asyncio.Queue[SseEvent]:
        queue: asyncio.Queue[SseEvent] = asyncio.Queue()
        async with self._guard:
            self._queues.setdefault(clinician_id, []).append(queue)
            self._history.setdefault(clinician_id, deque(maxlen=SSE_HISTORY_SIZE))
            self._next_id.setdefault(clinician_id, itertools.count(1))
        return queue

    async def unsubscribe(self, clinician_id: str, queue: asyncio.Queue[SseEvent]) -> None:
        async with self._guard:
            queues = self._queues.get(clinician_id, [])
            if queue in queues:
                queues.remove(queue)

    async def publish(self, clinician_id: str, event_type: str, data: dict[str, Any]) -> SseEvent:
        async with self._guard:
            counter = self._next_id.setdefault(clinician_id, itertools.count(1))
            event = SseEvent(id=next(counter), event_type=event_type, data=data)
            self._history.setdefault(clinician_id, deque(maxlen=SSE_HISTORY_SIZE)).append(event)
            queues = list(self._queues.get(clinician_id, []))
        for q in queues:
            await q.put(event)
        return event

    async def replay_since(self, clinician_id: str, last_event_id: int) -> list[SseEvent]:
        async with self._guard:
            history = self._history.get(clinician_id, deque())
            return [e for e in history if e.id > last_event_id]

    def reset(self) -> None:
        """Test-only: drop all subscribers/history between tests."""
        self._queues.clear()
        self._history.clear()
        self._next_id.clear()


broker = ClinicianBroker()
