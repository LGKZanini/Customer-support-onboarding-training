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

"""Unit tests for Orchestration & Logic (Strategic Model Routing and HITL Integration)."""

from app.agent import (
    decline_agent,
    request_manager_approval,
    shipping_faq_agent,
)


def test_strategic_model_routing():
    """Verify strategic model routing assigns differentiated model tiers based on agent complexity."""
    # Complex shipping agent requires high-reasoning Pro model
    assert hasattr(shipping_faq_agent, "model")
    assert shipping_faq_agent.model.model == "gemini-2.5-pro"

    # Fast decline agent uses low-latency Flash model
    assert hasattr(decline_agent, "model")
    assert decline_agent.model.model == "gemini-2.5-flash"

    # Ensure models are strategically different
    assert shipping_faq_agent.model.model != decline_agent.model.model


def test_hitl_request_manager_approval_tool():
    """Verify Human-in-the-Loop request_manager_approval tool generates correct HITL interrupt structure."""
    result = request_manager_approval(
        request_type="lost_package_refund",
        details="Customer package undelivered after 14 days, value $150",
        amount=150.0,
    )
    assert "[HITL_INTERRUPT]" in result
    assert "lost_package_refund" in result
    assert "150.00" in result
    assert "Human-in-the-Loop Manager Dashboard" in result


def test_shipping_agent_has_hitl_tool():
    """Verify shipping_faq_agent has the Human-in-the-Loop tool attached."""
    assert len(shipping_faq_agent.tools) > 0
    tool_names = [getattr(t, "name", str(t)) for t in shipping_faq_agent.tools]
    assert any("request_manager_approval" in name for name in tool_names)
