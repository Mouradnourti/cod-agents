import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import ValidationError

from app.agents.order_confirmation import OrderConfirmationInput, OrderConfirmationOutput
from app.agents.order_confirmation.schemas import ChatTurn, PendingOrder
from app.analytics.insights import OrderInsights
from app.api.catalog_schemas import (
    ContactKind, ContactOut, ImportRowError, OrderBulkIn, OrderBulkOut, OrderCreate, OrderImportRequest,
    OrderImportResult, OrderImportRow, OrderOut, OrderPage, OrderPatch, OrderStats, ReplyIn, ReplyOut,
    OrderStatus,
)
from app.api.catalog_views import (
    apply_reply_intent, build_insights, build_order_stats, to_order_out, turn, with_status_timestamps,
)
from app.api.deps import (
    get_blocklist_store, get_business_settings, get_order_store, get_product_store, get_runner,
    get_task_enqueuer, get_template_store,
)
from app.api.routes_agents import _dispatch, _run_response
from app.api.views import window_start
from app.core.business import BusinessSettings
from app.core.schemas import Price
from app.db.extra_stores import BlocklistStore, TemplateStore
from app.db.order_store import OrderRecord, OrderStore
from app.db.product_store import ProductStore
from app.integrations.message_templates import render_message
from app.integrations.phones import mask_phone_display, normalize_phone
from app.orchestrator.runner import OrchestratorRunner
from app.orchestrator.state import RequestType

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/orders", tags=["orders"])

HISTORY_TURNS = 10
_ALL = 1_000_000
_RISK_LEVELS = ("medium", "high", "blocked")


def _must_get(store: OrderStore, order_id: uuid.UUID) -> OrderRecord:
    rec = store.get(order_id)
    if rec is None:
        raise HTTPException(status_code=404, detail={"message": "order not found",
                                                     "order_id": str(order_id)})
    return rec


def _out(rec: OrderRecord, bs: BusinessSettings, insights: OrderInsights | None = None) -> OrderOut:
    return to_order_out(rec, bs.phone_country_code, insights)


# ---- collection endpoints (registered before /{order_id}) ----------------------------------

@router.get("", response_model=OrderPage)
def list_orders(
    status: OrderStatus | None = None,
    product_id: uuid.UUID | None = None,
    q: str | None = None,
    follow_up_due: bool | None = None,
    risk: str | None = Query(None, description="medium | high | blocked (comma-separated allowed)"),
    has_duplicate: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    store: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    levels = {x.strip() for x in risk.split(",") if x.strip()} if risk else set()
    if levels - set(_RISK_LEVELS):
        raise HTTPException(status_code=422, detail=f"risk must be one of {', '.join(_RISK_LEVELS)}")
    insights = build_insights(store, blocklist, bs)  # one pass over the orders, grouped by phone
    if follow_up_due or levels or has_duplicate:
        # The derived filters need every matching order, then we page in memory.
        recs, _ = store.list(status=status, product_id=product_id, q=q, limit=_ALL, offset=0)
        recs = [r for r in recs
                if (not follow_up_due or insights.follow_up(r) == "due")
                and (not levels or insights.risk_for(r).level in levels)
                and (not has_duplicate or insights.duplicate_of(r) is not None)]
        total, recs = len(recs), recs[offset:offset + limit]
    else:
        recs, total = store.list(status=status, product_id=product_id, q=q, limit=limit, offset=offset)
    return OrderPage(items=[_out(r, bs, insights) for r in recs], total=total, limit=limit, offset=offset)


@router.get("/stats", response_model=OrderStats)
def order_stats(
    days: int = Query(30, ge=1, le=365),
    store: OrderStore = Depends(get_order_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    return build_order_stats(store.all(since=window_start(days)), days=days, currency=bs.currency)


@router.post("", response_model=OrderOut, status_code=201)
def create_order(
    body: OrderCreate,
    store: OrderStore = Depends(get_order_store),
    products: ProductStore = Depends(get_product_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    if store.get_by_external_id(body.external_id) is not None:
        raise HTTPException(status_code=409, detail={
            "message": f"an order with external_id {body.external_id!r} already exists"})
    if body.product_id is not None and products.get(body.product_id) is None:
        raise HTTPException(status_code=404, detail={"message": "product not found"})
    fields = body.model_dump()
    fields["currency"] = fields["currency"] or bs.currency
    fields["total_price"] = round(fields["total_price"], 2)
    rec = store.create(**with_status_timestamps(None, fields))
    return _out(rec, bs, build_insights(store, blocklist, bs))


@router.post("/import", response_model=OrderImportResult)
def import_orders(
    body: OrderImportRequest,
    store: OrderStore = Depends(get_order_store),
    products: ProductStore = Depends(get_product_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    by_name = {p.name.strip().lower(): p.id for p in products.list()}
    result = OrderImportResult()
    touched: list[uuid.UUID] = []
    for i, raw in enumerate(body.rows, start=1):
        ext = raw.get("external_id")
        ext = str(ext).strip() if ext is not None and str(ext).strip() else None
        try:
            row = OrderImportRow.model_validate(raw)
        except ValidationError as e:
            msg = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'row'}: {err['msg']}"
                            for err in e.errors()[:4])
            result.errors.append(ImportRowError(row=i, external_id=ext, message=msg))
            continue
        fields = row.model_dump(exclude_unset=True, exclude_none=True)
        fields["external_id"] = row.external_id
        fields["total_price"] = round(row.total_price, 2)
        fields["currency"] = row.currency or bs.currency
        pid = by_name.get(row.product_name.strip().lower())
        if pid is not None:
            fields["product_id"] = pid
        existing = store.get_by_external_id(row.external_id)
        if existing is None:
            touched.append(store.create(**with_status_timestamps(None, fields)).id)
            result.created += 1
        elif body.update_existing:
            fields.pop("external_id")
            if row.currency is None:  # don't overwrite a stored currency with the default
                fields["currency"] = existing.currency
            store.update(existing.id, **with_status_timestamps(existing, fields))
            touched.append(existing.id)
            result.updated += 1
        else:
            result.skipped += 1
    if touched:  # blocked / high-risk phones are never rejected, only counted
        insights = build_insights(store, blocklist, bs)
        by_id = {o.id: o for g in insights.groups.values() for o in g}
        result.flagged = sum(1 for oid in touched if oid in by_id
                             and insights.risk_for(by_id[oid]).level in ("high", "blocked"))
    logger.info("orders imported", extra={"n_created": result.created, "n_updated": result.updated,
                                          "n_skipped": result.skipped, "n_errors": len(result.errors),
                                          "n_flagged": result.flagged})
    return result


@router.post("/bulk", response_model=OrderBulkOut)
def bulk_update(body: OrderBulkIn, store: OrderStore = Depends(get_order_store)):
    """Change status / courier / tracking for many orders at once. Unknown ids are skipped."""
    now = datetime.now(timezone.utc)
    updates: list[tuple[uuid.UUID, dict]] = []
    for oid in dict.fromkeys(body.ids):
        order = store.get(oid)
        if order is None:
            continue
        fields: dict = {}
        if body.status is not None:
            fields["status"] = body.status
        if body.courier is not None:
            fields["courier"] = body.courier
        if body.tracking_prefix is not None:
            fields["tracking_number"] = body.tracking_prefix + order.external_id
        updates.append((oid, with_status_timestamps(order, fields, now)))
    return OrderBulkOut(updated=store.update_many(updates))


# ---- single order ----------------------------------------------------------------------------

@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, store: OrderStore = Depends(get_order_store),
              blocklist: BlocklistStore = Depends(get_blocklist_store),
              bs: BusinessSettings = Depends(get_business_settings)):
    return _out(_must_get(store, order_id), bs, build_insights(store, blocklist, bs))


@router.patch("/{order_id}", response_model=OrderOut)
def patch_order(
    order_id: uuid.UUID, body: OrderPatch,
    store: OrderStore = Depends(get_order_store),
    products: ProductStore = Depends(get_product_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    existing = _must_get(store, order_id)
    fields = body.model_dump(exclude_unset=True)
    for k in ("status", "city", "phone"):  # NOT NULL columns
        if k in fields and fields[k] is None:
            raise HTTPException(status_code=422, detail=f"{k} cannot be null")
    if fields.get("product_id") is not None and products.get(fields["product_id"]) is None:
        raise HTTPException(status_code=404, detail={"message": "product not found"})
    if "shipping_cost" in fields and fields["shipping_cost"] is not None:
        fields["shipping_cost"] = round(fields["shipping_cost"], 2)
    rec = store.update(order_id, **with_status_timestamps(existing, fields))  # type: ignore[arg-type]
    return _out(rec, bs, build_insights(store, blocklist, bs))  # type: ignore[arg-type]


@router.delete("/{order_id}", status_code=204)
def delete_order(order_id: uuid.UUID, store: OrderStore = Depends(get_order_store)):
    _must_get(store, order_id)
    store.delete(order_id)
    return Response(status_code=204)


def _contact_warning(risk) -> str | None:
    if risk.level == "blocked":
        return "This customer is on your blocklist. " + "; ".join(r for r in risk.reasons[1:])
    if risk.level == "high":
        return "High-risk customer: " + "; ".join(risk.reasons) + "."
    return None


@router.post("/{order_id}/contact", response_model=ContactOut)
def contact_order(
    order_id: uuid.UUID,
    kind: ContactKind = "confirmation",
    store: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    templates: TemplateStore = Depends(get_template_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    """Builds the message of `kind` and a wa.me link and records the contact. Sends nothing.

    confirmation / followup count as an attempt (attempts+1, new -> awaiting_reply); the other kinds
    (shipped, delivery_day, review_request) only append to the conversation and set last_contact_at."""
    order = _must_get(store, order_id)
    digits = normalize_phone(order.phone, bs.phone_country_code)
    if digits is None:
        raise HTTPException(status_code=422, detail="Phone number can't be used for WhatsApp")
    language = order.language or bs.default_language
    message = render_message(kind, order, language, bs.shop_name,
                             override=templates.all().get((kind, language)))
    warning = _contact_warning(build_insights(store, blocklist, bs).risk_for(order))
    now = datetime.now(timezone.utc)
    fields: dict = {"conversation": [*order.conversation, turn("agent", message, now)],
                    "last_contact_at": now}
    if kind in ("confirmation", "followup"):
        fields["contact_attempts"] = order.contact_attempts + 1
        if order.status == "new":
            fields["status"] = "awaiting_reply"
    store.update(order_id, **fields)
    logger.info("order contact link built", extra={"order": order.external_id, "kind": kind,
                                                   "to": mask_phone_display(order.phone)})
    return ContactOut(message=message, whatsapp_url=f"https://wa.me/{digits}?text={quote(message, safe='')}",
                      language=language, kind=kind, warning=warning)


@router.post("/{order_id}/reply", response_model=ReplyOut)
def reply_to_order(
    order_id: uuid.UUID, body: ReplyIn, response: Response,
    store: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    runner: OrchestratorRunner = Depends(get_runner),
    enqueue: Callable[[uuid.UUID], str | None] = Depends(get_task_enqueuer),
    bs: BusinessSettings = Depends(get_business_settings),
):
    order = _must_get(store, order_id)
    history = [ChatTurn(role=t["role"], text=t["text"]) for t in order.conversation[-HISTORY_TURNS:]
               if t.get("role") in ("agent", "customer") and t.get("text")]
    inp = OrderConfirmationInput(
        customer_message=body.customer_message,
        order=PendingOrder(
            order_id=order.external_id, customer_name=order.customer_name, phone=order.phone,
            product_name=order.product_name, quantity=order.quantity,
            total_price=Price(amount=order.total_price, currency=order.currency),
            delivery_city=order.city, delivery_address=order.address),
        conversation_history=history,
    )
    order = store.update(order_id, conversation=[*order.conversation,
                                                 turn("customer", body.customer_message)])  # type: ignore[assignment]
    run = _dispatch(runner, enqueue, response, RequestType.handle_whatsapp_message, inp,
                    OrderConfirmationOutput, False, product_id=order.product_id, order_id=order_id)
    store.update(order_id, last_run_id=run.run_id)
    rec = runner.get(run.run_id)
    # Only a clean (not needs_review) result moves the status; reviews apply it on approve.
    if rec is not None and rec.status == "succeeded" and rec.output:
        apply_reply_intent(store, order_id, rec.output.get("intent"))
    return ReplyOut(order=_out(store.get(order_id), bs, build_insights(store, blocklist, bs)),  # type: ignore[arg-type]
                    run=_run_response(rec))  # type: ignore[arg-type]
