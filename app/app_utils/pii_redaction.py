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

"""PII Redaction utilities for sanitizing telemetry, spans, and structured logs."""

import re
from typing import Any

# Regex patterns for common PII types
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_REGEX = re.compile(
    r"(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b"
)
CREDIT_CARD_REGEX = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
SSN_REGEX = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

SENSITIVE_KEY_PATTERNS = {
    "password",
    "secret",
    "api_key",
    "apikey",
    "auth_token",
    "token",
    "credit_card",
    "ssn",
    "cpf",
    "cvv",
    "private_key",
    "credentials",
}


def redact_pii_text(text: str) -> str:
    """Redact PII (email, phone, credit card, SSN) from a string.

    Args:
        text: Input string.

    Returns:
        String with PII replaced by redaction placeholders.
    """
    if not text:
        return text

    sanitized = EMAIL_REGEX.sub("[REDACTED_EMAIL]", text)
    sanitized = SSN_REGEX.sub("[REDACTED_SSN]", sanitized)
    sanitized = CREDIT_CARD_REGEX.sub("[REDACTED_CREDIT_CARD]", sanitized)
    sanitized = PHONE_REGEX.sub("[REDACTED_PHONE]", sanitized)
    return sanitized


def redact_pii(data: Any) -> Any:
    """Recursively redact PII from strings, dicts, and lists.

    Also masks values associated with sensitive keys in dictionaries.

    Args:
        data: Arbitrary input data (str, dict, list, primitive).

    Returns:
        Sanitized data structure.
    """
    if isinstance(data, str):
        return redact_pii_text(data)

    if isinstance(data, dict):
        sanitized_dict: dict[str, Any] = {}
        for key, value in data.items():
            key_str = str(key).lower()
            if any(sens in key_str for sens in SENSITIVE_KEY_PATTERNS):
                sanitized_dict[key] = "[REDACTED_SENSITIVE_FIELD]"
            else:
                sanitized_dict[key] = redact_pii(value)
        return sanitized_dict

    if isinstance(data, list):
        return [redact_pii(item) for item in data]

    if isinstance(data, tuple):
        return tuple(redact_pii(item) for item in data)

    return data
