import uuid

from app.llm.errors import LLMRefusalError
from app.llm.fake import FakeLLM


class RefusingLLM(FakeLLM):
    def structured(self, **kw):
        raise LLMRefusalError("policy")


def test_analyze_mock_ok(api):
    client, h, _ = api()
    r = client.post("/agents/analyze-campaign", json={"platform": "meta"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "succeeded"
    assert {a["platform"] for a in body["result"]["ad_metrics"]} == {"meta"}
    rid = uuid.UUID(body["run_id"])
    rec = h.store.get(rid)
    assert rec.status == "succeeded" and rec.request_type == "analyze_campaign"
    assert "async_mode" not in rec.input  # transport flag stripped
    assert [e["node_name"] for e in h.entries(rid) if e["agent_name"] == "campaign_analyst"] == [
        "load_data", "compute_metrics", "analyze", "merge"]


def test_inline_rows(api):
    client, _, _ = api()
    row = {"date": "2026-01-01", "platform": "meta", "campaign_id": "c", "ad_id": "A", "ad_name": "A",
           "hook": "h", "angle": "a", "spend": 50, "impressions": 1000, "clicks": 20, "orders": 2,
           "confirmed_orders": 2, "delivered_orders": 1, "revenue_delivered": 25, "currency": "USD"}
    r = client.post("/agents/analyze-campaign", json={"source": "inline", "rows": [row]})
    assert r.status_code == 200
    assert r.json()["result"]["ad_metrics"][0]["cost_per_delivered"] == 50.0


def test_inline_without_rows_422(api):
    client, h, _ = api()
    r = client.post("/agents/analyze-campaign", json={"source": "inline"})
    assert r.status_code == 422
    assert not h.store.runs


def test_async_mode_returns_202_and_enqueues(api):
    client, h, enqueued = api()
    r = client.post("/agents/analyze-campaign", json={"async_mode": True})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "queued" and body["result"] is None
    rid = uuid.UUID(body["run_id"])
    assert enqueued == [rid]
    rec = h.store.get(rid)
    assert rec.status == "queued" and rec.celery_task_id == "task-123"
    assert "async_mode" not in rec.input
    assert h.entries() == []  # not executed inline


def test_no_data_422_and_run_failed(api):
    client, h, _ = api()
    r = client.post("/agents/analyze-campaign", json={"date_from": "2030-01-01"})
    assert r.status_code == 422
    assert r.json()["detail"]["error_type"] == "no_data"
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_refusal_422(api):
    client, h, _ = api(RefusingLLM())
    r = client.post("/agents/analyze-campaign", json={})
    assert r.status_code == 422
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_get_run_and_unknown_404(api):
    client, _, _ = api()
    rid = client.post("/agents/analyze-campaign", json={}).json()["run_id"]
    r = client.get(f"/agents/runs/{rid}")
    assert r.status_code == 200
    assert r.json()["status"] == "succeeded" and "ad_metrics" in r.json()["result"]
    assert client.get(f"/agents/runs/{uuid.uuid4()}").status_code == 404
    assert client.post(f"/agents/runs/{uuid.uuid4()}/resume").status_code == 404


def test_resume_finished_run(api):
    client, h, _ = api()
    rid = client.post("/agents/analyze-campaign", json={}).json()["run_id"]
    n = len(h.entries())
    r = client.post(f"/agents/runs/{rid}/resume")
    assert r.status_code == 200 and r.json()["status"] == "succeeded"
    assert len(h.entries()) == n


def test_enqueue_failure_marks_run_failed_503(api):
    from app.api.deps import get_task_enqueuer
    from app.main import app

    client, h, _ = api()

    def boom(run_id):
        raise ConnectionError("redis down")

    app.dependency_overrides[get_task_enqueuer] = lambda: boom
    r = client.post("/agents/analyze-campaign", json={"async_mode": True})
    assert r.status_code == 503
    assert [x.status for x in h.store.runs.values()] == ["failed"]
