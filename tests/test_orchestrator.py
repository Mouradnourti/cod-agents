import uuid

import pytest
from pydantic import BaseModel

from app.agents.ad_copy import AdCopyInput
from app.agents.campaign_analyst import CampaignAnalysisInput
from app.agents.order_confirmation import OrderConfirmationInput
from app.agents.order_confirmation.schemas import OrderReplyDraft
from app.agents.product_research import ProductResearchInput
from app.llm.errors import LLMError, LLMRefusalError
from app.llm.fake import FakeLLM
from app.orchestrator.state import RequestType
from tests.orch_helpers import AD_BODY, ORDER_BODY, full_fake_llm, make_harness, order_draft


class RaisingLLM(FakeLLM):
    def __init__(self, exc):
        super().__init__()
        self.exc = exc

    def web_research(self, **kw):
        raise self.exc


class Junk(BaseModel):
    x: int = 1


RESEARCH = ProductResearchInput(query="widget")

CASES = [
    (RequestType.new_product, RESEARCH, "product_research"),
    (RequestType.generate_ad_copy, AdCopyInput(**AD_BODY), "ad_copy"),
    (RequestType.analyze_campaign, CampaignAnalysisInput(), "campaign_analyst"),
    (RequestType.handle_whatsapp_message, OrderConfirmationInput(**ORDER_BODY), "order_confirmation"),
]


@pytest.mark.parametrize("rt,inp,agent", CASES)
def test_routing_each_request_type(rt, inp, agent):
    h = make_harness()
    rec = h.runner.execute(h.runner.submit(rt, inp))
    assert rec.status == "succeeded" and rec.output is not None and rec.error is None
    assert {e["agent_name"] for e in h.entries(rec.id)} == {"orchestrator", agent}
    assert [e["node_name"] for e in h.entries(rec.id) if e["agent_name"] == "orchestrator"] == [
        "route", "persist"]
    assert all(e["run_id"] == rec.id for e in h.entries())


def test_unknown_request_type_fails():
    h = make_harness()
    rec = h.runner.execute(h.runner.submit("bogus", Junk()))
    assert rec.status == "failed" and rec.error_type == "unknown_request"
    assert "bogus" in rec.error
    assert [e["node_name"] for e in h.entries(rec.id)] == ["route", "reject", "persist"]
    assert h.saved == []


def test_refusal_sets_error_type_and_category():
    h = make_harness(RaisingLLM(LLMRefusalError("cyber")))
    rec = h.runner.execute(h.runner.submit(RequestType.new_product, RESEARCH))
    assert rec.status == "failed" and rec.error_type == "refusal" and "cyber" in rec.error
    assert h.saved == []


def test_llm_error_type():
    h = make_harness(RaisingLLM(LLMError("boom")))
    rec = h.runner.execute(h.runner.submit(RequestType.new_product, RESEARCH))
    assert rec.error_type == "llm_error"


def test_internal_error_type():
    h = make_harness(RaisingLLM(RuntimeError("bug")))
    rec = h.runner.execute(h.runner.submit(RequestType.new_product, RESEARCH))
    assert rec.status == "failed" and rec.error_type == "internal" and "RuntimeError" in rec.error


def test_no_data_type():
    h = make_harness()
    rec = h.runner.execute(h.runner.submit(
        RequestType.analyze_campaign, CampaignAnalysisInput(date_from="2030-01-01")))
    assert rec.status == "failed" and rec.error_type == "no_data"


def test_invalid_payload_is_validation_error():
    h = make_harness()
    run_id = h.store.create("new_product", Junk())  # payload {"x": 1} lacks `query`
    rec = h.runner.execute(run_id)
    assert rec.status == "failed" and rec.error_type == "validation"


def test_knowledge_saved_only_for_new_product():
    h = make_harness()
    for rt, inp, _ in CASES:
        h.runner.execute(h.runner.submit(rt, inp))
    assert len(h.saved) == 1
    assert h.saved[0].product_name == "Widget"


def test_needs_review_from_order_confirmation():
    h = make_harness(full_fake_llm({OrderReplyDraft: order_draft(intent="unclear", confidence=0.1)}))
    rec = h.runner.execute(h.runner.submit(
        RequestType.handle_whatsapp_message, OrderConfirmationInput(**ORDER_BODY)))
    assert rec.status == "needs_review"
    assert rec.output["needs_human_review"] is True


def test_checkpoint_exists_for_thread():
    h = make_harness()
    rec = h.runner.execute(h.runner.submit(RequestType.generate_ad_copy, AdCopyInput(**AD_BODY)))
    assert h.saver.get({"configurable": {"thread_id": str(rec.id)}}) is not None


def test_resume_finished_run_returns_record_unchanged():
    h = make_harness()
    rec = h.runner.execute(h.runner.submit(RequestType.generate_ad_copy, AdCopyInput(**AD_BODY)))
    n = len(h.entries())
    again = h.runner.resume(rec.id)
    assert again == rec
    assert len(h.entries()) == n  # nothing re-executed


def test_resume_unstarted_run_executes_it():
    h = make_harness()
    run_id = h.runner.submit(RequestType.generate_ad_copy, AdCopyInput(**AD_BODY))
    assert h.runner.resume(run_id).status == "succeeded"


def test_resume_completed_graph_with_stale_store():
    h = make_harness()
    rec = h.runner.execute(h.runner.submit(RequestType.generate_ad_copy, AdCopyInput(**AD_BODY)))
    h.store.runs[rec.id].status = "running"  # simulate a crash after the graph finished
    h.store.runs[rec.id].output = None
    out = h.runner.resume(rec.id)
    assert out.status == "succeeded" and out.output is not None


def test_submit_queues_without_executing():
    h = make_harness()
    run_id = h.runner.submit(RequestType.new_product, RESEARCH)
    assert h.store.get(run_id).status == "queued"
    assert h.entries() == []
    assert h.runner.get(uuid.uuid4()) is None
