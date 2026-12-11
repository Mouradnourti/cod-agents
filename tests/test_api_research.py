import uuid

from app.llm.errors import LLMError, LLMRefusalError
from app.llm.fake import FakeLLM
from tests.orch_helpers import full_fake_llm
from tests.test_orchestrator import RaisingLLM


def test_research_ok(api):
    client, h, _ = api(full_fake_llm())
    r = client.post("/agents/research-product", json={"query": "widget", "target_markets": ["ma"]})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "succeeded"
    assert body["result"]["recommendation"] == "go"
    rid = uuid.UUID(body["run_id"])
    run = h.store.get(rid)
    assert run.status == "succeeded" and run.output["product_score"] == 80
    assert len([e for e in h.entries(rid) if e["agent_name"] == "product_research"]) == 3
    assert len(h.saved) == 1  # knowledge saved via orchestrator


def test_refusal_is_422(api):
    client, h, _ = api(RaisingLLM(LLMRefusalError("cyber")))
    r = client.post("/agents/research-product", json={"query": "widget"})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error_type"] == "refusal" and "cyber" in detail["message"]
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_llm_error_is_502(api):
    client, h, _ = api(RaisingLLM(LLMError("boom")))
    r = client.post("/agents/research-product", json={"query": "widget"})
    assert r.status_code == 502
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_internal_error_is_500(api):
    client, h, _ = api(RaisingLLM(RuntimeError("bug")))
    r = client.post("/agents/research-product", json={"query": "widget"})
    assert r.status_code == 500
    assert r.json()["detail"]["error_type"] == "internal"


def test_async_mode_202_enqueued_not_executed(api):
    client, h, enqueued = api(FakeLLM())  # FakeLLM has no canned data: executing would fail
    r = client.post("/agents/research-product", json={"query": "widget", "async_mode": True})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "queued" and body["result"] is None
    rid = uuid.UUID(body["run_id"])
    assert enqueued == [rid]
    assert h.store.get(rid).status == "queued" and h.store.get(rid).celery_task_id == "task-123"
    assert h.entries() == [] and h.saved == []
