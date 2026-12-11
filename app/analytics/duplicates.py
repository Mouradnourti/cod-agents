"""Duplicate-order detection. Pure."""
from collections.abc import Iterable
from datetime import timedelta
from typing import Any

from app.analytics.followup import as_utc

WINDOW = timedelta(hours=48)


def order_time(o: Any):
    return o.ordered_at or o.created_at


def _same_product(a: Any, b: Any) -> bool:
    if a.product_id is not None and a.product_id == b.product_id:
        return True
    return (a.product_name or "").strip().lower() == (b.product_name or "").strip().lower()


def find_duplicate(order: Any, same_phone: Iterable[Any]) -> str | None:
    """external_id of the most recent other order with the same product, created within the 48 hours
    before `order`, and not cancelled. `same_phone` holds the orders sharing this order's phone key."""
    t = order_time(order)
    if t is None:
        return None
    t = as_utc(t)
    best, best_t = None, None
    for o in same_phone:
        if o.id == order.id or o.status == "cancelled":
            continue
        ot = order_time(o)
        if ot is None:
            continue
        ot = as_utc(ot)
        if not (timedelta(0) <= t - ot <= WINDOW) or not _same_product(order, o):
            continue
        if best_t is None or ot > best_t:
            best, best_t = o, ot
    return best.external_id if best is not None else None
