"""A1 run listing, A2 stats, A3 human review, A5 public config (memory stores, no DB)."""
import uuid
from datetime import datetime, timedelta, timezone

from app.agents.order_confirmation.schemas import OrderReplyDraft
from app.api.schemas import RunSummary
from app.api.views import build_headline, build_stats
from app.audit.reader import UsageRow
from app.db.run_store import InMemoryRunStore, RunRecord
from app.integrations import mock_whatsapp
from tests.orch_helpers import AD_BODY, ORDER_BODY, full_fake_llm, order_draft

CANCEL_LLM = lambda: full_fake_llm({OrderReplyDraft: order_draft(intent="cancel", confidence=0.95)})  # noqa: E731


def _needs_review_run(client):
    r = client.post("/agents/handle-message", json=ORDER_BODY)
    assert r.json()["status"] == "needs_review"
    return r.json()["run_id"]


# ---- A1 -------------------------------------------------------------------------------------

def test_list_runs_filters_pagination_and_headline(api):
    client, h, _ = api(CANCEL_LLM())
    client.post("/agents/generate-ad-copy", json=AD_BODY)
    rid = _needs_review_run(client)
    client.post("/agents/analyze-campaign", json={"source": "mock"})
    page = client.get("/agents/runs").json()
    assert page["total"] == 3 and page["limit"] == 50 and page["offset"] == 0
    assert [i["request_type"] for i in page["items"]] == [
        "analyze_campaign", "handle_whatsapp_message", "generate_ad_copy"]  # newest first
    by_type = {i["request_type"]: i for i in page["items"]}
    assert by_type["handle_whatsapp_message"]["headline"] == "Order ORD-9 · cancel (95%)"
    assert by_type["generate_ad_copy"]["headline"].startswith("Projector · ")
    assert by_type["analyze_campaign"]["headline"].endswith("flagged")
    only = client.get("/agents/runs", params={"status": "needs_review"}).json()
    assert [i["run_id"] for i in only["items"]] == [rid]
    typed = client.get("/agents/runs", params={"request_type": "generate_ad_copy"}).json()
    assert typed["total"] == 1
    p2 = client.get("/agents/runs", params={"limit": 1, "offset": 1}).json()
    assert len(p2["items"]) == 1 and p2["total"] == 3
    assert client.get("/agents/runs", params={"limit": 0}).status_code == 422
    assert client.get("/agents/runs", params={"limit": 201}).status_code == 422
    assert client.get("/agents/runs", params={"offset": -1}).status_code == 422


def test_headline_never_raises_and_new_product():
    rec = RunRecord(id=uuid.uuid4(), request_type="new_product", status="queued",
                    input={"query": "LED lamp"})
    assert build_headline(rec) == "LED lamp"
    rec.output = {"product_name": "LED Lamp", "recommendation": "go", "product_score": 81}
    assert build_headline(rec) == "LED Lamp — go (81)"
    broken = RunRecord(id=uuid.uuid4(), request_type="handle_whatsapp_message", status="failed",
                       input={}, output={"intent": "confirm", "confidence": "abc"})
    assert build_headline(broken) == "handle_whatsapp_message"  # fell back
    assert RunSummary.model_validate(
        {"run_id": rec.id, "request_type": "x", "status": "s", "headline": "h"})


def test_in_memory_store_list_order():
    store = InMemoryRunStore()
    from app.agents.ad_copy import AdCopyInput
    inp = AdCopyInput(**AD_BODY)
    ids = [store.create("generate_ad_copy", inp) for _ in range(3)]
    recs, total = store.list(limit=2)
    assert total == 3 and len(recs) == 2
    assert recs[0].id == ids[2]


# ---- A2 -------------------------------------------------------------------------------------

def test_stats_endpoint_counts(api):
    client, h, _ = api(CANCEL_LLM())
    client.post("/agents/generate-ad-copy", json=AD_BODY)
    _needs_review_run(client)
    s = client.get("/agents/stats").json()
    assert s["days"] == 7 and s["total_runs"] == 2
    assert s["by_status"] == {"succeeded": 1, "needs_review": 1}
    assert s["needs_review_open"] == 1
    assert s["success_rate"] == 1.0
    assert len(s["runs_per_day"]) == 7 and sum(d["count"] for d in s["runs_per_day"]) == 2
    assert s["llm_kind"] == "real" and s["demo_mode"] is False
    assert client.get("/agents/stats", params={"days": 0}).status_code == 422
    assert client.get("/agents/stats", params={"days": 91}).status_code == 422


def test_build_stats_cost_and_zero_fill():
    now = datetime(2026, 12, 11, 10, tzinfo=timezone.utc)
    runs = [("new_product", "succeeded", now), ("new_product", "failed", now - timedelta(days=2)),
            ("handle_whatsapp_message", "needs_review", now)]
    usage = [UsageRow(agent_name="product_research", model="claude-opus-5-5",
                      input_tokens=1_000_000, output_tokens=500_000),
             UsageRow(agent_name="ad_copy", model="demo-fake", input_tokens=500, output_tokens=200),
             UsageRow(agent_name="ad_copy", model=None, input_tokens=9, output_tokens=9)]
    s = build_stats(days=3, runs=runs, usage=usage, needs_review_open=1, model="m",
                    llm_kind="real", demo_mode=False, today=now)
    assert [d.date for d in s.runs_per_day] == ["2026-12-09", "2026-12-10", "2026-12-11"]
    assert [d.count for d in s.runs_per_day] == [1, 0, 2]
    assert s.estimated_cost_usd == 4.0 + 10.0  # 1M*4 + 0.5M*20
    assert s.cost_by_agent == {"product_research": 14.0}
    assert s.input_tokens == 1_000_509 and s.output_tokens == 500_209
    assert s.success_rate == 2 / 3
    assert "Demo answers are free" not in s.cost_note
    fake = build_stats(days=1, runs=[], usage=[], needs_review_open=0, model="demo-fake",
                       llm_kind="fake", demo_mode=True, today=now)
    assert fake.success_rate is None and fake.cost_note.endswith("Demo answers are free.")


# ---- A3 -------------------------------------------------------------------------------------

def test_review_approve_with_edit_sends_mock(api, monkeypatch):
    client, h, _ = api(CANCEL_LLM())
    rid = _needs_review_run(client)
    sent = []

    def fake_send(phone, text):
        sent.append((phone, text))
        return mock_whatsapp.MockSendResult(message_id="m-1")

    monkeypatch.setattr(mock_whatsapp, "send_whatsapp_message", fake_send)
    r = client.post(f"/agents/runs/{rid}/review",
                    json={"action": "approve", "final_reply": "Edited reply", "note": "saved it"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "reviewed" and body["review_status"] == "approved"
    assert body["review"]["final_reply"] == "Edited reply" and body["review"]["message_id"] == "m-1"
    assert body["result"]["order_id"] == "ORD-9"
    assert sent == [("+212612345678", "Edited reply")]
    got = client.get(f"/agents/runs/{rid}").json()
    assert got["status"] == "reviewed" and got["review"]["note"] == "saved it"
    rows = [e for e in h.entries(uuid.UUID(rid)) if e["agent_name"] == "human_review"]
    assert len(rows) == 1 and rows[0]["node_name"] == "review"
    assert "612345678" not in str(rows[0])
    assert client.get("/agents/runs", params={"status": "reviewed"}).json()["total"] == 1
    # second review -> 409
    assert client.post(f"/agents/runs/{rid}/review", json={"action": "reject"}).status_code == 409


def test_review_approve_uses_stored_draft_and_reject_sends_nothing(api, monkeypatch):
    client, h, _ = api(CANCEL_LLM())
    sent = []
    monkeypatch.setattr(mock_whatsapp, "send_whatsapp_message",
                        lambda p, t: sent.append((p, t)) or mock_whatsapp.MockSendResult(message_id="x"))
    a = _needs_review_run(client)
    r = client.post(f"/agents/runs/{a}/review", json={"action": "approve"})
    assert r.json()["review"]["final_reply"] == "Mrhba!" and sent == [("+212612345678", "Mrhba!")]
    sent.clear()
    b = _needs_review_run(client)
    r = client.post(f"/agents/runs/{b}/review", json={"action": "reject", "note": "no"})
    assert r.json()["review_status"] == "rejected" and r.json()["status"] == "reviewed"
    assert r.json()["review"]["message_id"] is None and sent == []


def test_review_errors(api):
    client, h, _ = api()
    assert client.post(f"/agents/runs/{uuid.uuid4()}/review", json={"action": "approve"}).status_code == 404
    ok = client.post("/agents/handle-message", json=ORDER_BODY).json()["run_id"]  # succeeded
    assert client.post(f"/agents/runs/{ok}/review", json={"action": "approve"}).status_code == 409
    ad = client.post("/agents/generate-ad-copy", json=AD_BODY).json()["run_id"]
    assert client.post(f"/agents/runs/{ad}/review", json={"action": "approve"}).status_code == 409
    assert client.post(f"/agents/runs/{ok}/review", json={"action": "maybe"}).status_code == 422
    assert client.post(f"/agents/runs/{ok}/review",
                       json={"action": "approve", "final_reply": ""}).status_code == 422
    assert client.post(f"/agents/runs/{ok}/review",
                       json={"action": "approve", "final_reply": "x" * 1001}).status_code == 422


def test_in_memory_set_review():
    store = InMemoryRunStore()
    from app.agents.ad_copy import AdCopyInput
    rid = store.create("handle_whatsapp_message", AdCopyInput(**AD_BODY))
    store.set_review(rid, status="reviewed", review_status="approved", review={"action": "approve"})
    rec = store.get(rid)
    assert (rec.status, rec.review_status, rec.review) == ("reviewed", "approved", {"action": "approve"})


# ---- A5 -------------------------------------------------------------------------------------

def test_public_config(api):
    client, _, _ = api()
    c = client.get("/agents/config").json()
    assert set(c) == {"version", "demo_mode", "llm_kind", "model", "whatsapp_auto_send",
                      "order_confidence_threshold", "order_auto_handle_cancel",
                      "default_phone_country_code", "default_currency", "default_message_language"}
    assert c["default_phone_country_code"] == "212" and c["default_currency"] == "MAD"
    assert c["default_message_language"] == "darija_latin"
    assert c["version"] == "0.4.0" and c["llm_kind"] == "real"
    assert not any("key" in k or "url" in k for k in c)


def test_run_envelope_includes_stored_input(api):
    client, h, _ = api(CANCEL_LLM())
    rid = _needs_review_run(client)
    got = client.get(f"/agents/runs/{rid}").json()
    assert got["input"] == h.store.get(uuid.UUID(rid)).input
    assert got["input"]["customer_message"] == ORDER_BODY["customer_message"]
    rev = client.post(f"/agents/runs/{rid}/review", json={"action": "reject"}).json()
    assert rev["input"]["order"]["order_id"] == "ORD-9"
