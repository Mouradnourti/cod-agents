"""Pure helpers for products/orders: output mapping, rates, stats, status automation."""
import uuid
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

from app.analytics.insights import OrderInsights
from app.analytics.duplicates import order_time
from app.analytics.rates import CONFIRMED_SIDE as _CONFIRMED_SIDE, REJECTED_SIDE as _REJECTED_SIDE, rates
from app.api.catalog_schemas import CustomerOut, OrderOut, OrderStats, ProductOut, ProductSummary
from app.core.business import BusinessSettings
from app.db.extra_stores import BlocklistStore
from app.db.order_store import STATUSES, OrderRecord, OrderStore
from app.db.product_store import ProductRecord
from app.db.run_store import RunRecord
from app.integrations.phones import mask_phone_display, normalize_phone

# Customer replies may only move an order that is still being worked on.
_AUTOMATABLE = ("new", "awaiting_reply", "no_answer")


def _count(orders: Iterable[OrderRecord]) -> dict[str, int]:
    by = {s: 0 for s in STATUSES}
    for o in orders:
        by[o.status] = by.get(o.status, 0) + 1
    return by


def delivered_revenue(orders: Iterable[OrderRecord]) -> float:
    return round(sum(o.total_price for o in orders if o.status == "delivered"), 2)


def build_insights(orders: OrderStore, blocklist: BlocklistStore, bs: BusinessSettings,
                   now: datetime | None = None) -> OrderInsights:
    """One pass over the orders store: groups by phone key so per-row risk/duplicates are O(group)."""
    return OrderInsights(orders.all(), blocklist.all().keys(), default_cc=bs.phone_country_code,
                         risk_block_returns=bs.risk_block_returns,
                         followup_after_hours=bs.followup_after_hours,
                         max_contact_attempts=bs.max_contact_attempts, now=now)


def to_order_out(o: OrderRecord, default_cc: str, insights: OrderInsights | None = None) -> OrderOut:
    extra: dict[str, Any] = {}
    if insights is not None:
        extra = dict(risk=insights.risk_for(o), duplicate_of=insights.duplicate_of(o),
                     follow_up_due=insights.follow_up(o) == "due")
    return OrderOut(**o.model_dump(), phone_masked=mask_phone_display(o.phone),
                    whatsapp_ready=normalize_phone(o.phone, default_cc) is not None, **extra)


_STATUS_TS = {"shipped": "shipped_at", "delivered": "delivered_at", "returned": "returned_at"}


def with_status_timestamps(order: OrderRecord | None, fields: dict[str, Any],
                           now: datetime | None = None) -> dict[str, Any]:
    """When `fields` sets status to shipped/delivered/returned, fill the matching timestamp if empty
    (an explicit value in `fields` or an already stored one wins)."""
    ts = _STATUS_TS.get(fields.get("status") or "")
    if ts is None or fields.get(ts) is not None:
        return fields
    if order is not None and getattr(order, ts) is not None:
        return fields
    return {**fields, ts: now or datetime.now(timezone.utc)}


def to_customer_out(key: str, insights: OrderInsights) -> CustomerOut:
    orders = insights.groups[key]
    latest = max(orders, key=lambda o: order_time(o) or datetime.min.replace(tzinfo=timezone.utc))
    delivered = [o for o in orders if o.status == "delivered"]
    risk = insights.customer_risk(key)
    return CustomerOut(
        phone_key=key, phone_masked=mask_phone_display(latest.phone), name=latest.customer_name,
        city=latest.city, orders=len(orders), delivered=len(delivered),
        returned=sum(1 for o in orders if o.status == "returned"),
        cancelled=sum(1 for o in orders if o.status == "cancelled"),
        revenue=round(sum(o.total_price for o in delivered), 2), last_order_at=order_time(latest),
        risk=risk, blocked=key in insights.blocked)


def build_order_stats(orders: list[OrderRecord], *, days: int, currency: str) -> OrderStats:
    by = _count(orders)
    conf, deliv = rates(by)
    return OrderStats(
        days=days, total=len(orders), by_status=by, pending_contact=by["new"],
        awaiting_reply=by["awaiting_reply"], confirmation_rate=conf, delivery_rate=deliv,
        delivered_revenue=delivered_revenue(orders), currency=currency,
    )


def build_product_summary(runs: list[RunRecord], orders: list[OrderRecord]) -> ProductSummary:
    research = sorted((r for r in runs if r.request_type == "new_product"),
                      key=lambda r: r.created_at or datetime.min.replace(tzinfo=timezone.utc))
    latest = next((r for r in reversed(research) if r.output), None)
    by = _count(orders)
    conf, deliv = rates(by)
    score = (latest.output or {}).get("product_score") if latest else None
    return ProductSummary(
        research_runs=len(research),
        latest_score=int(score) if isinstance(score, (int, float)) else None,
        latest_recommendation=(latest.output or {}).get("recommendation") if latest else None,
        ad_copy_runs=sum(1 for r in runs if r.request_type == "generate_ad_copy"),
        orders=len(orders),
        confirmed_orders=sum(by[s] for s in _CONFIRMED_SIDE),
        delivered_orders=by["delivered"], delivered_revenue=delivered_revenue(orders),
        confirmation_rate=conf, delivery_rate=deliv,
    )


def to_product_out(p: ProductRecord, runs: list[RunRecord], orders: list[OrderRecord]) -> ProductOut:
    margin = multiple = None
    if p.selling_price is not None and p.cost_price is not None:
        margin = round(p.selling_price - p.cost_price, 2)
        multiple = round(p.selling_price / p.cost_price, 2) if p.cost_price > 0 else None
    return ProductOut(**p.model_dump(), margin=margin, margin_multiple=multiple,
                      summary=build_product_summary(runs, orders))


def apply_reply_intent(store: OrderStore, order_id: uuid.UUID, intent: str | None) -> OrderRecord | None:
    """Status automation: confirm -> confirmed, cancel -> cancelled; anything else unchanged."""
    order = store.get(order_id)
    if order is None or order.status not in _AUTOMATABLE:
        return order
    new = {"confirm": "confirmed", "cancel": "cancelled"}.get(intent or "")
    return store.update(order_id, status=new) if new else order


def turn(role: str, text: str, at: datetime | None = None) -> dict[str, Any]:
    return {"role": role, "text": text, "at": (at or datetime.now(timezone.utc)).isoformat()}
