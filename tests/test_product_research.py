import pytest

from app.agents.product_research import AGENT_NAME, ProductResearchInput, run
from app.agents.product_research.schemas import (
    DemandSignal, MarketSuggestion, ProductEvaluationDraft,
)
from app.core.config import Settings
from app.core.schemas import Price, Source
from app.llm.client import ResearchNotes
from app.llm.fake import FakeLLM

NOTES = ResearchNotes(
    text="Some research notes.",
    sources=[Source(title="Real", url="https://example.com/real")],
    searches_used=2, model="fake", input_tokens=1, output_tokens=2,
)


def make_draft(score: int = 75, **kw) -> ProductEvaluationDraft:
    base = dict(
        product_name="Widget", product_score=score, reasoning="because",
        demand_signals=[DemandSignal(signal="s", strength="high", source_url="https://x.y")],
        suggested_price=Price(amount=100, currency="MAD"),
        suggested_markets=[MarketSuggestion(country_code="ma", rationale="r")],
        risks=["r"],
    )
    base.update(kw)
    return ProductEvaluationDraft(**base)


def run_with(draft, audit):
    llm = FakeLLM(responses={ProductEvaluationDraft: draft}, research_notes=NOTES)
    out = run(ProductResearchInput(query="widget", target_markets=["ma"]),
              llm=llm, audit=audit, settings=Settings())
    return out, llm


def test_happy_path(audit):
    out, llm = run_with(make_draft(75), audit)
    assert out.recommendation == "go"
    assert out.product_name == "Widget"
    assert out.suggested_markets[0].country_code == "MA"
    assert [c["method"] for c in llm.calls] == ["web_research", "structured"]
    assert "<research_notes>" in llm.calls[1]["user"]


@pytest.mark.parametrize("score,expected", [
    (49, "no_go"), (50, "test_small"), (69, "test_small"), (70, "go"),
    (120, "go"), (-5, "no_go"),
])
def test_score_boundaries(audit, score, expected):
    out, _ = run_with(make_draft(score), audit)
    assert out.recommendation == expected
    assert 0 <= out.product_score <= 100


def test_score_clamped(audit):
    assert run_with(make_draft(120), audit)[0].product_score == 100
    assert run_with(make_draft(-5), audit)[0].product_score == 0


def test_sources_come_from_notes(audit):
    draft = make_draft()
    out, _ = run_with(draft, audit)
    assert [s.url for s in out.sources] == ["https://example.com/real"]


def test_one_audit_row_per_node(audit):
    run_with(make_draft(), audit)
    assert [(e["agent_name"], e["node_name"], e["status"]) for e in audit.entries] == [
        (AGENT_NAME, "search", "success"),
        (AGENT_NAME, "evaluate", "success"),
        (AGENT_NAME, "finalize", "success"),
    ]


def test_error_in_evaluate_logs_and_propagates(audit):
    llm = FakeLLM(responses={}, research_notes=NOTES)  # no canned draft -> KeyError in evaluate
    with pytest.raises(KeyError):
        run(ProductResearchInput(query="widget"), llm=llm, audit=audit, settings=Settings())
    assert [(e["node_name"], e["status"]) for e in audit.entries] == [
        ("search", "success"), ("evaluate", "error"),
    ]
    assert audit.entries[-1]["error"]
