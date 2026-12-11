"""v0.4 API: shipping/bulk, risk + duplicates + follow-ups on orders, templates, contact kinds,
ad spend, profit, customers, Today, search."""
import uuid
from datetime import datetime, timedelta, timezone

from tests.test_v03_api import CANCEL_LLM, mk_order

NOW = datetime.now(timezone.utc)


def seed_order(h, ext, *, hours_ago=0, phone="0612345678", status="new", name="Salma Alaoui",
               product="Galaxy Lamp", product_id=None, **kw):
    t = NOW - timedelta(hours=hours_ago)
    kw.setdefault("ordered_at", t)
    kw.setdefault("created_at", t)
    return h.orders.create(external_id=ext, customer_name=name, phone=phone, product_name=product,
                           product_id=product_id, quantity=1, total_price=200, currency="MAD", city="Rabat",
                           status=status, **kw)


def today_str(days_ago=0):
    return (NOW - timedelta(days=days_ago)).date().isoformat()


# ---- E2: shipping fields, product costs, bulk ----------------------------------------------------

def test_patch_shipping_fields_and_status_timestamps(api):
    c, _, _ = api()
    o = mk_order(c)
    assert o["courier"] is None and o["shipped_at"] is None and o["shipping_cost"] is None
    r = c.patch(f"/orders/{o['id']}", json={"courier": "Amana", "tracking_number": "T-1",
                                            "shipping_cost": 31.5, "status": "shipped"}).json()
    assert (r["courier"], r["tracking_number"], r["shipping_cost"]) == ("Amana", "T-1", 31.5)
    assert r["shipped_at"] and r["delivered_at"] is None
    first = r["shipped_at"]
    r = c.patch(f"/orders/{o['id']}", json={"status": "delivered"}).json()
    assert r["delivered_at"] and r["shipped_at"] == first
    r = c.patch(f"/orders/{o['id']}", json={"status": "returned", "returned_at": "2026-01-02T03:04:05Z"}).json()
    assert r["returned_at"].startswith("2026-01-02")  # an explicit value wins
    r = c.patch(f"/orders/{o['id']}", json={"shipping_cost": None}).json()
    assert r["shipping_cost"] is None  # back to the default
    assert c.patch(f"/orders/{o['id']}", json={"shipping_cost": -1}).status_code == 422


def test_product_costs_round_trip(api):
    c, _, _ = api()
    p = c.post("/products", json={"name": "A", "shipping_cost": 30, "return_cost": 12.5}).json()
    assert p["shipping_cost"] == 30 and p["return_cost"] == 12.5
    p = c.patch(f"/products/{p['id']}", json={"return_cost": None}).json()
    assert p["return_cost"] is None and p["shipping_cost"] == 30
    assert c.post("/products", json={"name": "B", "return_cost": -2}).status_code == 422


def test_bulk_update(api):
    c, _, _ = api()
    ids = [mk_order(c, f"B-{i}")["id"] for i in range(3)]
    r = c.post("/orders/bulk", json={"ids": ids + [str(uuid.uuid4())], "status": "shipped",
                                     "courier": "Cathedis", "tracking_prefix": "CT-"})
    assert r.status_code == 200 and r.json() == {"updated": 3}
    got = {o["external_id"]: o for o in c.get("/orders").json()["items"]}
    assert got["B-1"]["tracking_number"] == "CT-B-1" and got["B-1"]["courier"] == "Cathedis"
    assert got["B-1"]["status"] == "shipped" and got["B-1"]["shipped_at"]
    # status only: the timestamp fills, tracking stays
    c.post("/orders/bulk", json={"ids": ids[:1], "status": "delivered"})
    one = next(o for o in c.get("/orders").json()["items"] if o["external_id"] == "B-0")
    assert one["delivered_at"] and one["tracking_number"] == "CT-B-0"
    assert c.post("/orders/bulk", json={"ids": ids}).status_code == 422  # nothing to change
    assert c.post("/orders/bulk", json={"ids": [], "status": "new"}).status_code == 422
    assert c.post("/orders/bulk", json={"ids": [str(uuid.uuid4())] * 501, "status": "new"}).status_code == 422


# ---- E4/E6: risk, duplicates, follow-ups on OrderOut + filters -----------------------------------------

def test_order_out_risk_duplicate_and_follow_up(api):
    c, h, _ = api()
    seed_order(h, "R1", hours_ago=300, status="returned", phone="0600000001")
    seed_order(h, "R2", hours_ago=200, status="returned", phone="+212600000001")  # same customer
    risky = seed_order(h, "R3", hours_ago=1, phone="0600 000 001")
    seed_order(h, "D1", hours_ago=30, phone="0611111111", status="confirmed")
    dup = seed_order(h, "D2", hours_ago=2, phone="0611111111")
    seed_order(h, "F1", hours_ago=60, phone="0622222222", status="awaiting_reply",
               contact_attempts=1, last_contact_at=NOW - timedelta(hours=30))
    seed_order(h, "F2", hours_ago=90, phone="0633333333", status="awaiting_reply",
               contact_attempts=3, last_contact_at=NOW - timedelta(hours=40))
    got = {o["external_id"]: o for o in c.get("/orders", params={"limit": 200}).json()["items"]}
    r = got["R3"]["risk"]
    assert r["level"] == "high" and r["returned"] == 2 and r["orders"] == 2 and "2 returned orders" in r["reasons"]
    assert got["R1"]["risk"]["level"] == "medium"  # the other return counts, itself does not
    assert got["D2"]["duplicate_of"] == "D1" and got["D1"]["duplicate_of"] is None
    assert got["D2"]["risk"]["level"] == "low"
    assert got["F1"]["follow_up_due"] is True and got["F2"]["follow_up_due"] is False
    assert got["R3"]["follow_up_due"] is False

    def ids(**p):
        return sorted(o["external_id"] for o in c.get("/orders", params=p).json()["items"])

    assert ids(follow_up_due="true") == ["F1"]
    assert ids(risk="high") == ["R3"]
    assert ids(risk="medium") == ["R1", "R2"]
    assert ids(risk="medium,high") == ["R1", "R2", "R3"]
    assert ids(has_duplicate="true") == ["D2"]
    page = c.get("/orders", params={"risk": "medium,high", "limit": 1, "offset": 1}).json()
    assert page["total"] == 3 and len(page["items"]) == 1
    assert c.get("/orders", params={"risk": "bogus"}).status_code == 422
    assert c.get(f"/orders/{risky.id}").json()["risk"]["level"] == "high"
    assert c.get(f"/orders/{dup.id}").json()["duplicate_of"] == "D1"


def test_follow_up_respects_business_settings(api):
    c, h, _ = api()
    o = seed_order(h, "F1", status="awaiting_reply", contact_attempts=1,
                   last_contact_at=NOW - timedelta(hours=30))
    assert c.get(f"/orders/{o.id}").json()["follow_up_due"] is True
    c.put("/settings/business", json={"followup_after_hours": 48})
    assert c.get(f"/orders/{o.id}").json()["follow_up_due"] is False
    c.put("/settings/business", json={"followup_after_hours": 24, "max_contact_attempts": 1})
    assert c.get(f"/orders/{o.id}").json()["follow_up_due"] is False  # attempts exhausted


def test_blocklist_flags_orders_and_import_counts_flagged(api):
    c, h, _ = api()
    seed_order(h, "O1", phone="0600000009")
    key = c.get("/customers").json()["items"][0]["phone_key"]
    assert key == "212600000009"
    assert c.post(f"/customers/{key}/block", json={"reason": "fake orders"}).status_code == 204
    res = c.post("/orders/import", json={"rows": [
        {"external_id": "N1", "customer_name": "X", "phone": "+212600000009", "product_name": "P",
         "total_price": 10, "city": "Rabat"},
        {"external_id": "N2", "customer_name": "Y", "phone": "0677777777", "product_name": "P",
         "total_price": 10, "city": "Rabat"}]}).json()
    assert res["created"] == 2 and res["flagged"] == 1 and res["errors"] == []
    n1 = next(o for o in c.get("/orders").json()["items"] if o["external_id"] == "N1")
    assert n1["risk"]["level"] == "blocked" and n1["risk"]["score"] == 100


# ---- E5: templates + contact kinds -------------------------------------------------------------------------

def test_templates_crud_and_preview(api):
    c, _, _ = api()
    rows = c.get("/settings/templates").json()
    assert len(rows) == 30 and all(r["is_default"] for r in rows)
    assert {(r["kind"], r["language"]) for r in rows} == {
        (k, lg) for k in ("confirmation", "followup", "shipped", "delivery_day", "review_request")
        for lg in ("darija_latin", "darija_arabic", "french", "english", "swahili", "arabic")}
    r = c.put("/settings/templates/followup/english", json={"body": "Hey {first_name}, still want {product}?"})
    assert r.status_code == 200 and r.json()["is_default"] is False
    rows = {(x["kind"], x["language"]): x for x in c.get("/settings/templates").json()}
    assert rows[("followup", "english")]["body"] == "Hey {first_name}, still want {product}?"
    assert rows[("followup", "english")]["is_default"] is False
    assert sum(1 for x in rows.values() if not x["is_default"]) == 1
    p = c.post("/settings/templates/preview", json={"kind": "followup", "language": "english"}).json()
    assert p["text"] == "Hey Salma, still want LED Galaxy Projector?"  # sample order + saved override
    p = c.post("/settings/templates/preview", json={"kind": "followup", "language": "english",
                                                    "body": "{customer_name} / {shop}"}).json()
    assert p["text"] == "Salma Alaoui / our shop"
    o = mk_order(c, customer_name="Aya Test", product_name="Lamp")
    p = c.post("/settings/templates/preview", json={"kind": "followup", "language": "english",
                                                    "order_id": o["id"]}).json()
    assert p["text"] == "Hey Aya, still want Lamp?"
    assert c.post("/settings/templates/preview", json={"kind": "followup", "language": "english",
                                                       "order_id": str(uuid.uuid4())}).status_code == 404
    reset = c.delete("/settings/templates/followup/english")
    assert reset.status_code == 200 and reset.json()["is_default"] is True
    assert all(x["is_default"] for x in c.get("/settings/templates").json())


def test_template_validation(api):
    c, _, _ = api()
    r = c.put("/settings/templates/followup/english", json={"body": "Hi {first_name} {nope} {bad}"})
    assert r.status_code == 422
    d = r.json()["detail"]
    assert d["unknown"] == ["nope", "bad"] and "{nope}" in d["message"] and "{bad}" in d["message"]
    assert c.get("/settings/templates").json()[0]["is_default"] is True  # nothing saved
    assert c.put("/settings/templates/followup/english", json={"body": ""}).status_code == 422
    assert c.put("/settings/templates/followup/english", json={"body": "x" * 1001}).status_code == 422
    assert c.put("/settings/templates/followup/english", json={"body": "x" * 1000}).status_code == 200
    assert c.put("/settings/templates/nonsense/english", json={"body": "x"}).status_code == 422
    assert c.put("/settings/templates/followup/klingon", json={"body": "x"}).status_code == 422
    pv = c.post("/settings/templates/preview", json={"kind": "shipped", "language": "english", "body": "{zzz}"})
    assert pv.status_code == 422


def test_contact_kinds_and_side_effects(api):
    c, _, _ = api()
    o = mk_order(c)
    oid = o["id"]
    c.patch(f"/orders/{oid}", json={"courier": "Amana", "tracking_number": "TRK9"})
    # confirmation (default) and followup: attempts + 1, new -> awaiting_reply
    r = c.post(f"/orders/{oid}/contact").json()
    assert r["kind"] == "confirmation" and r["warning"] is None
    got = c.get(f"/orders/{oid}").json()
    assert got["contact_attempts"] == 1 and got["status"] == "awaiting_reply" and got["last_contact_at"]
    r = c.post(f"/orders/{oid}/contact", params={"kind": "followup"}).json()
    assert r["kind"] == "followup" and r["whatsapp_url"].startswith("https://wa.me/212612345678?text=")
    assert c.get(f"/orders/{oid}").json()["contact_attempts"] == 2
    # other kinds: conversation + last_contact_at only
    before = c.get(f"/orders/{oid}").json()
    r = c.post(f"/orders/{oid}/contact", params={"kind": "shipped"}).json()
    assert "Amana" in r["message"] and "TRK9" in r["message"] and "None" not in r["message"]
    after = c.get(f"/orders/{oid}").json()
    assert after["contact_attempts"] == before["contact_attempts"] == 2
    assert len(after["conversation"]) == len(before["conversation"]) + 1
    assert after["last_contact_at"] >= before["last_contact_at"]
    # other kinds never move a "new" order to awaiting_reply
    n = mk_order(c, "N-2")
    c.post(f"/orders/{n['id']}/contact", params={"kind": "review_request"})
    got = c.get(f"/orders/{n['id']}").json()
    assert got["status"] == "new" and got["contact_attempts"] == 0 and got["last_contact_at"]
    assert c.post(f"/orders/{n['id']}/contact", params={"kind": "bogus"}).status_code == 422


def test_contact_uses_saved_template_and_business_settings(api):
    c, _, _ = api()
    c.put("/settings/business", json={"shop_name": "Atlas", "phone_country_code": "254",
                                      "default_language": "english"})
    c.put("/settings/templates/delivery_day/english", json={"body": "{shop}: arriving, pay {total} {currency}"})
    o = mk_order(c, phone="0712345678", total_price=250)
    r = c.post(f"/orders/{o['id']}/contact", params={"kind": "delivery_day"}).json()
    assert r["message"] == "Atlas: arriving, pay 250 MAD" and r["language"] == "english"
    assert r["whatsapp_url"].startswith("https://wa.me/254712345678?")


def test_contact_warns_for_blocked_and_high_risk(api):
    c, h, _ = api()
    seed_order(h, "R1", hours_ago=100, status="returned", phone="0600000001")
    seed_order(h, "R2", hours_ago=90, status="returned", phone="0600000001")
    o = seed_order(h, "R3", phone="0600000001")
    r = c.post(f"/orders/{o.id}/contact").json()
    assert r["warning"] and "High-risk" in r["warning"] and "2 returned orders" in r["warning"]
    assert r["whatsapp_url"]  # still works
    c.post("/customers/212600000001/block", json={"reason": "x"})
    r = c.post(f"/orders/{o.id}/contact").json()
    assert "blocklist" in r["warning"]
    c.delete("/customers/212600000001/block")
    ok = seed_order(h, "OK", phone="0655555555")
    assert c.post(f"/orders/{ok.id}/contact").json()["warning"] is None


# ---- E3: ad spend + profit endpoint ----------------------------------------------------------------------------

def test_ad_spend_upsert_list_delete(api):
    c, _, _ = api()
    pid = c.post("/products", json={"name": "Lamp"}).json()["id"]
    body = {"date": today_str(), "product_id": pid, "platform": "facebook", "amount": 120.5, "note": "a"}
    r = c.put("/ad-spend", json=body)
    assert r.status_code == 200 and r.json()["amount"] == 120.5 and r.json()["product_name"] == "Lamp"
    first_id = r.json()["id"]
    r2 = c.put("/ad-spend", json={**body, "amount": 99})
    assert r2.json()["id"] == first_id and r2.json()["amount"] == 99  # overwritten, not duplicated
    c.put("/ad-spend", json={**body, "platform": "tiktok", "amount": 10})
    c.put("/ad-spend", json={**body, "date": today_str(40), "amount": 5})
    rows = c.get("/ad-spend", params={"days": 30}).json()
    assert sorted((r["platform"], r["amount"]) for r in rows) == [("facebook", 99), ("tiktok", 10)]
    assert len(c.get("/ad-spend", params={"days": 90, "product_id": pid}).json()) == 3
    assert c.get("/ad-spend", params={"product_id": str(uuid.uuid4())}).json() == []
    assert c.put("/ad-spend", json={**body, "amount": -1}).status_code == 422
    assert c.put("/ad-spend", json={**body, "platform": "myspace"}).status_code == 422
    assert c.put("/ad-spend", json={**body, "product_id": str(uuid.uuid4())}).status_code == 404
    assert c.delete(f"/ad-spend/{first_id}").status_code == 204
    assert c.delete(f"/ad-spend/{first_id}").status_code == 404
    assert len(c.get("/ad-spend").json()) == 1


def test_ad_spend_import_per_row_errors(api):
    c, _, _ = api()
    c.post("/products", json={"name": "Galaxy Lamp"})
    rows = [
        {"date": today_str(), "product": "galaxy lamp", "platform": "Facebook", "amount": "100"},
        {"date": "05/12/2026", "product": "GALAXY LAMP", "platform": "tiktok", "amount": 40.5},
        {"date": today_str(), "product": "nope", "platform": "facebook", "amount": 1},
        {"date": "garbage", "product": "Galaxy Lamp", "platform": "facebook", "amount": 1},
        {"date": today_str(), "product": "Galaxy Lamp", "platform": "myspace", "amount": 1},
        {"date": today_str(), "product": "Galaxy Lamp", "platform": "google", "amount": -5},
        {"date": today_str(), "product": "Galaxy Lamp", "platform": "facebook", "amount": 250},  # overwrites row 1
    ]
    r = c.post("/ad-spend/import", json={"rows": rows}).json()
    assert r["created"] == 2 and r["updated"] == 1
    assert [e["row"] for e in r["errors"]] == [3, 4, 5, 6]
    assert "unknown product" in r["errors"][0]["message"]
    assert "date" in r["errors"][1]["message"] and "platform" in r["errors"][2]["message"]
    assert "amount" in r["errors"][3]["message"]
    stored = {(x["date"], x["platform"]): x["amount"] for x in c.get("/ad-spend", params={"days": 365}).json()}
    assert stored[(today_str(), "facebook")] == 250 and stored[("2026-12-05", "tiktok")] == 40.5
    assert c.post("/ad-spend/import", json={"rows": [{}] * 5001}).status_code == 422


def test_profit_endpoint_numbers(api):
    c, h, _ = api()
    pid = c.post("/products", json={"name": "Lamp", "cost_price": 50, "shipping_cost": 20,
                                    "return_cost": 10, "stage": "testing"}).json()["id"]
    c.put("/settings/business", json={"cod_fee_percent": 5})
    for i in range(3):
        seed_order(h, f"D{i}", hours_ago=i * 5, status="delivered", product_id=pid, phone=f"061000000{i}")
    seed_order(h, "RET", hours_ago=3, status="returned", product_id=pid, phone="0610000009")
    seed_order(h, "SHP", hours_ago=3, status="shipped", product_id=pid, phone="0610000008",
               shipping_cost=40)
    c.put("/ad-spend", json={"date": today_str(), "product_id": pid, "platform": "facebook", "amount": 100})
    rep = c.get("/analytics/profit", params={"days": 7}).json()
    t = rep["totals"]
    # revenue 3 x 200 = 600; cogs 3 x 50 = 150; shipping: 3 delivered + 1 returned at 20 + shipped at 40 = 120;
    # returns 1 x 10; cod 5% of 600 = 30; spend 100 -> profit 600 - 100 - 150 - 120 - 10 - 30 = 190
    assert (t["revenue"], t["cogs"], t["shipping_costs"], t["return_costs"], t["cod_fees"], t["spend"]) == \
           (600, 150, 120, 10, 30, 100)
    assert t["profit"] == 190 and t["orders"] == 5 and t["delivered"] == 3
    assert t["product_id"] is None and t["product_name"] == "All products"
    assert rep["products"][0]["product_name"] == "Lamp" and rep["products"][0]["profit"] == 190
    assert rep["currency"] == "MAD" and rep["days"] == 7 and len(rep["daily"]) == 7
    assert rep["missing_cost_products"] == []
    assert c.get("/analytics/profit", params={"days": 7, "product_id": pid}).json()["totals"]["profit"] == 190
    assert c.get("/analytics/profit", params={"product_id": str(uuid.uuid4())}).status_code == 404
    assert c.get("/analytics/profit", params={"days": 0}).status_code == 422
    c.put("/settings/business", json={"cod_fee_percent": 0})  # business settings change the math
    assert c.get("/analytics/profit", params={"days": 7}).json()["totals"]["profit"] == 220
    c.delete(f"/products/{pid}")  # ad spend goes with its product
    assert c.get("/ad-spend").json() == []


# ---- E4: customers ----------------------------------------------------------------------------------------------------

def test_customers_list_detail_block_unblock(api):
    c, h, _ = api()
    seed_order(h, "A1", hours_ago=100, phone="0611111111", name="Old Name", status="delivered")
    seed_order(h, "A2", hours_ago=10, phone="+212611111111", name="Aya Newest", status="returned")
    seed_order(h, "B1", hours_ago=50, phone="0622222222", name="Omar", status="delivered")
    page = c.get("/customers").json()
    assert page["total"] == 2
    first = page["items"][0]  # newest order first
    assert first["phone_key"] == "212611111111" and first["name"] == "Aya Newest"
    assert first["phone_masked"] == "••••1111" and first["orders"] == 2
    assert (first["delivered"], first["returned"], first["cancelled"], first["revenue"]) == (1, 1, 0, 200)
    assert first["risk"]["level"] == "medium" and first["blocked"] is False and first["last_order_at"]
    assert [x["name"] for x in c.get("/customers", params={"q": "omar"}).json()["items"]] == ["Omar"]
    assert c.get("/customers", params={"q": "2222"}).json()["total"] == 1
    assert c.get("/customers", params={"risk": "medium"}).json()["total"] == 1
    assert c.get("/customers", params={"risk": "high"}).json()["total"] == 0
    assert c.get("/customers", params={"risk": "nonsense"}).status_code == 422
    assert c.get("/customers", params={"limit": 1, "offset": 1}).json()["items"][0]["name"] == "Omar"
    d = c.get("/customers/212611111111").json()
    assert d["customer"]["orders"] == 2 and [o["external_id"] for o in d["orders"]] == ["A2", "A1"]
    assert c.get("/customers/999999").status_code == 404
    assert c.post("/customers/212611111111/block", json={"reason": "refuses"}).status_code == 204
    cu = c.get("/customers/212611111111").json()["customer"]
    assert cu["blocked"] is True and cu["risk"]["level"] == "blocked"
    assert c.get("/customers", params={"risk": "blocked"}).json()["total"] == 1
    assert c.delete("/customers/212611111111/block").status_code == 204
    assert c.get("/customers/212611111111").json()["customer"]["blocked"] is False
    assert c.delete("/customers/212611111111/block").status_code == 204  # idempotent
    assert c.post("/customers/bad%20key!/block", json={"reason": "x"}).status_code == 422


# ---- E7: Today --------------------------------------------------------------------------------------------------------

def test_today_sections(api):
    c, h, _ = api(CANCEL_LLM())
    pid = c.post("/products", json={"name": "NoCost", "stage": "testing"}).json()["id"]
    seed_order(h, "N1", hours_ago=2, phone="0600000001")                                    # to_contact
    f1 = seed_order(h, "F1", hours_ago=60, phone="0600000002", status="awaiting_reply",
                    contact_attempts=1, last_contact_at=NOW - timedelta(hours=30))          # follow_ups
    seed_order(h, "X1", hours_ago=90, phone="0600000003", status="awaiting_reply",
               contact_attempts=3, last_contact_at=NOW - timedelta(hours=50))               # suggest_no_answer
    seed_order(h, "S1", hours_ago=70, phone="0600000004", status="confirmed",
               updated_at=NOW - timedelta(hours=40))                                        # to_ship
    seed_order(h, "S2", hours_ago=2, phone="0600000005", status="confirmed")                # too fresh
    seed_order(h, "K1", hours_ago=200, phone="0600000006", status="returned")
    seed_order(h, "K2", hours_ago=150, phone="0600000006", status="returned")
    seed_order(h, "K3", hours_ago=1, phone="0600000006")                                    # risky (high)
    run = c.post(f"/orders/{f1.id}/reply", json={"customer_message": "annuler"}).json()["run"]
    assert run["status"] == "needs_review"                                                   # inbox_review
    t = c.get("/today").json()
    assert [s["key"] for s in t["sections"]] == [
        "to_contact", "follow_ups", "suggest_no_answer", "inbox_review", "to_ship", "risky_orders",
        "product_alerts"]
    by = {s["key"]: s for s in t["sections"]}
    assert t["generated_at"] and t["counts"] == {k: s["count"] for k, s in by.items()}
    assert by["to_contact"]["count"] == 2  # N1 and K3
    assert by["to_contact"]["items"][0]["action"] == "contact"
    assert by["follow_ups"]["count"] == 1  # F1 (the reply attempt did not change its contact time)
    assert by["suggest_no_answer"]["count"] == 1 and by["suggest_no_answer"]["items"][0]["action"] == "open"
    item = by["inbox_review"]["items"][0]
    assert by["inbox_review"]["count"] == 1 and (item["kind"], item["action"], item["id"]) == \
        ("run", "review", run["run_id"])
    assert [i["title"].split(" ")[0] for i in by["to_ship"]["items"]] == ["#S1"]
    assert by["to_ship"]["items"][0]["action"] == "ship"
    assert [i["title"].split(" ")[0] for i in by["risky_orders"]["items"]] == ["#K3"]
    assert by["risky_orders"]["severity"] == "danger"
    assert "2 returned orders" in by["risky_orders"]["items"][0]["subtitle"]
    assert by["product_alerts"]["count"] == 1 and by["product_alerts"]["items"][0]["id"] == pid
    assert "Cost price is missing" in by["product_alerts"]["items"][0]["subtitle"]
    assert all(len(s["items"]) <= 8 for s in t["sections"])


def test_today_follow_up_items_and_caps(api):
    c, h, _ = api()
    for i in range(11):
        seed_order(h, f"F{i}", hours_ago=60 + i, phone=f"06000001{i:02d}", status="awaiting_reply",
                   contact_attempts=1, last_contact_at=NOW - timedelta(hours=30 + i))
    by = {s["key"]: s for s in c.get("/today").json()["sections"]}
    assert by["follow_ups"]["count"] == 11 and len(by["follow_ups"]["items"]) == 8
    assert by["follow_ups"]["items"][0]["action"] == "followup"
    assert by["follow_ups"]["items"][0]["title"] == "#F10 · Salma Alaoui"  # waiting longest first
    assert by["to_contact"]["count"] == 0 and by["to_contact"]["items"] == []  # empty sections still returned


def test_today_product_alert_for_losing_product(api):
    c, h, _ = api()
    pid = c.post("/products", json={"name": "Loser", "stage": "scaling", "cost_price": 50}).json()["id"]
    for i in range(12):
        seed_order(h, f"L{i}", hours_ago=i, phone=f"06100000{i:02d}",
                   status="cancelled" if i % 2 else "delivered", product_id=pid)
    c.put("/ad-spend", json={"date": today_str(), "product_id": pid, "platform": "facebook", "amount": 5000})
    item = next(s for s in c.get("/today").json()["sections"] if s["key"] == "product_alerts")["items"][0]
    assert item["id"] == pid and item["subtitle"].startswith("FIX")


# ---- E8: search ---------------------------------------------------------------------------------------------------------

def test_search(api):
    c, h, _ = api()
    pid = c.post("/products", json={"name": "Posture Corrector", "niche": "health"}).json()["id"]
    seed_order(h, "ORD-77", phone="0612000077", name="Yasmine Posture", product="Posture Corrector",
               product_id=pid)
    seed_order(h, "ORD-78", phone="0612000078", name="Other", product="Lamp")
    run = c.post("/agents/research-product", json={"query": "Posture belt"}).json()
    r = c.get("/search", params={"q": "posture"}).json()
    assert set(r) == {"orders", "products", "customers", "runs"}
    assert [o["external_id"] for o in r["orders"]] == ["ORD-77"]  # matches the customer name
    assert [p["name"] for p in r["products"]] == ["Posture Corrector"]
    assert [x["name"] for x in r["customers"]] == ["Yasmine Posture"]
    assert len(r["runs"]) == 1 and r["runs"][0]["run_id"] == run["run_id"]
    assert len(c.get("/search", params={"q": "ORD-7"}).json()["orders"]) == 2
    assert [x["run_id"] for x in c.get("/search", params={"q": run["run_id"][:8]}).json()["runs"]] == [run["run_id"]]
    assert [x["run_id"] for x in c.get("/search", params={"q": "new_product"}).json()["runs"]] == [run["run_id"]]
    assert c.get("/search", params={"q": "p"}).status_code == 422
    assert c.get("/search").status_code == 422
    assert c.get("/search", params={"q": "zzzzzz"}).json() == {
        "orders": [], "products": [], "customers": [], "runs": []}


def test_search_caps_each_group_at_five(api):
    c, h, _ = api()
    for i in range(8):
        seed_order(h, f"CAP-{i}", phone=f"06200000{i:02d}", name=f"Capper {i}")
    r = c.get("/search", params={"q": "capper"}).json()
    assert len(r["orders"]) == 5 and len(r["customers"]) == 5
