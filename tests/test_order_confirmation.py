import json

import pytest

from app.agents.order_confirmation import OrderConfirmationInput, run
from app.agents.order_confirmation import agent as agent_module
from app.agents.order_confirmation.schemas import OrderReplyDraft, PendingOrder
from app.core.config import Settings
from app.core.schemas import Price
from app.integrations.mock_whatsapp import MockSendResult
from app.llm.fake import FakeLLM

PHONE = "+212612345678"

ORDER = PendingOrder(
    order_id="ORD-1", customer_name="Salma", phone=PHONE, product_name="Projector",
    quantity=1, total_price=Price(amount=199, currency="MAD"), delivery_city="Casablanca",
)
INPUT = OrderConfirmationInput(customer_message="wakha", order=ORDER)


def draft(**kw) -> OrderReplyDraft:
    base = dict(intent="confirm", confidence=0.95, detected_language="Darija", draft_reply="Mrhba!",
                reasoning="r", model_requests_review=False, review_note=None)
    base.update(kw)
    return OrderReplyDraft(**base)


def go(d, audit, **settings):
    llm = FakeLLM(responses={OrderReplyDraft: d})
    return run(INPUT, llm=llm, audit=audit, settings=Settings(**settings))


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def fake_send(phone, text):
        calls.append((phone, text))
        return MockSendResult(message_id="m1")

    monkeypatch.setattr(agent_module.mock_whatsapp, "send_whatsapp_message", fake_send)
    return calls


def test_clean_confirm_needs_no_review(audit):
    out = go(draft(), audit)
    assert not out.needs_human_review and out.review_reasons == []
    assert out.order_id == "ORD-1"


@pytest.mark.parametrize("d,settings,fragment", [
    (draft(confidence=0.5), {}, "Low confidence"),
    (draft(intent="unclear"), {}, "unclear"),
    (draft(intent="cancel"), {}, "cancel"),
    (draft(model_requests_review=True, review_note="angry customer"), {}, "angry customer"),
    (draft(draft_reply=""), {}, "empty"),
    (draft(draft_reply="   "), {}, "empty"),
    (draft(draft_reply="x" * 601), {}, "too long"),
])
def test_each_guardrail_fires_alone(audit, d, settings, fragment):
    out = go(d, audit, **settings)
    assert out.needs_human_review
    assert len(out.review_reasons) == 1
    assert fragment in out.review_reasons[0]


def test_cancel_auto_handled_when_enabled(audit):
    out = go(draft(intent="cancel"), audit, order_auto_handle_cancel=True)
    assert not out.needs_human_review


def test_reply_of_600_chars_is_ok(audit):
    assert not go(draft(draft_reply="x" * 600), audit).needs_human_review


def test_multiple_reasons_accumulate(audit):
    out = go(draft(intent="unclear", confidence=0.1, model_requests_review=True), audit)
    assert len(out.review_reasons) == 3


@pytest.mark.parametrize("raw,expected", [(1.7, 1.0), (-0.4, 0.0), (0.9, 0.9)])
def test_confidence_clamped(audit, raw, expected):
    assert go(draft(confidence=raw), audit).confidence == expected


def test_no_send_by_default(audit, sent):
    out = go(draft(), audit)
    assert sent == [] and out.auto_sent is False


def test_sends_exactly_once_when_enabled_and_clean(audit, sent):
    out = go(draft(), audit, whatsapp_auto_send=True)
    assert sent == [(PHONE, "Mrhba!")]
    assert out.auto_sent is True


def test_never_sends_when_review_needed(audit, sent):
    out = go(draft(confidence=0.2), audit, whatsapp_auto_send=True)
    assert sent == [] and out.auto_sent is False and out.needs_human_review


def test_three_audit_rows_and_no_phone(audit, sent):
    go(draft(), audit, whatsapp_auto_send=True)
    assert [e["node_name"] for e in audit.entries] == ["classify_and_draft", "guardrails", "dispatch"]
    assert all(e["status"] == "success" and e["agent_name"] == "order_confirmation"
               for e in audit.entries)
    blob = json.dumps(audit.entries, default=str)
    assert PHONE not in blob and "612345678" not in blob
    assert "ORD-1" in blob


def test_phone_not_sent_to_llm(audit):
    llm = FakeLLM(responses={OrderReplyDraft: draft()})
    run(INPUT, llm=llm, audit=audit, settings=Settings())
    assert "612345678" not in llm.calls[0]["user"]


def test_prompt_wraps_untrusted_text(audit):
    llm = FakeLLM(responses={OrderReplyDraft: draft()})
    run(INPUT, llm=llm, audit=audit, settings=Settings())
    user = llm.calls[0]["user"]
    assert "<customer_message>\nwakha\n</customer_message>" in user
    assert "<conversation_history>" in user
