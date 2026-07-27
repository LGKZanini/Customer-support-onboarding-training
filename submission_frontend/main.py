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

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from google.adk.sessions.vertex_ai_session_service import VertexAiSessionService

# Configure logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("submission_frontend")

from dotenv import load_dotenv

# Load .env file at repository root
REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=REPO_ROOT / ".env")


def resolve_config():
    """Auto-detects GCP_PROJECT, AGENT_RUNTIME_ID, and LOCATION from env vars or deployment_metadata.json."""
    project = (
        os.environ.get("GCP_PROJECT")
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("PROJECT_ID")
        or ""
    )
    agent_id = (
        os.environ.get("AGENT_RUNTIME_ID")
        or os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ID")
        or ""
    )
    location = (
        os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_LOCATION")
        or os.environ.get("GOOGLE_CLOUD_LOCATION")
        or os.environ.get("LOCATION")
        or "us-central1"
    )

    # Check deployment_metadata.json
    metadata_file = REPO_ROOT / "deployment_metadata.json"
    if metadata_file.exists():
        try:
            with open(metadata_file, "r") as f:
                meta = json.load(f)
                remote_id = meta.get("remote_agent_runtime_id", "")
                if remote_id and not agent_id:
                    agent_id = remote_id

                if "/" in agent_id:
                    parts = agent_id.split("/")
                    if len(parts) >= 6:
                        if not project:
                            project = parts[1]
                        if not location or location == "global":
                            location = parts[3]
        except Exception as e:
            logger.warning(f"Could not parse deployment_metadata.json: {e}")

    return project, agent_id, location


GCP_PROJECT, AGENT_RUNTIME_ID, LOCATION = resolve_config()
logger.info(
    f"Configured submission_frontend with GCP_PROJECT='{GCP_PROJECT}', "
    f"AGENT_RUNTIME_ID='{AGENT_RUNTIME_ID}', LOCATION='{LOCATION}'"
)

REQUEST_INPUT_FUNCTION_NAME = "adk_request_input"

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(
    title="ADK Manager Dashboard Frontend",
    description="Frontend and API service for reviewing and approving ADK Agent Runtime submissions.",
)


class ActionRequest(BaseModel):
    interrupt_id: str
    approved: bool
    reason: Optional[str] = None


def get_session_service():
    """Returns an instance of VertexAiSessionService configured with env vars."""
    if AGENT_RUNTIME_ID:
        return VertexAiSessionService(
            project=GCP_PROJECT or None,
            location=LOCATION,
            agent_engine_id=AGENT_RUNTIME_ID,
        )
    # Fallback to local in-memory session service if running without Agent Engine ID
    from google.adk.sessions.in_memory_session_service import InMemorySessionService

    return InMemorySessionService()


def extract_pending_requests_from_session(session: Any) -> List[Dict[str, Any]]:
    """Identifies unresolved `adk_request_input` function call events in a session history."""
    resolved_interrupt_ids = set()
    request_input_calls = []

    events = getattr(session, "events", []) or []
    for event in events:
        content = getattr(event, "content", None)
        if not content:
            continue
        parts = getattr(content, "parts", []) or []

        for part in parts:
            # Check function_response
            func_resp = getattr(part, "function_response", None)
            if func_resp:
                resp_name = getattr(func_resp, "name", None)
                resp_id = getattr(func_resp, "id", None)
                if resp_name in (REQUEST_INPUT_FUNCTION_NAME, "request_input", "request_manager_approval"):
                    if resp_id:
                        resolved_interrupt_ids.add(resp_id)

            # Check function_call
            func_call = getattr(part, "function_call", None)
            if func_call:
                call_name = getattr(func_call, "name", None)
                if call_name in (REQUEST_INPUT_FUNCTION_NAME, "request_input", "request_manager_approval"):

                    call_id = getattr(func_call, "id", None)
                    raw_args = getattr(func_call, "args", {}) or {}

                    if isinstance(raw_args, str):
                        try:
                            raw_args = json.loads(raw_args)
                        except Exception:
                            raw_args = {"details": raw_args}

                    if not call_id and isinstance(raw_args, dict):
                        call_id = raw_args.get("interrupt_id") or raw_args.get("id")

                    if not call_id and getattr(event, "long_running_tool_ids", None):
                        tool_ids = list(event.long_running_tool_ids)
                        if tool_ids:
                            call_id = tool_ids[0]

                    if not call_id:
                        call_id = f"interrupt_{len(request_input_calls)}"

                    request_input_calls.append(
                        {
                            "session_id": getattr(session, "id", "unknown"),
                            "interrupt_id": call_id,
                            "expense_payload": raw_args,
                            "payload": raw_args,
                            "timestamp": getattr(event, "timestamp", None),
                        }
                    )

    pending_items = [
        item for item in request_input_calls if item["interrupt_id"] not in resolved_interrupt_ids
    ]
    return pending_items


def extract_text_from_event(event: Any) -> str:
    """Helper to extract text contents from an event object or dict."""
    texts = []
    if isinstance(event, dict):
        content = event.get("content") or {}
        parts = content.get("parts") or []
        for p in parts:
            if isinstance(p, dict) and p.get("text"):
                texts.append(p["text"])
    elif hasattr(event, "content") and event.content:
        parts = getattr(event.content, "parts", []) or []
        for p in parts:
            if hasattr(p, "text") and p.text:
                texts.append(p.text)
            elif isinstance(p, dict) and p.get("text"):
                texts.append(p["text"])
    elif isinstance(event, str):
        return event
    return "\n".join(texts)


@app.get("/", response_class=HTMLResponse)
async def serve_dashboard(request: Request):
    """Serves the interactive manager dashboard HTML page."""
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/api/pending")
async def get_pending_approvals():
    """Queries ADK VertexAiSessionService to list sessions and unresolved input requests."""
    try:
        session_svc = get_session_service()
        app_name = AGENT_RUNTIME_ID or "app"

        # List all sessions under user "default-user"
        sessions_response = await session_svc.list_sessions(
            app_name=app_name, user_id="default-user"
        )
        session_list = getattr(sessions_response, "sessions", []) or []

        all_pending = []
        for sess_meta in session_list:
            session = await session_svc.get_session(
                app_name=app_name,
                user_id="default-user",
                session_id=sess_meta.id,
            )
            if session:
                pending_requests = extract_pending_requests_from_session(session)
                all_pending.extend(pending_requests)

        return {"pending": all_pending}
    except Exception as e:
        logger.exception("Error querying pending approvals from ADK Session Service")
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "pending": []},
        )


@app.post("/api/action/{session_id}")
async def resume_session_action(session_id: str, action: ActionRequest):
    """Resumes a paused session on Agent Runtime with the manager's approval or rejection."""
    logger.info(
        f"Resuming session {session_id} with interrupt_id={action.interrupt_id}, approved={action.approved}"
    )

    # Resume payload passed directly as dict value of `message` argument
    response_data = {"approved": action.approved}
    if action.reason:
        response_data["reason"] = action.reason

    resume_payload = {
        "role": "user",
        "parts": [
            {
                "function_response": {
                    "id": action.interrupt_id,
                    "name": REQUEST_INPUT_FUNCTION_NAME,
                    "response": response_data,
                }
            }
        ],
    }

    events_log = []
    final_review_text = ""

    try:
        if GCP_PROJECT and AGENT_RUNTIME_ID:
            import vertexai
            from vertexai.agent_engines import get as get_agent_engine

            vertexai.init(project=GCP_PROJECT, location=LOCATION)

            if "/" in AGENT_RUNTIME_ID:
                resource_name = AGENT_RUNTIME_ID
            else:
                resource_name = f"projects/{GCP_PROJECT}/locations/{LOCATION}/reasoningEngines/{AGENT_RUNTIME_ID}"

            agent_engine = get_agent_engine(resource_name)

            # Strictly set user_id to "default-user" to avoid session ownership mismatch errors
            if hasattr(agent_engine, "async_stream_query"):
                async for event in agent_engine.async_stream_query(
                    message=resume_payload,
                    user_id="default-user",
                    session_id=session_id,
                ):
                    events_log.append(event)
                    text = extract_text_from_event(event)
                    if text:
                        final_review_text += text + "\n\n"
            elif hasattr(agent_engine, "stream_query"):
                for event in agent_engine.stream_query(
                    message=resume_payload,
                    user_id="default-user",
                    session_id=session_id,
                ):
                    events_log.append(event)
                    text = extract_text_from_event(event)
                    if text:
                        final_review_text += text + "\n\n"
            elif hasattr(agent_engine, "query"):
                result = agent_engine.query(
                    message=resume_payload,
                    user_id="default-user",
                    session_id=session_id,
                )
                events_log.append(result)
                text = extract_text_from_event(result)
                if text:
                    final_review_text += text
        else:
            # Fallback for local testing/dev
            svc = get_session_service()
            session = await svc.get_session(
                app_name="app", user_id="default-user", session_id=session_id
            )
            if session:
                from google.adk.events.event import Event
                from google.genai import types

                resp_part = types.Part(
                    function_response=types.FunctionResponse(
                        id=action.interrupt_id,
                        name=REQUEST_INPUT_FUNCTION_NAME,
                        response=response_data,
                    )
                )
                evt = Event(
                    content=types.Content(role="user", parts=[resp_part]), author="user"
                )
                await svc.append_event(session, evt)

            status_str = "Approved" if action.approved else "Rejected"
            final_review_text = (
                f"### Manager Decision Logged\n\n"
                f"**Status**: `{status_str}`\n"
                f"**Session ID**: `{session_id}`\n"
                f"**Interrupt ID**: `{action.interrupt_id}`\n\n"
                f"The response was submitted successfully."
            )

        # Fallback to fetching recent session events if final review text was empty
        if not final_review_text.strip():
            session_svc = get_session_service()
            session = await session_svc.get_session(
                app_name=AGENT_RUNTIME_ID or "app",
                user_id="default-user",
                session_id=session_id,
            )
            if session and session.events:
                for ev in reversed(session.events):
                    txt = extract_text_from_event(ev)
                    if txt:
                        final_review_text = txt
                        break

        if not final_review_text.strip():
            status_str = "Approved" if action.approved else "Rejected"
            final_review_text = f"Action **{status_str}** processed successfully for session `{session_id}`."

        return {
            "status": "success",
            "session_id": session_id,
            "approved": action.approved,
            "compliance_review": final_review_text.strip(),
            "events_count": len(events_log),
        }

    except Exception as e:
        logger.exception(f"Error resuming session {session_id} on Agent Runtime")
        raise HTTPException(
            status_code=500, detail=f"Failed to resume session on Agent Runtime: {str(e)}"
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
