import uuid

from app.agents.ad_copy import AdCopyOutput
from app.llm.errors import LLMRefusalError
from app.llm.fake import FakeLLM
from tests.orch_helpers import AD_BODY, full_fake_llm
from tests.test_ad_copy import hook, make_output


class RefusingLLM(FakeLLM):
    def structured(self, **kw):
        raise LLMRefusalError("policy")


def test_ad_copy_ok(api):
    client, h, _ = api()
    r = client.post("/agents/generate-ad-copy", json=AD_BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "succeeded"
    assert len(body["result"]["hooks"]) == 3
    rid = uuid.UUID(body["run_id"])
    assert h.store.get(rid).status == "succeeded"
    assert [e["node_name"] for e in h.entries(rid) if e["agent_name"] == "ad_copy"] == [
        "generate", "validate"]


def test_refusal_422(api):
    client, h, _ = api(RefusingLLM())
    r = client.post("/agents/generate-ad-copy", json=AD_BODY)
    assert r.status_code == 422
    assert r.json()["detail"]["error_type"] == "refusal"
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_validation_failure_marks_run_failed(api):
    client, h, _ = api(full_fake_llm({AdCopyOutput: make_output(hooks=[hook("urgency")])}))
    r = client.post("/agents/generate-ad-copy", json=AD_BODY)
    assert r.status_code == 422
    assert r.json()["detail"]["error_type"] == "validation"
    assert [x.status for x in h.store.runs.values()] == ["failed"]


def test_bad_request_422(api):
    client, h, _ = api()
    r = client.post("/agents/generate-ad-copy", json={**AD_BODY, "key_benefits": []})
    assert r.status_code == 422
    assert not h.store.runs
