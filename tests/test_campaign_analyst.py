from datetime import date

import pytest

from app.agents.campaign_analyst import CampaignAnalysisInput, NoDataError, run
from app.agents.campaign_analyst import metrics as m
from app.agents.campaign_analyst.schemas import (
    BudgetMove,
    CampaignInsightDraft,
    RuleFlag,
    WinnerInsight,
)
from app.core.config import Settings
from app.integrations.mock_ads import load_ad_performance
from app.llm.fake import FakeLLM
from tests.test_campaign_metrics import row

HOOK_WINNER = "Your room becomes a galaxy in 5 minutes"


def draft(**kw) -> CampaignInsightDraft:
    base = dict(budget_reallocation=[], summary="s", recommendations=["r"])
    base.update(kw)
    return CampaignInsightDraft(**base)


def go(d, audit, inp=None):
    llm = FakeLLM(responses={CampaignInsightDraft: d})
    out = run(inp or CampaignAnalysisInput(), llm=llm, audit=audit, settings=Settings())
    return out, llm


def test_mock_csv_loads_and_has_designed_patterns():
    rows = load_ad_performance()
    assert len(rows) == 18
    assert {r.platform for r in rows} == {"meta", "tiktok"}
    assert len({r.date for r in rows}) == 3 and len({r.ad_id for r in rows}) == 6
    ads = {a.ad_id: a for a in m.compute_ad_metrics(rows)}
    # one ad with zero deliveries
    zero = [a for a in ads.values() if a.delivered_orders == 0]
    assert [a.ad_id for a in zero] == ["T-203"] and zero[0].spend >= 20
    # one ad with a low confirmation rate
    low = [a for a in ads.values() if a.confirmation_rate is not None and a.confirmation_rate < 0.5]
    assert [a.ad_id for a in low] == ["M-103"]
    # one hook clearly wins on cost per delivered and ROAS
    hooks = [h for h in m.hook_metrics(rows) if h.cost_per_delivered is not None]
    best = min(hooks, key=lambda h: h.cost_per_delivered)
    assert best.name == HOOK_WINNER and best.ad_count == 2
    runner_up = sorted(h.cost_per_delivered for h in hooks)[1]
    assert best.cost_per_delivered < runner_up / 2
    assert best.roas == max(h.roas for h in hooks)


def test_mock_loader_filters():
    assert {r.platform for r in load_ad_performance(platform="tiktok")} == {"tiktok"}
    only_day = load_ad_performance(date_from=date(2026, 11, 29), date_to=date(2026, 11, 29))
    assert len(only_day) == 6 and {r.date for r in only_day} == {date(2026, 11, 29)}
    assert load_ad_performance(platform="meta", date_from=date(2027, 1, 1)) == []


def test_hallucinated_ad_ids_are_dropped_and_audited(audit):
    d = draft(
        budget_reallocation=[
            BudgetMove(from_ad_id="T-203", to_ad_id="T-201", percent_of_from_budget=150, rationale="ok"),
            BudgetMove(from_ad_id="T-203", to_ad_id="X-999", percent_of_from_budget=50, rationale="bad to"),
            BudgetMove(from_ad_id="NOPE", to_ad_id="M-101", percent_of_from_budget=50, rationale="bad from"),
            BudgetMove(from_ad_id=None, to_ad_id="M-101", percent_of_from_budget=-5, rationale="new money"),
        ],
        winning_hook=WinnerInsight(name="Invented hook", rationale="x"),
        winning_angle=WinnerInsight(name="demonstration", rationale="y"),
        extra_flags=[RuleFlag(ad_id="GHOST-1", reasons=["x"], severity="pause"),
                     RuleFlag(ad_id="M-101", reasons=["model note"], severity="pause")],
    )
    out, _ = go(d, audit)
    assert [(mv.from_ad_id, mv.to_ad_id, mv.percent_of_from_budget) for mv in out.budget_reallocation] == [
        ("T-203", "T-201", 100.0), (None, "M-101", 0.0)]
    assert out.winning_hook is None and out.winning_angle.name == "demonstration"
    flags = {f.ad_id: f for f in out.underperformers}
    assert "GHOST-1" not in flags
    assert flags["M-101"].severity == "pause" and flags["M-101"].reasons == ["model note"]

    assert [e["node_name"] for e in audit.entries] == ["load_data", "compute_metrics", "analyze", "merge"]
    assert all(e["status"] == "success" and e["agent_name"] == "campaign_analyst" for e in audit.entries)
    dropped = "\n".join(audit.entries[-1]["output"]["dropped"])
    assert "X-999" in dropped and "NOPE" in dropped and "GHOST-1" in dropped and "Invented hook" in dropped


def test_rule_flags_win_over_model_flags(audit):
    d = draft(extra_flags=[RuleFlag(ad_id="T-203", reasons=["model says"], severity="watch")])
    out, _ = go(d, audit)
    f = {x.ad_id: x for x in out.underperformers}["T-203"]
    assert f.severity == "pause"  # rule severity kept
    assert f.reasons[0].startswith("Spent") and "model says" in f.reasons


def test_llm_gets_tables_not_raw_rows(audit):
    _, llm = go(draft(), audit)
    user = llm.calls[0]["user"]
    assert "<data>" in user and '"rule_flags"' in user and '"cost_per_delivered"' in user
    assert '"campaign_id"' not in user  # raw-row field
    assert "invent" in llm.calls[0]["system"].lower()


def test_output_contains_computed_tables(audit):
    out, _ = go(draft(), audit)
    assert out.period_start == date(2026, 11, 28) and out.period_end == date(2026, 11, 30)
    assert len(out.ad_metrics) == 6 and len(out.hook_metrics) == 5 and len(out.angle_metrics) == 5
    assert out.target_cost_per_delivered == 13.12
    assert {f.ad_id for f in out.underperformers} == {"M-103", "T-202", "T-203"}


def test_platform_filter_and_explicit_target(audit):
    out, _ = go(draft(), audit, CampaignAnalysisInput(platform="meta", target_cost_per_delivered=5.0))
    assert {a.platform for a in out.ad_metrics} == {"meta"}
    assert out.target_cost_per_delivered == 5.0


def test_inline_source_filters_rows(audit):
    rows = [row("A", date(2026, 1, 1), spend=50, impressions=1000, clicks=20, delivered=2),
            row("A", date(2026, 1, 2), spend=50, impressions=1000, clicks=20, delivered=2),
            row("B", date(2026, 1, 2), platform="tiktok", spend=50, impressions=1000, clicks=20, delivered=1)]
    inp = CampaignAnalysisInput(source="inline", rows=rows, date_from=date(2026, 1, 2))
    out, _ = go(draft(), audit, inp)
    assert out.period_start == date(2026, 1, 2)
    assert {a.ad_id: a.spend for a in out.ad_metrics} == {"A": 50.0, "B": 50.0}
    out2, _ = go(draft(), type(audit)(), CampaignAnalysisInput(source="inline", rows=rows, platform="tiktok"))
    assert [a.ad_id for a in out2.ad_metrics] == ["B"]


def test_inline_requires_rows():
    with pytest.raises(ValueError):
        CampaignAnalysisInput(source="inline")
    with pytest.raises(ValueError):
        CampaignAnalysisInput(source="inline", rows=[])


def test_no_data_raises_and_logs_error(audit):
    inp = CampaignAnalysisInput(date_from=date(2030, 1, 1))
    with pytest.raises(NoDataError):
        go(draft(), audit, inp)
    assert [(e["node_name"], e["status"]) for e in audit.entries] == [("load_data", "error")]
