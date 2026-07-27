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

"""Unit tests for Tool Pydantic JSON Schemas and Guided Error Handling."""

import pytest

from app.agent import (
    ApprovalType,
    ManagerApprovalRequestSchema,
    PackageTrackingRequestSchema,
    request_manager_approval,
    track_package_status,
)


def test_pydantic_schema_validation():
    """Verify Pydantic schemas enforce strict LLM parameter constraints."""
    valid_approval = ManagerApprovalRequestSchema(
        request_type=ApprovalType.REFUND,
        details="Refund for damaged item in transit",
        amount=50.0,
        tracking_number="TRK123456",
    )
    assert valid_approval.request_type == "refund"
    assert valid_approval.amount == 50.0

    valid_tracking = PackageTrackingRequestSchema(tracking_number="TRK987654321")
    assert valid_tracking.tracking_number == "TRK987654321"


def test_pydantic_schema_invalid_constraints():
    """Verify Pydantic schema rejects out-of-bound parameters."""
    with pytest.raises(Exception):
        # Invalid amount < 0
        ManagerApprovalRequestSchema(
            request_type=ApprovalType.REFUND,
            details="Refund for item",
            amount=-10.0,
        )

    with pytest.raises(Exception):
        # Details too short (< 5 chars)
        ManagerApprovalRequestSchema(
            request_type=ApprovalType.REFUND,
            details="bad",
        )

    with pytest.raises(Exception):
        # Invalid tracking number (< 6 chars)
        PackageTrackingRequestSchema(tracking_number="123")


def test_request_manager_approval_guided_error_handling():
    """Verify request_manager_approval provides guided recovery instructions upon failure."""
    # Valid call
    valid_res = request_manager_approval(
        request_type="refund",
        details="Package lost during severe weather delay",
        amount=75.0,
    )
    assert "[HITL_INTERRUPT]" in valid_res

    # Invalid call (invalid category)
    invalid_res = request_manager_approval(
        request_type="invalid_category",
        details="Some details",
        amount=75.0,
    )
    assert "[TOOL ERROR]" in invalid_res
    assert "Recovery Instruction for Agent:" in invalid_res


def test_track_package_status_guided_error_handling():
    """Verify track_package_status provides guided recovery instructions upon failure."""
    # Valid call
    valid_res = track_package_status(tracking_number="TRK88888888")
    assert "[TRACKING STATUS]" in valid_res

    # Invalid call (short tracking number)
    invalid_res = track_package_status(tracking_number="12")
    assert "[TOOL ERROR]" in invalid_res
    assert "Recovery Instruction for Agent:" in invalid_res
