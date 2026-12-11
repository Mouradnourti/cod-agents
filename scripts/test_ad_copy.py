"""Run the Ad Copy agent from the terminal (no DB needed).

    python -m scripts.test_ad_copy --language Darija --script-style latin --fake
"""
import argparse
import json

from app.agents.ad_copy import AdCopyInput, AdCopyOutput, run
from app.audit.logger import MemoryAuditLogger
from app.core.schemas import Price
from app.llm.demo_responses import ad_copy_output
from app.llm.fake import FakeLLM


def build_fake_llm(length: int) -> FakeLLM:
    return FakeLLM(responses={AdCopyOutput: ad_copy_output(length)})


def main() -> None:
    p = argparse.ArgumentParser(description="Test the Ad Copy agent")
    p.add_argument("--product", default="LED galaxy projector")
    p.add_argument("--description", default="USB projector that turns any room into a starry night sky.")
    p.add_argument("--benefits", nargs="*", default=["7 colors", "Remote control", "USB powered"])
    p.add_argument("--price", type=float, default=199)
    p.add_argument("--currency", default="MAD")
    p.add_argument("--market", default="MA")
    p.add_argument("--language", default="Darija")
    p.add_argument("--script-style", choices=["native", "latin"], default="native")
    p.add_argument("--tone", default="ugc_casual")
    p.add_argument("--offer", default="Free delivery, pay on delivery")
    p.add_argument("--length", type=int, default=30)
    p.add_argument("--fake", action="store_true", help="use FakeLLM (no API key needed)")
    a = p.parse_args()

    llm = build_fake_llm(a.length) if a.fake else __import__("app.llm.client", fromlist=["x"]).AnthropicLLM()
    audit = MemoryAuditLogger()
    inp = AdCopyInput(
        product_name=a.product, product_description=a.description, key_benefits=a.benefits,
        price=Price(amount=a.price, currency=a.currency), target_market=a.market,
        language=a.language, script_style=a.script_style, tone=a.tone, offer=a.offer,
        video_length_seconds=a.length,
    )
    out = run(inp, llm=llm, audit=audit)

    print("=== OUTPUT ===")
    print(out.model_dump_json(indent=2))
    print("\n=== AUDIT ENTRIES ===")
    print(json.dumps(audit.entries, indent=2, default=str))


if __name__ == "__main__":
    main()
