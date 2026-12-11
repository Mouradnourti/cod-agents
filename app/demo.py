"""DEMO_MODE wiring: everything in memory, no Postgres / Redis / Celery, optional real Claude."""
import itertools
import json
import logging
import os
import tempfile
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.audit.logger import MemoryAuditLogger
from app.audit.reader import MemoryLogReader
from app.core.config import Settings, get_settings
from app.db.extra_stores import (
    InMemoryAdSpendStore, InMemoryBlocklistStore, InMemoryBusinessStore, InMemoryTemplateStore,
)
from app.db.order_store import InMemoryOrderStore, OrderRecord
from app.db.product_store import InMemoryProductStore, ProductRecord
from app.db.run_store import InMemoryRunStore, RunRecord
from app.llm.client import LLMClient
from app.llm.demo_responses import build_demo_fake_llm
from app.orchestrator.checkpointer import memory_checkpointer
from app.orchestrator.graph import build_orchestrator
from app.orchestrator.runner import OrchestratorRunner

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# One shared audit trail: every run's logger appends here, so /agents/logs shows everything.
_shared_audit = MemoryAuditLogger()
_counter = itertools.count(1)
_state_lock = threading.RLock()  # guards the state file and the one-time load
_loaded = False
_store: "PersistentRunStore | None" = None
_products: "PersistentProductStore | None" = None
_orders: "PersistentOrderStore | None" = None
_business: "PersistentBusinessStore | None" = None
_ad_spend: "PersistentAdSpendStore | None" = None
_blocked: "PersistentBlocklistStore | None" = None
_templates: "PersistentTemplateStore | None" = None
_seeded = False  # persisted as "seeded": true so deleting everything never reseeds
_seed_v04 = False  # persisted as "seed_v04": true once the v0.4 sample data was added (one-time top-up)


def state_path() -> Path | None:
    """Where demo runs/audit rows are persisted; None when DEMO_STATE_FILE is empty."""
    raw = get_settings().demo_state_file.strip()
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_absolute() else PROJECT_ROOT / p


def _jsonable(o: Any) -> Any:
    # Audit rows may hold small dict snapshots with dates/models in them (e.g. campaign rows).
    if isinstance(o, (datetime, date, time)):
        return o.isoformat()
    if isinstance(o, (uuid.UUID, Decimal)):
        return str(o)
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, BaseModel):
        return o.model_dump(mode="json")
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    return str(o)  # never let one odd value stop the whole history from saving


_suspend_save = 0  # >0 while a batch is being applied: the batch saves once at the end


def save_state() -> None:
    """Atomic write (temp file + replace) of all runs and audit rows. Never raises."""
    path = state_path()
    if path is None or _store is None or _suspend_save:
        return
    with _state_lock:
        try:
            data = {"runs": [r.model_dump(mode="json") for r in list(_store.runs.values())],
                    "audit": list(_shared_audit.entries),
                    "products": [p.model_dump(mode="json") for p in
                                 list(_products.products.values())] if _products else [],
                    "orders": [o.model_dump(mode="json") for o in
                               list(_orders.orders.values())] if _orders else [],
                    "business_settings": _business.dump() if _business else {},
                    "ad_spend": _ad_spend.dump() if _ad_spend else [],
                    "blocked_phones": _blocked.dump() if _blocked else {},
                    "message_templates": _templates.dump() if _templates else [],
                    "seeded": _seeded, "seed_v04": _seed_v04}
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, default=_jsonable)
                os.replace(tmp, path)
            except BaseException:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
        except Exception:
            logger.exception("could not save demo state")


def _load_state(store: "PersistentRunStore") -> None:
    global _seeded, _seed_v04
    path = state_path()
    if path is None or not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for r in data.get("runs", []):
            rec = RunRecord.model_validate(r)
            if rec.status in ("queued", "running"):
                # The process that owned this run is gone (demo runs live in memory), so it can never
                # finish on its own. Close it out honestly instead of showing "running" forever.
                rec = rec.model_copy(update={
                    "status": "failed", "error_type": "internal",
                    "error": "Interrupted: the server restarted before this run finished. Run it again.",
                })
            store.runs[rec.id] = rec
        for p in data.get("products", []):
            rec = ProductRecord.model_validate(p)
            _products.products[rec.id] = rec  # type: ignore[union-attr]
        for o in data.get("orders", []):
            rec_o = OrderRecord.model_validate(o)
            _orders.orders[rec_o.id] = rec_o  # type: ignore[union-attr]
        _seeded = bool(data.get("seeded")) or bool(_products.products or _orders.orders)  # type: ignore[union-attr]
        _seed_v04 = bool(data.get("seed_v04"))
        _business.load(data.get("business_settings"))  # type: ignore[union-attr]
        _ad_spend.load(data.get("ad_spend"))  # type: ignore[union-attr]
        _blocked.load(data.get("blocked_phones"))  # type: ignore[union-attr]
        _templates.load(data.get("message_templates"))  # type: ignore[union-attr]
        for e in data.get("audit", []):
            e["created_at"] = datetime.fromisoformat(e["created_at"])
            if e.get("run_id"):
                e["run_id"] = uuid.UUID(e["run_id"])
            _shared_audit.entries.append(e)
        if _shared_audit.entries:  # keep ids increasing after a restart
            MemoryAuditLogger._ids = itertools.count(max(e["id"] for e in _shared_audit.entries) + 1)
        logger.info(f"demo state loaded: {len(store.runs)} runs, {len(_shared_audit.entries)} audit rows")
    except Exception:
        logger.exception("could not load demo state; starting empty")
        store.runs.clear()
        _shared_audit.entries.clear()
        _products.products.clear()  # type: ignore[union-attr]
        _orders.orders.clear()  # type: ignore[union-attr]
        _business.load(None)  # type: ignore[union-attr]
        _ad_spend.load(None)  # type: ignore[union-attr]
        _blocked.load(None)  # type: ignore[union-attr]
        _templates.load(None)  # type: ignore[union-attr]
        _seeded = False
        _seed_v04 = False


class PersistentRunStore(InMemoryRunStore):
    """In-memory store that rewrites the demo state file after every write."""

    def create(self, request_type, input, **kw):
        rid = super().create(request_type, input, **kw)
        save_state()
        return rid

    def mark_running(self, run_id):
        super().mark_running(run_id)
        save_state()

    def finish(self, run_id, **kw):
        super().finish(run_id, **kw)
        save_state()

    def set_task_id(self, run_id, task_id):
        super().set_task_id(run_id, task_id)
        save_state()

    def set_review(self, run_id, **kw):
        super().set_review(run_id, **kw)
        save_state()


class PersistentProductStore(InMemoryProductStore):
    def create(self, **kw):
        rec = super().create(**kw)
        save_state()
        return rec

    def update(self, product_id, **kw):
        rec = super().update(product_id, **kw)
        save_state()
        return rec

    def delete(self, product_id):
        ok = super().delete(product_id)
        save_state()
        return ok


class PersistentOrderStore(InMemoryOrderStore):
    def create(self, **kw):
        rec = super().create(**kw)
        save_state()
        return rec

    def update(self, order_id, **kw):
        rec = super().update(order_id, **kw)
        save_state()
        return rec

    def update_many(self, updates):
        # one disk write for the whole batch (InMemory.update_many calls self.update per item)
        global _suspend_save
        _suspend_save += 1
        try:
            n = super().update_many(updates)
        finally:
            _suspend_save -= 1
        save_state()
        return n

    def delete(self, order_id):
        ok = super().delete(order_id)
        save_state()
        return ok

    def unlink_product(self, product_id):
        super().unlink_product(product_id)
        save_state()


class PersistentBusinessStore(InMemoryBusinessStore):
    def set(self, data):
        super().set(data)
        save_state()


class PersistentAdSpendStore(InMemoryAdSpendStore):
    def upsert(self, **kw):
        out = super().upsert(**kw)
        save_state()
        return out

    def delete(self, spend_id):
        ok = super().delete(spend_id)
        save_state()
        return ok

    def delete_for_product(self, product_id):
        super().delete_for_product(product_id)
        save_state()


class PersistentBlocklistStore(InMemoryBlocklistStore):
    def add(self, phone_key, reason):
        super().add(phone_key, reason)
        save_state()

    def remove(self, phone_key):
        ok = super().remove(phone_key)
        save_state()
        return ok


class PersistentTemplateStore(InMemoryTemplateStore):
    def set(self, kind, language, body):
        super().set(kind, language, body)
        save_state()

    def delete(self, kind, language):
        ok = super().delete(kind, language)
        save_state()
        return ok


class _PersistingAuditLogger(MemoryAuditLogger):
    def log(self, **kw) -> None:
        super().log(**kw)
        save_state()


def _seed_if_needed() -> None:
    """Demo data, demo mode only.

    First start (no products, no orders, no "seeded" flag): the v0.3 base data plus the v0.4 data.
    A state file already seeded with v0.3 data gets the one-time v0.4 top-up (its own "seed_v04" flag):
    ad spend, scenario orders and a blocklisted phone, attached to the sample products that still exist.
    """
    global _seeded, _seed_v04, _suspend_save
    settings = get_settings()
    if not settings.demo_mode or not settings.demo_seed:
        return
    from app.demo_seed import seed_demo_data, seed_v04
    changed = False
    _suspend_save += 1  # one disk write for the whole seed instead of one per record
    try:
        if not _seeded:
            if _products.products or _orders.orders:  # type: ignore[union-attr]
                return
            seed_demo_data(_products, _orders, settings)  # type: ignore[arg-type]
            _seeded = changed = True
            logger.info("demo data seeded: sample products and orders")
        if _seeded and not _seed_v04:
            by_name = {p.name: p for p in _products.products.values()}  # type: ignore[union-attr]
            n = seed_v04(by_name, _orders, _ad_spend, _blocked)  # type: ignore[arg-type]
            _seed_v04 = changed = True
            logger.info(f"demo v0.4 data added: {n} sample orders, ad spend, blocklist entry")
    finally:
        _suspend_save -= 1
    if changed:
        save_state()


def _ensure_loaded() -> "PersistentRunStore":
    global _loaded, _store, _products, _orders, _business, _ad_spend, _blocked, _templates
    with _state_lock:
        if _store is None:
            _store = PersistentRunStore()
        if _products is None:
            _products = PersistentProductStore()
        if _orders is None:
            _orders = PersistentOrderStore()
        if _business is None:
            _business = PersistentBusinessStore()
        if _ad_spend is None:
            _ad_spend = PersistentAdSpendStore()
        if _blocked is None:
            _blocked = PersistentBlocklistStore()
        if _templates is None:
            _templates = PersistentTemplateStore()
        if not _loaded:
            _load_state(_store)
            _loaded = True
            _seed_if_needed()
        return _store


def _api_key() -> str | None:
    return get_settings().anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or None


def demo_llm_kind() -> Literal["fake", "real"]:
    return "real" if _api_key() else "fake"


def _build_llm() -> LLMClient:
    key = _api_key()
    if key:
        from app.llm.client import AnthropicLLM
        return AnthropicLLM(get_settings().model_copy(update={"anthropic_api_key": key}))
    return build_demo_fake_llm()


def _audit_factory(run_id: uuid.UUID) -> MemoryAuditLogger:
    lg = _PersistingAuditLogger(run_id)
    lg.entries = _shared_audit.entries  # same list object: all runs append into one place
    return lg


def demo_audit_factory(run_id: uuid.UUID) -> MemoryAuditLogger:
    return _audit_factory(run_id)


@lru_cache
def build_demo_runner() -> OrchestratorRunner:
    store = _ensure_loaded()
    saved: list = []
    settings: Settings = get_settings()
    graph = build_orchestrator(_build_llm(), _audit_factory, settings, memory_checkpointer(),
                               saved.append)
    return OrchestratorRunner(store, graph)


def get_demo_product_store() -> PersistentProductStore:
    _ensure_loaded()
    return _products  # type: ignore[return-value]


def get_demo_order_store() -> PersistentOrderStore:
    _ensure_loaded()
    return _orders  # type: ignore[return-value]


def get_demo_business_store() -> PersistentBusinessStore:
    _ensure_loaded()
    return _business  # type: ignore[return-value]


def get_demo_ad_spend_store() -> PersistentAdSpendStore:
    _ensure_loaded()
    return _ad_spend  # type: ignore[return-value]


def get_demo_blocklist_store() -> PersistentBlocklistStore:
    _ensure_loaded()
    return _blocked  # type: ignore[return-value]


def get_demo_template_store() -> PersistentTemplateStore:
    _ensure_loaded()
    return _templates  # type: ignore[return-value]


def get_demo_log_reader() -> MemoryLogReader:
    _ensure_loaded()
    return MemoryLogReader(_shared_audit)


def demo_task_enqueuer() -> Callable[[uuid.UUID], str | None]:
    runner = build_demo_runner()

    def enqueue(run_id: uuid.UUID) -> str | None:
        threading.Thread(target=runner.execute, args=(run_id,), daemon=True).start()
        return f"demo-thread-{next(_counter)}"

    return enqueue


def reset_demo_state() -> None:
    """Drop cached runner and audit rows (tests)."""
    global _loaded, _store, _products, _orders, _seeded, _seed_v04
    global _business, _ad_spend, _blocked, _templates
    build_demo_runner.cache_clear()
    _shared_audit.entries.clear()
    _store = None
    _products = None
    _orders = None
    _business = _ad_spend = _blocked = _templates = None
    _seeded = False
    _seed_v04 = False
    _loaded = False
