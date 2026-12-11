"""Profit engine. Pure: no I/O, no clock reads (callers pass `now`).

Definitions (see docs/V04_SPEC.md E3):
  revenue        sum of total_price over delivered orders
  cogs           sum over delivered orders of quantity * product.cost_price (0 when the cost is unknown)
  shipping_costs over shipped/delivered/returned orders: order.shipping_cost, else product.shipping_cost,
                 else the business default
  return_costs   returned orders x (product.return_cost, else the business default)
  cod_fees       revenue * cod_fee_percent / 100
  profit         revenue - spend - cogs - shipping_costs - return_costs - cod_fees
Money is rounded to 2 decimals on output; rates are fractions (0.8 = 80%) rounded to 4.
"""
import uuid
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel

from app.analytics.rates import CONFIRMED_SIDE, SHIPPED_SIDE, rates

Verdict = Literal["scale", "watch", "fix", "kill", "not_enough_data"]
MIN_ORDERS = 10


class ProfitConfig(BaseModel):
    default_shipping_cost: float = 25.0
    default_return_cost: float = 15.0
    cod_fee_percent: float = 0.0


class ProfitRow(BaseModel):
    product_id: uuid.UUID | None = None
    product_name: str = "All products"
    stage: str | None = None
    spend: float = 0.0
    orders: int = 0
    confirmed: int = 0
    shipped: int = 0
    delivered: int = 0
    returned: int = 0
    revenue: float = 0.0
    cogs: float = 0.0
    shipping_costs: float = 0.0
    return_costs: float = 0.0
    cod_fees: float = 0.0
    profit: float = 0.0
    margin_percent: float | None = None
    roas: float | None = None
    cpo: float | None = None
    cpd: float | None = None
    confirmation_rate: float | None = None
    delivery_rate: float | None = None
    profit_per_delivered: float | None = None
    breakeven_cpo: float | None = None
    verdict: Verdict = "not_enough_data"
    verdict_reason: str = ""


class DayRow(BaseModel):
    date: str
    spend: float = 0.0
    revenue: float = 0.0
    profit: float = 0.0
    orders: int = 0
    delivered: int = 0


class ProfitReport(BaseModel):
    currency: str
    days: int
    totals: ProfitRow
    products: list[ProfitRow]
    daily: list[DayRow]
    missing_cost_products: list[uuid.UUID]


def _r2(x: float) -> float:
    return round(x + 0.0, 2)


def _div(a: float, b: float) -> float | None:
    return a / b if b else None


def order_date(o: Any) -> date | None:
    t = o.ordered_at or o.created_at
    if t is None:
        return None
    if t.tzinfo is not None:
        t = t.astimezone(timezone.utc)
    return t.date()


class _Acc:
    """Running sums for one group of orders."""

    def __init__(self) -> None:
        self.by_status: dict[str, int] = {}
        self.orders = self.delivered = self.returned = self.shipped = self.confirmed = 0
        self.revenue = self.cogs = self.shipping = self.returns = 0.0

    def add(self, o: Any, prod: Any, cfg: ProfitConfig) -> None:
        st = o.status
        self.orders += 1
        self.by_status[st] = self.by_status.get(st, 0) + 1
        if st in CONFIRMED_SIDE:
            self.confirmed += 1
        if st in SHIPPED_SIDE:
            self.shipped += 1
            if o.shipping_cost is not None:
                self.shipping += o.shipping_cost
            elif prod is not None and prod.shipping_cost is not None:
                self.shipping += prod.shipping_cost
            else:
                self.shipping += cfg.default_shipping_cost
        if st == "delivered":
            self.delivered += 1
            self.revenue += o.total_price
            if prod is not None and prod.cost_price is not None:
                self.cogs += o.quantity * prod.cost_price
        if st == "returned":
            self.returned += 1
            self.returns += (prod.return_cost if prod is not None and prod.return_cost is not None
                             else cfg.default_return_cost)


def _verdict(orders: int, profit: float, roas: float | None,
             confirmation_rate: float | None) -> tuple[Verdict, str]:
    if orders < MIN_ORDERS:
        return "not_enough_data", f"Only {orders} orders so far; at least {MIN_ORDERS} are needed to judge."
    if profit > 0 and roas is not None and roas >= 2:
        return "scale", f"Profitable with ROAS {roas:.1f}x: scale the budget gradually."
    if profit > 0:
        why = f"ROAS {roas:.1f}x is under 2x" if roas is not None else "no ad spend recorded"
        return "watch", f"Profitable, but {why}: watch the margin before scaling."
    if confirmation_rate is not None and confirmation_rate < 0.6:
        return "fix", (f"Losing money and only {confirmation_rate:.0%} of orders get confirmed: "
                       "fix confirmation before spending more.")
    if orders >= 20:
        return "kill", f"Still losing money after {orders} orders: stop it or rework the offer."
    return "not_enough_data", "Losing money, but not enough orders yet to call it a loser."


def _row(acc: _Acc, spend: float, cfg: ProfitConfig, product: Any | None) -> ProfitRow:
    cod = acc.revenue * cfg.cod_fee_percent / 100
    profit = acc.revenue - spend - acc.cogs - acc.shipping - acc.returns - cod
    roas = _div(acc.revenue, spend)
    conf, deliv = rates(acc.by_status)
    before_ads = acc.revenue - acc.cogs - acc.shipping - acc.returns - cod
    verdict, reason = _verdict(acc.orders, profit, roas, conf)
    margin = _div(profit, acc.revenue)
    cpo, cpd = _div(spend, acc.orders), _div(spend, acc.delivered)
    ppd, be = _div(profit, acc.delivered), _div(before_ads, acc.orders)

    def opt(x: float | None, nd: int = 2) -> float | None:
        return None if x is None else round(x + 0.0, nd)

    return ProfitRow(
        product_id=product.id if product is not None else None,
        product_name=product.name if product is not None else "All products",
        stage=product.stage if product is not None else None,
        spend=_r2(spend), orders=acc.orders, confirmed=acc.confirmed, shipped=acc.shipped,
        delivered=acc.delivered, returned=acc.returned, revenue=_r2(acc.revenue), cogs=_r2(acc.cogs),
        shipping_costs=_r2(acc.shipping), return_costs=_r2(acc.returns), cod_fees=_r2(cod),
        profit=_r2(profit), margin_percent=opt(None if margin is None else margin * 100),
        roas=opt(roas), cpo=opt(cpo), cpd=opt(cpd), confirmation_rate=opt(conf, 4),
        delivery_rate=opt(deliv, 4), profit_per_delivered=opt(ppd), breakeven_cpo=opt(be),
        verdict=verdict, verdict_reason=reason,
    )


def compute_profit(
    orders: Iterable[Any], products: Iterable[Any], spend_rows: Iterable[Any], cfg: ProfitConfig, *,
    days: int, now: datetime, currency: str, product_id: uuid.UUID | None = None,
) -> ProfitReport:
    """Orders need: status, total_price, quantity, shipping_cost, product_id, ordered_at/created_at.
    Products need: id, name, stage, cost_price, shipping_cost, return_cost. Spend rows: date, product_id, amount."""
    today = now.astimezone(timezone.utc).date() if now.tzinfo else now.date()
    start = today - timedelta(days=days - 1)
    prods = {p.id: p for p in products}

    win_orders = []
    for o in orders:
        d = order_date(o)
        if d is None or not (start <= d <= today):
            continue
        if product_id is not None and o.product_id != product_id:
            continue
        win_orders.append((d, o))
    win_spend = [s for s in spend_rows if start <= s.date <= today
                 and (product_id is None or s.product_id == product_id)]

    per_prod: dict[uuid.UUID, _Acc] = {}
    per_prod_spend: dict[uuid.UUID, float] = {}
    per_day: dict[date, _Acc] = {}
    per_day_spend: dict[date, float] = {}
    total = _Acc()
    missing: list[uuid.UUID] = []
    for d, o in win_orders:
        prod = prods.get(o.product_id) if o.product_id is not None else None
        total.add(o, prod, cfg)
        per_day.setdefault(d, _Acc()).add(o, prod, cfg)
        if prod is not None:
            per_prod.setdefault(prod.id, _Acc()).add(o, prod, cfg)
            if o.status == "delivered" and prod.cost_price is None and prod.id not in missing:
                missing.append(prod.id)
    for s in win_spend:
        per_prod_spend[s.product_id] = per_prod_spend.get(s.product_id, 0.0) + s.amount
        per_day_spend[s.date] = per_day_spend.get(s.date, 0.0) + s.amount
    total_spend = sum(per_prod_spend.values())

    ids = set(per_prod) | {pid for pid in per_prod_spend if pid in prods}
    if product_id is not None and product_id in prods:
        ids.add(product_id)
    rows = [_row(per_prod.get(pid, _Acc()), per_prod_spend.get(pid, 0.0), cfg, prods[pid]) for pid in ids]
    rows.sort(key=lambda r: (-r.profit, r.product_name.lower()))

    daily = []
    for i in range(days):
        d = start + timedelta(days=i)
        acc = per_day.get(d, _Acc())
        sp = per_day_spend.get(d, 0.0)
        profit = acc.revenue - sp - acc.cogs - acc.shipping - acc.returns \
            - acc.revenue * cfg.cod_fee_percent / 100
        daily.append(DayRow(date=d.isoformat(), spend=_r2(sp), revenue=_r2(acc.revenue),
                            profit=_r2(profit), orders=acc.orders, delivered=acc.delivered))

    return ProfitReport(currency=currency, days=days, totals=_row(total, total_spend, cfg, None),
                        products=rows, daily=daily, missing_cost_products=missing)
