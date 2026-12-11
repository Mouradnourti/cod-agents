"""Product persistence behind a Protocol (Sql for production, InMemory for demo/tests)."""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import case, select

from app.db.models import Product

STAGES = ("idea", "testing", "scaling", "paused", "killed")
_STAGE_RANK = {s: i for i, s in enumerate(STAGES)}


def money(v: Any) -> float | None:
    """Numeric/Decimal/float -> float rounded to 2 places (API models keep money as float)."""
    return None if v is None else round(float(v), 2)


class ProductRecord(BaseModel):
    id: uuid.UUID
    name: str
    niche: str | None = None
    stage: str = "idea"
    target_markets: list[str] = Field(default_factory=list)
    selling_price: float | None = None
    cost_price: float | None = None
    currency: str
    notes: str | None = None
    position: int = 0
    shipping_cost: float | None = None
    return_cost: float | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ProductStore(Protocol):
    def create(self, **fields: Any) -> ProductRecord: ...
    def get(self, product_id: uuid.UUID) -> ProductRecord | None: ...
    def list(self) -> list[ProductRecord]: ...
    def update(self, product_id: uuid.UUID, **fields: Any) -> ProductRecord | None: ...
    def delete(self, product_id: uuid.UUID) -> bool: ...


def _record(row: Product) -> ProductRecord:
    return ProductRecord(
        id=row.id, name=row.name, niche=row.niche, stage=row.stage,
        target_markets=list(row.target_markets or []), selling_price=money(row.selling_price),
        cost_price=money(row.cost_price), currency=row.currency, notes=row.notes,
        position=row.position or 0, shipping_cost=money(row.shipping_cost),
        return_cost=money(row.return_cost), created_at=row.created_at, updated_at=row.updated_at,
    )


class SqlProductStore:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def create(self, **fields: Any) -> ProductRecord:
        with self.session_factory() as s:
            row = Product(id=uuid.uuid4(), **fields)
            s.add(row)
            s.commit()
            s.refresh(row)
            return _record(row)

    def get(self, product_id: uuid.UUID) -> ProductRecord | None:
        with self.session_factory() as s:
            row = s.get(Product, product_id)
            return _record(row) if row is not None else None

    def list(self) -> list[ProductRecord]:
        rank = case(*[(Product.stage == st, i) for st, i in _STAGE_RANK.items()], else_=99)
        with self.session_factory() as s:
            rows = s.scalars(select(Product).order_by(rank, Product.position, Product.created_at)).all()
            return [_record(r) for r in rows]

    def update(self, product_id: uuid.UUID, **fields: Any) -> ProductRecord | None:
        with self.session_factory() as s:
            row = s.get(Product, product_id)
            if row is None:
                return None
            for k, v in fields.items():
                setattr(row, k, v)
            s.commit()
            s.refresh(row)
            return _record(row)

    def delete(self, product_id: uuid.UUID) -> bool:
        with self.session_factory() as s:
            row = s.get(Product, product_id)
            if row is None:
                return False
            s.delete(row)  # orders.product_id is ON DELETE SET NULL
            s.commit()
            return True


class InMemoryProductStore:
    def __init__(self) -> None:
        self.products: dict[uuid.UUID, ProductRecord] = {}

    def create(self, **fields: Any) -> ProductRecord:
        now = datetime.now(timezone.utc)
        fields.setdefault("created_at", now)
        fields["updated_at"] = fields.get("updated_at") or now
        rec = ProductRecord(id=uuid.uuid4(), **fields)
        self.products[rec.id] = rec
        return rec

    def get(self, product_id: uuid.UUID) -> ProductRecord | None:
        return self.products.get(product_id)

    def list(self) -> list[ProductRecord]:
        floor = datetime.min.replace(tzinfo=timezone.utc)
        return sorted(self.products.values(), key=lambda p: (
            _STAGE_RANK.get(p.stage, 99), p.position, p.created_at or floor))

    def update(self, product_id: uuid.UUID, **fields: Any) -> ProductRecord | None:
        rec = self.products.get(product_id)
        if rec is None:
            return None
        rec = ProductRecord.model_validate({**rec.model_dump(), **fields,
                                            "updated_at": datetime.now(timezone.utc)})
        self.products[product_id] = rec
        return rec

    def delete(self, product_id: uuid.UUID) -> bool:
        return self.products.pop(product_id, None) is not None
