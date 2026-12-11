"""v0.3 products + orders API, run linking, reply automation (memory stores, no DB)."""
import uuid
from urllib.parse import parse_qs, urlparse

from app.agents.order_confirmation.schemas import OrderReplyDraft
from tests.orch_helpers import AD_BODY, ORDER_BODY, full_fake_llm, order_draft

CANCEL_LLM = lambda: full_fake_llm({OrderReplyDraft: order_draft(intent="cancel", confidence=0.95)})  # noqa: E731
RESEARCH = {"query": "LED lamp"}


def order_body(ext="A-1", **kw):
    base = dict(external_id=ext, customer_name="Salma Alaoui", phone="0612345678",
                product_name="Galaxy Lamp", quantity=2, total_price=398, city="Rabat")
    base.update(kw)
    return base


def mk_order(client, ext="A-1", **kw):
    r = client.post("/orders", json=order_body(ext, **kw))
    assert r.status_code == 201, r.text
    return r.json()


# ---- products -------------------------------------------------------------------------------

def test_products_crud_and_ordering(api):
    client, _, _ = api()
    a = client.post("/products", json={"name": "A", "stage": "scaling", "selling_price": 200,
                                       "cost_price": 50}).json()
    b = client.post("/products", json={"name": "B"}).json()
    assert b["stage"] == "idea" and b["currency"] == "MAD" and b["target_markets"] == []
    assert a["margin"] == 150 and a["margin_multiple"] == 4.0
    assert b["margin"] is None and b["margin_multiple"] is None
    assert [p["name"] for p in client.get("/products").json()] == ["B", "A"]  # idea before scaling
    up = client.patch(f"/products/{b['id']}", json={"stage": "killed", "position": 3, "niche": "x"}).json()
    assert up["stage"] == "killed" and up["position"] == 3 and up["niche"] == "x"
    assert [p["name"] for p in client.get("/products").json()] == ["A", "B"]
    assert client.get(f"/products/{a['id']}").json()["name"] == "A"
    assert client.patch(f"/products/{a['id']}", json={"stage": "bogus"}).status_code == 422
    assert client.patch(f"/products/{a['id']}", json={"name": None}).status_code == 422
    assert client.post("/products", json={}).status_code == 422
    assert client.get(f"/products/{uuid.uuid4()}").status_code == 404
    assert client.delete(f"/products/{a['id']}").status_code == 204
    assert client.get(f"/products/{a['id']}").status_code == 404
    assert client.delete(f"/products/{a['id']}").status_code == 404


def test_product_summary_numbers(api):
    client, _, _ = api()
    p = client.post("/products", json={"name": "Galaxy Lamp"}).json()
    pid = p["id"]
    assert client.post("/agents/research-product", params={"product_id": pid}, json=RESEARCH).status_code == 200
    client.post("/agents/generate-ad-copy", params={"product_id": pid}, json=AD_BODY)
    client.post("/agents/generate-ad-copy", json=AD_BODY)  # unlinked: not counted
    for i, st in enumerate(["confirmed", "delivered", "delivered", "returned", "cancelled", "new"]):
        mk_order(client, f"S-{i}", status=st, product_id=pid, total_price=100)
    s = client.get(f"/products/{pid}").json()["summary"]
    assert s["research_runs"] == 1 and s["latest_score"] == 80 and s["latest_recommendation"]
    assert s["ad_copy_runs"] == 1
    assert s["orders"] == 6 and s["confirmed_orders"] == 4 and s["delivered_orders"] == 2
    assert s["delivered_revenue"] == 200.0
    assert s["confirmation_rate"] == 0.8 and s["delivery_rate"] == 2 / 3
    empty = client.post("/products", json={"name": "Z"}).json()["summary"]
    assert empty["orders"] == 0 and empty["confirmation_rate"] is None and empty["latest_score"] is None


def test_delete_product_keeps_orders(api):
    client, _, _ = api()
    pid = client.post("/products", json={"name": "Galaxy Lamp"}).json()["id"]
    o = mk_order(client, product_id=pid)
    assert o["product_id"] == pid
    client.delete(f"/products/{pid}")
    got = client.get(f"/orders/{o['id']}").json()
    assert got["product_id"] is None and got["product_name"] == "Galaxy Lamp"


# ---- run linking (C4) -------------------------------------------------------------------------

def test_run_linking_and_filters(api):
    client, _, _ = api()
    pid = client.post("/products", json={"name": "P"}).json()["id"]
    r = client.post("/agents/research-product", params={"product_id": pid}, json=RESEARCH).json()
    client.post("/agents/generate-ad-copy", json=AD_BODY)
    assert client.get(f"/agents/runs/{r['run_id']}").json()["product_id"] == pid
    page = client.get("/agents/runs", params={"product_id": pid}).json()
    assert page["total"] == 1 and page["items"][0]["product_id"] == pid
    assert client.get("/agents/runs").json()["total"] == 2
    pr = client.get(f"/products/{pid}/runs").json()
    assert pr["total"] == 1 and pr["items"][0]["run_id"] == r["run_id"]
    assert client.get("/agents/runs", params={"order_id": str(uuid.uuid4())}).json()["total"] == 0


def test_unknown_product_or_order_id_is_404_before_running(api):
    client, h, _ = api()
    bad = str(uuid.uuid4())
    for path, body in [("research-product", RESEARCH), ("generate-ad-copy", AD_BODY),
                       ("handle-message", ORDER_BODY), ("analyze-campaign", {"source": "mock"})]:
        assert client.post(f"/agents/{path}", params={"product_id": bad}, json=body).status_code == 404
    assert client.post("/agents/handle-message", params={"order_id": bad}, json=ORDER_BODY).status_code == 404
    assert h.store.runs == {}  # nothing ran


def test_handle_message_links_order(api):
    client, _, _ = api()
    o = mk_order(client)
    r = client.post("/agents/handle-message", params={"order_id": o["id"]}, json=ORDER_BODY).json()
    assert client.get(f"/agents/runs/{r['run_id']}").json()["order_id"] == o["id"]
    assert client.get("/agents/runs", params={"order_id": o["id"]}).json()["total"] == 1


# ---- orders CRUD + import ---------------------------------------------------------------------

def test_orders_create_list_filter_patch_delete(api):
    client, _, _ = api()
    o = mk_order(client)
    assert o["status"] == "new" and o["currency"] == "MAD" and o["phone_masked"] == "••••5678"
    assert o["whatsapp_ready"] is True and o["conversation"] == [] and o["contact_attempts"] == 0
    assert client.post("/orders", json=order_body("A-1")).status_code == 409
    mk_order(client, "A-2", customer_name="Omar", city="Fes", phone="0700000001", status="confirmed")
    mk_order(client, "A-3", phone="12", city="Agadir")
    page = client.get("/orders").json()
    assert page["total"] == 3 and page["limit"] == 50 and page["offset"] == 0
    assert [i["external_id"] for i in page["items"]] == ["A-3", "A-2", "A-1"]  # newest first
    assert next(i for i in page["items"] if i["external_id"] == "A-3")["whatsapp_ready"] is False
    assert client.get("/orders", params={"status": "confirmed"}).json()["total"] == 1
    assert client.get("/orders", params={"status": "bogus"}).status_code == 422
    assert client.get("/orders", params={"q": "omar"}).json()["total"] == 1
    assert client.get("/orders", params={"q": "FES"}).json()["total"] == 1
    assert client.get("/orders", params={"q": "a-2"}).json()["total"] == 1
    assert client.get("/orders", params={"q": "0700 000 001"}).json()["total"] == 1
    assert client.get("/orders", params={"limit": 1, "offset": 1}).json()["items"][0]["external_id"] == "A-2"
    up = client.patch(f"/orders/{o['id']}", json={"status": "shipped", "notes": "n", "city": "Sale"}).json()
    assert up["status"] == "shipped" and up["notes"] == "n" and up["city"] == "Sale"
    assert client.patch(f"/orders/{o['id']}", json={"status": "bogus"}).status_code == 422
    assert client.patch(f"/orders/{o['id']}", json={"city": None}).status_code == 422
    assert client.patch(f"/orders/{o['id']}", json={"product_id": str(uuid.uuid4())}).status_code == 404
    assert client.delete(f"/orders/{o['id']}").status_code == 204
    assert client.get(f"/orders/{o['id']}").status_code == 404


def test_import_create_update_skip_errors_and_product_match(api):
    client, _, _ = api()
    pid = client.post("/products", json={"name": "Galaxy Lamp"}).json()["id"]
    rows = [
        order_body("I-1", product_name="  galaxy LAMP "),                    # matches product
        order_body("I-2", product_name="Other thing", status="confirmed", currency="KES"),
        {**order_body("I-3"), "total_price": ""},                               # missing price
        {**order_body("I-4"), "status": "weird"},                               # bad status
        {"customer_name": "No id"},                                             # many missing
        order_body("I-5", quantity="3", total_price="199.5", address=" "),     # csv-style strings
    ]
    res = client.post("/orders/import", json={"rows": rows}).json()
    assert (res["created"], res["updated"], res["skipped"]) == (3, 0, 0)
    assert [e["row"] for e in res["errors"]] == [3, 4, 5]
    assert res["errors"][0]["external_id"] == "I-3" and "total_price" in res["errors"][0]["message"]
    assert res["errors"][2]["external_id"] is None
    items = {i["external_id"]: i for i in client.get("/orders").json()["items"]}
    assert items["I-1"]["product_id"] == pid and items["I-2"]["product_id"] is None
    assert items["I-2"]["status"] == "confirmed" and items["I-2"]["currency"] == "KES"
    assert items["I-5"]["quantity"] == 3 and items["I-5"]["total_price"] == 199.5
    assert items["I-5"]["address"] is None and items["I-1"]["currency"] == "MAD"
    # re-import: upsert by external_id, status only changes when provided
    again = [order_body("I-1", city="Sale"), order_body("I-6")]
    res2 = client.post("/orders/import", json={"rows": again}).json()
    assert (res2["created"], res2["updated"]) == (1, 1)
    i1 = client.get(f"/orders/{items['I-1']['id']}").json()
    assert i1["city"] == "Sale" and i1["status"] == "new"
    res3 = client.post("/orders/import", json={"rows": [order_body("I-1", city="Fes")],
                                               "update_existing": False}).json()
    assert (res3["created"], res3["updated"], res3["skipped"]) == (0, 0, 1)
    assert client.get(f"/orders/{items['I-1']['id']}").json()["city"] == "Sale"
    assert client.post("/orders/import", json={"rows": [{}] * 2001}).status_code == 422


# ---- contact -----------------------------------------------------------------------------------

def test_contact_builds_link_and_records_attempt(api):
    client, _, _ = api()
    o = mk_order(client, language="french")
    r = client.post(f"/orders/{o['id']}/contact")
    assert r.status_code == 200
    body = r.json()
    assert body["language"] == "french"
    assert body["whatsapp_url"].startswith("https://wa.me/212612345678?text=")
    q = parse_qs(urlparse(body["whatsapp_url"]).query)
    assert q["text"][0] == body["message"] and "Galaxy Lamp" in body["message"] and "Salma" in body["message"]
    got = client.get(f"/orders/{o['id']}").json()
    assert got["status"] == "awaiting_reply" and got["contact_attempts"] == 1
    assert got["last_contact_at"] is not None
    assert got["conversation"][0]["role"] == "agent" and got["conversation"][0]["text"] == body["message"]
    # second contact: stays awaiting_reply, attempts grow; default language when order has none
    o2 = mk_order(client, "A-2", status="confirmed")
    b2 = client.post(f"/orders/{o2['id']}/contact").json()
    assert b2["language"] == "darija_latin"
    got2 = client.get(f"/orders/{o2['id']}").json()
    assert got2["status"] == "confirmed" and got2["contact_attempts"] == 1
    client.post(f"/orders/{o['id']}/contact")
    assert client.get(f"/orders/{o['id']}").json()["contact_attempts"] == 2


def test_contact_rejects_unusable_phone(api):
    client, _, _ = api()
    o = mk_order(client, phone="12")
    r = client.post(f"/orders/{o['id']}/contact")
    assert r.status_code == 422 and "WhatsApp" in r.json()["detail"]
    assert client.get(f"/orders/{o['id']}").json()["contact_attempts"] == 0
    assert client.post(f"/orders/{uuid.uuid4()}/contact").status_code == 404


# ---- reply automation ------------------------------------------------------------------------

def test_reply_confirm_auto_confirms(api):
    client, h, _ = api()
    pid = client.post("/products", json={"name": "Galaxy Lamp"}).json()["id"]
    o = mk_order(client, product_id=pid)
    client.post(f"/orders/{o['id']}/contact")
    r = client.post(f"/orders/{o['id']}/reply", json={"customer_message": "wakha, confirmi"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["order"]["status"] == "confirmed"
    assert body["run"]["status"] == "succeeded" and body["run"]["result"]["intent"] == "confirm"
    assert body["order"]["last_run_id"] == body["run"]["run_id"]
    assert [t["role"] for t in body["order"]["conversation"]] == ["agent", "customer"]
    rec = h.store.get(uuid.UUID(body["run"]["run_id"]))
    assert str(rec.order_id) == o["id"] and str(rec.product_id) == pid
    sent = rec.input["order"]
    assert sent["order_id"] == "A-1" and rec.input["conversation_history"][0]["role"] == "agent"
    assert client.post(f"/orders/{o['id']}/reply", json={"customer_message": ""}).status_code == 422


def test_reply_history_is_capped_to_last_10_turns(api):
    client, h, _ = api()
    o = mk_order(client)
    for i in range(12):
        client.post(f"/orders/{o['id']}/contact")
    r = client.post(f"/orders/{o['id']}/reply", json={"customer_message": "ok"}).json()
    rec = h.store.get(uuid.UUID(r["run"]["run_id"]))
    assert len(rec.input["conversation_history"]) == 10


def test_reply_cancel_needs_review_then_approve_cancels(api):
    client, h, _ = api(CANCEL_LLM())
    o = mk_order(client)
    client.post(f"/orders/{o['id']}/contact")
    body = client.post(f"/orders/{o['id']}/reply", json={"customer_message": "annuler"}).json()
    assert body["run"]["status"] == "needs_review"
    assert body["order"]["status"] == "awaiting_reply"  # unchanged until a human approves
    rid = body["run"]["run_id"]
    rev = client.post(f"/agents/runs/{rid}/review", json={"action": "approve"})
    assert rev.status_code == 200
    got = client.get(f"/orders/{o['id']}").json()
    assert got["status"] == "cancelled"
    assert got["conversation"][-1]["role"] == "agent" and got["conversation"][-1]["text"] == "Mrhba!"


def test_reply_cancel_reject_changes_nothing(api):
    client, _, _ = api(CANCEL_LLM())
    o = mk_order(client)
    client.post(f"/orders/{o['id']}/contact")
    rid = client.post(f"/orders/{o['id']}/reply", json={"customer_message": "annuler"}).json()["run"]["run_id"]
    before = client.get(f"/orders/{o['id']}").json()
    client.post(f"/agents/runs/{rid}/review", json={"action": "reject"})
    after = client.get(f"/orders/{o['id']}").json()
    assert after["status"] == "awaiting_reply" and after["conversation"] == before["conversation"]


def test_reply_does_not_move_shipped_orders(api):
    client, _, _ = api()
    o = mk_order(client, status="shipped")
    body = client.post(f"/orders/{o['id']}/reply", json={"customer_message": "wakha"}).json()
    assert body["order"]["status"] == "shipped"


def test_reply_question_stays_awaiting_reply(api):
    llm = full_fake_llm({OrderReplyDraft: order_draft(intent="question", confidence=0.9)})
    client, _, _ = api(llm)
    o = mk_order(client)
    client.post(f"/orders/{o['id']}/contact")
    body = client.post(f"/orders/{o['id']}/reply", json={"customer_message": "when?"}).json()
    assert body["order"]["status"] == "awaiting_reply"


# ---- stats ------------------------------------------------------------------------------------

def test_order_stats_math(api):
    client, _, _ = api()
    spec = {"new": 2, "awaiting_reply": 1, "confirmed": 1, "shipped": 1, "delivered": 2, "returned": 1,
            "cancelled": 1, "no_answer": 1}
    n = 0
    for st, count in spec.items():
        for _ in range(count):
            n += 1
            mk_order(client, f"T-{n}", status=st, total_price=100.5)
    s = client.get("/orders/stats").json()
    assert s["days"] == 30 and s["total"] == 10 and s["currency"] == "MAD"
    assert s["by_status"]["new"] == 2 and s["by_status"]["delivered"] == 2
    assert s["pending_contact"] == 2 and s["awaiting_reply"] == 1
    assert s["confirmation_rate"] == 5 / 7 and s["delivery_rate"] == 2 / 3
    assert s["delivered_revenue"] == 201.0
    assert client.get("/orders/stats", params={"days": 0}).status_code == 422


def test_order_stats_empty_has_null_rates(api):
    client, _, _ = api()
    s = client.get("/orders/stats").json()
    assert s["total"] == 0 and s["confirmation_rate"] is None and s["delivery_rate"] is None
    assert s["delivered_revenue"] == 0


def test_stats_window_excludes_old_orders(api):
    from datetime import datetime, timedelta, timezone
    client, h, _ = api()
    mk_order(client, "NEW-1")
    h.orders.create(external_id="OLD-1", product_name="x", customer_name="c", phone="0612345678",
                    total_price=1, currency="MAD", city="r",
                    created_at=datetime.now(timezone.utc) - timedelta(days=40))
    assert client.get("/orders/stats", params={"days": 30}).json()["total"] == 1
    assert client.get("/orders/stats", params={"days": 90}).json()["total"] == 2


def test_phone_never_in_logs(api, caplog):
    import logging
    caplog.set_level(logging.INFO)
    client, _, _ = api()
    o = mk_order(client, phone="0698765432")
    client.post(f"/orders/{o['id']}/contact")
    client.post(f"/orders/{o['id']}/reply", json={"customer_message": "wakha"})
    blob = " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert "0698765432" not in blob and "698765432" not in blob
