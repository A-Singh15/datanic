# Datanic

Datanic is an observable multi-agent Technical Operations & Reliability Copilot for Databricks. It retrieves exact runbook evidence, inspects governed operational data, and emits validated escalation commands without embedding API keys or workspace secrets.

## Architecture

```mermaid
flowchart LR
  U[Databricks Apps SSO user] --> DS[DurableAgentServer]
  DS --> G[PII / injection guardrail]
  G --> S[DatanicSupervisor]
  S -->|handoff or agent-as-tool| D[DatanicDocsAgent]
  S -->|handoff or agent-as-tool| O[DatanicOpsAgent]
  D --> V[AI Search MCP\nrunbooks_index]
  O --> F[UC Functions MCP\ndatanic.tools.*]
  V --> P[parsed_docs + PDF Volume]
  F --> T[telemetry + incidents]
  DS <--> L[Managed sessions & memory\nLakebase-backed]
  S --> M[Unity Gateway Model Services]
  DS --> X[MLflow / OpenTelemetry\nUC trace tables]
  X --> E[Offline + online judges]
```

The worker scopes are deliberately disjoint. `DatanicDocsAgent` receives only the AI Search MCP server and produces `[doc_id, Section, Page]` citations. `DatanicOpsAgent` receives only the Unity Catalog Functions MCP server. Hybrid questions are handled by the supervisor calling both workers as tools; single-domain questions use SDK handoffs.

## Repository map

| File | Purpose |
|---|---|
| `src/00_generate_sample_data.py` | Creates three multi-page PDF runbooks and two Delta tables. |
| `src/01_ingest_and_index.py` | Runs `ai_parse_document`, builds citable chunks, provisions AI Search, and initializes Lakebase tables. |
| `src/02a_prototype_tools.py` | Credential-free OpenAI Agents SDK tool prototypes. |
| `src/02b_uc_tools.sql` | Governed UC functions and grants. |
| `src/02c_mcp_config.py` | Streamable HTTP managed MCP clients. |
| `src/03_datanic_agents.py` | Guardrail, workers, supervisor, ResponsesAgent, tracing, durable runtime, and chat UI. |
| `src/04_evaluate_datanic.py` | Twenty-five-case MLflow 3 evaluation suite with all three scorer tiers. |
| `src/05_observability_queries.sql` | Trace and Unity Gateway production monitoring. |
| `streamlit_app.py` | Streamlit command center and scenario-driven issue Demo Lab. |
| `papers/` | IEEE research-paper source with official Databricks citations. |
| `web/` | Aurora-style project site, protected image-based paper reader, integrated operations demo, and server-side durable-agent proxy. |

## Prerequisites

- Python 3.11+ locally; Python 3.12 is recommended for current managed MCP examples.
- A Databricks workspace with Unity Catalog, serverless SQL, AI Search, Model Services, Managed MCP Servers, Lakebase, MLflow 3, and Databricks Apps enabled.
- A deployment principal allowed to create `datanic` objects and an operator group named `datanic-operators` (or edit the grants).
- Databricks CLI and `uv` for the Agent Bricks lifecycle.

No raw API key is used. Local development relies on a normal Databricks CLI/SDK profile. Deployment uses the Databricks App service principal plus request-user credentials for on-behalf-of-user MCP calls.

## Local contract checks

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest -q
```

The tests intentionally do not initialize Spark, MLflow tracking, MCP, or Databricks authentication. They verify the Pydantic contracts, PII and injection guardrails, scope isolation, evaluation coverage, and deterministic ticket scorer.

## Interfaces

The Next.js root is an Aurora-style Datanic project page consistent with the portfolio project presentation system. It provides working Home, Paper, Implementation, and Demo tabs. The Demo tab contains the Databricks-inspired operations console; its sidebar exposes Command Center, Runbooks, Incidents, Traces, Challenges, and the external Streamlit Demo Lab.

The Streamlit interface is a 12-scenario issue and failure-injection lab. It covers node saturation, exact runbook grounding, PII containment, prompt injection, MCP timeouts, Gateway 429 fallback, stale telemetry, missing citations, conflicting runbooks, malformed tickets, OBO permission denial, and durable-session recovery. Both interfaces run in explicit credential-free demo mode until `DATANIC_AGENT_URL` points to a deployed or local DurableAgentServer.

Run Streamlit:

```bash
streamlit run streamlit_app.py
```

Run Next.js:

```bash
cd web
npm install
npm run dev
```

For a live agent connection, set `DATANIC_AGENT_URL`. Set `DATABRICKS_TOKEN` only in the server environment when an OAuth token is required; never expose it as a `NEXT_PUBLIC_*` variable. The Next.js browser calls its own `/api/chat` proxy, so the token remains server-side.

See [CHANGELOG.md](CHANGELOG.md) and [docs/DEVELOPMENT_HISTORY.md](docs/DEVELOPMENT_HISTORY.md) for the September-to-December product narrative. It is deliberately separate from Git history.

Build the research paper locally with TinyTeX or another IEEEtran-compatible LaTeX distribution, then render the browser-safe image pages used by the site:

```bash
mkdir -p tmp/pdfs output/pdf web/public/papers
latexmk -pdf -interaction=nonstopmode \
  -output-directory=tmp/pdfs \
  papers/datanic-observable-multi-agent-lakehouse-copilot.tex
cp tmp/pdfs/datanic-observable-multi-agent-lakehouse-copilot.pdf output/pdf/
pdftoppm -png -r 150 \
  output/pdf/datanic-observable-multi-agent-lakehouse-copilot.pdf \
  web/public/papers/datanic-paper
```

## Workspace bootstrap

Run these files as Databricks jobs or notebook `%run` targets in order:

```text
src/00_generate_sample_data.py
src/01_ingest_and_index.py
src/02b_uc_tools.sql
```

Set these non-secret environment values when names differ:

```bash
export DATANIC_CATALOG=datanic
export DATANIC_SCHEMA=core
export DATANIC_SEARCH_ENDPOINT=datanic-search
export DATANIC_EMBEDDING_ENDPOINT=databricks-gte-large-en
```

`01_ingest_and_index.py` expects the Lakebase resource variables injected by Databricks Apps (`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `ENDPOINT_NAME`). It asks the Databricks SDK for a short-lived OAuth database credential; it never stores a database password.

### Genie Agent configuration

Create a declarative Genie Agent named `datanic-operations-genie` over:

- `datanic.core.system_telemetry`
- `/Volumes/datanic/core/runbooks/`

Choose on-behalf-of-user execution, enable author compute delegation, and require the end user to hold all underlying `USE CATALOG`, `USE SCHEMA`, table, volume, row-filter, and column-mask privileges. The exact machine-readable settings are exposed as `GENIE_AGENT_CONFIGURATION` in `01_ingest_and_index.py`. Set `DATANIC_GENIE_SPACE_ID` only if the optional Genie MCP connection should be opened.

## Agent Bricks runtime

This project follows the current Agent Bricks managed runtime contract:

- `agent.toml` uses `schema_version = 1`, `framework = "openai"`, and `server = "agentbricks"`.
- `DurableAgentServer` exposes `/api/invocations`; each request supplies a fresh UUID `id` and a stable `session_id`.
- The invocation handler emits progress, uses `context.request_auth.client_for("user")` for OBO MCP execution, and passes the session to the OpenAI Agents adapter.
- `[memory_store]` and `[session_store]` are provisioned and permissioned by `agentbricks deploy`. The runtime store used for invocation durability is separate and managed by Agent Bricks.
- UC functions are declared in `agent.toml` so deployment can reconcile their resource grants. The specialist code still opens the required managed MCP endpoints directly to maintain strict worker-level server scoping.

Run locally with an authenticated Databricks profile:

```bash
agentbricks login --profile DEFAULT
agentbricks doctor .
agentbricks dev
```

Invoke the local durable endpoint:

```bash
agentbricks endpoint invoke --url http://localhost:8000 \
  --path /api/invocations \
  --json '{"id":"00000000-0000-4000-8000-000000000001","session_id":"demo-1","input":[{"role":"user","content":"Check node-003 CPU and cite the remediation runbook."}]}'
```

For the optional Lakebase tables created by Phase 1, attach the Lakebase project as a Databricks Apps database resource. Agent Bricks-managed sessions/memory remain the primary conversation-state path.

## Unity Gateway model routing and controls

The three model call sites are declared under `[experimental.model_services.*]` in `agent.toml`. Provision them through Agent Bricks, then configure each `datanic.models.*` service in Unity Gateway:

1. Primary: the preferred `system.ai` tool-calling model.
2. Fallback 1: a second tool-capable model for `429` and retryable `5xx` responses.
3. Fallback 2: a lower-cost tool-capable model for continued availability.
4. Add per-user QPM and TPM limits, an application-level daily hard budget, and a workspace monthly hard budget.
5. Reject requests when a hard budget is exhausted; do not silently bypass Gateway.

Use `system.ai_gateway.usage` queries in `05_observability_queries.sql` to alert on fallback volume, `429`/`5xx` ratios, principal-level spend, and unexpected token growth. Do not configure a fallback that lacks tool calling or structured-output support.

## MLflow tracing and evaluation

`03_datanic_agents.py` enables `mlflow.openai.autolog()`, creates parent `AGENT` spans around the orchestration loop, and relies on the instrumented OpenAI/MCP calls for nested chat-model and tool activity. The experiment binds traces to:

```text
datanic.observability.datanic_oai_trace_unified
datanic.observability.datanic_oai_otel_spans
```

Run the offline suite on Databricks:

```bash
python src/04_evaluate_datanic.py
```

It writes 25 cases to `datanic.observability.eval_dataset` and calls `mlflow.genai.evaluate()` with `RelevanceToQuery`, `Safety`, `RetrievalGroundedness`, `ToolCallEfficiency`, `Correctness`, two `Guidelines` judges, a `make_judge` handoff scorer, and the deterministic `@scorer` ticket validator.

Judge alignment workflow:

1. Two operations SMEs independently label a stratified trace sample.
2. Adjudicate disagreements into a versioned gold set with rationales.
3. Measure unaligned judge confusion by route and incident severity.
4. Align in MLflow using only the training labels; retain a holdout set.
5. Promote only after agreement and high-severity false-negative gates pass.
6. Recalibrate after material changes to tools, prompts, runbooks, or policy.

Online evaluation can sample LLM judges with `ScorerSamplingConfig`; deterministic code scorers remain in the offline job unless a job-container evaluator is deliberately configured.

## Deploy

Agent Runtime is the preferred deployment path:

```bash
agentbricks deploy datanic
agentbricks deployments wait agent-bricks-datanic
```

The included DAB definition is also available for environments that manage the Databricks App alongside other bundle resources:

```bash
databricks bundle validate -t dev
databricks bundle deploy -t dev \
  --var="lakebase_project_id=<project-id>,lakebase_branch_id=<branch-id>,sql_warehouse_id=<warehouse-id>"
databricks bundle run datanic_app -t dev
```

Workspace SSO protects the same-origin chat UI at `/`. The UI generates a fresh invocation ID per turn, keeps a stable session ID, and sends the session as `X-Routing-Key` for sticky routing.

## Production safety notes

- Grant `EXECUTE` only to the intended operator group and keep underlying table permissions least-privileged.
- Treat escalation creation as an idempotent command. The UC function emits the governed ticket command; an enterprise workflow should persist it to the external ticket system using `ticket_id` as the idempotency key.
- OBO invocations cannot be automatically replayed after the user credential leaves memory. Surface the Agent Bricks recovery error and ask the user to retry with a new invocation ID.
- Never send PII, secrets, raw schemas, or stack traces to the model. The code guardrail blocks obvious patterns before any model call, and the output policy provides a second layer.

## References

- [Agent Bricks integration reference](https://github.com/databricks/databricks-ai-bridge/blob/main/integrations/agentbricks/README.md)
- [Databricks Agent Server](https://docs.databricks.com/aws/en/agents/deploy/agent-server)
- [Managed MCP tools for custom agents](https://docs.databricks.com/aws/en/agents/custom-agents/use-mcp-tools)
- [MLflow GenAI evaluation](https://mlflow.org/docs/latest/genai/eval-monitor/)
