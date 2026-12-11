"""Hand-computed expectations on a tiny dataset.

Ad A (2 rows): spend 30+20=50, impr 5000+5000=10000, clicks 100+100=200, orders 6+4=10,
  confirmed 5+3=8, delivered 4+2=6, revenue 100+60=160.
  ctr 0.02, cpc 0.25, cost/order 5.0, confirmation 0.8, delivery 6/8=0.75, cpd 50/6=8.33, roas 3.2
Ad B: spend 40, impr 1000, clicks 5, orders 2, confirmed 1, delivered 1, revenue 20.
  ctr 0.005, cpc 8.0, cost/order 20.0, confirmation 0.5, delivery 1.0, cpd 40.0, roas 0.5
Ad C: spend 25, impr 4000, clicks 80, orders 0, ... delivered 0 -> orders-based rates None.
Ad D: spend 5 (below min spend), delivered 0.
"""
from datetime import date

import pytest

from app.agents.campaign_analyst import metrics as m
from app.agents.campaign_analyst.schemas import AdMetrics, AdPerformanceRow


def row(ad_id="A", d=date(2026, 1, 1), platform="meta", hook="h", angle="a", spend=0.0,
        impressions=0, clicks=0, orders=0, confirmed=0, delivered=0, revenue=0.0, currency="USD"):
    return AdPerformanceRow(
        date=d, platform=platform, campaign_id="c", ad_id=ad_id, ad_name=ad_id, hook=hook,
        angle=angle, spend=spend, impressions=impressions, clicks=clicks, orders=orders,
        confirmed_orders=confirmed, delivered_orders=delivered, revenue_delivered=revenue,
        currency=currency,
    )


ROWS = [
    row("A", date(2026, 1, 1), spend=30, impressions=5000, clicks=100, orders=6, confirmed=5, delivered=4, revenue=100),
    row("A", date(2026, 1, 2), spend=20, impressions=5000, clicks=100, orders=4, confirmed=3, delivered=2, revenue=60),
    row("B", date(2026, 1, 1), hook="h2", angle="b", spend=40, impressions=1000, clicks=5, orders=2,
        confirmed=1, delivered=1, revenue=20),
    row("C", date(2026, 1, 1), hook="h2", angle="b", spend=25, impressions=4000, clicks=80),
    row("D", date(2026, 1, 1), spend=5, impressions=1000, clicks=20, orders=1, confirmed=1),
]


def by_id(ads):
    return {a.ad_id: a for a in ads}


def test_ad_metrics_hand_computed():
    a = by_id(m.compute_ad_metrics(ROWS))["A"]
    assert (a.spend, a.impressions, a.clicks, a.orders) == (50.0, 10000, 200, 10)
    assert (a.confirmed_orders, a.delivered_orders, a.revenue_delivered) == (8, 6, 160.0)
    assert a.ctr == 0.02
    assert a.cpc == 0.25
    assert a.cost_per_order == 5.0
    assert a.confirmation_rate == 0.8
    assert a.delivery_rate == 0.75
    assert a.cost_per_delivered == 8.33  # 50/6 rounded to 2 dp
    assert a.roas == 3.2


def test_rounding_rates_four_decimals():
    ad = m.compute_ad_metrics([row(spend=10, impressions=3, clicks=1)])[0]
    assert ad.ctr == 0.3333


def test_divide_by_zero_gives_none():
    c = by_id(m.compute_ad_metrics(ROWS))["C"]
    assert c.cost_per_order is None and c.confirmation_rate is None
    assert c.delivery_rate is None and c.cost_per_delivered is None
    assert c.ctr == 0.02 and c.roas == 0.0
    z = m.compute_ad_metrics([row(spend=0)])[0]
    assert z.ctr is None and z.cpc is None and z.roas is None


def test_ads_keep_first_seen_order_and_attributes():
    ads = m.compute_ad_metrics(ROWS)
    assert [a.ad_id for a in ads] == ["A", "B", "C", "D"]
    assert by_id(ads)["B"].hook == "h2" and by_id(ads)["B"].platform == "meta"


def test_totals():
    t = m.compute_totals(ROWS)
    assert t.spend == 120.0 and t.impressions == 16000 and t.clicks == 305
    assert t.orders == 13 and t.delivered_orders == 7 and t.revenue_delivered == 180.0
    assert t.currency == "USD"
    assert t.cost_per_delivered == 17.14  # 120/7
    assert m.compute_totals([row(currency="USD"), row(currency="MAD")]).currency == "MIXED"


def test_group_metrics_by_hook_and_angle():
    hooks = {g.name: g for g in m.hook_metrics(ROWS)}
    assert hooks["h"].ad_count == 2 and hooks["h"].spend == 55.0
    assert hooks["h2"].ad_count == 2 and hooks["h2"].spend == 65.0
    assert hooks["h2"].delivered_orders == 1 and hooks["h2"].cost_per_delivered == 65.0
    angles = {g.name: g for g in m.angle_metrics(ROWS)}
    assert set(angles) == {"a", "b"} and angles["b"].spend == 65.0
    assert [g.name for g in m.hook_metrics(ROWS)] == ["h2", "h"]  # sorted by spend desc


def test_filter_rows_inclusive_dates_and_platform():
    rows = [row(d=date(2026, 1, 1)), row(d=date(2026, 1, 2), platform="tiktok"), row(d=date(2026, 1, 3))]
    assert len(m.filter_rows(rows, date_from=date(2026, 1, 2))) == 2
    assert len(m.filter_rows(rows, date_to=date(2026, 1, 2))) == 2
    assert len(m.filter_rows(rows, platform="tiktok")) == 1
    assert len(m.filter_rows(rows)) == 3


# ---- rule flags (build AdMetrics directly through rows to keep numbers obvious) ----

def one_ad(**kw) -> AdMetrics:
    defaults = dict(spend=100, impressions=10000, clicks=200, orders=10, confirmed=8, delivered=5, revenue=100)
    defaults.update(kw)
    return m.compute_ad_metrics([row(**defaults)])[0]


def flag_for(ad, target, min_spend=20.0):
    flags = m.compute_rule_flags([ad], target, min_spend)
    return flags[0] if flags else None


def test_no_flag_for_healthy_ad():
    ad = one_ad()  # cpd 20, ctr 2%, confirmation 80%
    assert ad.cost_per_delivered == 20.0
    assert flag_for(ad, target=20.0) is None  # exactly at target is not above it


def test_zero_delivered_is_pause():
    f = flag_for(one_ad(delivered=0, revenue=0), target=20.0)
    assert f.severity == "pause" and "zero delivered" in f.reasons[0]


def test_cost_above_1_5x_target_is_pause():
    f = flag_for(one_ad(), target=12.0)  # 20 > 18
    assert f.severity == "pause"


def test_cost_between_1x_and_1_5x_target_is_reduce():
    f = flag_for(one_ad(), target=15.0)  # 20 > 15 but 20 < 22.5
    assert f.severity == "reduce"
    assert flag_for(one_ad(), target=40 / 3).severity == "reduce"  # 20 == 1.5x exactly: not "more than"


def test_low_ctr_is_watch():
    f = flag_for(one_ad(clicks=50), target=100.0)  # ctr 0.5%
    assert f.severity == "watch" and "CTR" in f.reasons[0]
    assert flag_for(one_ad(clicks=80), target=100.0) is None  # exactly 0.8% is fine


def test_low_confirmation_is_watch():
    f = flag_for(one_ad(confirmed=4), target=100.0)  # 40%
    assert f.severity == "watch" and "confirmation" in f.reasons[0].lower()
    assert flag_for(one_ad(confirmed=5), target=100.0) is None  # exactly 50% is fine


def test_multiple_reasons_one_flag_max_severity():
    f = flag_for(one_ad(clicks=50, confirmed=4), target=12.0)
    assert f.severity == "pause" and len(f.reasons) == 3


def test_min_spend_skips_judgement():
    ads = m.compute_ad_metrics(ROWS)
    flags = {f.ad_id: f for f in m.compute_rule_flags(ads, target=None, min_spend=20.0)}
    assert "D" not in flags  # spend 5 < 20, even though it has zero deliveries
    assert flags["C"].severity == "pause"  # zero delivered
    assert "D" in {f.ad_id for f in m.compute_rule_flags(ads, target=None, min_spend=5.0)}


def test_no_cost_rules_without_target():
    # cpd 20 would be flagged against a low target, but no target means no cost rule
    assert flag_for(one_ad(), target=None) is None


def test_target_defaults_to_median_of_ads_with_deliveries():
    ads = m.compute_ad_metrics([
        row("A", spend=10, delivered=1),   # cpd 10
        row("B", spend=30, delivered=1),   # cpd 30
        row("C", spend=20, delivered=1),   # cpd 20
        row("Z", spend=50, delivered=0),   # no deliveries: excluded from the median
    ])
    assert m.resolve_target(ads, None) == 20.0
    assert m.resolve_target(ads, 7.5) == 7.5
    assert m.resolve_target(m.compute_ad_metrics([row(spend=10)]), None) is None
    flags = {f.ad_id: f for f in m.compute_rule_flags(ads, 20.0, 5.0)}
    assert flags["B"].severity == "reduce"  # 30 > 20 but not > 30
    assert flags["Z"].severity == "pause"
    assert "A" not in flags and "C" not in flags


@pytest.mark.parametrize("bad", [dict(spend=-1), dict(clicks=-1)])
def test_rows_reject_negative_numbers(bad):
    with pytest.raises(ValueError):
        row(**bad)
