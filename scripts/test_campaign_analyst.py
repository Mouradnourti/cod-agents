"""Run the Campaign Analyst agent on data/mock_ads.csv from the terminal (no DB needed).

    python -m scripts.test_campaign_analyst --fake
    python -m scripts.test_campaign_analyst --fake --platform tiktok --target-cpd 10
"""
import argparse
import json

from app.agents.campaign_analyst import CampaignAnalysisInput, run
from app.agents.campaign_analyst.schemas import CampaignInsightDraft
from app.audit.logger import MemoryAuditLogger
from app.llm.demo_responses import campaign_insight_draft
from app.llm.fake import FakeLLM

def build_fake_llm() -> FakeLLM:
    return FakeLLM(responses={CampaignInsightDraft: campaign_insight_draft()})


def main() -> None:
    p = argparse.ArgumentParser(description="Test the Campaign Analyst agent")
    p.add_argument("--platform", choices=["meta", "tiktok"])
    p.add_argument("--date-from")
    p.add_argument("--date-to")
    p.add_argument("--target-cpd", type=float, help="target cost per delivered order")
    p.add_argument("--min-spend", type=float, default=20.0)
    p.add_argument("--fake", action="store_true", help="use FakeLLM (no API key needed)")
    a = p.parse_args()

    if a.fake:
        llm = build_fake_llm()
    else:
        from app.llm.client import AnthropicLLM
        llm = AnthropicLLM()
    audit = MemoryAuditLogger()
    inp = CampaignAnalysisInput(
        source="mock", platform=a.platform, date_from=a.date_from, date_to=a.date_to,
        target_cost_per_delivered=a.target_cpd, min_spend_for_judgement=a.min_spend,
    )
    out = run(inp, llm=llm, audit=audit)

    print("=== OUTPUT ===")
    print(out.model_dump_json(indent=2))
    print("\n=== AUDIT ENTRIES ===")
    print(json.dumps(audit.entries, indent=2, default=str))


if __name__ == "__main__":
    main()
