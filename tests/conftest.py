import pytest

from app.audit.logger import MemoryAuditLogger
from app.llm.fake import FakeLLM


@pytest.fixture(autouse=True)
def _never_touch_the_real_demo_state(monkeypatch):
    """The developer's .env may enable DEMO_MODE with a real .demo_state.json: since the v0.4 seed top-up
    rewrites a state file on load, no test may fall back to that default path. Tests that need persistence
    set DEMO_STATE_FILE to a tmp_path themselves."""
    from app.core.config import get_settings
    monkeypatch.setenv("DEMO_STATE_FILE", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def audit() -> MemoryAuditLogger:
    return MemoryAuditLogger()


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def api():
    """Factory: api(llm=None) -> (TestClient, Harness, enqueued_run_ids). Cleans overrides after."""
    from fastapi.testclient import TestClient

    from app.api.deps import (
        get_ad_spend_store, get_audit_factory, get_blocklist_store, get_business_store, get_llm_kind,
        get_log_reader, get_order_store, get_product_store, get_runner, get_task_enqueuer,
        get_template_store,
    )
    from app.audit.logger import MemoryAuditLogger
    from app.audit.reader import MemoryLogReader
    from app.core.config import Settings, get_settings
    from app.main import app
    from tests.orch_helpers import make_harness

    def _api(llm=None, task_id="task-123"):
        h = make_harness(llm)
        enqueued: list = []

        def enqueue(run_id):
            enqueued.append(run_id)
            return task_id

        def audit_factory(run_id):
            lg = MemoryAuditLogger(run_id)
            h.loggers.append(lg)
            return lg

        reader = MemoryLogReader()
        reader.audits = h.loggers  # same list object: sees loggers created later
        # the developer's .env may enable DEMO_MODE: tests must not depend on it
        app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, demo_mode=False)
        app.dependency_overrides[get_llm_kind] = lambda: "real"
        app.dependency_overrides[get_runner] = lambda: h.runner
        app.dependency_overrides[get_product_store] = lambda: h.products
        app.dependency_overrides[get_order_store] = lambda: h.orders
        app.dependency_overrides[get_business_store] = lambda: h.business
        app.dependency_overrides[get_ad_spend_store] = lambda: h.ad_spend
        app.dependency_overrides[get_blocklist_store] = lambda: h.blocklist
        app.dependency_overrides[get_template_store] = lambda: h.templates
        app.dependency_overrides[get_audit_factory] = lambda: audit_factory
        app.dependency_overrides[get_log_reader] = lambda: reader
        app.dependency_overrides[get_task_enqueuer] = lambda: enqueue
        return TestClient(app, raise_server_exceptions=False), h, enqueued

    from app.main import app as _app
    yield _api
    _app.dependency_overrides.clear()
