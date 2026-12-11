import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.demo import reset_demo_state
from tests.orch_helpers import AD_BODY, ORDER_BODY


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DEMO_STATE_FILE", "")  # never touch the real .demo_state.json in tests
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody:nobody@127.0.0.1:1/none")
    get_settings.cache_clear()
    reset_demo_state()
    from app.main import create_app
    # api key may come from .env; force fake for determinism
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()
    reset_demo_state()


def test_health_and_header(client):
    r = client.get("/health")
    assert r.json() == {"status": "ok", "mode": "demo", "llm": "fake"}
    assert r.headers["X-Demo-Mode"] == "fake-llm"


def test_all_sync_endpoints_and_logs(client):
    ids = []
    r = client.post("/agents/handle-message", json=ORDER_BODY)
    assert r.status_code == 200, r.text
    ids.append(r.json()["run_id"])
    r = client.post("/agents/generate-ad-copy", json=AD_BODY)
    assert r.status_code == 200, r.text
    ids.append(r.json()["run_id"])
    r = client.post("/agents/analyze-campaign", json={"source": "mock"})
    assert r.status_code == 200, r.text
    ids.append(r.json()["run_id"])
    r = client.post("/agents/research-product", json={"query": "LED galaxy projector"})
    assert r.status_code == 200, r.text
    ids.append(r.json()["run_id"])
    assert r.json()["result"]["product_score"] is not None or r.json()["result"]
    logs = client.get("/agents/logs", params={"limit": 200}).json()
    logged = {i["run_id"] for i in logs["items"]}
    assert set(ids) <= logged


def test_async_research_polls_to_success(client):
    r = client.post("/agents/research-product", json={"query": "LED galaxy projector", "async_mode": True})
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    status = None
    for _ in range(50):
        status = client.get(f"/agents/runs/{run_id}").json()["status"]
        if status in ("succeeded", "needs_review", "failed"):
            break
        time.sleep(0.1)
    assert status == "succeeded"
    assert client.get("/agents/logs", params={"run_id": run_id}).json()["total"] > 0
