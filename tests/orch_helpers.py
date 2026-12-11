"""Shared builders for orchestrator / API tests (FakeLLM + in-memory everything)."""
from dataclasses import dataclass, field

from app.agents.ad_copy import AdCopyOutput
from app.agents.campaign_analyst.schemas import CampaignInsightDraft
from app.agents.order_confirmation.schemas import OrderReplyDraft
from app.agents.product_research.schemas import ProductEvaluationDraft
from app.audit.logger import MemoryAuditLogger
from app.core.config import Settings
from app.db.extra_stores import (
    InMemoryAdSpendStore, InMemoryBlocklistStore, InMemoryBusinessStore, InMemoryTemplateStore,
)
from app.db.order_store import InMemoryOrderStore
from app.db.product_store import InMemoryProductStore
from app.db.run_store import InMemoryRunStore
from app.llm.fake import FakeLLM
from app.orchestrator.checkpointer import memory_checkpointer
from app.orchestrator.graph import build_orchestrator
from app.orchestrator.runner import OrchestratorRunner
from tests.test_ad_copy import make_output
from tests.test_product_research import NOTES, make_draft

ORDER_BODY = {
    "customer_message": "wakha",
    "order": {
        "order_id": "ORD-9", "customer_name": "Salma", "phone": "+212612345678",
        "product_name": "Projector", "quantity": 1,
        "total_price": {"amount": 199, "currency": "MAD"}, "delivery_city": "Casablanca",
    },
}
AD_BODY = {
    "product_name": "Projector", "product_description": "Star projector",
    "key_benefits": ["7 colors"], "target_market": "MA", "language": "Darija",
    "script_style": "latin", "video_length_seconds": 30,
}
CAMPAIGN_DRAFT = CampaignInsightDraft(budget_reallocation=[], summary="s", recommendations=["r"])


def order_draft(**kw) -> OrderReplyDraft:
    base = dict(intent="confirm", confidence=0.95, detected_language="Darija", draft_reply="Mrhba!",
                reasoning="r", model_requests_review=False)
    base.update(kw)
    return OrderReplyDraft(**base)


def full_fake_llm(overrides=None) -> FakeLLM:
    responses = {
        ProductEvaluationDraft: make_draft(80),
        AdCopyOutput: make_output(),
        OrderReplyDraft: order_draft(),
        CampaignInsightDraft: CAMPAIGN_DRAFT,
    }
    responses.update(overrides or {})
    return FakeLLM(responses=responses, research_notes=NOTES)


@dataclass
class Harness:
    runner: OrchestratorRunner
    store: InMemoryRunStore
    saver: object
    loggers: list[MemoryAuditLogger] = field(default_factory=list)
    saved: list = field(default_factory=list)
    products: InMemoryProductStore = field(default_factory=InMemoryProductStore)
    orders: InMemoryOrderStore = field(default_factory=InMemoryOrderStore)
    business: InMemoryBusinessStore = field(default_factory=InMemoryBusinessStore)
    ad_spend: InMemoryAdSpendStore = field(default_factory=InMemoryAdSpendStore)
    blocklist: InMemoryBlocklistStore = field(default_factory=InMemoryBlocklistStore)
    templates: InMemoryTemplateStore = field(default_factory=InMemoryTemplateStore)

    def entries(self, run_id=None):
        return [e for lg in self.loggers for e in lg.entries if run_id is None or e["run_id"] == run_id]


def make_harness(llm=None) -> Harness:
    store = InMemoryRunStore()
    saver = memory_checkpointer()
    h = Harness(runner=None, store=store, saver=saver)  # type: ignore[arg-type]

    def factory(run_id):
        lg = MemoryAuditLogger(run_id)
        h.loggers.append(lg)
        return lg

    graph = build_orchestrator(llm or full_fake_llm(), factory, Settings(), saver, h.saved.append)
    h.runner = OrchestratorRunner(store, graph)
    return h
