"""v0.4 E3: profit engine, hand-computed numbers (pure, no API)."""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.analytics.profit import ProfitConfig, compute_profit
from app.db.extra_stores import AdSpendRecord
from app.db.order_store import OrderRecord
from app.db.product_store import ProductRecord

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
CFG = ProfitConfig(default_shipping_cost=25, default_return_cost=15, cod_fee_percent=2)
CUR = "MAD"
P1, P2, P3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def prod(pid, name, cost, **kw):
    return ProductRecord(id=pid, name=name, currency=CUR, stage="testing", cost_price=cost, **kw)


def order(pid, status, price=200.0, qty=1, days_ago=0, **kw):
    t = NOW - timedelta(days=days_ago)
    return OrderRecord(id=uuid.uuid4(), external_id=str(uuid.uuid4())[:8], product_id=pid,
                       product_name="x", customer_name="c", phone="0612345678", quantity=qty,
                       total_price=price, currency=CUR, city="Rabat", status=status,
                       ordered_at=t, created_at=t, **kw)


def spend(pid, amount, days_ago=0):
    return AdSpendRecord(id=uuid.uuid4(), date=(NOW - timedelta(days=days_ago)).date(), product_id=pid,
                         platform="facebook", amount=amount)


def fixture():
    """P1 (cost 60, ship cost 30, return cost 20): 12 orders
         6 delivered (qty 1 x4 @200, qty 2 @400 x2), 2 returned, 2 cancelled, 1 shipped, 1 new
       P2 (no cost): 2 delivered @100.  Spend P1 = 300 + 100, P2 = 50."""
    products = [prod(P1, "Lamp", 60, shipping_cost=30, return_cost=20), prod(P2, "Mystery", None)]
    orders = [order(P1, "delivered", 200, 1, days_ago=i) for i in range(4)]
    orders += [order(P1, "delivered", 400, 2, days_ago=5, shipping_cost=40),
               order(P1, "delivered", 400, 2, days_ago=6)]
    orders += [order(P1, "returned", days_ago=3), order(P1, "returned", days_ago=4)]
    orders += [order(P1, "cancelled"), order(P1, "cancelled", days_ago=2)]
    orders += [order(P1, "shipped"), order(P1, "new")]
    orders += [order(P2, "delivered", 100, 1, days_ago=1), order(P2, "delivered", 100, 1, days_ago=2)]
    orders += [order(P1, "delivered", 200, days_ago=40)]  # outside the 30-day window
    sp = [spend(P1, 300), spend(P1, 100, days_ago=10), spend(P2, 50), spend(P1, 999, days_ago=45)]
    return orders, products, sp


def test_product_row_hand_computed():
    orders, products, sp = fixture()
    rep = compute_profit(orders, products, sp, CFG, days=30, now=NOW, currency=CUR)
    row = next(r for r in rep.products if r.product_id == P1)
    # 12 orders in window: 6 delivered, 2 returned, 2 cancelled, 1 shipped, 1 new
    assert (row.orders, row.confirmed, row.shipped, row.delivered, row.returned) == (12, 9, 9, 6, 2)
    assert row.spend == 400
    assert row.revenue == 4 * 200 + 2 * 400 == 1600
    assert row.cogs == 4 * 60 + 2 * (2 * 60) == 480
    # shipped side = 6 delivered + 2 returned + 1 shipped = 9; one order has its own cost 40,
    # the other 8 use the product's 30 -> 40 + 8*30
    assert row.shipping_costs == 280
    assert row.return_costs == 2 * 20 == 40
    assert row.cod_fees == 32  # 1600 * 2%
    assert row.profit == 1600 - 400 - 480 - 280 - 40 - 32 == 368
    assert row.margin_percent == 23.0  # 368/1600
    assert row.roas == 4.0 and row.cpo == pytest.approx(400 / 12, abs=0.01) and row.cpd == pytest.approx(66.67)
    assert row.confirmation_rate == pytest.approx(9 / 11, abs=1e-4)  # 9 / (9 + 2 cancelled)
    assert row.delivery_rate == 0.75  # 6 / (6 + 2)
    assert row.profit_per_delivered == pytest.approx(61.33)
    assert row.breakeven_cpo == pytest.approx((1600 - 480 - 280 - 40 - 32) / 12, abs=0.01)  # 64.0
    assert row.verdict == "scale" and "ROAS 4.0x" in row.verdict_reason


def test_missing_cost_and_totals():
    orders, products, sp = fixture()
    rep = compute_profit(orders, products, sp, CFG, days=30, now=NOW, currency=CUR)
    assert rep.missing_cost_products == [P2]
    m = next(r for r in rep.products if r.product_id == P2)
    # P2: 2 delivered @100, cogs 0 (unknown), shipping 2 x 25 default, cod 2% of 200 = 4
    assert (m.revenue, m.cogs, m.shipping_costs, m.cod_fees, m.spend) == (200, 0, 50, 4, 50)
    assert m.profit == 200 - 50 - 50 - 4 == 96
    assert m.verdict == "not_enough_data"  # 2 orders < 10
    t = rep.totals
    assert t.product_id is None and t.product_name == "All products" and t.stage is None
    assert t.orders == 14 and t.revenue == 1800 and t.spend == 450
    assert t.profit == 368 + 96 == 464
    assert t.profit == pytest.approx(sum(r.profit for r in rep.products))
    assert rep.currency == "MAD" and rep.days == 30


def test_daily_series_sums_to_totals():
    orders, products, sp = fixture()
    rep = compute_profit(orders, products, sp, CFG, days=30, now=NOW, currency=CUR)
    assert len(rep.daily) == 30 and rep.daily[-1].date == "2026-12-10"
    assert sum(d.profit for d in rep.daily) == pytest.approx(rep.totals.profit, abs=0.05)
    assert sum(d.spend for d in rep.daily) == 450 and sum(d.orders for d in rep.daily) == 14
    last = rep.daily[-1]  # today: P1 delivered 200, cancelled, shipped, new + 450? spend today = 300 + 50
    assert last.spend == 350 and last.orders == 4 and last.delivered == 1 and last.revenue == 200


def test_product_filter_and_window():
    orders, products, sp = fixture()
    rep = compute_profit(orders, products, sp, CFG, days=7, now=NOW, currency=CUR, product_id=P2)
    assert [r.product_id for r in rep.products] == [P2]
    assert rep.totals.orders == 2 and rep.totals.spend == 50
    seven = compute_profit(orders, products, sp, CFG, days=7, now=NOW, currency=CUR)
    p1 = next(r for r in seven.products if r.product_id == P1)
    # days_ago 0..6 inclusive are inside a 7-day window; the 400-price orders at 5 and 6 days ago count
    assert p1.delivered == 4 + 2 and p1.spend == 300


def _verdict_case(n_orders, delivered, cancelled, spend_amt, price=100.0):
    pid = uuid.uuid4()
    p = [prod(pid, "V", 10, shipping_cost=0, return_cost=0)]
    o = [order(pid, "delivered", price) for _ in range(delivered)] \
        + [order(pid, "cancelled") for _ in range(cancelled)] \
        + [order(pid, "new") for _ in range(n_orders - delivered - cancelled)]
    rep = compute_profit(o, p, [spend(pid, spend_amt)] if spend_amt else [],
                         ProfitConfig(default_shipping_cost=0, default_return_cost=0), days=30, now=NOW,
                         currency=CUR)
    return rep.products[0]


def test_verdicts():
    # orders < 10 is always not_enough_data, even when very profitable
    assert _verdict_case(9, 9, 0, 10).verdict == "not_enough_data"
    # 10 orders, 10 delivered @100, cogs 100, spend 100 -> profit 800, roas 10 -> scale
    assert _verdict_case(10, 10, 0, 100).verdict == "scale"
    # profit 200 - cogs... 10 delivered=1000 rev, cogs 100, spend 600: profit 300, roas 1.67 -> watch
    r = _verdict_case(10, 10, 0, 600)
    assert r.profit == 300 and r.verdict == "watch"
    # profitable with no spend recorded: roas None -> watch
    assert _verdict_case(10, 10, 0, 0).verdict == "watch"
    # losing, 12 orders, 3 delivered / 6 cancelled -> conf 3/9 = .33 < .6 -> fix
    r = _verdict_case(12, 3, 6, 500)
    assert r.profit < 0 and r.confirmation_rate < 0.6 and r.verdict == "fix"
    # losing, 20 orders, conf >= .6 -> kill (rev 1000, cogs 100, spend 1500 -> -600)
    r = _verdict_case(20, 10, 2, 1500)
    assert r.profit == 1000 - 100 - 1500 and r.confirmation_rate >= 0.6 and r.verdict == "kill"
    # losing, 12 orders, conf >= .6, < 20 orders -> not enough data
    assert _verdict_case(12, 6, 1, 1500).verdict == "not_enough_data"


def test_null_ratios_without_data():
    rep = compute_profit([], [prod(P1, "Lamp", 60)], [], CFG, days=7, now=NOW, currency=CUR, product_id=P1)
    t = rep.totals
    assert (t.orders, t.profit) == (0, 0)
    assert t.margin_percent is t.roas is t.cpo is t.cpd is t.breakeven_cpo is None
    assert t.profit_per_delivered is t.confirmation_rate is t.delivery_rate is None
    assert t.verdict == "not_enough_data"
