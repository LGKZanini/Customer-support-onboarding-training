# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Context Management and Memory Services for ADK Agent.

Provides:
1. History Compaction: Summarizes or compacts long event histories to manage context bloat.
2. Async Memory Operations: Asynchronous memory service implementation preventing UI blocking.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from google.adk.events.event import Event
from google.adk.memory.base_memory_service import (
    BaseMemoryService,
    SearchMemoryResponse,
)
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.sessions.session import Session
from google.genai import types

logger = logging.getLogger(__name__)


def compact_session_history(
    session: Session,
    max_uncompacted_events: int = 6,
) -> Session:
    """Compacts the session event history to manage context bloat.

    Retains recent `max_uncompacted_events` events and summarizes older events
    into a single compacted summary event.

    Args:
        session: The input Session object.
        max_uncompacted_events: Number of recent events to keep uncompacted.

    Returns:
        The session with compacted event history.
    """
    events = getattr(session, "events", []) or []
    if len(events) <= max_uncompacted_events:
        return session

    older_events = events[:-max_uncompacted_events]
    recent_events = events[-max_uncompacted_events:]

    summary_parts = []
    for ev in older_events:
        content = getattr(ev, "content", None)
        if not content:
            continue
        parts = getattr(content, "parts", []) or []
        for p in parts:
            txt = getattr(p, "text", "")
            if txt:
                summary_parts.append(txt[:100])

    compacted_text = (
        "[COMPACTED CONVERSATION HISTORY SUMMARY]\n"
        f"Compacted {len(older_events)} past events.\n"
        f"Key topics & context: {' | '.join(summary_parts[:10])}..."
    )

    summary_event = Event(
        content=types.Content(
            role="user",
            parts=[types.Part.from_text(text=compacted_text)],
        ),
        author="system_compactor",
    )

    new_events = [summary_event] + list(recent_events)
    session.events = new_events
    logger.info(
        "Compacted session %s history: %d events reduced to %d events",
        getattr(session, "id", "unknown"),
        len(events),
        len(new_events),
    )
    return session


class AsyncMemoryService(BaseMemoryService):
    """Asynchronous Memory Service supporting background memory operations and compaction.

    Runs memory ingestion tasks asynchronously in the background to prevent UI blocking,
    and supports searching memory entries.
    """

    def __init__(self, max_uncompacted_events: int = 6) -> None:
        self.max_uncompacted_events = max_uncompacted_events
        self._memory_store: dict[str, list[MemoryEntry]] = {}
        self._lock = asyncio.Lock()

    def _get_key(self, app_name: str, user_id: str) -> str:
        return f"{app_name}:{user_id}"

    async def add_session_to_memory(self, session: Session) -> None:
        """Asynchronously ingests a session into memory in a non-blocking background task."""
        # Run background ingestion task to avoid blocking the main UI thread
        asyncio.create_task(self._ingest_session_async(session))

    async def _ingest_session_async(self, session: Session) -> None:
        """Internal async task for digesting and compacting session events."""
        try:
            compacted_session = compact_session_history(
                session, self.max_uncompacted_events
            )
            app_name = getattr(compacted_session, "app_name", "app") or "app"
            user_id = getattr(compacted_session, "user_id", "default-user") or "default-user"
            key = self._get_key(app_name, user_id)

            entries = []
            events = getattr(compacted_session, "events", []) or []
            for ev in events:
                content = getattr(ev, "content", None)
                if content:
                    entries.append(
                        MemoryEntry(
                            content=content,
                            author=getattr(ev, "author", "user"),
                            timestamp=datetime.now(timezone.utc).isoformat(),
                        )
                    )

            async with self._lock:
                if key not in self._memory_store:
                    self._memory_store[key] = []
                self._memory_store[key].extend(entries)

            logger.info(
                "Asynchronously ingested %d memory entries for session %s",
                len(entries),
                getattr(compacted_session, "id", "unknown"),
            )
        except Exception as e:
            logger.exception("Error in async memory ingestion: %s", e)

    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Asynchronously adds incremental event deltas to memory without blocking."""
        asyncio.create_task(
            self._add_events_async(
                app_name=app_name,
                user_id=user_id,
                events=events,
                session_id=session_id,
            )
        )

    async def _add_events_async(
        self,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
    ) -> None:
        key = self._get_key(app_name, user_id)
        entries = []
        for ev in events:
            content = getattr(ev, "content", None)
            if content:
                entries.append(
                    MemoryEntry(
                        content=content,
                        author=getattr(ev, "author", "user"),
                        timestamp=datetime.now(timezone.utc).isoformat(),
                    )
                )

        async with self._lock:
            if key not in self._memory_store:
                self._memory_store[key] = []
            self._memory_store[key].extend(entries)

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
    ) -> SearchMemoryResponse:
        """Asynchronously searches stored memory entries for matches to the query."""
        key = self._get_key(app_name, user_id)
        async with self._lock:
            entries = self._memory_store.get(key, [])

        query_lower = query.lower()
        matched = []
        for entry in entries:
            parts = getattr(entry.content, "parts", []) or []
            for p in parts:
                txt = getattr(p, "text", "")
                if txt and query_lower in txt.lower():
                    matched.append(entry)
                    break

        return SearchMemoryResponse(memories=matched)
