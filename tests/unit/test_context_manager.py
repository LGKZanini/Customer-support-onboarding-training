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

"""Unit tests for Context & Memory (History Compaction and Async Memory Operations)."""

import asyncio

import pytest
from google.adk.events.event import Event
from google.adk.sessions.session import Session
from google.genai import types

from app.app_utils.context_manager import (
    AsyncMemoryService,
    compact_session_history,
)


def create_sample_event(text: str) -> Event:
    return Event(
        content=types.Content(
            role="user",
            parts=[types.Part.from_text(text=text)],
        ),
        author="user",
    )


def test_history_compaction_under_threshold():
    """Events under the threshold should not be compacted."""
    session = Session(
        id="test-session-1",
        app_name="app",
        user_id="user1",
        events=[create_sample_event(f"Message {i}") for i in range(4)],
    )
    compacted = compact_session_history(session, max_uncompacted_events=6)
    assert len(compacted.events) == 4


def test_history_compaction_over_threshold():
    """Events over the threshold should be compacted into a summary event + recent events."""
    events = [create_sample_event(f"Query about shipping package #{i}") for i in range(10)]
    session = Session(
        id="test-session-2",
        app_name="app",
        user_id="user1",
        events=events,
    )
    compacted = compact_session_history(session, max_uncompacted_events=4)

    # 1 summary event + 4 recent events = 5 total events
    assert len(compacted.events) == 5
    summary_event = compacted.events[0]
    assert summary_event.author == "system_compactor"
    assert "[COMPACTED CONVERSATION HISTORY SUMMARY]" in summary_event.content.parts[0].text


@pytest.mark.asyncio
async def test_async_memory_service_operations():
    """Verify AsyncMemoryService ingests and searches memory asynchronously without blocking."""
    mem_service = AsyncMemoryService(max_uncompacted_events=4)

    events = [
        create_sample_event("Track shipping package 123456"),
        create_sample_event("Delivery address updated to New York"),
    ]
    session = Session(
        id="test-session-3",
        app_name="app",
        user_id="user-async",
        events=events,
    )

    # Ingest session (triggers background async task)
    await mem_service.add_session_to_memory(session)

    # Give background asyncio task time to execute
    await asyncio.sleep(0.1)

    # Perform async search
    search_res = await mem_service.search_memory(
        app_name="app",
        user_id="user-async",
        query="package 123456",
    )

    assert len(search_res.memories) > 0
    match_text = search_res.memories[0].content.parts[0].text
    assert "package 123456" in match_text
