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

from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from submission_frontend.main import app, extract_pending_requests_from_session
from google.adk.events.event import Event
from google.adk.sessions.session import Session
from google.genai import types


client = TestClient(app)


def test_serve_dashboard():
    response = client.get("/")
    assert response.status_code == 200
    assert "Manager Approval Portal" in response.text


def test_extract_pending_requests():
    # Create session with unresolved adk_request_input
    part_fc = types.Part(
        function_call=types.FunctionCall(
            name="adk_request_input",
            id="interrupt_101",
            args={"amount": 1250.0, "vendor": "ACME Corp", "category": "Equipment"},
        )
    )
    event_fc = Event(content=types.Content(role="model", parts=[part_fc]))
    session = Session(app_name="app", user_id="default-user", id="sess_123", events=[event_fc])

    pending = extract_pending_requests_from_session(session)
    assert len(pending) == 1
    assert pending[0]["session_id"] == "sess_123"
    assert pending[0]["interrupt_id"] == "interrupt_101"
    assert pending[0]["expense_payload"]["amount"] == 1250.0

    # Resolve event
    part_fr = types.Part(
        function_response=types.FunctionResponse(
            name="adk_request_input",
            id="interrupt_101",
            response={"approved": True},
        )
    )
    event_fr = Event(content=types.Content(role="user", parts=[part_fr]))
    session.events.append(event_fr)

    pending_resolved = extract_pending_requests_from_session(session)
    assert len(pending_resolved) == 0


@patch("submission_frontend.main.get_session_service")
def test_get_pending_api(mock_get_svc):
    mock_svc = AsyncMock()
    mock_get_svc.return_value = mock_svc

    mock_svc.list_sessions.return_value.sessions = [
        type("Sess", (), {"id": "sess_001"})()
    ]

    part_fc = types.Part(
        function_call=types.FunctionCall(
            name="adk_request_input",
            id="int_001",
            args={"amount": 500.0, "vendor": "Software Co"},
        )
    )
    session = Session(app_name="app", user_id="default-user", id="sess_001", events=[Event(content=types.Content(role="model", parts=[part_fc]))])
    mock_svc.get_session.return_value = session

    response = client.get("/api/pending")
    assert response.status_code == 200
    data = response.json()
    assert "pending" in data
    assert len(data["pending"]) == 1
    assert data["pending"][0]["session_id"] == "sess_001"


def test_post_action_fallback():
    payload = {
        "interrupt_id": "int_001",
        "approved": True,
        "reason": "Verified receipt",
    }
    response = client.post("/api/action/sess_001", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["session_id"] == "sess_001"
    assert data["approved"] is True
    assert "compliance_review" in data
