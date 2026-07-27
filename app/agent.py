# ruff: noqa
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

from enum import Enum
import logging
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.events.event import Event
from google.adk.events.event_actions import EventActions
from google.adk.models import Gemini
from google.adk.workflow import START, Edge, FunctionNode, Workflow
from google.genai import types
from opentelemetry import trace
from pydantic import BaseModel, Field

from app.app_utils.pii_redaction import redact_pii_text
from app.app_utils.telemetry import log_agent_execution

tracer = trace.get_tracer("customer-support-agent")
logger = logging.getLogger(__name__)


# Explicit JSON Pydantic Schemas for Strict LLM Parameter Constraints
class ApprovalType(str, Enum):
    REFUND = "refund"
    LOST_PACKAGE_CLAIM = "lost_package_claim"
    ADDRESS_CHANGE = "address_change"
    RATE_OVERRIDE = "rate_override"
    POLICY_EXCEPTION = "policy_exception"


class ManagerApprovalRequestSchema(BaseModel):
    """Pydantic schema enforcing strict LLM parameter constraints for manager approval."""

    request_type: ApprovalType = Field(
        ...,
        description="The categorized approval request type ('refund', 'lost_package_claim', 'address_change', 'rate_override', 'policy_exception').",
    )
    details: str = Field(
        ...,
        min_length=5,
        max_length=500,
        description="Detailed explanation of why manager approval is required (at least 5 characters).",
    )
    amount: float = Field(
        0.0,
        ge=0.0,
        le=10000.0,
        description="Monetary impact or refund amount in USD (between 0.0 and 10000.0).",
    )
    tracking_number: str | None = Field(
        None,
        description="Optional tracking number associated with the shipment claim.",
    )


class PackageTrackingRequestSchema(BaseModel):
    """Pydantic schema for package tracking requests."""

    tracking_number: str = Field(
        ...,
        min_length=6,
        description="Package tracking identifier (e.g. TRK12345678, at least 6 characters).",
    )


def classify_query(node_input: Any) -> Event:
    """Classifies if the incoming query is related to shipping or unrelated.

    Args:
        node_input: The input received from the predecessor node (or START).

    Returns:
        Event with route="shipping" if related to rates, tracking, delivery, or returns;
        otherwise route="unrelated".
    """
    tracer = trace.get_tracer("customer-support-agent")
    with tracer.start_as_current_span("classify_query") as span:
        query_text = ""
        if isinstance(node_input, types.Content):
            query_text = (
                " ".join([p.text for p in node_input.parts if p.text])
                if node_input.parts
                else ""
            )
        elif isinstance(node_input, str):
            query_text = node_input
        elif isinstance(node_input, dict):
            query_text = (
                node_input.get("user_query")
                or node_input.get("text")
                or str(node_input)
            )
        else:
            query_text = str(node_input)

        shipping_keywords = {
            "ship",
            "shipping",
            "rate",
            "rates",
            "track",
            "tracking",
            "deliver",
            "delivery",
            "return",
            "returns",
            "package",
            "parcel",
            "courier",
            "postage",
            "freight",
            "transit",
            "address",
            "order",
            "status",
            "cost",
            "box",
            "weight",
            "customs",
            "carrier",
            "delay",
            "lost",
            "refund",
            "fee",
        }

        words = set(
            query_text.lower()
            .replace("?", " ")
            .replace("!", " ")
            .replace(".", " ")
            .split()
        )
        is_related = bool(words.intersection(shipping_keywords)) or any(
            kw in query_text.lower()
            for kw in [
                "how much to send",
                "where is my",
                "send a package",
                "cost to ship",
            ]
        )

        route = "shipping" if is_related else "unrelated"
        sanitized_query = redact_pii_text(query_text)

        agent_intent = {
            "goal": "Classify customer query topic to determine routing destination",
            "intended_routes": ["shipping_faq_agent", "decline_agent"],
            "query_text": sanitized_query,
        }
        actual_outcome = {
            "status": "SUCCESS",
            "selected_route": route,
            "is_shipping_related": is_related,
            "target_agent": "shipping_faq_agent" if is_related else "decline_agent",
        }

        span.set_attribute("agent.intent", str(agent_intent))
        span.set_attribute("agent.outcome", str(actual_outcome))
        span.set_attribute("query.text", sanitized_query)
        span.set_attribute("query.route", route)
        span.set_attribute("query.is_shipping_related", is_related)

        log_agent_execution(
            logger_instance=logger,
            event="query_classification",
            intent=agent_intent,
            outcome=actual_outcome,
            severity="INFO",
        )

        return Event(output=query_text, actions=EventActions(route=route))


# Classifier node
classifier_node = FunctionNode(
    func=classify_query,
    name="classifier_node",
)


def request_manager_approval(
    request_type: str,
    details: str,
    amount: float = 0.0,
    tracking_number: str | None = None,
) -> str:

    """Request human manager approval for high-value claims, refunds, address overrides, or policy exceptions.

    Args:
        request_type: Approval category ('refund', 'lost_package_claim', 'address_change', 'rate_override', 'policy_exception').
        details: Detailed explanation of why manager approval is required (min 5 characters).
        amount: Estimated financial impact or refund amount in USD (between 0.0 and 10000.0).
        tracking_number: Optional package tracking identifier.

    Returns:
        Status message or guided recovery instructions upon parameter/execution failure.
    """
    try:
        validated = ManagerApprovalRequestSchema(
            request_type=request_type,
            details=details,
            amount=amount,
            tracking_number=tracking_number,
        )
        logger.info(
            "HITL Manager Approval Requested: %s (amount=$%.2f, tracking=%s) - %s",
            validated.request_type.value,
            validated.amount,
            validated.tracking_number or "N/A",
            validated.details,
        )
        return (
            f"[HITL_INTERRUPT] Manager approval requested for {validated.request_type.value} "
            f"($ {validated.amount:.2f}). Tracking: {validated.tracking_number or 'N/A'}. "
            f"Details: {validated.details}. Pending review on Human-in-the-Loop Manager Dashboard."
        )
    except Exception as e:
        logger.warning("Tool validation error in request_manager_approval: %s", e)
        return (
            f"[TOOL ERROR] Parameter validation failed: '{str(e)}'. "
            "Recovery Instruction for Agent: Ensure request_type is one of "
            "['refund', 'lost_package_claim', 'address_change', 'rate_override', 'policy_exception'], "
            "ensure amount is between $0 and $10,000, provide a detailed description (>5 chars), "
            "and retry calling request_manager_approval."
        )


def track_package_status(
    tracking_number: str,
) -> str:
    """Track current shipment delivery status for a package tracking number.

    Args:
        tracking_number: Package tracking identifier (min 6 characters, e.g. TRK12345678).

    Returns:
        Tracking status details or guided error recovery instructions upon failure.
    """
    try:
        validated = PackageTrackingRequestSchema(tracking_number=tracking_number)
        num = validated.tracking_number.strip().upper()
        logger.info("Tracking status queried for tracking_number: %s", num)
        return (
            f"[TRACKING STATUS] Package {num}: In Transit. "
            f"Current Location: Sorting Facility (Chicago, IL). Estimated Delivery: Tomorrow by 5:00 PM."
        )
    except Exception as e:
        logger.warning("Tool validation error in track_package_status: %s", e)
        return (
            f"[TOOL ERROR] Parameter validation failed for tracking_number: '{str(e)}'. "
            "Recovery Instruction for Agent: Ask the customer for a valid tracking number "
            "(at least 6 characters, e.g. TRK12345678) and retry calling track_package_status."
        )


# Shipping FAQ Agent - Uses Gemini 2.5 Pro (Strategic Model Routing: Higher reasoning for complex shipping inquiries, policy checks, & HITL evaluation)
shipping_faq_agent = LlmAgent(
    name="shipping_faq_agent",
    model=Gemini(
        model="gemini-2.5-pro",
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are a helpful customer support representative for a shipping company. "
        "Your role is to assist customers with queries about shipping, including shipping rates, "
        "package tracking, delivery status, shipping options, transit times, and return policies. "
        "Provide accurate, polite, and helpful information. "
        "FOR HIGH-VALUE CLAIMS, REFUNDS, ADDRESS CHANGES IN TRANSIT, OR POLICY EXCEPTIONS: "
        "You MUST invoke the `request_manager_approval` tool to route the request to the "
        "Human-in-the-Loop Manager Dashboard for human review and approval."
    ),
    tools=[request_manager_approval, track_package_status],
)



# Decline Agent - Uses Gemini 2.5 Flash (Strategic Model Routing: Fast, low-cost model for simple, rapid out-of-scope refusals)
decline_agent = LlmAgent(
    name="decline_agent",
    model=Gemini(
        model="gemini-2.5-flash",
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are a customer support representative for a shipping company. "
        "The customer asked a question that is NOT related to shipping (rates, tracking, delivery, returns). "
        "Politely inform the customer that you can only assist with shipping, tracking, delivery, "
        "rates, and return inquiries, and politely decline to answer unrelated topics."
    ),
)



# ADK 2.0 Graph Workflow Agent
root_agent = Workflow(
    name="customer_support_workflow",
    description="Customer support graph workflow agent for a shipping company.",
    edges=[
        (START, classifier_node),
        Edge(from_node=classifier_node, to_node=shipping_faq_agent, route="shipping"),
        Edge(from_node=classifier_node, to_node=decline_agent, route="unrelated"),
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
