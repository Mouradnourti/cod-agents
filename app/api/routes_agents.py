import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from app.agents.ad_copy import AdCopyInput, AdCopyOutput
from app.agents.campaign_analyst import CampaignAnalysisInput, CampaignAnalysisOutput
from app.agents.order_confirmation import OrderConfirmationInput, OrderConfirmationOutput
from app.agents.product_research import ProductResearchInput, ProductResearchOutput
from app.api.catalog_views import apply_reply_intent, turn
from app.api.deps import (
    get_audit_factory, get_business_settings, get_llm_kind, get_log_reader, get_order_store, get_product_store, get_runner,
    get_task_enqueuer,
)
from app.api.schemas import (
    LogPage, PublicConfig, ReviewAction, RunPage, RunResponse, StatsOut,
)
from app.core.business import BusinessSettings
from app.api.views import build_stats, to_summary, window_start
from app.audit.logger import AuditLogger
from app.audit.reader import LogReader
from app.core.config import Settings, get_settings
from app.db.order_store import OrderStore
from app.db.product_store import ProductStore
from app.db.run_store import RunRecord
from app.integrations import mock_whatsapp
from app.orchestrator.runner import OrchestratorRunner, RunFailed
from app.orchestrator.state import RequestType

logger = logging.getLogger(__name__)

APP_VERSION = "0.4.0"

router = APIRouter(prefix="/agents", tags=["agents"])

Out = TypeVar("Out", bound=BaseModel)

# error_type -> HTTP status for failed synchronous runs
_HTTP_STATUS = {
    "refusal": 422, "validation": 422, "no_data": 422, "unknown_request": 422,
    "llm_error": 502, "internal": 500,
}


def _http_error(rec: RunRecord) -> HTTPException:
    f = RunFailed.from_record(rec)
    return HTTPException(
        status_code=_HTTP_STATUS.get(f.error_type, 500),
        detail={"run_id": str(f.run_id), "error_type": f.error_type, "message": f.message},
    )


def _dispatch(
    runner: OrchestratorRunner, enqueue: Callable[[uuid.UUID], str | None], response: Response,
    request_type: RequestType, inp: BaseModel, out_model: type[Out], async_mode: bool,
    product_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None,
) -> RunResponse[Out]:
    run_id = runner.submit(request_type, inp, product_id=product_id, order_id=order_id)
    if async_mode:
        try:
            task_id = enqueue(run_id)
            if task_id:
                runner.store.set_task_id(run_id, task_id)
        except Exception as e:
            logger.exception("enqueue failed")
            runner.fail(run_id, "internal", f"could not enqueue task: {type(e).__name__}: {e}")
            raise HTTPException(
                status_code=503,
                detail={"run_id": str(run_id), "error_type": "internal", "message": "task queue unavailable"},
            ) from e
        response.status_code = 202
        return RunResponse[out_model](run_id=run_id, status="queued", result=None,  # type: ignore[valid-type]
                                      product_id=product_id, order_id=order_id)
    rec = runner.execute(run_id)
    if rec.status == "failed":
        raise _http_error(rec)
    return RunResponse[out_model](  # type: ignore[valid-type]
        run_id=run_id, status=rec.status, product_id=product_id, order_id=order_id,
        result=out_model.model_validate(rec.output) if rec.output is not None else None,
    )


def _check_product(store: ProductStore, product_id: uuid.UUID | None) -> None:
    if product_id is not None and store.get(product_id) is None:
        raise HTTPException(status_code=404, detail={"message": "product not found",
                                                     "product_id": str(product_id)})


class ResearchProductRequest(ProductResearchInput):
    async_mode: bool = False


@router.post("/research-product", response_model=RunResponse[ProductResearchOutput])
def research_product(
    body: ResearchProductRequest, response: Response, product_id: uuid.UUID | None = None,
    runner: OrchestratorRunner = Depends(get_runner),
    enqueue: Callable[[uuid.UUID], str | None] = Depends(get_task_enqueuer),
    products: ProductStore = Depends(get_product_store),
):
    _check_product(products, product_id)
    # Strip the transport-only flag so the agent sees a pure ProductResearchInput.
    inp = ProductResearchInput(**body.model_dump(exclude={"async_mode"}))
    return _dispatch(runner, enqueue, response, RequestType.new_product, inp,
                     ProductResearchOutput, body.async_mode, product_id=product_id)


@router.post("/generate-ad-copy", response_model=RunResponse[AdCopyOutput])
def generate_ad_copy(
    body: AdCopyInput, response: Response, product_id: uuid.UUID | None = None,
    runner: OrchestratorRunner = Depends(get_runner),
    enqueue: Callable[[uuid.UUID], str | None] = Depends(get_task_enqueuer),
    products: ProductStore = Depends(get_product_store),
):
    _check_product(products, product_id)
    return _dispatch(runner, enqueue, response, RequestType.generate_ad_copy, body, AdCopyOutput, False,
                     product_id=product_id)


@router.post("/handle-message", response_model=RunResponse[OrderConfirmationOutput])
def handle_message(
    body: OrderConfirmationInput, response: Response,
    product_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None,
    runner: OrchestratorRunner = Depends(get_runner),
    enqueue: Callable[[uuid.UUID], str | None] = Depends(get_task_enqueuer),
    products: ProductStore = Depends(get_product_store),
    orders: OrderStore = Depends(get_order_store),
):
    _check_product(products, product_id)
    if order_id is not None and orders.get(order_id) is None:
        raise HTTPException(status_code=404, detail={"message": "order not found",
                                                     "order_id": str(order_id)})
    return _dispatch(runner, enqueue, response, RequestType.handle_whatsapp_message, body,
                     OrderConfirmationOutput, False, product_id=product_id, order_id=order_id)


class AnalyzeCampaignRequest(CampaignAnalysisInput):
    async_mode: bool = False


@router.post("/analyze-campaign", response_model=RunResponse[CampaignAnalysisOutput])
def analyze_campaign(
    body: AnalyzeCampaignRequest, response: Response, product_id: uuid.UUID | None = None,
    runner: OrchestratorRunner = Depends(get_runner),
    enqueue: Callable[[uuid.UUID], str | None] = Depends(get_task_enqueuer),
    products: ProductStore = Depends(get_product_store),
):
    _check_product(products, product_id)
    inp = CampaignAnalysisInput(**body.model_dump(exclude={"async_mode"}))
    return _dispatch(runner, enqueue, response, RequestType.analyze_campaign, inp,
                     CampaignAnalysisOutput, body.async_mode, product_id=product_id)


@router.get("/logs", response_model=LogPage)
def list_logs(
    agent_name: str | None = None,
    run_id: uuid.UUID | None = None,
    status: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    reader: LogReader = Depends(get_log_reader),
):
    return reader.query(agent_name=agent_name, run_id=run_id, status=status, since=since,
                        until=until, limit=limit, offset=offset)


def _run_response(rec: RunRecord) -> RunResponse[dict[str, Any]]:
    return RunResponse[dict[str, Any]](
        run_id=rec.id, status=rec.status, result=rec.output, error=rec.error,
        review=rec.review, review_status=rec.review_status, input=rec.input,
        product_id=rec.product_id, order_id=rec.order_id)


@router.get("/runs", response_model=RunPage)
def list_runs(
    request_type: str | None = None,
    status: str | None = None,
    product_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    runner: OrchestratorRunner = Depends(get_runner),
):
    # Registered before /runs/{run_id} so "runs" is never parsed as an id.
    recs, total = runner.store.list(request_type=request_type, status=status,
                                    product_id=product_id, order_id=order_id,
                                    limit=limit, offset=offset)
    return RunPage(items=[to_summary(r) for r in recs], total=total, limit=limit, offset=offset)


@router.get("/stats", response_model=StatsOut)
def get_stats(
    days: int = Query(7, ge=1, le=90),
    runner: OrchestratorRunner = Depends(get_runner),
    reader: LogReader = Depends(get_log_reader),
    settings: Settings = Depends(get_settings),
    llm_kind: str = Depends(get_llm_kind),
):
    since = window_start(days)
    _, open_reviews = runner.store.list(status="needs_review", limit=1)
    model = settings.anthropic_model if llm_kind == "real" else "demo-fake"
    return build_stats(
        days=days, runs=runner.store.runs_since(since), usage=reader.usage_since(since),
        needs_review_open=open_reviews, model=model, llm_kind=llm_kind,
        demo_mode=settings.demo_mode,
    )


@router.get("/config", response_model=PublicConfig)
def get_public_config(settings: Settings = Depends(get_settings),
                      llm_kind: str = Depends(get_llm_kind),
                      bs: BusinessSettings = Depends(get_business_settings)):
    return PublicConfig(
        version=APP_VERSION, demo_mode=settings.demo_mode, llm_kind=llm_kind,  # type: ignore[arg-type]
        model=settings.anthropic_model if llm_kind == "real" else "demo-fake",
        whatsapp_auto_send=settings.whatsapp_auto_send,
        order_confidence_threshold=settings.order_confidence_threshold,
        order_auto_handle_cancel=settings.order_auto_handle_cancel,
        # runtime business settings win over the .env values that only seed them
        default_phone_country_code=bs.phone_country_code,
        default_currency=bs.currency,
        default_message_language=bs.default_language,
    )


@router.get("/runs/{run_id}", response_model=RunResponse[dict[str, Any]])
def get_run(run_id: uuid.UUID, runner: OrchestratorRunner = Depends(get_runner)):
    rec = runner.get(run_id)
    if rec is None:
        raise HTTPException(status_code=404, detail={"run_id": str(run_id), "message": "run not found"})
    return _run_response(rec)


@router.post("/runs/{run_id}/resume", response_model=RunResponse[dict[str, Any]])
def resume_run(run_id: uuid.UUID, runner: OrchestratorRunner = Depends(get_runner)):
    if runner.get(run_id) is None:
        raise HTTPException(status_code=404, detail={"run_id": str(run_id), "message": "run not found"})
    # DECISION: resume always answers 200 with the run's state (failure is visible in status/error).
    return _run_response(runner.resume(run_id))


@router.post("/runs/{run_id}/review", response_model=RunResponse[dict[str, Any]])
def review_run(
    run_id: uuid.UUID, body: ReviewAction,
    runner: OrchestratorRunner = Depends(get_runner),
    audit_factory: Callable[[uuid.UUID], AuditLogger] = Depends(get_audit_factory),
    orders: OrderStore = Depends(get_order_store),
):
    rec = runner.get(run_id)
    if rec is None:
        raise HTTPException(status_code=404, detail={"run_id": str(run_id), "message": "run not found"})
    if rec.request_type != RequestType.handle_whatsapp_message.value or rec.status != "needs_review":
        raise HTTPException(status_code=409, detail={
            "run_id": str(run_id),
            "message": "only WhatsApp runs with status needs_review can be reviewed "
                       f"(this run is {rec.request_type} / {rec.status})"})
    output = rec.output or {}
    reply = body.final_reply or output.get("draft_reply") or ""
    message_id = None
    if body.action == "approve":
        phone = (rec.input.get("order") or {}).get("phone", "")
        # MOCK send: never reaches WhatsApp (see app/integrations/mock_whatsapp.py).
        message_id = mock_whatsapp.send_whatsapp_message(phone, reply).message_id
    review = {
        "action": body.action,
        "final_reply": reply if body.action == "approve" else body.final_reply,
        "note": body.note,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "message_id": message_id,
    }
    review_status = "approved" if body.action == "approve" else "rejected"
    runner.store.set_review(run_id, status="reviewed", review_status=review_status, review=review)
    audit_factory(run_id).log(
        agent_name="human_review", node_name="review",
        input={"order_id": output.get("order_id"), "action": body.action,
               "edited": bool(body.final_reply and body.final_reply != output.get("draft_reply"))},
        output={"review_status": review_status, "message_id": message_id},
        reasoning=body.note,
    )
    if body.action == "approve" and rec.order_id is not None:
        # Same automation as a clean reply, plus the approved text joins the order's conversation.
        order = orders.get(rec.order_id)
        if order is not None:
            orders.update(order.id, conversation=[*order.conversation, turn("agent", reply)])
            apply_reply_intent(orders, order.id, output.get("intent"))
    return _run_response(runner.get(run_id))  # type: ignore[arg-type]
