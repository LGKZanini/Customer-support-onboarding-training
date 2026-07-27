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
import os
from typing import Any



def setup_otlp_exporter() -> None:
    """Configure OTLP trace exporter if endpoint environment variables are set."""
    otlp_endpoint = os.environ.get(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
    ) or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not otlp_endpoint:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        service_name = os.environ.get("OTEL_SERVICE_NAME", "customer-support-agent")
        commit_sha = os.environ.get("COMMIT_SHA", "dev")

        resource = Resource.create(
            {
                SERVICE_NAME: service_name,
                "service.namespace": "customer-support-agent",
                "service.version": commit_sha,
            }
        )

        current_provider = trace.get_tracer_provider()
        if not isinstance(current_provider, TracerProvider):
            provider = TracerProvider(resource=resource)
            trace.set_tracer_provider(provider)
        else:
            provider = current_provider

        headers = {}
        if os.environ.get("OTEL_EXPORTER_OTLP_HEADERS"):
            for header in os.environ["OTEL_EXPORTER_OTLP_HEADERS"].split(","):
                if "=" in header:
                    k, v = header.split("=", 1)
                    headers[k.strip()] = v.strip()

        otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint, headers=headers)
        span_processor = BatchSpanProcessor(otlp_exporter)
        provider.add_span_processor(span_processor)
        logging.info(
            "OTLP Span Exporter successfully initialized for %s", otlp_endpoint
        )
    except Exception as e:
        logging.warning("Failed to initialize OTLP Span Exporter: %s", e)


def setup_telemetry() -> str | None:
    """Configure GenAI prompt/response logging via OpenTelemetry."""
    # Keep full prompts/responses out of trace span attributes (use GenAI logging instead).
    os.environ.setdefault("ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS", "false")
    os.environ.setdefault("GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", "true")

    bucket = os.environ.get("LOGS_BUCKET_NAME")
    capture_content = os.environ.get(
        "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "false"
    )
    if bucket and capture_content != "false":
        logging.info(
            "Prompt-response logging enabled - mode: NO_CONTENT (metadata only, no prompts/responses)"
        )
        os.environ["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] = "NO_CONTENT"
        os.environ.setdefault("OTEL_INSTRUMENTATION_GENAI_UPLOAD_FORMAT", "jsonl")
        os.environ.setdefault("OTEL_INSTRUMENTATION_GENAI_COMPLETION_HOOK", "upload")
        os.environ.setdefault(
            "OTEL_SEMCONV_STABILITY_OPT_IN", "gen_ai_latest_experimental"
        )
        commit_sha = os.environ.get("COMMIT_SHA", "dev")
        os.environ.setdefault(
            "OTEL_RESOURCE_ATTRIBUTES",
            f"service.namespace=customer-support-agent,service.version={commit_sha}",
        )
        path = os.environ.get("GENAI_TELEMETRY_PATH", "completions")
        os.environ.setdefault(
            "OTEL_INSTRUMENTATION_GENAI_UPLOAD_BASE_PATH",
            f"gs://{bucket}/{path}",
        )
    else:
        logging.info(
            "Prompt-response logging disabled (set LOGS_BUCKET_NAME=gs://your-bucket and OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=NO_CONTENT to enable)"
        )

    # Configure OTLP Exporter if endpoint is set in environment
    setup_otlp_exporter()

    return bucket


def setup_agent_engine_telemetry() -> None:
    """Install the Agent Engine tracer provider (traces/logs to the customer project).

    Tags spans with the reasoningEngine resource. The OTel resource is fixed at
    provider creation, so this must run before get_fast_api_app to set the tags.
    No-op unless GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY is set.
    """
    if os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", "").lower() not in (
        "true",
        "1",
    ):
        return

    import google.auth
    from vertexai.agent_engines.templates.adk import _default_instrumentor_builder

    _, project_id = google.auth.default()
    _default_instrumentor_builder(project_id, enable_tracing=True, enable_logging=True)


def log_agent_execution(
    logger_instance: logging.Logger | Any,
    event: str,
    intent: Any,
    outcome: Any,
    severity: str = "INFO",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Logs structured JSON with explicit agent intent vs outcome, applying PII redaction.

    Args:
        logger_instance: Logger instance (e.g. google.cloud.logging.Logger or standard logging.Logger).
        event: Event description/name.
        intent: Agent's intended goal, planned route, or input details.
        outcome: Actual outcome, status, response, or result.
        severity: Log severity level.
        extra: Additional metadata.

    Returns:
        The sanitized log payload structure.
    """
    from app.app_utils.pii_redaction import redact_pii

    payload: dict[str, Any] = {
        "event": event,
        "agent_intent": redact_pii(intent),
        "actual_outcome": redact_pii(outcome),
    }
    if extra:
        payload["extra"] = redact_pii(extra)

    if hasattr(logger_instance, "log_struct"):
        logger_instance.log_struct(payload, severity=severity)
    else:
        log_msg = f"[{event}] INTENT: {payload['agent_intent']} | OUTCOME: {payload['actual_outcome']}"
        log_level = getattr(logging, severity.upper(), logging.INFO)
        logger_instance.log(log_level, log_msg)

    return payload

