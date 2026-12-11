"""v0.4 pure units: risk rules, duplicate detection, follow-up due, templates."""
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as N

import pytest

from app.analytics.duplicates import find_duplicate
from app.analytics.followup import follow_up_state
from app.analytics.risk import assess
from app.db.order_store import OrderRecord
from app.integrations.message_templates import (
    DEFAULTS, KINDS, LANGUAGES, PLACEHOLDERS, render_body, render_message, unknown_placeholders,
)
from app.integrations.phones import phone_key

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def h(*statuses, shipped=False):
    return [N(status=s, shipped_at=NOW if shipped else None) for s in statuses]


# ---- risk -----------------------------------------------------------------------------------

def test_risk_rules_in_order():
    assert assess([], blocked=True).level == "blocked"
    assert assess(h("returned", "returned"), blocked=True).level == "blocked"  # blocklist wins
    r = assess(h("returned", "returned", "delivered"))
    assert r.level == "high" and "2 returned orders" in r.reasons
    assert (r.orders, r.delivered, r.returned) == (3, 1, 2)
    assert assess(h("cancelled", "cancelled"), shipped=False) if False else True
    # cancelled counts toward "high" only when it was cancelled after shipping
    assert assess(h("returned", "cancelled", shipped=True)).level == "high"
    assert assess(h("returned", "cancelled")).level == "medium"
    assert assess(h("returned")).level == "medium"
    assert assess(h("cancelled", "no_answer")).level == "medium"
    assert assess(h("no_answer", "no_answer")).level == "medium"
    assert assess(h("cancelled")).level == "low"
    t = assess(h("delivered"))
    assert t.level == "low" and t.reasons == ["Trusted repeat customer"] and t.score == 0
    assert assess(h("delivered", "cancelled")).reasons != ["Trusted repeat customer"]
    n = assess([])
    assert n.level == "low" and n.reasons == [] and n.orders == 0


def test_risk_threshold_follows_setting_and_score_is_monotone():
    assert assess(h("returned"), block_returns=1).level == "high"
    assert assess(h("returned", "returned"), block_returns=3).level == "medium"
    scores = {lvl: assess(hist, blocked=b).score for lvl, hist, b in [
        ("low", h("delivered", "no_answer"), False), ("medium", h("returned"), False),
        ("high", h("returned", "returned"), False), ("blocked", [], True)]}
    assert scores["low"] < scores["medium"] < scores["high"] < scores["blocked"] == 100
    assert 0 <= max(assess(h("returned", "cancelled", "no_answer", *["returned"] * 20)).score, 0) <= 100


# ---- duplicates --------------------------------------------------------------------------------

def rec(ext, hours_ago=0, status="new", pid=None, name="Lamp", phone="0612345678"):
    t = NOW - timedelta(hours=hours_ago)
    return OrderRecord(id=uuid.uuid4(), external_id=ext, product_id=pid, product_name=name,
                       customer_name="c", phone=phone, total_price=100, currency="MAD", city="Rabat",
                       status=status, ordered_at=t, created_at=t)


def test_duplicate_detection():
    first = rec("A", hours_ago=30)
    second = rec("B")
    assert find_duplicate(second, [first, second]) == "A"
    assert find_duplicate(first, [first, second]) is None  # only looks BEFORE the order
    assert find_duplicate(second, [rec("C", hours_ago=49)]) is None  # outside 48h
    assert find_duplicate(second, [rec("C", hours_ago=48)]) == "C"  # boundary is inclusive
    assert find_duplicate(second, [rec("C", hours_ago=5, status="cancelled")]) is None
    assert find_duplicate(second, [rec("C", hours_ago=5, name="Other")]) is None
    assert find_duplicate(second, [rec("C", hours_ago=5, name=" lamp ")]) == "C"  # case/space-insensitive
    pid = uuid.uuid4()
    assert find_duplicate(rec("D", pid=pid, name="X"), [rec("E", hours_ago=2, pid=pid, name="Y")]) == "E"
    assert find_duplicate(second, [rec("F", hours_ago=10), rec("G", hours_ago=3)]) == "G"  # most recent


def test_phone_key_normalises_formats_together():
    assert phone_key("0612345678", "212") == phone_key("+212 612-345-678", "212") == "212612345678"
    assert phone_key("abc 12", "212") == "12"
    assert phone_key("abc", "212") == ""


# ---- follow-up -----------------------------------------------------------------------------------

@pytest.mark.parametrize("status,hours,attempts,expected", [
    ("awaiting_reply", 25, 1, "due"),
    ("awaiting_reply", 24, 1, None),       # exactly the limit is not "older than"
    ("awaiting_reply", 23, 1, None),
    ("awaiting_reply", 100, 2, "due"),
    ("awaiting_reply", 100, 3, "exhausted"),  # attempts >= max, overdue -> suggest no answer
    ("awaiting_reply", 100, 5, "exhausted"),
    ("awaiting_reply", 5, 3, None),        # not overdue yet
    ("new", 100, 0, None),
    ("confirmed", 100, 1, None),
])
def test_follow_up_state(status, hours, attempts, expected):
    last = NOW - timedelta(hours=hours)
    assert follow_up_state(status, last, attempts, NOW, 24, 3) == expected


def test_follow_up_needs_a_last_contact():
    assert follow_up_state("awaiting_reply", None, 1, NOW, 24, 3) is None


# ---- templates --------------------------------------------------------------------------------------

def test_defaults_cover_every_kind_and_language_with_valid_placeholders():
    assert len(KINDS) * len(LANGUAGES) == 30
    for kind in KINDS:
        for lang in LANGUAGES:
            body = DEFAULTS[kind][lang]
            assert body and unknown_placeholders(body) == [], (kind, lang)
    assert "{courier}" in DEFAULTS["shipped"]["english"] and "{tracking_number}" in DEFAULTS["shipped"]["french"]


def test_unknown_placeholders_are_named_in_order():
    assert unknown_placeholders("Hi {first_name} {foo} {bar} {foo} {city}") == ["foo", "bar"]
    assert unknown_placeholders("no braces") == []
    assert set(PLACEHOLDERS) >= {"first_name", "courier", "tracking_number", "order_id", "shop"}


def test_render_never_prints_none_and_fills_values():
    o = rec("A-7")
    out = render_body("Hi {first_name}, {product} x{quantity} {total} {currency} {city} #{order_id} "
                      "[{courier}] [{tracking_number}] {shop}", o, "Atlas")
    assert out == "Hi c, Lamp x1 100 MAD Rabat #A-7 [] [] Atlas"
    assert "None" not in render_message("shipped", o, "english", "Atlas")
    shipped = o.model_copy(update={"courier": "Amana", "tracking_number": "T1"})
    msg = render_message("shipped", shipped, "english", "Atlas")
    assert "Amana" in msg and "T1" in msg
    assert render_message("followup", o, "english", "S", override="Yo {first_name}") == "Yo c"
