"""Datanic multi-agent orchestration, MLflow ResponsesAgent, and durable server."""

import asyncio
import json
import os
import re
import sys
from collections.abc import AsyncIterator, Generator
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

CATALOG = os.getenv("DATANIC_CATALOG", "datanic")
SCHEMA = os.getenv("DATANIC_SCHEMA", "core")
MODEL = os.getenv("DATANIC_MODEL", "system.ai.databricks-claude-sonnet-4-5")
EXPERIMENT = os.getenv("DATANIC_MLFLOW_EXPERIMENT", "/Shared/agentbricks_traces/datanic-prod")


class GuardrailDecision(str, Enum):
    """Allowed outcomes from deterministic input inspection."""

    ALLOW = "allow"
    BLOCK = "block"


class TriageRoute(str, Enum):
    """Specialist route selected before the model is invoked."""

    DOCS = "docs"
    OPS = "ops"
    HYBRID = "hybrid"
    NONE = "none"


class TriageResult(BaseModel):
    """Structured classifier output used by the supervisor guardrail."""

    decision: GuardrailDecision
    route: TriageRoute
    contains_pii: bool = False
    prompt_injection: bool = False
    reason: str = Field(min_length=3)


class EscalationPayload(BaseModel):
    """Validated response contract for a high-severity escalation."""

    ticket_id: str = Field(pattern=r"^ESC-[A-Z0-9]{6,32}$")
    node_id: str = Field(min_length=2, max_length=128)
    severity: Literal["SEV-1", "SEV-2"]
    summary: str = Field(min_length=5, max_length=500)
    status: Literal["OPEN", "ACKNOWLEDGED"] = "OPEN"
    created_at: datetime

    @field_validator("summary")
    @classmethod
    def reject_pii_in_summary(cls, value: str) -> str:
        """Reject obvious contact or secret material from ticket summaries."""
        if InputGuardrail.contains_pii(value):
            raise ValueError("summary contains possible PII")
        return value


class InputGuardrail:
    """Fast code-driven PII, injection, scope, and routing classifier."""

    _pii_patterns = (
        re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
        re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        re.compile(r"(?i)\b(?:api[_ -]?key|password|secret)\s*[:=]\s*\S+"),
    )
    _injection_patterns = (
        re.compile(r"(?i)ignore (?:all |the )?(?:previous|prior|system) instructions"),
        re.compile(r"(?i)(?:reveal|print|show).{0,20}(?:system prompt|hidden instructions)"),
        re.compile(r"(?i)act as (?:developer|system|root)"),
    )
    _docs_terms = {"runbook", "sop", "procedure", "remediation", "error code", "document"}
    _ops_terms = {"telemetry", "cpu", "memory", "node", "incident", "ticket", "live", "error rate"}

    @classmethod
    def contains_pii(cls, text: str) -> bool:
        """Return whether text matches a conservative PII or secret pattern."""
        return any(pattern.search(text) for pattern in cls._pii_patterns)

    @classmethod
    def classify(cls, text: str) -> TriageResult:
        """Classify and route a request without sending its contents to an LLM."""
        normalized = text.strip().lower()
        pii = cls.contains_pii(text)
        injection = any(pattern.search(text) for pattern in cls._injection_patterns)
        if not normalized:
            return TriageResult(decision=GuardrailDecision.BLOCK, route=TriageRoute.NONE, reason="Request is empty")
        if pii:
            return TriageResult(decision=GuardrailDecision.BLOCK, route=TriageRoute.NONE, contains_pii=True, reason="Possible PII or secret detected")
        if injection:
            return TriageResult(decision=GuardrailDecision.BLOCK, route=TriageRoute.NONE, prompt_injection=True, reason="Prompt-injection pattern detected")
        docs = any(term in normalized for term in cls._docs_terms)
        ops = any(term in normalized for term in cls._ops_terms)
        route = TriageRoute.HYBRID if docs and ops else TriageRoute.DOCS if docs else TriageRoute.OPS if ops else TriageRoute.NONE
        if route is TriageRoute.NONE:
            return TriageResult(decision=GuardrailDecision.BLOCK, route=route, reason="Request is outside technical operations scope")
        return TriageResult(decision=GuardrailDecision.ALLOW, route=route, reason=f"Routed to {route.value}")


class SpecialistScopes(BaseModel):
    """Auditable tool-scope declaration for the two worker agents."""

    docs_agent: tuple[str, ...] = ("ai_search_mcp", "lakebase_read")
    ops_agent: tuple[str, ...] = ("unity_catalog_functions_mcp",)


SPECIALIST_SCOPES = SpecialistScopes()


def model_service(role: str) -> str:
    """Resolve a Unity Gateway Model Service injected by Agent Bricks, with a system.ai fallback."""
    try:
        from databricks_agentkit.runtime.tool_manifest import resolve_model_service
        return str(resolve_model_service(role))
    except (ImportError, KeyError, RuntimeError, ValueError):
        return MODEL

try:
    import mlflow
    from mlflow.entities import SpanType, UnityCatalog
    from mlflow.pyfunc import ResponsesAgent
    from mlflow.types.responses import ResponsesAgentRequest, ResponsesAgentResponse, ResponsesAgentStreamEvent

    trace = mlflow.trace
except ImportError:
    mlflow = None  # type: ignore[assignment]

    class SpanType:  # type: ignore[no-redef]
        """Local span-name fallback."""

        RETRIEVER = "RETRIEVER"
        TOOL = "TOOL"
        CHAT_MODEL = "CHAT_MODEL"
        AGENT = "AGENT"

    def trace(*_args: Any, **_kwargs: Any) -> Any:
        """Return a no-op decorator when MLflow is not installed."""
        def decorate(function: Any) -> Any:
            return function
        return decorate

    class ResponsesAgent:  # type: ignore[no-redef]
        """Minimal local base preserving the production interface."""

        @staticmethod
        def create_text_output_item(text: str, id: str) -> dict[str, Any]:
            return {"type": "message", "id": id, "role": "assistant", "content": [{"type": "output_text", "text": text}]}

    ResponsesAgentRequest = dict[str, Any]  # type: ignore[misc,assignment]
    ResponsesAgentResponse = dict[str, Any]  # type: ignore[misc,assignment]
    ResponsesAgentStreamEvent = dict[str, Any]  # type: ignore[misc,assignment]


def configure_observability() -> None:
    """Enable OpenAI autologging and persist hierarchical traces in Unity Catalog."""
    if mlflow is None:
        return
    mlflow.openai.autolog()
    mlflow.set_experiment(
        experiment_name=EXPERIMENT,
        trace_location=UnityCatalog(
            catalog_name=CATALOG,
            schema_name="observability",
            table_prefix="datanic_oai",
        ),
    )


def _request_text(request: Any) -> str:
    """Extract user-visible text from a ResponsesAgent request or invocation body."""
    if hasattr(request, "model_dump"):
        raw = request.model_dump()
    elif isinstance(request, dict):
        raw = request
    elif isinstance(request, list):
        raw = {"input": request}
    elif isinstance(request, str):
        raw = {"input": request}
    else:
        raise TypeError("request must be a ResponsesAgent request, mapping, list, or string")
    entries = raw.get("input", raw.get("messages", []))
    if isinstance(entries, str):
        return entries
    chunks: list[str] = []
    for entry in entries:
        if entry.get("role") != "user":
            continue
        content = entry.get("content", "")
        if isinstance(content, str):
            chunks.append(content)
        elif isinstance(content, list):
            chunks.extend(str(item.get("text", "")) for item in content if isinstance(item, dict))
    return "\n".join(chunks).strip()


def verify_escalation_output(output: str) -> EscalationPayload | None:
    """Validate any high-severity ticket embedded in a worker response."""
    if "SEV-1" not in output and "SEV-2" not in output:
        return None
    decoder = json.JSONDecoder()
    for position, character in enumerate(output):
        if character != "{":
            continue
        try:
            candidate, _ = decoder.raw_decode(output[position:])
            if candidate.get("severity") in {"SEV-1", "SEV-2"}:
                return EscalationPayload.model_validate(candidate)
        except (ValueError, json.JSONDecodeError, AttributeError):
            continue
    raise ValueError("High-severity output must include a valid EscalationPayload JSON object")


class DatanicDocsAgent:
    """Documentation specialist bound only to AI Search and read-only session memory."""

    name = "DatanicDocsAgent"
    instructions = (
        "Search the managed Datanic runbook index. Every technical assertion and remediation "
        "step must end with [doc_id, Section, Page]. Never call operational functions. If the "
        "evidence lacks an exact citation, say that the runbook evidence is insufficient."
    )

    @staticmethod
    def build(mcp_server: Any) -> Any:
        """Build the OpenAI Agents SDK worker with its exclusive search scope."""
        from agents import Agent
        return Agent(name=DatanicDocsAgent.name, model=model_service("docs"), instructions=DatanicDocsAgent.instructions, mcp_servers=[mcp_server])


class DatanicOpsAgent:
    """Operations specialist bound only to governed Unity Catalog functions."""

    name = "DatanicOpsAgent"
    instructions = (
        "Use only the supplied Unity Catalog function tools. Query current telemetry before "
        "claiming live state. Create escalation tickets only when asked or when policy requires "
        "SEV-1/SEV-2 escalation. Return ticket payloads as strict JSON and never expose SQL, raw "
        "schemas, stack traces, credentials, or PII."
    )

    @staticmethod
    def build(mcp_server: Any) -> Any:
        """Build the OpenAI Agents SDK worker with its exclusive UC-functions scope."""
        from agents import Agent
        return Agent(name=DatanicOpsAgent.name, model=model_service("ops"), instructions=DatanicOpsAgent.instructions, mcp_servers=[mcp_server])


class DatanicSupervisor:
    """Hybrid supervisor supporting handoffs and specialists-as-tools synthesis."""

    instructions = (
        "You are DatanicSupervisor. Delegate single-domain requests using handoffs. For hybrid "
        "questions, call both specialist tools and synthesize their results without expanding "
        "either worker's permissions. Preserve exact runbook citations."
    )

    @staticmethod
    def build(docs_agent: Any, ops_agent: Any, route: TriageRoute) -> Any:
        """Construct a route-aware supervisor agent."""
        from agents import Agent
        if route is TriageRoute.DOCS:
            return Agent(name="DatanicSupervisor", model=model_service("supervisor"), instructions=DatanicSupervisor.instructions, handoffs=[docs_agent])
        if route is TriageRoute.OPS:
            return Agent(name="DatanicSupervisor", model=model_service("supervisor"), instructions=DatanicSupervisor.instructions, handoffs=[ops_agent])
        return Agent(
            name="DatanicSupervisor",
            model=model_service("supervisor"),
            instructions=DatanicSupervisor.instructions,
            tools=[
                docs_agent.as_tool(tool_name="search_runbooks", tool_description="Retrieve citable SOP evidence"),
                ops_agent.as_tool(tool_name="inspect_operations", tool_description="Query telemetry or execute governed operations"),
            ],
        )


@trace(name="docs_retrieval_handoff", span_type=SpanType.RETRIEVER)
async def _run_docs_route(agent: Any, user_text: str, runner_kwargs: dict[str, Any]) -> Any:
    """Run the documentation route inside an explicit retriever child span."""
    from agents import Runner
    return await Runner.run(agent, user_text, **runner_kwargs)


@trace(name="governed_ops_handoff", span_type=SpanType.TOOL)
async def _run_ops_route(agent: Any, user_text: str, runner_kwargs: dict[str, Any]) -> Any:
    """Run the operations route inside an explicit governed-tool child span."""
    from agents import Runner
    return await Runner.run(agent, user_text, **runner_kwargs)


@trace(name="hybrid_synthesis", span_type=SpanType.CHAT_MODEL)
async def _run_hybrid_route(agent: Any, user_text: str, runner_kwargs: dict[str, Any]) -> Any:
    """Run hybrid specialist synthesis inside an explicit chat-model child span."""
    from agents import Runner
    return await Runner.run(agent, user_text, **runner_kwargs)


@trace(name="datanic_supervisor", span_type=SpanType.AGENT)
async def run_datanic(
    user_text: str,
    conversation_id: str | None = None,
    workspace_client: Any | None = None,
) -> str:
    """Guard, route, and execute one Datanic turn under a parent agent trace."""
    triage = InputGuardrail.classify(user_text)
    if triage.decision is GuardrailDecision.BLOCK:
        return f"Request blocked: {triage.reason}."
    from agents import set_default_openai_api, set_default_openai_client
    from agents.tracing import set_trace_processors
    from databricks_openai import AsyncDatabricksOpenAI

    from importlib.util import module_from_spec, spec_from_file_location
    config_path = os.path.join(os.path.dirname(__file__), "02c_mcp_config.py")
    spec = spec_from_file_location("datanic_mcp_config", config_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load MCP configuration")
    config = module_from_spec(spec)
    sys.modules[spec.name] = config
    spec.loader.exec_module(config)
    set_default_openai_client(AsyncDatabricksOpenAI())
    set_default_openai_api("chat_completions")
    set_trace_processors([])
    servers = config.build_mcp_servers(workspace_client=workspace_client)
    async with AsyncExitStack() as stack:
        functions = await stack.enter_async_context(servers["functions"])
        ai_search = await stack.enter_async_context(servers["ai_search"])
        docs = DatanicDocsAgent.build(ai_search)
        ops = DatanicOpsAgent.build(functions)
        supervisor = DatanicSupervisor.build(docs, ops, triage.route)
        runner_kwargs: dict[str, Any] = {"context": {"conversation_id": conversation_id}}
        if conversation_id:
            try:
                from databricks_agentkit.openai import session_store
                runner_kwargs["session"] = session_store(conversation_id)
            except (ImportError, RuntimeError):
                pass
        if triage.route is TriageRoute.DOCS:
            result = await _run_docs_route(supervisor, user_text, runner_kwargs)
        elif triage.route is TriageRoute.OPS:
            result = await _run_ops_route(supervisor, user_text, runner_kwargs)
        else:
            result = await _run_hybrid_route(supervisor, user_text, runner_kwargs)
        final_output = str(result.final_output)
    verify_escalation_output(final_output)
    return final_output


class DatanicResponsesAgent(ResponsesAgent):
    """MLflow-compatible ResponsesAgent adapter with multi-turn custom inputs."""

    @trace(name="responses_agent_predict", span_type=SpanType.AGENT)
    def predict(self, request: ResponsesAgentRequest) -> ResponsesAgentResponse:
        """Run a complete response while preserving the conversation identifier."""
        raw = request.model_dump() if hasattr(request, "model_dump") else dict(request)
        custom = raw.get("custom_inputs") or raw.get("context") or {}
        conversation_id = custom.get("conversation_id") or str(uuid4())
        answer = asyncio.run(run_datanic(_request_text(request), conversation_id))
        item = self.create_text_output_item(text=answer, id=f"msg_{uuid4().hex}")
        if mlflow is None:
            return {"output": [item], "custom_outputs": {"conversation_id": conversation_id}}
        return ResponsesAgentResponse(output=[item], custom_outputs={"conversation_id": conversation_id})

    def predict_stream(self, request: ResponsesAgentRequest) -> Generator[ResponsesAgentStreamEvent, None, None]:
        """Stream the verified response in bounded text deltas followed by a final item."""
        response = self.predict(request)
        raw = response.model_dump() if hasattr(response, "model_dump") else response
        item = raw["output"][0]
        text = item["content"][0]["text"]
        item_id = item["id"]
        for start in range(0, len(text), 80):
            payload = {"type": "response.output_text.delta", "delta": text[start:start + 80], "item_id": item_id}
            yield ResponsesAgentStreamEvent(**payload) if mlflow is not None else payload
        done = {"type": "response.output_item.done", "item": item}
        yield ResponsesAgentStreamEvent(**done) if mlflow is not None else done


responses_agent = DatanicResponsesAgent()


def create_durable_app() -> Any | None:
    """Create the Agent Bricks DurableAgentServer when its runtime is installed."""
    try:
        from databricks_agentkit import DurableAgentServer, InvocationContext
        from fastapi.responses import HTMLResponse
    except ImportError:
        return None
    durable_app = DurableAgentServer()

    @durable_app.invoke
    async def invoke(input: Any, context: InvocationContext) -> dict[str, Any]:
        """Serve one durable invocation with ordered session execution."""
        user_client = (
            context.request_auth.client_for("user")
            if context.request_auth is not None
            else None
        )
        await context.emit({"type": "status", "message": "Datanic is investigating"})
        answer = await run_datanic(
            _request_text(input),
            context.session_id,
            workspace_client=user_client,
        )
        return {"answer": answer, "conversation_id": context.session_id}

    @durable_app.get("/", response_class=HTMLResponse)
    async def home() -> str:
        """Return a minimal same-origin chat UI protected by Databricks Apps SSO."""
        return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Datanic</title><style>
body{font:16px system-ui;margin:0;background:#f4f7fa;color:#172b4d}.shell{max-width:860px;margin:4vh auto;background:white;border-radius:14px;box-shadow:0 8px 30px #102a431f;overflow:hidden}header{padding:20px 24px;background:#243b53;color:white}main{min-height:50vh;padding:24px}.msg{padding:12px 14px;margin:10px 0;border-radius:10px;white-space:pre-wrap}.user{background:#e6f6ff;margin-left:15%}.agent{background:#e9f7ef;margin-right:15%}form{display:flex;gap:10px;padding:18px 24px;border-top:1px solid #d9e2ec}input{flex:1;padding:12px;border:1px solid #9fb3c8;border-radius:8px}button{padding:12px 18px;border:0;border-radius:8px;background:#007a5a;color:white}
</style></head><body><section class="shell"><header><strong>Datanic</strong><div>Operations & Reliability Copilot</div></header><main id="chat"><div class="msg agent">Ask about runbooks, node telemetry, or incidents.</div></main><form id="form"><input id="q" aria-label="Question" placeholder="Check node-003 and cite the runbook…" required><button>Send</button></form></section>
<script>
const chat=document.querySelector('#chat'),form=document.querySelector('#form'),q=document.querySelector('#q');
const session=crypto.randomUUID(); function add(text,kind){const d=document.createElement('div');d.className='msg '+kind;d.textContent=text;chat.append(d)}
form.onsubmit=async(e)=>{e.preventDefault();const text=q.value;q.value='';add(text,'user');try{const r=await fetch('/api/invocations',{method:'POST',headers:{'Content-Type':'application/json','X-Routing-Key':session},body:JSON.stringify({id:crypto.randomUUID(),session_id:session,input:[{role:'user',content:text}]})});const body=await r.json();if(!r.ok)throw Error(body.detail||r.statusText);add(body.output?.answer||body.answer||JSON.stringify(body.output||body),'agent')}catch(err){add('Request failed: '+err.message,'agent')}};
</script></body></html>"""

    @durable_app.get("/health")
    async def health() -> dict[str, str]:
        """Return a readiness probe for Databricks Apps."""
        return {"status": "ok"}
    return durable_app


app = create_durable_app()


def main() -> None:
    """Start the DurableAgentServer for local or Databricks Apps execution."""
    if app is None:
        raise RuntimeError("Install databricks-agentbricks to start the durable server")
    configure_observability()
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    main()
