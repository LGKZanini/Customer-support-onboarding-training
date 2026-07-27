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

"""Unit tests for PII redaction and structured intent/outcome logging."""

from app.app_utils.pii_redaction import redact_pii, redact_pii_text
from app.app_utils.telemetry import log_agent_execution


class DummyLogger:
    def __init__(self):
        self.logs = []

    def log_struct(self, payload, severity="INFO"):
        self.logs.append((payload, severity))


def test_redact_pii_email():
    text = "Please contact john.doe@example.com for details."
    redacted = redact_pii_text(text)
    assert "john.doe@example.com" not in redacted
    assert "[REDACTED_EMAIL]" in redacted


def test_redact_pii_phone():
    text = "Call me at 555-123-4567 or +1 (555) 987-6543."
    redacted = redact_pii_text(text)
    assert "555-123-4567" not in redacted
    assert "[REDACTED_PHONE]" in redacted


def test_redact_pii_ssn():
    text = "My SSN is 123-45-6789."
    redacted = redact_pii_text(text)
    assert "123-45-6789" not in redacted
    assert "[REDACTED_SSN]" in redacted


def test_redact_pii_dict_sensitive_keys():
    data = {
        "user_email": "alice@test.com",
        "api_key": "secret-12345",
        "password": "my_password",
        "nested": {"token": "bearer-abc", "info": "Call 555-000-1111"},
    }
    sanitized = redact_pii(data)
    assert sanitized["user_email"] == "[REDACTED_EMAIL]"
    assert sanitized["api_key"] == "[REDACTED_SENSITIVE_FIELD]"
    assert sanitized["password"] == "[REDACTED_SENSITIVE_FIELD]"
    assert sanitized["nested"]["token"] == "[REDACTED_SENSITIVE_FIELD]"
    assert "[REDACTED_PHONE]" in sanitized["nested"]["info"]


def test_log_agent_execution_intent_and_outcome():
    logger = DummyLogger()
    intent = {"goal": "Process order", "email": "user@domain.com"}
    outcome = {"status": "SUCCESS", "tracking_number": "1Z999999"}

    payload = log_agent_execution(
        logger_instance=logger,
        event="order_processing",
        intent=intent,
        outcome=outcome,
        severity="INFO",
    )

    assert len(logger.logs) == 1
    logged_payload, severity = logger.logs[0]
    assert severity == "INFO"
    assert logged_payload["event"] == "order_processing"
    assert "agent_intent" in logged_payload
    assert "actual_outcome" in logged_payload
    assert logged_payload["agent_intent"]["email"] == "[REDACTED_EMAIL]"
    assert logged_payload["actual_outcome"]["status"] == "SUCCESS"
