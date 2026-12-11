"""Ad Copy agent: generate -> validate -> (generate again once | END) (spec 6.2)."""
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.ad_copy.prompts import SYSTEM_PROMPT, build_user_prompt
from app.agents.ad_copy.schemas import AdCopyInput, AdCopyOutput, AgentValidationError
from app.audit.logger import AuditLogger, timed_node
from app.core.config import Settings, get_settings
from app.llm.client import LLMClient

AGENT_NAME = "ad_copy"
MAX_ATTEMPTS = 2  # first try + one retry
DURATION_TOLERANCE_S = 3


class State(TypedDict, total=False):
    input: AdCopyInput
    draft: AdCopyOutput
    errors: list[str]
    attempt: int
    output: AdCopyOutput


def validate_draft(draft: AdCopyOutput, video_length: int) -> tuple[AdCopyOutput, list[str]]:
    """Deterministic checks. Returns (possibly fixed copy, errors)."""
    errors: list[str] = []

    if len(draft.hooks) != 3:
        errors.append(f"Expected exactly 3 hooks, got {len(draft.hooks)}.")
    angles = [h.angle for h in draft.hooks]
    if len(set(angles)) != len(angles):
        errors.append(f"Hook angles must all be distinct, got {angles}.")

    scenes = draft.script.scenes
    if not scenes:
        errors.append("The script has no scenes.")
    else:
        if scenes[0].start_s != 0:
            errors.append(f"The first scene must start at 0 s, it starts at {scenes[0].start_s} s.")
        for i, sc in enumerate(scenes):
            if sc.end_s <= sc.start_s:
                errors.append(f"Scene {i + 1} ends ({sc.end_s}) at or before its start ({sc.start_s}).")
            if i > 0 and sc.start_s != scenes[i - 1].end_s:
                errors.append(
                    f"Scene {i + 1} starts at {sc.start_s} s but scene {i} ends at "
                    f"{scenes[i - 1].end_s} s (scenes must be contiguous)."
                )
            if not sc.voiceover.strip():
                errors.append(f"Scene {i + 1} has an empty voiceover.")
        last_end = scenes[-1].end_s
        if abs(last_end - video_length) > DURATION_TOLERANCE_S:
            errors.append(
                f"The script ends at {last_end} s but the video must be {video_length} s "
                f"(+/- {DURATION_TOLERANCE_S} s)."
            )
    if not draft.cta.strip():
        errors.append("The CTA is empty.")

    # total_duration_seconds is bookkeeping: fix silently rather than burning a retry.
    if scenes and draft.script.total_duration_seconds != scenes[-1].end_s:
        draft = draft.model_copy(deep=True)
        draft.script.total_duration_seconds = scenes[-1].end_s
    return draft, errors


def build_graph(llm: LLMClient, audit: AuditLogger, settings: Settings):
    def generate(state: State) -> State:
        inp = state["input"]
        attempt = state.get("attempt", 0) + 1
        errors = state.get("errors") or None  # feedback only present on the retry
        with timed_node(audit, AGENT_NAME, "generate", inp) as t:
            res = llm.structured(
                system=SYSTEM_PROMPT, user=build_user_prompt(inp, errors),
                output_model=AdCopyOutput, effort=settings.effort_ad_copy,
            )
        audit.log(
            agent_name=AGENT_NAME, node_name="generate", input=inp, output=res.parsed,
            reasoning=f"attempt {attempt}" + (" (retry with validation feedback)" if errors else ""),
            model=res.model, input_tokens=res.input_tokens, output_tokens=res.output_tokens,
            duration_ms=t["duration_ms"],
        )
        return {"draft": res.parsed, "attempt": attempt}

    def validate(state: State) -> State:
        inp, attempt = state["input"], state["attempt"]
        with timed_node(audit, AGENT_NAME, "validate", {"attempt": attempt}) as t:
            fixed, errors = validate_draft(state["draft"], inp.video_length_seconds)
        giving_up = bool(errors) and attempt >= MAX_ATTEMPTS
        audit.log(
            agent_name=AGENT_NAME, node_name="validate", input={"attempt": attempt},
            output={"errors": errors, "will_retry": bool(errors) and not giving_up},
            status="error" if giving_up else "success",
            error="; ".join(errors) if giving_up else None,
            duration_ms=t["duration_ms"],
        )
        if giving_up:
            raise AgentValidationError(errors)
        return {"draft": fixed, "errors": errors, "output": fixed}

    def route(state: State) -> Literal["generate", "__end__"]:
        return "generate" if state["errors"] else END

    g = StateGraph(State)
    g.add_node("generate", generate)
    g.add_node("validate", validate)
    g.add_edge(START, "generate")
    g.add_edge("generate", "validate")
    g.add_conditional_edges("validate", route, {"generate": "generate", END: END})
    return g.compile()


def run(input: AdCopyInput, *, llm: LLMClient, audit: AuditLogger,
        settings: Settings | None = None) -> AdCopyOutput:
    graph = build_graph(llm, audit, settings or get_settings())
    return graph.invoke({"input": input, "attempt": 0, "errors": []})["output"]
