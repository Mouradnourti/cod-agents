"""v0.3 demo mode: templated research, one-time seeding, products/orders persistence."""
import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.demo import reset_demo_state


def _client(monkeypatch, state_file: str, seed: str | None = None, demo: bool = True):
    monkeypatch.setenv("DEMO_MODE", "true" if demo else "false")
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


def test_demo_research_is_templated_from_query(monkeypatch):
    with _client(monkeypatch, "") as c:
        r = c.post("/agents/research-product", json={"query": "Posture corrector"}).json()["result"]
    text = json.dumps(r).lower()
    assert "projector" not in text and "galaxy" not in text and "lens" not in text
    assert r["reasoning"].startswith("[Demo sample]")
    assert r["sources"], "demo sources expected"
    for s in r["sources"]:
        assert s["title"].startswith("Demo: search 'Posture corrector'")
        assert "Posture%20corrector" in s["url"]
    assert r["sources"][0]["url"] == "https://www.jumia.ma/catalog/?q=Posture%20corrector"


def test_seed_creates_sample_products_and_orders(monkeypatch):
    with _client(monkeypatch, "") as c:
        prods = c.get("/products").json()
        orders = c.get("/orders", params={"limit": 200}).json()
        stats = c.get("/orders/stats").json()
    assert len(prods) == 3 and {p["stage"] for p in prods} >= {"idea", "testing", "scaling"}
    assert orders["total"] == 40  # 12 v0.3 samples + 28 v0.4 scenario orders
    assert {o["status"] for o in orders["items"]} == {"new", "awaiting_reply", "confirmed", "shipped",
                                                      "delivered", "returned", "cancelled", "no_answer"}
    assert all(o["customer_name"].startswith("Sample ") for o in orders["items"])
    assert any(o["phone"] == "0600000001" for o in orders["items"])
    assert stats["total"] == 40 and stats["pending_contact"] == 9
    assert all(o["whatsapp_ready"] for o in orders["items"])


def test_seed_only_once_even_after_deleting_everything(monkeypatch, tmp_path):
    state = str(tmp_path / "s.json")
    with _client(monkeypatch, state) as c:
        assert len(c.get("/products").json()) == 3
        for p in c.get("/products").json():
            c.delete(f"/products/{p['id']}")
        for o in c.get("/orders", params={"limit": 200}).json()["items"]:
            c.delete(f"/orders/{o['id']}")
    data = json.loads(open(state, encoding="utf-8").read())
    assert data["seeded"] is True and data["products"] == [] and data["orders"] == []
    with _client(monkeypatch, state) as c:  # restart: still empty, no reseed
        assert c.get("/products").json() == []
        assert c.get("/orders").json()["total"] == 0


def test_seed_not_repeated_and_state_round_trips(monkeypatch, tmp_path):
    state = str(tmp_path / "s.json")
    with _client(monkeypatch, state) as c:
        o = c.get("/orders", params={"limit": 1}).json()["items"][0]
        c.post(f"/orders/{o['id']}/contact")
        c.post("/products", json={"name": "Mine"})
    with _client(monkeypatch, state) as c:
        assert c.get("/orders").json()["total"] == 40
        assert len(c.get("/products").json()) == 4
        got = c.get(f"/orders/{o['id']}").json()
        assert got["contact_attempts"] >= 1 and got["status"] != "new"


def test_demo_seed_false_starts_empty(monkeypatch):
    with _client(monkeypatch, "", seed="false") as c:
        assert c.get("/products").json() == []
        assert c.get("/orders").json()["total"] == 0


def test_never_seeds_outside_demo_mode(monkeypatch):
    from app import demo
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("DEMO_STATE_FILE", "")  # never read the developer's real state file
    get_settings.cache_clear()
    reset_demo_state()
    demo._ensure_loaded()  # even if the demo wiring is touched, demo_mode off means no seed
    assert not demo._products.products and not demo._orders.orders


def test_old_state_file_without_new_keys_loads_and_seeds(monkeypatch, tmp_path):
    state = tmp_path / "old.json"
    state.write_text(json.dumps({"runs": [], "audit": []}), encoding="utf-8")
    with _client(monkeypatch, str(state)) as c:
        assert c.get("/agents/runs").json()["total"] == 0
        assert c.get("/orders").json()["total"] == 40  # empty state, no flag -> seeded once
    assert json.loads(state.read_text(encoding="utf-8"))["seeded"] is True


def test_state_with_products_but_no_flag_is_not_seeded(monkeypatch, tmp_path):
    state = tmp_path / "s.json"
    with _client(monkeypatch, str(state), seed="false") as c:
        c.post("/products", json={"name": "Keep me"})
    with _client(monkeypatch, str(state)) as c:
        assert [p["name"] for p in c.get("/products").json()] == ["Keep me"]


def test_demo_full_loop_over_http(monkeypatch):
    with _client(monkeypatch, "", seed="false") as c:
        pid = c.post("/products", json={"name": "Lamp"}).json()["id"]
        res = c.post("/orders/import", json={"rows": [
            {"external_id": "X1", "customer_name": "Aya Test", "phone": "0611111111",
             "product_name": "lamp", "total_price": 199, "city": "Rabat"},
            {"external_id": "X2", "customer_name": "Omar Test", "phone": "0622222222",
             "product_name": "lamp", "total_price": 199, "city": "Fes"}]}).json()
        assert res["created"] == 2
        items = {i["external_id"]: i for i in c.get("/orders").json()["items"]}
        assert items["X1"]["product_id"] == pid
        c.post(f"/orders/{items['X1']['id']}/contact")
        ok = c.post(f"/orders/{items['X1']['id']}/reply", json={"customer_message": "wakha, confirmi"}).json()
        assert ok["order"]["status"] == "confirmed"
        c.post(f"/orders/{items['X2']['id']}/contact")
        cancel = c.post(f"/orders/{items['X2']['id']}/reply", json={"customer_message": "annuler"}).json()
        assert cancel["order"]["status"] == "awaiting_reply" and cancel["run"]["status"] == "needs_review"
        c.post(f"/agents/runs/{cancel['run']['run_id']}/review", json={"action": "approve"})
        assert c.get(f"/orders/{items['X2']['id']}").json()["status"] == "cancelled"
        assert c.get(f"/products/{pid}").json()["summary"]["orders"] == 2
        assert c.get(f"/products/{pid}/runs").json()["total"] == 2
