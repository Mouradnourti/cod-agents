"""Orchestrator graph: START -> route -> agent | reject -> persist -> END."""
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError

from app.agents import ad_copy, campaign_analyst, order_confirmation, product_research
from app.audit.logger import AuditLogger
from app.core.config import Settings
from app.llm.client import LLMClient
from app.llm.errors import LLMError, LLMRefusalError
from app.orchestrator.state import OrchestratorState, RequestType

logger = logging.getLogger(__name__)

ORCHESTRATOR = "orchestrator"


@dataclass(frozen=True)
class AgentSpec:
    node: str
    agent_name: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    run: Callable[..., BaseModel]


AGENT_SPECS: dict[RequestType, AgentSpec] = {
    RequestType.new_product: AgentSpec(
        "product_research", product_research.AGENT_NAME, product_research.ProductResearchInput,
        product_research.ProductResearchOutput, product_research.run),
    RequestType.generate_ad_copy: AgentSpec(
        "ad_copy", ad_copy.AGENT_NAME, ad_copy.AdCopyInput, ad_copy.AdCopyOutput, ad_copy.run),
    RequestType.handle_whatsapp_message: AgentSpec(
        "order_confirmation", order_confirmation.AGENT_NAME, order_confirmation.OrderConfirmationInput,
        order_confirmation.OrderConfirmationOutput, order_confirmation.run),
    RequestType.analyze_campaign: AgentSpec(
        "campaign_analyst", campaign_analyst.AGENT_NAME, campaign_analyst.CampaignAnalysisInput,
        campaign_analyst.CampaignAnalysisOutput, campaign_analyst.run),
}


def classify_error(exc: Exception) -> str:
    if isinstance(exc, LLMRefusalError):
        return "refusal"
    if isinstance(exc, LLMError):
        return "llm_error"
    if isinstance(exc, ad_copy.AgentValidationError):
        return "validation"
    if isinstance(exc, campaign_analyst.NoDataError):
        return "no_data"
    return "internal"


def _parse_request_type(raw: Any) -> RequestType | None:
    try:
        return RequestType(raw)
    except ValueError:
        return None


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def build_orchestrator(
    llm: LLMClient,
    audit_factory: Callable[[uuid.UUID], AuditLogger],
    settings: Settings,
    checkpointer: Any,
    knowledge_saver: Callable[[product_research.ProductResearchOutput], None],
):
    def audit_for(state: OrchestratorState) -> AuditLogger:
        return audit_factory(uuid.UUID(state["run_id"]))

    def target_of(state: OrchestratorState) -> str:
        rt = _parse_request_type(state.get("request_type"))
        return AGENT_SPECS[rt].node if rt else "reject"

    def route(state: OrchestratorState) -> dict:
        start = time.perf_counter()
        audit_for(state).log(
            agent_name=ORCHESTRATOR, node_name="route",
            input={"request_type": str(state.get("request_type"))},
            output={"target": target_of(state)}, duration_ms=_ms(start),
        )
        return {"status": "running"}

    def make_agent_node(spec: AgentSpec):
        def node(state: OrchestratorState) -> dict:
            run_id = uuid.UUID(state["run_id"])
            try:
                inp = spec.input_model.model_validate(state["payload"])
            except ValidationError as e:
                return {"result": None, "status": "failed", "error_type": "validation",
                        "error": f"Invalid payload for {spec.agent_name}: {e}"}
            try:
                out = spec.run(inp, llm=llm, audit=audit_factory(run_id), settings=settings)
            except Exception as e:
                et = classify_error(e)
                if et == "internal":
                    logger.exception("agent failed", extra={"agent_name": spec.agent_name})
                    msg = f"{type(e).__name__}: {e}"
                else:
                    msg = str(e)  # refusal text includes the category
                return {"result": None, "status": "failed", "error_type": et, "error": msg}
            return {"result": out.model_dump(mode="json"), "status": "running",
                    "error": None, "error_type": None}
        return node

    def reject(state: OrchestratorState) -> dict:
        start = time.perf_counter()
        msg = f"Unknown request_type: {state.get('request_type')!r}"
        audit_for(state).log(
            agent_name=ORCHESTRATOR, node_name="reject",
            input={"request_type": str(state.get("request_type"))}, output=None,
            status="error", error=msg, duration_ms=_ms(start),
        )
        return {"result": None, "status": "failed", "error": msg, "error_type": "unknown_request"}

    def persist(state: OrchestratorState) -> dict:
        start = time.perf_counter()
        audit = audit_for(state)
        snapshot = {"request_type": str(state.get("request_type"))}
        if state.get("status") == "failed":
            audit.log(
                agent_name=ORCHESTRATOR, node_name="persist", input=snapshot,
                output={"skipped": True, "reason": "run failed"}, status="error",
                error=state.get("error"), duration_ms=_ms(start),
            )
            return {}
        result = state.get("result") or {}
        knowledge_saved = False
        knowledge_error = None
        if _parse_request_type(state.get("request_type")) is RequestType.new_product:
            try:
                knowledge_saver(product_research.ProductResearchOutput.model_validate(result))
                knowledge_saved = True
            except Exception as e:  # a lost knowledge item must not fail a finished run
                logger.exception("knowledge save failed")
                knowledge_error = f"{type(e).__name__}: {e}"
        status = "needs_review" if result.get("needs_human_review") is True else "succeeded"
        audit.log(
            agent_name=ORCHESTRATOR, node_name="persist", input=snapshot,
            output={"status": status, "knowledge_saved": knowledge_saved,
                    "knowledge_error": knowledge_error},
            duration_ms=_ms(start),
        )
        return {"status": status}

    g = StateGraph(OrchestratorState)
    g.add_node("route", route)
    for spec in AGENT_SPECS.values():
        g.add_node(spec.node, make_agent_node(spec))
    g.add_node("reject", reject)
    g.add_node("persist", persist)
    g.add_edge(START, "route")
    g.add_conditional_edges(
        "route", target_of, {**{s.node: s.node for s in AGENT_SPECS.values()}, "reject": "reject"})
    for spec in AGENT_SPECS.values():
        g.add_edge(spec.node, "persist")
    g.add_edge("reject", "persist")
    g.add_edge("persist", END)
    return g.compile(checkpointer=checkpointer)
