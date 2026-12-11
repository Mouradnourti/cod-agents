"""Product Research agent: search -> evaluate -> finalize (spec 6.1)."""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.product_research.prompts import (
    EVALUATE_SYSTEM_PROMPT, RESEARCH_SYSTEM_PROMPT, build_research_prompt, build_user_prompt,
)
from app.agents.product_research.schemas import (
    ProductEvaluationDraft, ProductResearchInput, ProductResearchOutput,
)
from app.audit.logger import AuditLogger, timed_node
from app.core.config import Settings, get_settings
from app.llm.client import LLMClient, ResearchNotes

AGENT_NAME = "product_research"


class State(TypedDict, total=False):
    input: ProductResearchInput
    notes: ResearchNotes
    draft: ProductEvaluationDraft
    output: ProductResearchOutput


def score_to_recommendation(score: int) -> str:
    if score >= 70:
        return "go"
    if score >= 50:
        return "test_small"
    return "no_go"


def build_graph(llm: LLMClient, audit: AuditLogger, settings: Settings):
    # Each node writes exactly one audit row: timed_node logs the error row on failure,
    # the node itself logs the success row.
    def search(state: State) -> State:
        inp = state["input"]
        with timed_node(audit, AGENT_NAME, "search", inp) as t:
            notes = llm.web_research(
                system=RESEARCH_SYSTEM_PROMPT, user=build_research_prompt(inp),
                max_searches=settings.research_max_web_searches,
                effort=settings.effort_product_research,
            )
        audit.log(
            agent_name=AGENT_NAME, node_name="search", input=inp,
            output={"sources": len(notes.sources), "searches_used": notes.searches_used,
                    "notes_chars": len(notes.text)},
            reasoning=notes.text[:500], model=notes.model, input_tokens=notes.input_tokens,
            output_tokens=notes.output_tokens, duration_ms=t["duration_ms"],
        )
        return {"notes": notes}

    def evaluate(state: State) -> State:
        inp, notes = state["input"], state["notes"]
        with timed_node(audit, AGENT_NAME, "evaluate", {"query": inp.query}) as t:
            res = llm.structured(
                system=EVALUATE_SYSTEM_PROMPT, user=build_user_prompt(inp, notes.text),
                output_model=ProductEvaluationDraft, effort=settings.effort_product_research,
            )
        draft = res.parsed
        audit.log(
            agent_name=AGENT_NAME, node_name="evaluate", input={"query": inp.query},
            output=draft, reasoning=draft.reasoning, model=res.model,
            input_tokens=res.input_tokens, output_tokens=res.output_tokens,
            duration_ms=t["duration_ms"],
        )
        return {"draft": draft}

    def finalize(state: State) -> State:
        draft, notes = state["draft"], state["notes"]
        with timed_node(audit, AGENT_NAME, "finalize", {"raw_score": draft.product_score}) as t:
            score = max(0, min(100, int(draft.product_score)))  # clamp to 0-100
            data = draft.model_dump()
            for m in data["suggested_markets"]:
                m["country_code"] = m["country_code"].upper()
            data.update(
                product_score=score,
                # label is derived so it can never contradict the number
                recommendation=score_to_recommendation(score),
                # the model cannot invent sources: only what the web search returned
                sources=[s.model_dump() for s in notes.sources],
            )
            out = ProductResearchOutput.model_validate(data)
        audit.log(
            agent_name=AGENT_NAME, node_name="finalize",
            input={"raw_score": draft.product_score},
            output={"product_score": out.product_score, "recommendation": out.recommendation,
                    "sources": len(out.sources)},
            duration_ms=t["duration_ms"],
        )
        return {"output": out}

    g = StateGraph(State)
    g.add_node("search", search)
    g.add_node("evaluate", evaluate)
    g.add_node("finalize", finalize)
    g.add_edge(START, "search")
    g.add_edge("search", "evaluate")
    g.add_edge("evaluate", "finalize")
    g.add_edge("finalize", END)
    return g.compile()


def run(input: ProductResearchInput, *, llm: LLMClient, audit: AuditLogger,
        settings: Settings | None = None) -> ProductResearchOutput:
    graph = build_graph(llm, audit, settings or get_settings())
    return graph.invoke({"input": input})["output"]
