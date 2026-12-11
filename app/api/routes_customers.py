"""Customers (grouped by phone), risk and the blocklist (E4)."""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.analytics.duplicates import order_time
from app.api.catalog_schemas import BlockIn, CustomerDetail, CustomerOut, CustomerPage
from app.api.catalog_views import build_insights, to_customer_out, to_order_out
from app.api.deps import get_blocklist_store, get_business_settings, get_order_store
from app.core.business import BusinessSettings
from app.db.extra_stores import BlocklistStore
from app.db.order_store import OrderStore, phone_query
from datetime import datetime, timezone

router = APIRouter(prefix="/customers", tags=["customers"])

_KEY = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
_FLOOR = datetime.min.replace(tzinfo=timezone.utc)


def _check_key(key: str) -> str:
    if not _KEY.match(key):
        raise HTTPException(status_code=422, detail="invalid phone key")
    return key


def list_customer_outs(insights, q: str | None = None, risk: str | None = None) -> list[CustomerOut]:
    """All customers (newest order first), optionally filtered by search text / risk level."""
    needle = (q or "").strip().lower()
    digits = phone_query(q) if q else ""
    outs: list[CustomerOut] = []
    for key, orders in insights.groups.items():
        if needle:
            hit = needle in key or any(
                needle in o.customer_name.lower() or needle in o.city.lower()
                or (digits and digits in "".join(ch for ch in o.phone if ch.isdigit())) for o in orders)
            if not hit:
                continue
        c = to_customer_out(key, insights)
        if risk and c.risk.level != risk:
            continue
        outs.append(c)
    outs.sort(key=lambda c: c.last_order_at or _FLOOR, reverse=True)
    return outs


@router.get("", response_model=CustomerPage)
def list_customers(
    q: str | None = None,
    risk: str | None = Query(None, pattern="^(low|medium|high|blocked)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    orders: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    outs = list_customer_outs(build_insights(orders, blocklist, bs), q, risk)
    return CustomerPage(items=outs[offset:offset + limit], total=len(outs))


@router.get("/{phone_key}", response_model=CustomerDetail)
def get_customer(
    phone_key: str,
    orders: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    _check_key(phone_key)
    insights = build_insights(orders, blocklist, bs)
    group = insights.groups.get(phone_key)
    if not group:
        raise HTTPException(status_code=404, detail={"message": "customer not found"})
    newest_first = sorted(group, key=lambda o: order_time(o) or _FLOOR, reverse=True)
    return CustomerDetail(
        customer=to_customer_out(phone_key, insights),
        orders=[to_order_out(o, bs.phone_country_code, insights) for o in newest_first])


@router.post("/{phone_key}/block", status_code=204)
def block_customer(phone_key: str, body: BlockIn,
                   blocklist: BlocklistStore = Depends(get_blocklist_store)):
    blocklist.add(_check_key(phone_key), body.reason.strip())
    return Response(status_code=204)


@router.delete("/{phone_key}/block", status_code=204)
def unblock_customer(phone_key: str, blocklist: BlocklistStore = Depends(get_blocklist_store)):
    blocklist.remove(_check_key(phone_key))
    return Response(status_code=204)
