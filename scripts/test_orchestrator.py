"""Run all four request types through the orchestrator graph (no DB needed with --fake).

    python -m scripts.test_orchestrator --fake
"""
import argparse
import json

from app.agents.ad_copy import AdCopyInput, AdCopyOutput
from app.agents.campaign_analyst import CampaignAnalysisInput
from app.agents.campaign_analyst.schemas import CampaignInsightDraft
from app.agents.order_confirmation import OrderConfirmationInput
from app.agents.order_confirmation.schemas import OrderReplyDraft
from app.agents.product_research import ProductResearchInput
from app.agents.product_research.schemas import (
    DemandSignal, MarketSuggestion, ProductEvaluationDraft,
)
from app.audit.logger import MemoryAuditLogger
from app.core.config import get_settings
from app.core.schemas import Price, Source
from app.db.run_store import InMemoryRunStore
from app.llm.client import ResearchNotes
from app.llm.demo_responses import build_demo_fake_llm
from app.llm.fake import FakeLLM
from app.orchestrator.checkpointer import memory_checkpointer
from app.orchestrator.graph import build_orchestrator
from app.orchestrator.runner import OrchestratorRunner
from app.orchestrator.state import RequestType


def build_fake_llm() -> FakeLLM:
    return build_demo_fake_llm()


def main() -> None:
    p = argparse.ArgumentParser(description="Test the orchestrator")
    p.add_argument("--fake", action="store_true",
                   help="FakeLLM + in-memory store/checkpointer (no API key, no DB)")
    a = p.parse_args()
    loggers: list[MemoryAuditLogger] = []
    if not a.fake:
        from app.orchestrator.runner import build_default_runner
        runner = build_default_runner()
    else:


        def factory(run_id):
            lg = MemoryAuditLogger(run_id)
            loggers.append(lg)
            return lg

        graph = build_orchestrator(build_fake_llm(), factory, get_settings(), memory_checkpointer(),
                                   lambda out: print(f"  [knowledge saved] {out.product_name}"))
        runner = OrchestratorRunner(InMemoryRunStore(), graph)

    cases = [
        (RequestType.new_product, ProductResearchInput(query="LED galaxy projector",
                                                       target_markets=["MA"])),
        (RequestType.generate_ad_copy, AdCopyInput(
            product_name="LED galaxy projector", product_description="Starry sky projector",
            key_benefits=["7 colors"], target_market="MA", language="Darija",
            script_style="latin", video_length_seconds=30)),
        (RequestType.analyze_campaign, CampaignAnalysisInput()),
        (RequestType.handle_whatsapp_message, OrderConfirmationInput(
            customer_message="wakha, confirmi",
            order={"order_id": "ORD-1", "customer_name": "Salma", "phone": "+212612345678",
                   "product_name": "Projector", "quantity": 1,
                   "total_price": {"amount": 199, "currency": "MAD"}, "delivery_city": "Casablanca"})),
    ]
    for rt, inp in cases:
        print(f"\n=== {rt.value} ===")
        rec = runner.execute(runner.submit(rt, inp))
        print(f"status={rec.status} error_type={rec.error_type} error={rec.error}")
        print(json.dumps(rec.output, indent=2, default=str)[:1500])
    if a.fake:
        print(f"\n{sum(len(lg.entries) for lg in loggers)} audit rows written across {len(cases)} runs")


if __name__ == "__main__":
    main()
