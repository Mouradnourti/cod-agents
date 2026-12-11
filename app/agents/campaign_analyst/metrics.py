"""Pure metric and rule functions for the Campaign Analyst (no I/O, no LLM)."""
from collections.abc import Callable, Iterable
from datetime import date
from statistics import median

from app.agents.campaign_analyst.schemas import (
    AdMetrics,
    AdPerformanceRow,
    GroupMetrics,
    RuleFlag,
    Severity,
    Totals,
)

CTR_WATCH_BELOW = 0.008  # 0.8%
CONFIRMATION_WATCH_BELOW = 0.5  # 50%
PAUSE_COST_FACTOR = 1.5
REDUCE_COST_FACTOR = 1.0

_SEVERITY_RANK: dict[Severity, int] = {"watch": 0, "reduce": 1, "pause": 2}


def _div(a: float, b: float) -> float | None:
    return None if b == 0 else a / b


def _r(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


def block_fields(rows: Iterable[AdPerformanceRow]) -> dict:
    """Sums over rows plus derived rates. Money rounded to 2 decimals, rates to 4."""
    rows = list(rows)
    spend = sum(r.spend for r in rows)
    impressions = sum(r.impressions for r in rows)
    clicks = sum(r.clicks for r in rows)
    orders = sum(r.orders for r in rows)
    confirmed = sum(r.confirmed_orders for r in rows)
    delivered = sum(r.delivered_orders for r in rows)
    revenue = sum(r.revenue_delivered for r in rows)
    return {
        "spend": round(spend, 2), "impressions": impressions, "clicks": clicks,
        "orders": orders, "confirmed_orders": confirmed, "delivered_orders": delivered,
        "revenue_delivered": round(revenue, 2),
        "ctr": _r(_div(clicks, impressions), 4),
        "cpc": _r(_div(spend, clicks), 2),
        "cost_per_order": _r(_div(spend, orders), 2),
        "confirmation_rate": _r(_div(confirmed, orders), 4),
        # DECISION: delivery_rate = delivered / confirmed (COD funnel: order -> confirmed -> delivered).
        "delivery_rate": _r(_div(delivered, confirmed), 4),
        "cost_per_delivered": _r(_div(spend, delivered), 2),
        "roas": _r(_div(revenue, spend), 4),
    }


def filter_rows(rows: Iterable[AdPerformanceRow], platform: str | None = None,
                date_from: date | None = None, date_to: date | None = None) -> list[AdPerformanceRow]:
    """Inclusive date bounds."""
    return [
        r for r in rows
        if (platform is None or r.platform == platform)
        and (date_from is None or r.date >= date_from)
        and (date_to is None or r.date <= date_to)
    ]


def compute_ad_metrics(rows: Iterable[AdPerformanceRow]) -> list[AdMetrics]:
    """One AdMetrics per ad_id, in order of first appearance."""
    by_ad: dict[str, list[AdPerformanceRow]] = {}
    for r in rows:
        by_ad.setdefault(r.ad_id, []).append(r)
    return [
        AdMetrics(ad_id=ad_id, ad_name=g[0].ad_name, platform=g[0].platform,
                  hook=g[0].hook, angle=g[0].angle, **block_fields(g))
        for ad_id, g in by_ad.items()
    ]


def compute_totals(rows: Iterable[AdPerformanceRow]) -> Totals:
    rows = list(rows)
    currencies = {r.currency for r in rows}
    currency = currencies.pop() if len(currencies) == 1 else "MIXED"
    return Totals(currency=currency, **block_fields(rows))


def compute_group_metrics(rows: Iterable[AdPerformanceRow],
                          key: Callable[[AdPerformanceRow], str]) -> list[GroupMetrics]:
    """Aggregate by a row attribute (hook or angle), highest spend first."""
    groups: dict[str, list[AdPerformanceRow]] = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    out = [
        GroupMetrics(name=name, ad_count=len({r.ad_id for r in g}), **block_fields(g))
        for name, g in groups.items()
    ]
    return sorted(out, key=lambda m: -m.spend)


def hook_metrics(rows: Iterable[AdPerformanceRow]) -> list[GroupMetrics]:
    return compute_group_metrics(rows, lambda r: r.hook)


def angle_metrics(rows: Iterable[AdPerformanceRow]) -> list[GroupMetrics]:
    return compute_group_metrics(rows, lambda r: r.angle)


def resolve_target(ads: Iterable[AdMetrics], target: float | None) -> float | None:
    """Explicit target wins; otherwise the median cost_per_delivered of ads with deliveries."""
    if target is not None:
        return target
    costs = [a.cost_per_delivered for a in ads if a.cost_per_delivered is not None]
    return round(median(costs), 2) if costs else None


def compute_rule_flags(ads: Iterable[AdMetrics], target: float | None,
                       min_spend: float) -> list[RuleFlag]:
    """Rule-based flags. Only ads with spend >= min_spend are judged.

    One flag per ad: all matching reasons, severity = the most severe rule that fired.
    """
    flags: list[RuleFlag] = []
    for a in ads:
        if a.spend < min_spend:
            continue
        reasons: list[str] = []
        severity: Severity = "watch"

        def hit(sev: Severity, reason: str) -> None:
            nonlocal severity
            reasons.append(reason)
            if _SEVERITY_RANK[sev] > _SEVERITY_RANK[severity]:
                severity = sev

        if a.delivered_orders == 0:
            hit("pause", f"Spent {a.spend:.2f} with zero delivered orders.")
        elif target is not None and a.cost_per_delivered is not None:
            if a.cost_per_delivered > PAUSE_COST_FACTOR * target:
                hit("pause", f"Cost per delivered order {a.cost_per_delivered:.2f} is more than "
                             f"{PAUSE_COST_FACTOR}x the target {target:.2f}.")
            elif a.cost_per_delivered > REDUCE_COST_FACTOR * target:
                hit("reduce", f"Cost per delivered order {a.cost_per_delivered:.2f} is above "
                              f"the target {target:.2f}.")
        if a.ctr is not None and a.ctr < CTR_WATCH_BELOW:
            hit("watch", f"CTR {a.ctr:.2%} is below {CTR_WATCH_BELOW:.1%}: weak hook or creative.")
        if a.confirmation_rate is not None and a.confirmation_rate < CONFIRMATION_WATCH_BELOW:
            hit("watch", f"Confirmation rate {a.confirmation_rate:.0%} is below "
                         f"{CONFIRMATION_WATCH_BELOW:.0%}: lead quality / confirmation script problem.")
        if reasons:
            flags.append(RuleFlag(ad_id=a.ad_id, reasons=reasons, severity=severity))
    return flags
