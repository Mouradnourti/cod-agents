"""A4: the reply must not state an amount different from the order total."""
import pytest

from app.agents.order_confirmation.agent import apply_guardrails, find_price_mismatch
from app.core.config import Settings
from tests.test_order_confirmation import INPUT, draft


def fires(reply: str, total: float = 199, currency: str = "MAD") -> bool:
    return find_price_mismatch(reply, total, currency) is not None


@pytest.mark.parametrize("reply", [
    "Total: 199 MAD, pay on delivery.",
    "199 DH à la livraison",
    "Ghadi tkhelles 199,00 DH",       # decimal comma
    "199.00 dhs",
    "MAD 199",
    "199 درهم",
    "١٩٩ درهم",                       # Arabic-Indic digits
    "€199",
])
def test_matching_amounts_do_not_fire(reply):
    assert not fires(reply)


@pytest.mark.parametrize("reply", [
    "Total: 250 MAD",
    "Only 99 DH!",
    "250 درهم",
    "$ 20",
    "198,50 DH",
])
def test_wrong_amounts_fire(reply):
    assert fires(reply)


@pytest.mark.parametrize("reply", [
    "2 pièces pour la commande ORD-12345 le 12/05",
    "Livraison sous 3 jours, 1 projecteur",
    "Mrhba!",
])
def test_plain_numbers_never_fire(reply):
    assert not fires(reply)


def test_thousand_separators():
    assert not fires("1 999 DH", total=1999)
    assert not fires("1,999 MAD", total=1999)
    assert not fires("1.999,00 MAD", total=1999)
    assert not fires("2 199 MAD")  # could be "2 pieces, 199 MAD"
    assert fires("2 500 MAD", total=1999)


def test_order_own_currency_and_word_boundary():
    assert fires("150 CHF", total=199, currency="CHF")
    assert not fires("199 CHF", total=199, currency="CHF")
    assert not fires("5 dhabi")  # 'dh' inside a word is not a currency


def test_guardrail_integration(audit):
    ok = apply_guardrails(INPUT, draft(draft_reply="Total 199 MAD, tkhelles mnin ytwesslek"), Settings())
    assert not ok.needs_human_review
    bad = apply_guardrails(INPUT, draft(draft_reply="Total 250 MAD"), Settings())
    assert bad.needs_human_review
    assert bad.review_reasons == [
        "Reply mentions an amount (250) that differs from the order total (199)."]
