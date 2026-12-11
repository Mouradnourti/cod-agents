import uuid

from app.agents.order_confirmation.schemas import OrderReplyDraft
from app.llm.errors import LLMRefusalError
from app.llm.fake import FakeLLM
from tests.orch_helpers import ORDER_BODY as BODY
from tests.orch_helpers import full_fake_llm, order_draft


class RefusingLLM(FakeLLM):
    def structured(self, **kw):
        raise LLMRefusalError("policy")


def test_confirm_succeeds(api):
    client, h, _ = api()
    r = client.post("/agents/handle-message", json=BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "succeeded"
    assert body["result"]["needs_human_review"] is False
    assert body["result"]["auto_sent"] is False
    rid = uuid.UUID(body["run_id"])
    assert h.store.get(rid).status == "succeeded"
    assert h.store.get(rid).request_type == "handle_whatsapp_message"
    assert [e["node_name"] for e in h.entries(rid) if e["agent_name"] == "order_confirmation"] == [
        "classify_and_draft", "guardrails", "dispatch"]


def test_review_needed_gives_needs_review_status(api):
    llm = full_fake_llm({OrderReplyDraft: order_draft(intent="unclear", confidence=0.2)})
    client, h, _ = api(llm)
    r = client.post("/agents/handle-message", json=BODY)
    assert r.status_code == 200
    assert r.json()["status"] == "needs_review"
    assert r.json()["result"]["review_reasons"]
    assert [x.status for x in h.store.runs.values()] == ["needs_review"]


def test_refusal_422(api):
    client, h, _ = api(RefusingLLM())
    r = client.post("/agents/handle-message", json=BODY)
    assert r.status_code == 422
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_bad_request_422(api):
    client, h, _ = api()
    r = client.post("/agents/handle-message", json={**BODY, "customer_message": ""})
    assert r.status_code == 422
    assert not h.store.runs
