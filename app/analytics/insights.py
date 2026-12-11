"""Per-request order insights: risk, duplicates and follow-up state from ONE pass over the orders.

Orders are grouped by phone key once; every lookup afterwards only touches that phone's small group,
so annotating a page of orders never issues a query per row.
"""
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

from app.analytics.duplicates import find_duplicate, order_time
from app.analytics.followup import FollowUp, follow_up_state
from app.analytics.risk import Risk, assess
from app.integrations.phones import phone_key


class OrderInsights:
    def __init__(self, orders: Iterable[Any], blocked: Iterable[str], *, default_cc: str,
                 risk_block_returns: int = 2, followup_after_hours: int = 24,
                 max_contact_attempts: int = 3, now: datetime | None = None):
        self.blocked = set(blocked)
        self.default_cc = default_cc
        self.risk_block_returns = risk_block_returns
        self.followup_after_hours = followup_after_hours
        self.max_contact_attempts = max_contact_attempts
        self.now = now or datetime.now(timezone.utc)
        self.groups: dict[str, list[Any]] = {}
        self._key_by_id: dict[Any, str] = {}
        for o in orders:
            k = self.key_of(o)
            self._key_by_id[o.id] = k
            self.groups.setdefault(k, []).append(o)

    def key_of(self, o: Any) -> str:
        cached = self._key_by_id.get(o.id)
        if cached is not None:
            return cached
        # a phone with no digits at all must not merge unrelated orders into one "customer"
        return phone_key(o.phone, self.default_cc) or f"u{o.id.hex[:12]}"

    def group_of(self, o: Any) -> list[Any]:
        return self.groups.get(self.key_of(o), [])

    def risk_for(self, o: Any) -> Risk:
        """Risk from this phone's OTHER orders (the order itself is not counted)."""
        k = self.key_of(o)
        others = [x for x in self.groups.get(k, []) if x.id != o.id]
        return assess(others, k in self.blocked, self.risk_block_returns)

    def customer_risk(self, key: str) -> Risk:
        return assess(self.groups.get(key, []), key in self.blocked, self.risk_block_returns)

    def duplicate_of(self, o: Any) -> str | None:
        return find_duplicate(o, self.group_of(o))

    def follow_up(self, o: Any) -> FollowUp | None:
        return follow_up_state(o.status, o.last_contact_at, o.contact_attempts, self.now,
                               self.followup_after_hours, self.max_contact_attempts)

    def last_order_time(self, key: str):
        ts = [order_time(o) for o in self.groups.get(key, []) if order_time(o) is not None]
        return max(ts) if ts else None
