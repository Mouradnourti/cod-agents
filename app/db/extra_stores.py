"""v0.4 stores: business settings, ad spend, blocklist, message templates.

Each follows the Protocol + Sql + InMemory pattern. In demo mode the InMemory classes are persisted
in the demo state file through their `dump()` / `load()` helpers (see app/demo.py).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy import select

from app.db.models import AdSpend, BlockedPhone, BusinessSettingsRow, MessageTemplate
from app.db.product_store import money


# ---- business settings ---------------------------------------------------------------------

class BusinessStore(Protocol):
    def get(self) -> dict[str, Any]: ...
    def set(self, data: dict[str, Any]) -> None: ...


class SqlBusinessStore:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def get(self) -> dict[str, Any]:
        with self.session_factory() as s:
            row = s.get(BusinessSettingsRow, 1)
            return dict(row.data or {}) if row is not None else {}

    def set(self, data: dict[str, Any]) -> None:
        with self.session_factory() as s:
            row = s.get(BusinessSettingsRow, 1)
            if row is None:
                s.add(BusinessSettingsRow(id=1, data=data))
            else:
                row.data = data
            s.commit()


class InMemoryBusinessStore:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self) -> dict[str, Any]:
        return dict(self.data)

    def set(self, data: dict[str, Any]) -> None:
        self.data = dict(data)

    def dump(self) -> dict[str, Any]:
        return dict(self.data)

    def load(self, raw: Any) -> None:
        self.data = dict(raw) if isinstance(raw, dict) else {}


# ---- blocklist -------------------------------------------------------------------------------

class BlocklistStore(Protocol):
    def all(self) -> dict[str, str]: ...
    def add(self, phone_key: str, reason: str) -> None: ...
    def remove(self, phone_key: str) -> bool: ...


class SqlBlocklistStore:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def all(self) -> dict[str, str]:
        with self.session_factory() as s:
            return {r.phone_key: r.reason or "" for r in s.scalars(select(BlockedPhone)).all()}

    def add(self, phone_key: str, reason: str) -> None:
        with self.session_factory() as s:
            row = s.get(BlockedPhone, phone_key)
            if row is None:
                s.add(BlockedPhone(phone_key=phone_key, reason=reason))
            else:
                row.reason = reason
            s.commit()

    def remove(self, phone_key: str) -> bool:
        with self.session_factory() as s:
            row = s.get(BlockedPhone, phone_key)
            if row is None:
                return False
            s.delete(row)
            s.commit()
            return True


class InMemoryBlocklistStore:
    def __init__(self) -> None:
        self.blocked: dict[str, str] = {}

    def all(self) -> dict[str, str]:
        return dict(self.blocked)

    def add(self, phone_key: str, reason: str) -> None:
        self.blocked[phone_key] = reason

    def remove(self, phone_key: str) -> bool:
        return self.blocked.pop(phone_key, None) is not None

    def dump(self) -> dict[str, str]:
        return dict(self.blocked)

    def load(self, raw: Any) -> None:
        self.blocked = {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


# ---- message templates -------------------------------------------------------------------------

class TemplateStore(Protocol):
    def all(self) -> dict[tuple[str, str], str]: ...
    def set(self, kind: str, language: str, body: str) -> None: ...
    def delete(self, kind: str, language: str) -> bool: ...


class SqlTemplateStore:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def all(self) -> dict[tuple[str, str], str]:
        with self.session_factory() as s:
            return {(r.kind, r.language): r.body for r in s.scalars(select(MessageTemplate)).all()}

    def set(self, kind: str, language: str, body: str) -> None:
        with self.session_factory() as s:
            row = s.get(MessageTemplate, (kind, language))
            if row is None:
                s.add(MessageTemplate(kind=kind, language=language, body=body))
            else:
                row.body = body
            s.commit()

    def delete(self, kind: str, language: str) -> bool:
        with self.session_factory() as s:
            row = s.get(MessageTemplate, (kind, language))
            if row is None:
                return False
            s.delete(row)
            s.commit()
            return True


class InMemoryTemplateStore:
    def __init__(self) -> None:
        self.bodies: dict[tuple[str, str], str] = {}

    def all(self) -> dict[tuple[str, str], str]:
        return dict(self.bodies)

    def set(self, kind: str, language: str, body: str) -> None:
        self.bodies[(kind, language)] = body

    def delete(self, kind: str, language: str) -> bool:
        return self.bodies.pop((kind, language), None) is not None

    def dump(self) -> list[dict[str, str]]:
        return [{"kind": k, "language": lang, "body": b} for (k, lang), b in self.bodies.items()]

    def load(self, raw: Any) -> None:
        self.bodies = {}
        for r in raw or []:
            self.bodies[(r["kind"], r["language"])] = r["body"]


# ---- ad spend -----------------------------------------------------------------------------------

PLATFORMS = ("facebook", "instagram", "tiktok", "snapchat", "google", "other")


class AdSpendRecord(BaseModel):
    id: uuid.UUID
    date: date
    product_id: uuid.UUID
    platform: str
    amount: float
    currency: str | None = None
    note: str | None = None
    created_at: datetime | None = None


class AdSpendStore(Protocol):
    def upsert(self, *, date: date, product_id: uuid.UUID, platform: str, amount: float,
               currency: str | None, note: str | None) -> tuple[AdSpendRecord, bool]: ...
    def list(self, *, product_id: uuid.UUID | None = None,
             since: date | None = None) -> list[AdSpendRecord]: ...
    def delete(self, spend_id: uuid.UUID) -> bool: ...
    def delete_for_product(self, product_id: uuid.UUID) -> None: ...


def _spend_record(r: AdSpend) -> AdSpendRecord:
    return AdSpendRecord(id=r.id, date=r.date, product_id=r.product_id, platform=r.platform,
                         amount=money(r.amount) or 0.0, currency=r.currency, note=r.note,
                         created_at=r.created_at)


class SqlAdSpendStore:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def upsert(self, *, date: date, product_id: uuid.UUID, platform: str, amount: float,
               currency: str | None, note: str | None) -> tuple[AdSpendRecord, bool]:
        with self.session_factory() as s:
            row = s.scalar(select(AdSpend).where(AdSpend.date == date, AdSpend.product_id == product_id,
                                                 AdSpend.platform == platform))
            created = row is None
            if row is None:
                row = AdSpend(id=uuid.uuid4(), date=date, product_id=product_id, platform=platform,
                              amount=amount, currency=currency, note=note)
                s.add(row)
            else:
                row.amount, row.currency, row.note = amount, currency, note
            s.commit()
            s.refresh(row)
            return _spend_record(row), created

    def list(self, *, product_id: uuid.UUID | None = None,
             since: date | None = None) -> list[AdSpendRecord]:
        conds = []
        if product_id is not None:
            conds.append(AdSpend.product_id == product_id)
        if since is not None:
            conds.append(AdSpend.date >= since)
        with self.session_factory() as s:
            rows = s.scalars(select(AdSpend).where(*conds)
                             .order_by(AdSpend.date.desc(), AdSpend.platform)).all()
            return [_spend_record(r) for r in rows]

    def delete(self, spend_id: uuid.UUID) -> bool:
        with self.session_factory() as s:
            row = s.get(AdSpend, spend_id)
            if row is None:
                return False
            s.delete(row)
            s.commit()
            return True

    def delete_for_product(self, product_id: uuid.UUID) -> None:
        with self.session_factory() as s:  # also cascaded by the FK; explicit so both stores agree
            for row in s.scalars(select(AdSpend).where(AdSpend.product_id == product_id)).all():
                s.delete(row)
            s.commit()


class InMemoryAdSpendStore:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, AdSpendRecord] = {}

    def upsert(self, *, date: date, product_id: uuid.UUID, platform: str, amount: float,
               currency: str | None, note: str | None) -> tuple[AdSpendRecord, bool]:
        for rid, r in self.rows.items():
            if r.date == date and r.product_id == product_id and r.platform == platform:
                rec = r.model_copy(update={"amount": amount, "currency": currency, "note": note})
                self.rows[rid] = rec
                return rec, False
        rec = AdSpendRecord(id=uuid.uuid4(), date=date, product_id=product_id, platform=platform,
                            amount=amount, currency=currency, note=note,
                            created_at=datetime.now(timezone.utc))
        self.rows[rec.id] = rec
        return rec, True

    def list(self, *, product_id: uuid.UUID | None = None,
             since: date | None = None) -> list[AdSpendRecord]:
        recs = [r for r in list(self.rows.values())
                if (product_id is None or r.product_id == product_id)
                and (since is None or r.date >= since)]
        recs.sort(key=lambda r: (r.date, r.platform), reverse=True)
        return recs

    def delete(self, spend_id: uuid.UUID) -> bool:
        return self.rows.pop(spend_id, None) is not None

    def delete_for_product(self, product_id: uuid.UUID) -> None:
        for rid in [i for i, r in self.rows.items() if r.product_id == product_id]:
            del self.rows[rid]

    def dump(self) -> list[dict[str, Any]]:
        return [r.model_dump(mode="json") for r in self.rows.values()]

    def load(self, raw: Any) -> None:
        self.rows = {}
        for r in raw or []:
            rec = AdSpendRecord.model_validate(r)
            self.rows[rec.id] = rec
