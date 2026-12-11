"""v0.3 pure units: phone normalisation, message templates, rate math."""
import pytest

from app.api.catalog_views import rates
from app.db.order_store import OrderRecord
from app.integrations.message_templates import LANGUAGES, render_confirmation
from app.integrations.phones import mask_phone_display, normalize_phone


@pytest.mark.parametrize("raw,expected", [
    ("+212612345678", "212612345678"),
    ("+212 612-345-678", "212612345678"),
    ("00212612345678", "212612345678"),
    ("0612345678", "212612345678"),
    ("06 12 34 56 78", "212612345678"),
    ("(06) 12.34.56.78", "212612345678"),
    ("212612345678", "212612345678"),
    ("+254 712 345 678", "254712345678"),
    ("0612", None),                    # too short
    ("+1234567890123456", None),       # too long (16 digits)
    ("abc", None),
    ("06123x5678", None),
    ("", None),
])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw, "212") == expected


def test_normalize_phone_uses_given_country_code():
    assert normalize_phone("0712345678", "254") == "254712345678"


def test_mask_phone_display():
    assert mask_phone_display("+212 612 341234") == "••••1234"
    assert mask_phone_display("") == "••••"


def _order(**kw):
    base = dict(id="00000000-0000-0000-0000-000000000001", external_id="A1", product_name="Galaxy Lamp",
                customer_name="Salma Alaoui", phone="0612345678", quantity=2, total_price=398.0,
                currency="MAD", city="Rabat")
    base.update(kw)
    return OrderRecord(**base)


@pytest.mark.parametrize("language", LANGUAGES)
def test_templates_contain_order_facts(language):
    text = render_confirmation(_order(), language, shop_name="Atlas Shop")
    assert "Salma" in text and "Alaoui" not in text
    assert "Galaxy Lamp" in text and "398" in text and "MAD" in text and "Rabat" in text
    assert "Atlas Shop" in text and "2" in text


def test_unknown_language_falls_back_to_english():
    assert render_confirmation(_order(), "klingon", "S") == render_confirmation(_order(), "english", "S")
    assert render_confirmation(_order(), None, "S") == render_confirmation(_order(), "english", "S")


def test_template_formats_decimal_total():
    assert "398.50" in render_confirmation(_order(total_price=398.5), "english", "S")


def test_rates_math():
    assert rates({}) == (None, None)
    conf, deliv = rates({"confirmed": 1, "shipped": 1, "delivered": 2, "returned": 1,
                         "cancelled": 1, "no_answer": 1, "new": 5, "awaiting_reply": 3})
    assert conf == pytest.approx(5 / 7) and deliv == pytest.approx(2 / 3)
    assert rates({"cancelled": 2}) == (0.0, None)
