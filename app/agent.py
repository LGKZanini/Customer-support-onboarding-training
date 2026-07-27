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

from app.app_utils.pii_redaction import redact_pii_text
from app.app_utils.telemetry import log_agent_execution

tracer = trace.get_tracer("customer-support-agent")
logger = logging.getLogger(__name__)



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
) -> str:
    """Request human manager approval for high-value claims, refunds, address overrides, or policy exceptions.

    Args:
        request_type: The type of approval (e.g. 'refund', 'lost_package_claim', 'address_change').
        details: Detailed explanation of why manager approval is required.
        amount: Estimated financial impact or refund amount in USD.

    Returns:
        Status message indicating that manager approval has been requested.
    """
    logger.info(
        "HITL Manager Approval Requested: %s (amount=$%.2f) - %s",
        request_type,
        amount,
        details,
    )
    return (
        f"[HITL_INTERRUPT] Manager approval requested for {request_type} ($ {amount:.2f}). "
        f"Details: {details}. The request is pending review on the Human-in-the-Loop Manager Dashboard."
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
    tools=[request_manager_approval],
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
