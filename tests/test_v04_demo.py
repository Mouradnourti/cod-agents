"""v0.4 E9: the richer first-run seed and the one-time seed_v04 top-up for already-seeded state files."""
import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.demo import reset_demo_state


def _client(monkeypatch, state_file: str, seed: str | None = None):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DEMO_STATE_FILE", state_file)
    if seed is None:
        monkeypatch.delenv("DEMO_SEED", raising=False)
    else:
        monkeypatch.setenv("DEMO_SEED", seed)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    reset_demo_state()
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    from app.main import create_app
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    get_settings.cache_clear()
    reset_demo_state()


def _all_orders(c):
    return c.get("/orders", params={"limit": 200}).json()["items"]


def test_first_run_seed_shows_profit_risk_followups_and_today(monkeypatch, tmp_path):
    state = tmp_path / "s.json"
    with _client(monkeypatch, str(state)) as c:
        items = _all_orders(c)
        assert len(items) == 40
        # profit: non-trivial numbers and a spread of verdicts
        rep = c.get("/analytics/profit", params={"days": 14}).json()
        by_name = {r["product_name"]: r for r in rep["products"]}
        assert by_name["Sample Neck Massager"]["verdict"] == "scale" and by_name["Sample Neck Massager"]["profit"] > 0
        assert by_name["Sample LED Galaxy Projector"]["verdict"] == "fix"
        assert by_name["Sample LED Galaxy Projector"]["profit"] < 0
        assert rep["totals"]["spend"] > 0 and rep["totals"]["revenue"] > 0 and rep["missing_cost_products"] == []
        assert sum(1 for d in rep["daily"] if d["spend"] > 0) == 14
        # 14 days of spend on 2 platforms
        spend = c.get("/ad-spend", params={"days": 14}).json()
        assert {r["platform"] for r in spend} == {"facebook", "tiktok"} and len(spend) == 3 * 14 * 2
        # risk: one high-risk phone, one blocked phone, one duplicate
        levels = [o["risk"]["level"] for o in items]
        assert levels.count("high") == 1 and levels.count("blocked") == 2  # one phone, 2 orders
        assert sum(1 for o in items if o["duplicate_of"]) == 1
        assert sum(1 for o in items if o["follow_up_due"]) >= 3
        customers = c.get("/customers", params={"risk": "blocked"}).json()
        assert customers["total"] == 1 and customers["items"][0]["name"] == "Sample Blocked Customer"
        # Today has several non-empty sections
        sections = {s["key"]: s for s in c.get("/today").json()["sections"]}
        non_empty = [k for k, s in sections.items() if s["count"] > 0]
        assert len(non_empty) >= 5
        for k in ("to_contact", "follow_ups", "suggest_no_answer", "to_ship", "risky_orders", "product_alerts"):
            assert sections[k]["count"] > 0, k
        # spread over the last 14 days and shipping fields set on shipped-side orders
        assert {o["status"] for o in items} >= {"delivered", "returned", "shipped", "confirmed"}
        assert all(o["courier"] and o["shipped_at"] for o in items if o["status"] in ("delivered", "returned"))
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["seeded"] is True and data["seed_v04"] is True
    assert len(data["ad_spend"]) == 84 and len(data["blocked_phones"]) == 1


def test_state_round_trips_v04_data(monkeypatch, tmp_path):
    state = str(tmp_path / "s.json")
    with _client(monkeypatch, state) as c:
        c.put("/settings/business", json={"shop_name": "Atlas", "cod_fee_percent": 3})
        c.put("/settings/templates/followup/english", json={"body": "Yo {first_name}"})
        key = c.get("/customers").json()["items"][0]["phone_key"]
        c.post(f"/customers/{key}/block", json={"reason": "test"})
    with _client(monkeypatch, state) as c:
        assert c.get("/settings/business").json()["shop_name"] == "Atlas"
        rows = {(r["kind"], r["language"]): r for r in c.get("/settings/templates").json()}
        assert rows[("followup", "english")]["body"] == "Yo {first_name}"
        assert c.get(f"/customers/{key}").json()["customer"]["blocked"] is True
        assert len(_all_orders(c)) == 40 and len(c.get("/ad-spend", params={"days": 14}).json()) == 84


def _make_v03_state(monkeypatch, tmp_path):
    """A state file as v0.3 wrote it: sample products + the first 12 sample orders, no v0.4 data/flag."""
    state = tmp_path / "v03.json"
    with _client(monkeypatch, str(state)) as c:
        assert len(_all_orders(c)) == 40
    data = json.loads(state.read_text(encoding="utf-8"))
    data["orders"] = [o for o in data["orders"] if int(o["external_id"].split("-")[1]) < 2000]
    for k in ("ad_spend", "blocked_phones", "message_templates", "business_settings", "seed_v04"):
        data.pop(k, None)
    assert len(data["orders"]) == 12 and data["seeded"] is True
    state.write_text(json.dumps(data), encoding="utf-8")
    return state


def test_seed_v04_top_up_runs_once_on_a_v03_state_file(monkeypatch, tmp_path):
    state = _make_v03_state(monkeypatch, tmp_path)
    with _client(monkeypatch, str(state)) as c:
        items = _all_orders(c)
        assert len(items) == 40
        assert sum(1 for o in items if o["risk"]["level"] == "blocked") == 2  # one blocked phone
        assert len(c.get("/ad-spend", params={"days": 14}).json()) == 84
        assert c.get("/analytics/profit", params={"days": 14}).json()["totals"]["profit"] != 0
        # the owner then deletes some of the sample orders and adds their own
        for o in items[:5]:
            c.delete(f"/orders/{o['id']}")
        c.post("/orders", json={"external_id": "MINE-1", "customer_name": "Real", "phone": "0611223344",
                                "product_name": "X", "total_price": 10, "city": "Rabat"})
    assert json.loads(state.read_text(encoding="utf-8"))["seed_v04"] is True
    with _client(monkeypatch, str(state)) as c:  # restart: no second top-up
        assert len(_all_orders(c)) == 36
        assert len(c.get("/ad-spend", params={"days": 14}).json()) == 84


def test_top_up_skips_when_sample_products_are_gone(monkeypatch, tmp_path):
    state = tmp_path / "custom.json"
    state.write_text(json.dumps({"runs": [], "audit": [], "seeded": True, "orders": [], "products": [
        {"id": "7b0b5f2e-0000-4000-8000-000000000001", "name": "My Real Product", "currency": "MAD",
         "stage": "scaling", "cost_price": 10}]}), encoding="utf-8")
    with _client(monkeypatch, str(state)) as c:
        assert [p["name"] for p in c.get("/products").json()] == ["My Real Product"]
        assert c.get("/orders").json()["total"] == 0
        assert c.get("/ad-spend").json() == []
    assert json.loads(state.read_text(encoding="utf-8"))["seed_v04"] is True  # flagged: never retried


def test_top_up_respects_demo_seed_false(monkeypatch, tmp_path):
    state = _make_v03_state(monkeypatch, tmp_path)
    with _client(monkeypatch, str(state), seed="false") as c:
        assert c.get("/orders").json()["total"] == 12
        assert c.get("/ad-spend").json() == []
    assert not json.loads(state.read_text(encoding="utf-8")).get("seed_v04")


def test_seed_v04_unit_is_idempotent_per_order():
    from app.db.extra_stores import InMemoryAdSpendStore, InMemoryBlocklistStore
    from app.db.order_store import InMemoryOrderStore
    from app.db.product_store import InMemoryProductStore
    from app.demo_seed import PRODUCT_NAMES, seed_v04

    products = InMemoryProductStore()
    prods = {n: products.create(name=n, currency="MAD", cost_price=10.0, selling_price=100.0)
             for n in PRODUCT_NAMES}
    orders, spend, block = InMemoryOrderStore(), InMemoryAdSpendStore(), InMemoryBlocklistStore()
    assert seed_v04(prods, orders, spend, block) == 28
    assert seed_v04(prods, orders, spend, block) == 0
    assert len(orders.orders) == 28 and len(spend.rows) == 84 and len(block.all()) == 1
