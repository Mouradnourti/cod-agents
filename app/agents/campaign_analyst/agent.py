"""Campaign Analyst agent: load_data -> compute_metrics -> analyze -> merge (spec 6.4)."""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.campaign_analyst import metrics as m
from app.agents.campaign_analyst.prompts import SYSTEM_PROMPT, build_user_prompt
from app.agents.campaign_analyst.schemas import (
    AdPerformanceRow,
    AnalysisTables,
    BudgetMove,
    CampaignAnalysisInput,
    CampaignAnalysisOutput,
    CampaignInsightDraft,
    NoDataError,
    RuleFlag,
    WinnerInsight,
)
from app.audit.logger import AuditLogger, timed_node
from app.core.config import Settings, get_settings
from app.integrations import mock_ads
from app.llm.client import LLMClient

AGENT_NAME = "campaign_analyst"


class State(TypedDict, total=False):
    input: CampaignAnalysisInput
    rows: list[AdPerformanceRow]
    tables: AnalysisTables
    draft: CampaignInsightDraft
    output: CampaignAnalysisOutput


def _clamp_percent(value: float) -> float:
    return min(100.0, max(0.0, value))


def merge_insights(
    tables: AnalysisTables, draft: CampaignInsightDraft
) -> tuple[CampaignAnalysisOutput, list[str]]:
    """Deterministic merge. Returns (output, human-readable list of what was dropped)."""
    known_ads = {a.ad_id for a in tables.ads}
    known_hooks = {h.name for h in tables.hooks}
    known_angles = {a.name for a in tables.angles}
    dropped: list[str] = []

    moves: list[BudgetMove] = []
    for mv in draft.budget_reallocation:
        bad = [i for i in (mv.from_ad_id, mv.to_ad_id) if i is not None and i not in known_ads]
        if bad:
            dropped.append(f"budget move {mv.from_ad_id}->{mv.to_ad_id}: unknown ad_id {bad}")
        elif mv.from_ad_id == mv.to_ad_id:
            dropped.append(f"budget move {mv.from_ad_id}->{mv.to_ad_id}: same ad on both sides")
        else:
            moves.append(mv.model_copy(update={"percent_of_from_budget": _clamp_percent(mv.percent_of_from_budget)}))

    # Rule flags win: for an ad both flagged, keep the rule severity; add the model's extra reasons.
    flags: dict[str, RuleFlag] = {f.ad_id: f.model_copy(deep=True) for f in tables.rule_flags}
    for f in draft.extra_flags:
        if f.ad_id not in known_ads:
            dropped.append(f"extra flag: unknown ad_id {f.ad_id}")
        elif f.ad_id in flags:
            existing = flags[f.ad_id]
            existing.reasons += [r for r in f.reasons if r not in existing.reasons]
        else:
            flags[f.ad_id] = f.model_copy(deep=True)

    def winner(w: WinnerInsight | None, known: set[str], kind: str) -> WinnerInsight | None:
        if w is not None and w.name not in known:
            dropped.append(f"winning_{kind}: unknown {kind} {w.name!r}")
            return None
        return w

    output = CampaignAnalysisOutput(
        period_start=tables.period_start, period_end=tables.period_end,
        target_cost_per_delivered=tables.target_cost_per_delivered, totals=tables.totals,
        ad_metrics=tables.ads, hook_metrics=tables.hooks, angle_metrics=tables.angles,
        underperformers=list(flags.values()), budget_reallocation=moves,
        winning_hook=winner(draft.winning_hook, known_hooks, "hook"),
        winning_angle=winner(draft.winning_angle, known_angles, "angle"),
        summary=draft.summary, recommendations=draft.recommendations,
    )
    return output, dropped


def build_graph(llm: LLMClient, audit: AuditLogger, settings: Settings):
    def load_data(state: State) -> State:
        inp = state["input"]
        snapshot = {"source": inp.source, "platform": inp.platform,
                    "date_from": inp.date_from, "date_to": inp.date_to,
                    "inline_rows": len(inp.rows) if inp.rows else 0}
        with timed_node(audit, AGENT_NAME, "load_data", snapshot) as t:
            if inp.source == "mock":
                rows = mock_ads.load_ad_performance(inp.platform, inp.date_from, inp.date_to)
            else:
                rows = m.filter_rows(inp.rows or [], inp.platform, inp.date_from, inp.date_to)
            if not rows:
                raise NoDataError("No ad performance rows match the requested source and filters.")
        audit.log(
            agent_name=AGENT_NAME, node_name="load_data", input=snapshot,
            output={"row_count": len(rows), "ad_count": len({r.ad_id for r in rows}),
                    "first_date": min(r.date for r in rows), "last_date": max(r.date for r in rows)},
            duration_ms=t["duration_ms"],
        )
        return {"rows": rows}

    def compute_metrics(state: State) -> State:
        inp, rows = state["input"], state["rows"]
        snapshot = {"row_count": len(rows), "min_spend_for_judgement": inp.min_spend_for_judgement,
                    "target_cost_per_delivered": inp.target_cost_per_delivered}
        with timed_node(audit, AGENT_NAME, "compute_metrics", snapshot) as t:
            ads = m.compute_ad_metrics(rows)
            target = m.resolve_target(ads, inp.target_cost_per_delivered)
            tables = AnalysisTables(
                period_start=min(r.date for r in rows), period_end=max(r.date for r in rows),
                target_cost_per_delivered=target,
                min_spend_for_judgement=inp.min_spend_for_judgement,
                totals=m.compute_totals(rows), ads=ads,
                hooks=m.hook_metrics(rows), angles=m.angle_metrics(rows),
                rule_flags=m.compute_rule_flags(ads, target, inp.min_spend_for_judgement),
            )
        source = "given" if inp.target_cost_per_delivered is not None else "median of ads with deliveries"
        audit.log(
            agent_name=AGENT_NAME, node_name="compute_metrics", input=snapshot, output=tables,
            reasoning=f"Target cost per delivered: {target} ({source}); "
                      f"{len(tables.rule_flags)} rule flag(s).",
            duration_ms=t["duration_ms"],
        )
        return {"tables": tables}

    def analyze(state: State) -> State:
        tables = state["tables"]
        snapshot = {"ad_count": len(tables.ads), "hook_count": len(tables.hooks),
                    "angle_count": len(tables.angles), "rule_flags": len(tables.rule_flags)}
        with timed_node(audit, AGENT_NAME, "analyze", snapshot) as t:
            res = llm.structured(
                system=SYSTEM_PROMPT, user=build_user_prompt(tables),
                output_model=CampaignInsightDraft, effort=settings.effort_campaign_analyst,
            )
        audit.log(
            agent_name=AGENT_NAME, node_name="analyze", input=snapshot, output=res.parsed,
            model=res.model, input_tokens=res.input_tokens, output_tokens=res.output_tokens,
            duration_ms=t["duration_ms"],
        )
        return {"draft": res.parsed}

    def merge(state: State) -> State:
        tables, draft = state["tables"], state["draft"]
        snapshot = {"model_moves": len(draft.budget_reallocation),
                    "model_extra_flags": len(draft.extra_flags),
                    "rule_flags": len(tables.rule_flags)}
        with timed_node(audit, AGENT_NAME, "merge", snapshot) as t:
            output, dropped = merge_insights(tables, draft)
        audit.log(
            agent_name=AGENT_NAME, node_name="merge", input=snapshot,
            output={"dropped": dropped, "budget_moves": len(output.budget_reallocation),
                    "underperformers": [f.ad_id for f in output.underperformers]},
            reasoning=f"Dropped {len(dropped)} invalid model item(s)." if dropped else "Nothing dropped.",
            duration_ms=t["duration_ms"],
        )
        return {"output": output}

    g = StateGraph(State)
    g.add_node("load_data", load_data)
    g.add_node("compute_metrics", compute_metrics)
    g.add_node("analyze", analyze)
    g.add_node("merge", merge)
    g.add_edge(START, "load_data")
    g.add_edge("load_data", "compute_metrics")
    g.add_edge("compute_metrics", "analyze")
    g.add_edge("analyze", "merge")
    g.add_edge("merge", END)
    return g.compile()


def run(input: CampaignAnalysisInput, *, llm: LLMClient, audit: AuditLogger,
        settings: Settings | None = None) -> CampaignAnalysisOutput:
    graph = build_graph(llm, audit, settings or get_settings())
    return graph.invoke({"input": input})["output"]
