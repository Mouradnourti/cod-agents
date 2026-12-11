"""Order Confirmation agent: classify_and_draft -> guardrails -> dispatch (spec 6.3)."""
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.order_confirmation.prompts import SYSTEM_PROMPT, build_user_prompt
from app.agents.order_confirmation.schemas import (
    OrderConfirmationInput,
    OrderConfirmationOutput,
    OrderReplyDraft,
)
from app.audit.logger import AuditLogger, timed_node
from app.core.config import Settings, get_settings
from app.integrations import mock_whatsapp
from app.llm.client import LLMClient

AGENT_NAME = "order_confirmation"
MAX_REPLY_CHARS = 600


class State(TypedDict, total=False):
    input: OrderConfirmationInput
    draft: OrderReplyDraft
    decision: OrderConfirmationOutput
    output: OrderConfirmationOutput


_LATIN_CURRENCIES = ("MAD", "DHS", "DH", "KES", "KSH", "EUR", "USD", "XOF", "FCFA", "CFA", "TND",
                     "DZD", "EGP", "NGN", "GHS")
_SYMBOL_CURRENCIES = ("€", "$", "₦", "درهم")
_NUMBER = r"\d{1,3}(?:[ \u00a0\u202f\u2009][\d]{3})+(?:[.,]\d{1,2})?|\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _amount_candidates(raw: str) -> set[float]:
    """All plausible numeric readings of a matched amount (thousand vs decimal separators)."""
    spaced = re.split(r"[ \u00a0\u202f\u2009]", raw)
    readings = {"".join(spaced)}
    if len(spaced) > 1:
        readings.add(spaced[-1])  # "2 199 MAD" may be quantity 2 + price 199
    out: set[float] = set()
    for r in readings:
        if "." in r and "," in r:
            dec = "." if r.rfind(".") > r.rfind(",") else ","
            thou = "," if dec == "." else "."
            forms = [r.replace(thou, "").replace(dec, ".")]
        elif "." in r or "," in r:
            sep = "." if "." in r else ","
            parts = r.split(sep)
            if len(parts) > 2:
                forms = ["".join(parts)]
            elif len(parts[1]) == 3:
                forms = ["".join(parts), r.replace(sep, ".")]  # "1,999" is 1999 or 1.999
            else:
                forms = [r.replace(sep, ".")]
        else:
            forms = [r]
        for f in forms:
            try:
                out.add(float(f))
            except ValueError:
                pass
    return out


def find_price_mismatch(reply: str, total: float, currency: str) -> float | None:
    """First money amount in `reply` (a number next to a currency token) that is not `total`."""
    text = reply.translate(_ARABIC_DIGITS)
    latin = "|".join(sorted({*_LATIN_CURRENCIES, currency.upper()} - {""}, key=len, reverse=True))
    symbols = "|".join(re.escape(c) for c in _SYMBOL_CURRENCIES)
    cur = rf"(?:(?<![A-Za-z])(?:{latin})(?![A-Za-z])|{symbols})"
    ws = r"[ \u00a0\u202f\u2009]?"
    patterns = (
        rf"(?<![\d.,])(?P<n>{_NUMBER}){ws}{cur}",
        rf"{cur}{ws}(?P<n>{_NUMBER})(?![\d])",
    )
    for pat in patterns:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            cands = _amount_candidates(m.group("n"))
            if cands and not any(abs(c - total) <= 0.01 for c in cands):
                return min(cands, key=lambda c: abs(c - total))
    return None


def apply_guardrails(
    inp: OrderConfirmationInput, draft: OrderReplyDraft, settings: Settings
) -> OrderConfirmationOutput:
    """Deterministic rules: the authority on whether a human must review. Pure function."""
    confidence = min(1.0, max(0.0, draft.confidence))
    reasons: list[str] = []
    if confidence < settings.order_confidence_threshold:
        reasons.append(
            f"Low confidence ({confidence:.2f} < threshold {settings.order_confidence_threshold:.2f})."
        )
    if draft.intent == "unclear":
        reasons.append("Customer intent is unclear.")
    if draft.intent == "cancel" and not settings.order_auto_handle_cancel:
        reasons.append("Customer wants to cancel: a human should try to save the order.")
    if draft.model_requests_review:
        note = f": {draft.review_note}" if draft.review_note else "."
        reasons.append(f"The model asked for human review{note}")
    reply = draft.draft_reply.strip()
    if not reply:
        reasons.append("Draft reply is empty.")
    elif len(reply) > MAX_REPLY_CHARS:
        reasons.append(f"Draft reply is too long ({len(reply)} > {MAX_REPLY_CHARS} characters).")
    total = inp.order.total_price
    wrong = find_price_mismatch(reply, total.amount, total.currency)
    if wrong is not None:
        reasons.append(
            f"Reply mentions an amount ({wrong:g}) that differs from the order total ({total.amount:g})."
        )
    return OrderConfirmationOutput(
        order_id=inp.order.order_id, intent=draft.intent, confidence=confidence,
        detected_language=draft.detected_language, draft_reply=draft.draft_reply,
        needs_human_review=bool(reasons), review_reasons=reasons, reasoning=draft.reasoning,
        auto_sent=False,
    )


def build_graph(llm: LLMClient, audit: AuditLogger, settings: Settings):
    # Audit rows identify the order by order_id only. The phone number is never logged.
    def classify_and_draft(state: State) -> State:
        inp = state["input"]
        snapshot = {"order_id": inp.order.order_id, "customer_message": inp.customer_message,
                    "history_turns": len(inp.conversation_history)}
        with timed_node(audit, AGENT_NAME, "classify_and_draft", snapshot) as t:
            res = llm.structured(
                system=SYSTEM_PROMPT, user=build_user_prompt(inp),
                output_model=OrderReplyDraft, effort=settings.effort_order_confirmation,
            )
        audit.log(
            agent_name=AGENT_NAME, node_name="classify_and_draft", input=snapshot,
            output=res.parsed, reasoning=res.parsed.reasoning, model=res.model,
            input_tokens=res.input_tokens, output_tokens=res.output_tokens,
            duration_ms=t["duration_ms"],
        )
        return {"draft": res.parsed}

    def guardrails(state: State) -> State:
        inp, draft = state["input"], state["draft"]
        snapshot = {"order_id": inp.order.order_id, "intent": draft.intent,
                    "model_confidence": draft.confidence}
        with timed_node(audit, AGENT_NAME, "guardrails", snapshot) as t:
            decision = apply_guardrails(inp, draft, settings)
        audit.log(
            agent_name=AGENT_NAME, node_name="guardrails", input=snapshot,
            output={"needs_human_review": decision.needs_human_review,
                    "review_reasons": decision.review_reasons, "confidence": decision.confidence},
            reasoning="; ".join(decision.review_reasons) or "No guardrail fired.",
            duration_ms=t["duration_ms"],
        )
        return {"decision": decision}

    def dispatch(state: State) -> State:
        inp, decision = state["input"], state["decision"]
        snapshot = {"order_id": inp.order.order_id, "needs_human_review": decision.needs_human_review,
                    "whatsapp_auto_send": settings.whatsapp_auto_send}
        with timed_node(audit, AGENT_NAME, "dispatch", snapshot) as t:
            auto_sent = False
            message_id = None
            if not decision.needs_human_review and settings.whatsapp_auto_send:
                result = mock_whatsapp.send_whatsapp_message(inp.order.phone, decision.draft_reply)
                auto_sent, message_id = True, result.message_id
            output = decision.model_copy(update={"auto_sent": auto_sent})
        audit.log(
            agent_name=AGENT_NAME, node_name="dispatch", input=snapshot,
            output={"auto_sent": auto_sent, "message_id": message_id},
            reasoning="Sent automatically." if auto_sent else "Not sent: left as a draft for a human.",
            duration_ms=t["duration_ms"],
        )
        return {"output": output}

    g = StateGraph(State)
    g.add_node("classify_and_draft", classify_and_draft)
    g.add_node("guardrails", guardrails)
    g.add_node("dispatch", dispatch)
    g.add_edge(START, "classify_and_draft")
    g.add_edge("classify_and_draft", "guardrails")
    g.add_edge("guardrails", "dispatch")
    g.add_edge("dispatch", END)
    return g.compile()


def run(input: OrderConfirmationInput, *, llm: LLMClient, audit: AuditLogger,
        settings: Settings | None = None) -> OrderConfirmationOutput:
    graph = build_graph(llm, audit, settings or get_settings())
    return graph.invoke({"input": input})["output"]
