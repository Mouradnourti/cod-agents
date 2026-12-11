import uuid
from collections.abc import Callable
from functools import lru_cache

from fastapi import Depends

from app.audit.logger import AuditLogger, DBAuditLogger
from app.audit.reader import LogReader, SqlLogReader
from app.core.business import BusinessSettings
from app.core.config import Settings, get_settings  # noqa: F401  (re-export)
from app.db.extra_stores import (
    AdSpendStore, BlocklistStore, BusinessStore, SqlAdSpendStore, SqlBlocklistStore, SqlBusinessStore,
    SqlTemplateStore, TemplateStore,
)
from app.db.order_store import OrderStore, SqlOrderStore
from app.db.product_store import ProductStore, SqlProductStore
from app.db.run_store import RunStore, SqlRunStore
from app.db.session import SessionLocal, get_db  # noqa: F401  (get_db re-export)
from app.llm.client import AnthropicLLM, LLMClient
from app.orchestrator.runner import OrchestratorRunner, build_default_runner


@lru_cache
def get_llm() -> LLMClient:
    return AnthropicLLM()


def get_run_store() -> RunStore:
    return SqlRunStore(SessionLocal)


def get_product_store() -> ProductStore:
    if get_settings().demo_mode:
        from app.demo import get_demo_product_store
        return get_demo_product_store()
    return SqlProductStore(SessionLocal)


def get_order_store() -> OrderStore:
    if get_settings().demo_mode:
        from app.demo import get_demo_order_store
        return get_demo_order_store()
    return SqlOrderStore(SessionLocal)


def get_business_store() -> BusinessStore:
    if get_settings().demo_mode:
        from app.demo import get_demo_business_store
        return get_demo_business_store()
    return SqlBusinessStore(SessionLocal)


def get_ad_spend_store() -> AdSpendStore:
    if get_settings().demo_mode:
        from app.demo import get_demo_ad_spend_store
        return get_demo_ad_spend_store()
    return SqlAdSpendStore(SessionLocal)


def get_blocklist_store() -> BlocklistStore:
    if get_settings().demo_mode:
        from app.demo import get_demo_blocklist_store
        return get_demo_blocklist_store()
    return SqlBlocklistStore(SessionLocal)


def get_template_store() -> TemplateStore:
    if get_settings().demo_mode:
        from app.demo import get_demo_template_store
        return get_demo_template_store()
    return SqlTemplateStore(SessionLocal)


def load_business(store: BusinessStore, settings: Settings) -> BusinessSettings:
    """Env settings seed the defaults; anything saved through PUT /settings/business wins."""
    base = BusinessSettings.defaults_from_env(settings).model_dump()
    try:
        return BusinessSettings.model_validate({**base, **store.get()})
    except Exception:  # a corrupt stored value must never take the API down
        return BusinessSettings.model_validate(base)


def get_business_settings(store: BusinessStore = Depends(get_business_store),
                          settings: Settings = Depends(get_settings)) -> BusinessSettings:
    return load_business(store, settings)


def get_audit_factory() -> Callable[[uuid.UUID], AuditLogger]:
    if get_settings().demo_mode:
        from app.demo import demo_audit_factory
        return demo_audit_factory
    return lambda run_id: DBAuditLogger(SessionLocal, run_id)


def get_runner() -> OrchestratorRunner:
    if get_settings().demo_mode:
        from app.demo import build_demo_runner
        return build_demo_runner()
    return build_default_runner()


def get_task_enqueuer() -> Callable[[uuid.UUID], str | None]:
    if get_settings().demo_mode:
        from app.demo import demo_task_enqueuer
        return demo_task_enqueuer()

    def enqueue(run_id: uuid.UUID) -> str | None:
        from app.worker.tasks import execute_run_task

        return execute_run_task.delay(str(run_id)).id

    return enqueue


def get_log_reader() -> LogReader:
    if get_settings().demo_mode:
        from app.demo import get_demo_log_reader
        return get_demo_log_reader()
    return SqlLogReader(SessionLocal)


def get_llm_kind() -> str:
    """"fake" only in demo mode without an API key; otherwise "real"."""
    if get_settings().demo_mode:
        from app.demo import demo_llm_kind
        return demo_llm_kind()
    return "real"
