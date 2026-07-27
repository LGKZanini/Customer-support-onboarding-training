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

import os

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.agent import classify_query
from app.app_utils.telemetry import setup_otlp_exporter, setup_telemetry


def test_setup_telemetry_defaults():
    """Test setup_telemetry sets default environment variables."""
    setup_telemetry()
    assert os.environ.get("ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS") == "false"
    assert os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY") == "true"


def test_otlp_exporter_initialization(monkeypatch):
    """Test setup_otlp_exporter initializes when endpoint env var is present."""
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "test-service")
    setup_otlp_exporter()
    provider = trace.get_tracer_provider()
    assert isinstance(provider, TracerProvider)


def test_classify_query_creates_otel_span():
    """Test classify_query function records custom OTEL span attributes."""
    provider = trace.get_tracer_provider()
    exporter = InMemorySpanExporter()
    processor = SimpleSpanProcessor(exporter)

    if isinstance(provider, TracerProvider):
        provider.add_span_processor(processor)

    event = classify_query("Where is my package?")
    assert event.actions.route == "shipping"

    spans = exporter.get_finished_spans()
    classify_spans = [s for s in spans if s.name == "classify_query"]
    assert len(classify_spans) == 1

    span = classify_spans[0]
    assert span.attributes["query.route"] == "shipping"
    assert span.attributes["query.is_shipping_related"] is True
    assert span.attributes["query.text"] == "Where is my package?"
    assert "agent.intent" in span.attributes
    assert "agent.outcome" in span.attributes


def test_classify_query_redacts_pii_in_spans():
    """Test classify_query redacts PII in OTEL span attributes."""
    provider = trace.get_tracer_provider()
    exporter = InMemorySpanExporter()
    processor = SimpleSpanProcessor(exporter)

    if isinstance(provider, TracerProvider):
        provider.add_span_processor(processor)

    classify_query("Where is my package? Contact me at user@example.com or 555-123-4567")

    spans = exporter.get_finished_spans()
    classify_spans = [s for s in spans if s.name == "classify_query"]
    latest_span = classify_spans[-1]

    query_text_attr = latest_span.attributes["query.text"]
    assert "user@example.com" not in query_text_attr
    assert "555-123-4567" not in query_text_attr
    assert "[REDACTED_EMAIL]" in query_text_attr
    assert "[REDACTED_PHONE]" in query_text_attr

