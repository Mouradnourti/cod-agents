"""v0.4 E1: runtime business settings."""


def test_business_defaults_come_from_env_settings(api):
    c, _, _ = api()
    r = c.get("/settings/business")
    assert r.status_code == 200
    assert r.json() == {
        "shop_name": "our shop", "currency": "MAD", "phone_country_code": "212",
        "default_language": "darija_latin", "followup_after_hours": 24, "max_contact_attempts": 3,
        "default_shipping_cost": 25.0, "default_return_cost": 15.0, "cod_fee_percent": 0.0,
        "ship_reminder_hours": 24, "risk_block_returns": 2}


def test_business_partial_update_persists_and_validates(api):
    c, h, _ = api()
    r = c.put("/settings/business", json={"shop_name": "Atlas", "followup_after_hours": 48,
                                          "phone_country_code": "+254"})
    assert r.status_code == 200
    assert r.json()["shop_name"] == "Atlas" and r.json()["phone_country_code"] == "254"
    assert r.json()["max_contact_attempts"] == 3  # untouched
    assert c.get("/settings/business").json()["followup_after_hours"] == 48
    assert h.business.get()["shop_name"] == "Atlas"
    # config endpoint reflects runtime values
    cfg = c.get("/agents/config").json()
    assert cfg["default_phone_country_code"] == "254"


def test_business_validation_errors(api):
    c, _, _ = api()
    for bad in ({"followup_after_hours": 0}, {"followup_after_hours": 169}, {"max_contact_attempts": 11},
                {"max_contact_attempts": 0}, {"default_shipping_cost": -1}, {"cod_fee_percent": 101},
                {"default_language": "klingon"}, {"phone_country_code": "abc"}, {"shop_name": ""},
                {"bogus": 1}, {"shop_name": None}):
        assert c.put("/settings/business", json=bad).status_code == 422, bad
    assert c.get("/settings/business").json()["followup_after_hours"] == 24  # nothing was stored
    assert c.put("/settings/business", json={}).status_code == 200
    assert c.put("/settings/business", json={"followup_after_hours": 168, "max_contact_attempts": 10,
                                             "cod_fee_percent": 100}).status_code == 200
