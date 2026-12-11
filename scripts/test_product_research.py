"""Run the Product Research agent from the terminal (no DB needed).

    python -m scripts.test_product_research "LED galaxy projector" --markets MA KE --fake
"""
import argparse
import json

from app.agents.product_research import ProductResearchInput, run
from app.agents.product_research.schemas import ProductEvaluationDraft
from app.audit.logger import MemoryAuditLogger
from app.llm.demo_responses import product_evaluation_draft, research_notes
from app.llm.fake import FakeLLM


def build_fake_llm() -> FakeLLM:
    return FakeLLM(responses={ProductEvaluationDraft: product_evaluation_draft()},
                   research_notes=research_notes())


def main() -> None:
    p = argparse.ArgumentParser(description="Test the Product Research agent")
    p.add_argument("query")
    p.add_argument("--markets", nargs="*", default=[])
    p.add_argument("--notes", default=None)
    p.add_argument("--fake", action="store_true", help="use FakeLLM (no API key needed)")
    args = p.parse_args()

    if args.fake:
        llm = build_fake_llm()
    else:
        from app.llm.client import AnthropicLLM
        llm = AnthropicLLM()

    audit = MemoryAuditLogger()
    inp = ProductResearchInput(query=args.query, target_markets=args.markets, notes=args.notes)
    out = run(inp, llm=llm, audit=audit)

    print("=== OUTPUT ===")
    print(out.model_dump_json(indent=2))
    print("\n=== AUDIT ENTRIES ===")
    print(json.dumps(audit.entries, indent=2, default=str))


if __name__ == "__main__":
    main()
