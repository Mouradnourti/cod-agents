"""Order persistence behind a Protocol (Sql for production, InMemory for demo/tests)."""
from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update as sa_update

from app.db.models import Order
from app.db.product_store import money

STATUSES = ("new", "awaiting_reply", "confirmed", "cancelled", "no_answer", "shipped",
            "delivered", "returned")


class OrderRecord(BaseModel):
    id: uuid.UUID
    external_id: str
    product_id: uuid.UUID | None = None
    product_name: str
    customer_name: str
    phone: str
    quantity: int = 1
    total_price: float
    currency: str
    city: str
    address: str | None = None
    language: str | None = None
    status: str = "new"
    contact_attempts: int = 0
    last_contact_at: datetime | None = None
    conversation: list[dict[str, Any]] = Field(default_factory=list)
    last_run_id: uuid.UUID | None = None
    notes: str | None = None
    ordered_at: datetime | None = None
    courier: str | None = None
    tracking_number: str | None = None
    shipping_cost: float | None = None  # None = use the product's / business default
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    returned_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class OrderStore(Protocol):
    def create(self, **fields: Any) -> OrderRecord: ...
    def get(self, order_id: uuid.UUID) -> OrderRecord | None: ...
    def get_by_external_id(self, external_id: str) -> OrderRecord | None: ...
    def list(self, *, status: str | None = None, product_id: uuid.UUID | None = None,
             q: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[OrderRecord], int]: ...
    def all(self, *, product_id: uuid.UUID | None = None,
            since: datetime | None = None) -> list[OrderRecord]: ...
    def update(self, order_id: uuid.UUID, **fields: Any) -> OrderRecord | None: ...
    def update_many(self, updates: list[tuple[uuid.UUID, dict[str, Any]]]) -> int: ...
    def delete(self, order_id: uuid.UUID) -> bool: ...
    def unlink_product(self, product_id: uuid.UUID) -> None: ...


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


def phone_query(q: str) -> str:
    """Digits to match against phones, only when the search looks like a phone number."""
    return _digits(q) if re.fullmatch(r"[\d\s+\-().]+", q.strip()) else ""


def _record(row: Order) -> OrderRecord:
    return OrderRecord(
        id=row.id, external_id=row.external_id, product_id=row.product_id,
        product_name=row.product_name, customer_name=row.customer_name, phone=row.phone,
        quantity=row.quantity, total_price=money(row.total_price) or 0.0, currency=row.currency,
        city=row.city, address=row.address, language=row.language, status=row.status,
        contact_attempts=row.contact_attempts or 0, last_contact_at=row.last_contact_at,
        conversation=list(row.conversation or []), last_run_id=row.last_run_id, notes=row.notes,
        ordered_at=row.ordered_at, courier=row.courier, tracking_number=row.tracking_number,
        shipping_cost=money(row.shipping_cost), shipped_at=row.shipped_at,
        delivered_at=row.delivered_at, returned_at=row.returned_at,
        created_at=row.created_at, updated_at=row.updated_at,
    )


class SqlOrderStore:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def create(self, **fields: Any) -> OrderRecord:
        with self.session_factory() as s:
            row = Order(id=uuid.uuid4(), **fields)
            s.add(row)
            s.commit()
            s.refresh(row)
            return _record(row)

    def get(self, order_id: uuid.UUID) -> OrderRecord | None:
        with self.session_factory() as s:
            row = s.get(Order, order_id)
            return _record(row) if row is not None else None

    def get_by_external_id(self, external_id: str) -> OrderRecord | None:
        with self.session_factory() as s:
            row = s.scalar(select(Order).where(Order.external_id == external_id))
            return _record(row) if row is not None else None

    def list(self, *, status: str | None = None, product_id: uuid.UUID | None = None,
             q: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[OrderRecord], int]:
        conds = []
        if status:
            conds.append(Order.status == status)
        if product_id is not None:
            conds.append(Order.product_id == product_id)
        if q and q.strip():
            term = f"%{q.strip()}%"
            parts = [Order.external_id.ilike(term), Order.customer_name.ilike(term),
                     Order.city.ilike(term)]
            digits = phone_query(q)
            if digits:
                parts.append(func.regexp_replace(Order.phone, r"\D", "", "g").like(f"%{digits}%"))
            conds.append(or_(*parts))
        with self.session_factory() as s:
            total = s.scalar(select(func.count()).select_from(Order).where(*conds)) or 0
            rows = s.scalars(select(Order).where(*conds)
                             .order_by(func.coalesce(Order.ordered_at, Order.created_at).desc(),
                                       Order.created_at.desc(), Order.id.desc())
                             .limit(limit).offset(offset)).all()
            return [_record(r) for r in rows], total

    def all(self, *, product_id: uuid.UUID | None = None,
            since: datetime | None = None) -> list[OrderRecord]:
        conds = []
        if product_id is not None:
            conds.append(Order.product_id == product_id)
        if since is not None:
            conds.append(Order.created_at >= since)
        with self.session_factory() as s:
            return [_record(r) for r in s.scalars(select(Order).where(*conds)).all()]

    def update(self, order_id: uuid.UUID, **fields: Any) -> OrderRecord | None:
        with self.session_factory() as s:
            row = s.get(Order, order_id)
            if row is None:
                return None
            for k, v in fields.items():
                setattr(row, k, v)
            s.commit()
            s.refresh(row)
            return _record(row)

    def update_many(self, updates: list[tuple[uuid.UUID, dict[str, Any]]]) -> int:
        """Applies several updates in one transaction; returns how many orders existed."""
        n = 0
        with self.session_factory() as s:
            for order_id, fields in updates:
                row = s.get(Order, order_id)
                if row is None:
                    continue
                for k, v in fields.items():
                    setattr(row, k, v)
                n += 1
            s.commit()
        return n

    def delete(self, order_id: uuid.UUID) -> bool:
        with self.session_factory() as s:
            row = s.get(Order, order_id)
            if row is None:
                return False
            s.delete(row)
            s.commit()
            return True

    def unlink_product(self, product_id: uuid.UUID) -> None:
        with self.session_factory() as s:
            s.execute(sa_update(Order).where(Order.product_id == product_id).values(product_id=None))
            s.commit()


class InMemoryOrderStore:
    def __init__(self) -> None:
        self.orders: dict[uuid.UUID, OrderRecord] = {}

    def create(self, **fields: Any) -> OrderRecord:
        now = datetime.now(timezone.utc)
        fields.setdefault("created_at", now)
        fields["updated_at"] = fields.get("updated_at") or now
        rec = OrderRecord(id=uuid.uuid4(), **fields)
        self.orders[rec.id] = rec
        return rec

    def get(self, order_id: uuid.UUID) -> OrderRecord | None:
        return self.orders.get(order_id)

    def get_by_external_id(self, external_id: str) -> OrderRecord | None:
        return next((o for o in self.orders.values() if o.external_id == external_id), None)

    def list(self, *, status: str | None = None, product_id: uuid.UUID | None = None,
             q: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[OrderRecord], int]:
        recs = [o for o in list(self.orders.values())
                if (not status or o.status == status)
                and (product_id is None or o.product_id == product_id)]
        if q and q.strip():
            needle = q.strip().lower()
            digits = phone_query(q)
            recs = [o for o in recs if needle in o.external_id.lower()
                    or needle in o.customer_name.lower() or needle in o.city.lower()
                    or (digits and digits in _digits(o.phone))]
        floor = datetime.min.replace(tzinfo=timezone.utc)
        order = {o.id: i for i, o in enumerate(self.orders.values())}
        recs.sort(key=lambda o: (o.ordered_at or o.created_at or floor, o.created_at or floor,
                                 order.get(o.id, 0)), reverse=True)
        return recs[offset:offset + limit], len(recs)

    def all(self, *, product_id: uuid.UUID | None = None,
            since: datetime | None = None) -> list[OrderRecord]:
        return [o for o in list(self.orders.values())
                if (product_id is None or o.product_id == product_id)
                and (since is None or (o.created_at is not None and o.created_at >= since))]

    def update(self, order_id: uuid.UUID, **fields: Any) -> OrderRecord | None:
        rec = self.orders.get(order_id)
        if rec is None:
            return None
        rec = OrderRecord.model_validate({**rec.model_dump(), **fields,
                                          "updated_at": datetime.now(timezone.utc)})
        self.orders[order_id] = rec
        return rec

    def update_many(self, updates: list[tuple[uuid.UUID, dict[str, Any]]]) -> int:
        n = 0
        for order_id, fields in updates:
            if self.update(order_id, **fields) is not None:
                n += 1
        return n

    def delete(self, order_id: uuid.UUID) -> bool:
        return self.orders.pop(order_id, None) is not None

    def unlink_product(self, product_id: uuid.UUID) -> None:
        for oid, o in list(self.orders.items()):
            if o.product_id == product_id:
                self.orders[oid] = o.model_copy(update={"product_id": None})
