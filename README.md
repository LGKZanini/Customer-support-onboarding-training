# customer-support-agent

Simple ReAct agent
Agent generated with `agents-cli` version `1.1.0`

## Project Structure

```
customer-support-agent/
├── app/         # Core agent code
│   ├── agent.py               # Main agent logic
│   ├── fast_api_app.py        # FastAPI Backend server
│   └── app_utils/             # App utilities and helpers
├── tests/                     # Unit, integration, and load tests
├── GEMINI.md                  # AI-assisted development guide
└── pyproject.toml             # Project dependencies
```

> 💡 **Tip:** Use [Antigravity CLI](https://antigravity.google/) for AI-assisted development - project context is pre-configured in `GEMINI.md`.

## Requirements

Before you begin, ensure you have:
- **uv**: Python package manager (used for all dependency management in this project) - [Install](https://docs.astral.sh/uv/getting-started/installation/) ([add packages](https://docs.astral.sh/uv/concepts/dependencies/) with `uv add <package>`)
- **agents-cli**: Agents CLI - Install with `uv tool install google-agents-cli`
- **Google Cloud SDK**: For GCP services - [Install](https://cloud.google.com/sdk/docs/install)


## Quick Start

Install `agents-cli` and its skills if not already installed:

```bash
uvx google-agents-cli setup
```

Install required packages:

```bash
agents-cli install
```

Test the agent with a local web server:

```bash
agents-cli playground
```

You can also use features from the [ADK](https://adk.dev/) CLI with `uv run adk`.

## Commands

| Command              | Description                                                                                 |
| -------------------- | ------------------------------------------------------------------------------------------- |
| `agents-cli install` | Install dependencies using uv                                                         |
| `agents-cli playground` | Launch local development environment                                                  |
| `agents-cli lint`    | Run code quality checks                                                               |
| `agents-cli eval`    | Evaluate agent behavior (generate, grade, analyze, and more — see `agents-cli eval --help`) |
| `uv run pytest tests/unit tests/integration` | Run unit and integration tests                                                        |
| `agents-cli deploy`  | Deploy agent to Agent Runtime                                                                |
| `agents-cli publish gemini-enterprise` | Register deployed agent to Gemini Enterprise                    || [A2A Inspector](https://github.com/a2aproject/a2a-inspector) | Launch A2A Protocol Inspector                                                        |

## 🛠️ Project Management

| Command | What It Does |
|---------|--------------|
| `agents-cli scaffold enhance` | Add CI/CD pipelines and Terraform infrastructure |
| `agents-cli infra cicd` | One-command setup of entire CI/CD pipeline + infrastructure |
| `agents-cli scaffold upgrade` | Auto-upgrade to latest version while preserving customizations |

---

## Development

Edit your agent logic in `app/agent.py` and test with `agents-cli playground` - it auto-reloads on save.

## Orchestration & Architecture

### 🎯 Strategic Model Routing
The agent architecture utilizes specialized Gemini model tiers matched to task complexity:
- **Domain Reasoning Agent (`shipping_faq_agent`)**: Uses **`gemini-2.5-pro`** to handle complex shipping calculations, tracking disputes, rate evaluations, and policy compliance.
- **Fast Decline Agent (`decline_agent`)**: Uses **`gemini-2.5-flash`** for rapid, low-latency, and cost-effective refusal of non-shipping queries.

### 👤 Human-in-the-Loop (HITL) Integration
- **Manager Approval Tool**: `shipping_faq_agent` is equipped with the `request_manager_approval` tool.
- **Workflow Pausing & Resuming**: For high-value refund requests, package loss claims, or address overrides in transit, execution pauses and emits an interrupt to the interactive Manager Dashboard (`submission_frontend/`), allowing human operators to review, approve, or decline actions.

### 🧠 Context & Memory Management
- **History Compaction**: Long conversation histories are automatically compacted via `compact_session_history` in `app/app_utils/context_manager.py`. Retains recent turns uncompacted while summarizing older turns into a single context-rich summary event to manage context bloat and optimize LLM token usage.
- **Async Memory Operations**: Process-wide memory service (`AsyncMemoryService`) executes memory ingestion, updates, and memory search asynchronously using non-blocking background tasks (`asyncio.create_task`), ensuring streaming UI responses and API throughput are never blocked.

### 🛠️ Tool Definitions, Pydantic Schemas & Guided Error Handling
- **Explicit Pydantic JSON Schemas**: Tools (`request_manager_approval`, `track_package_status`) use explicit Pydantic models (`ManagerApprovalRequestSchema`, `PackageTrackingRequestSchema`) defining strict field constraints, enums (`ApprovalType`), length checks, and numeric bounds for function declaration schemas.
- **Guided Error Recovery Instructions**: Any invalid parameters, out-of-bound inputs, or tool exceptions are caught gracefully inside the tool, returning structured error messages containing explicit **Recovery Instructions** (`[TOOL ERROR] ... Recovery Instruction for Agent: ...`) to guide the LLM toward self-correction without crashing.

## Deployment



```bash
gcloud config set project <your-project-id>
agents-cli deploy
```

To add CI/CD and Terraform, run `agents-cli scaffold enhance`.
To set up your production infrastructure, run `agents-cli infra cicd`.

## Observability & Security

Built-in telemetry exports to OpenTelemetry, Cloud Trace, BigQuery, and Cloud Logging with dedicated security and tracking features:

### 🔒 PII Redaction & Data Security
- **Automatic Sanitization**: All telemetry events, OpenTelemetry span attributes, and structured logs pass through `app/app_utils/pii_redaction.py`.
- **Redacted Information**: Automatically sanitizes emails (`[REDACTED_EMAIL]`), phone numbers (`[REDACTED_PHONE]`), SSNs/tax IDs (`[REDACTED_SSN]`), credit card numbers (`[REDACTED_CREDIT_CARD]`), and sensitive payload fields (`password`, `token`, `secret`, `api_key`, `credentials`, etc.).

### 📊 Agent Intent vs. Actual Outcome Tracking
- **Structured JSON Logging**: Logs emitted via Google Cloud `log_struct` explicitly record `agent_intent` (intended goal, query routing context) and `actual_outcome` (execution status, target agent, response details).
- **Distributed Tracing**: OpenTelemetry spans in `app/agent.py` record `agent.intent` and `agent.outcome` span attributes alongside sanitized query text.

## A2A Inspector

This agent supports the [A2A Protocol](https://a2a-protocol.org/). Use the [A2A Inspector](https://github.com/a2aproject/a2a-inspector) to test interoperability.
See the [A2A Inspector docs](https://github.com/a2aproject/a2a-inspector) for details.

