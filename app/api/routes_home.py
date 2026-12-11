"""Today (E7) and global search (E8)."""
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.analytics.duplicates import order_time
from app.analytics.followup import as_utc
from app.analytics.insights import OrderInsights
from app.api.catalog_schemas import SearchOut
from app.api.catalog_views import build_insights, to_order_out
from app.api.deps import (
    get_ad_spend_store, get_blocklist_store, get_business_settings, get_order_store, get_product_store,
    get_runner,
)
from app.api.routes_customers import list_customer_outs
from app.api.routes_profit import build_profit_report
from app.api.routes_products import _out as product_out
from app.api.views import to_summary
from app.core.business import BusinessSettings
from app.db.extra_stores import AdSpendStore, BlocklistStore
from app.db.order_store import OrderRecord, OrderStore
from app.db.product_store import ProductStore
from app.orchestrator.runner import OrchestratorRunner

router = APIRouter(tags=["home"])

MAX_ITEMS = 8
PRODUCT_ALERT_DAYS = 14


class TodayItem(BaseModel):
    kind: Literal["order", "run", "product"]
    id: str
    title: str
    subtitle: str
    action: Literal["contact", "followup", "reply", "review", "ship", "open", "research"]


class TodaySection(BaseModel):
    key: str
    title: str
    hint: str
    severity: Literal["info", "warn", "danger"]
    count: int
    items: list[TodayItem] = Field(default_factory=list)


class TodayOut(BaseModel):
    generated_at: datetime
    counts: dict[str, int]
    sections: list[TodaySection]


def _money(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.2f}"


def _order_item(o: OrderRecord, action: str, extra: str = "") -> TodayItem:
    sub = f"{o.product_name} x{o.quantity} · {_money(o.total_price)} {o.currency} · {o.city}"
    return TodayItem(kind="order", id=str(o.id), title=f"#{o.external_id} · {o.customer_name}",
                     subtitle=f"{sub} · {extra}" if extra else sub, action=action)  # type: ignore[arg-type]


def _ago(now: datetime, t: datetime | None) -> str:
    if t is None:
        return "never"
    h = int((as_utc(now) - as_utc(t)).total_seconds() // 3600)
    return f"{h}h ago" if h < 48 else f"{h // 24}d ago"


def build_today(orders: list[OrderRecord], insights: OrderInsights, bs: BusinessSettings,
                runs_needing_review: tuple[list[Any], int], products: list[Any], profit14: Any,
                now: datetime) -> TodayOut:
    floor = datetime.min.replace(tzinfo=timezone.utc)

    def oldest_first(xs):
        return sorted(xs, key=lambda o: order_time(o) or floor)

    to_contact = oldest_first(o for o in orders if o.status == "new")
    due = sorted((o for o in orders if insights.follow_up(o) == "due"),
                 key=lambda o: o.last_contact_at or floor)
    exhausted = sorted((o for o in orders if insights.follow_up(o) == "exhausted"),
                       key=lambda o: o.last_contact_at or floor)
    cutoff = as_utc(now) - timedelta(hours=bs.ship_reminder_hours)
    to_ship = sorted((o for o in orders if o.status == "confirmed"
                      and as_utc(o.updated_at or o.last_contact_at or o.created_at or now) < cutoff),
                     key=lambda o: o.updated_at or floor)
    risky: list[tuple[OrderRecord, str]] = []
    for o in oldest_first(o for o in orders if o.status in ("new", "awaiting_reply")):
        r, dup = insights.risk_for(o), insights.duplicate_of(o)
        why = []
        if r.level in ("high", "blocked"):
            why.append(f"{r.level} risk" + (f" ({'; '.join(r.reasons)})" if r.reasons else ""))
        if dup:
            why.append(f"possible duplicate of #{dup}")
        if why:
            risky.append((o, ", ".join(why)))

    review_runs, review_total = runs_needing_review
    review_items = [TodayItem(kind="run", id=str(r.id), title=to_summary(r).headline,
                              subtitle="A reply is waiting for your approval", action="review")
                    for r in review_runs[:MAX_ITEMS]]

    alerts: dict[Any, list[str]] = {}
    names = {p.id: p for p in products}
    for row in profit14.products:
        p = names.get(row.product_id)
        if p is not None and p.stage in ("testing", "scaling") and row.verdict in ("kill", "fix"):
            alerts.setdefault(p.id, []).append(f"{row.verdict.upper()}: {row.verdict_reason}")
    for p in products:
        if p.cost_price is None and p.stage != "killed":
            alerts.setdefault(p.id, []).append("Cost price is missing, so profit can't be computed.")
    alert_items = [TodayItem(kind="product", id=str(pid), title=names[pid].name,
                             subtitle=" ".join(msgs), action="open") for pid, msgs in alerts.items()]

    def section(key, title, hint, severity, items, count=None):
        return TodaySection(key=key, title=title, hint=hint, severity=severity,
                            count=len(items) if count is None else count, items=items[:MAX_ITEMS])

    sections = [
        section("to_contact", "New orders to contact", "Send the confirmation message on WhatsApp.",
                "info", [_order_item(o, "contact", f"ordered {_ago(now, order_time(o))}") for o in to_contact]),
        section("follow_ups", "Follow-ups due",
                f"No reply for over {bs.followup_after_hours}h: send a reminder.", "warn",
                [_order_item(o, "followup", f"last contact {_ago(now, o.last_contact_at)}, "
                                            f"attempt {o.contact_attempts}/{bs.max_contact_attempts}")
                 for o in due]),
        section("suggest_no_answer", "Mark as no answer?",
                f"Contacted {bs.max_contact_attempts} times with no reply.", "info",
                [_order_item(o, "open", f"{o.contact_attempts} attempts, last {_ago(now, o.last_contact_at)}")
                 for o in exhausted]),
        section("inbox_review", "Replies to review", "The assistant wants your OK before answering.",
                "warn", review_items, count=review_total),
        section("to_ship", "Confirmed, not shipped yet",
                f"Confirmed over {bs.ship_reminder_hours}h ago: hand them to the courier.", "warn",
                [_order_item(o, "ship", f"confirmed {_ago(now, o.updated_at)}") for o in to_ship]),
        section("risky_orders", "Risky orders", "High-risk or blocked phones, and possible duplicates.",
                "danger", [_order_item(o, "open", why) for o, why in risky]),
        section("product_alerts", "Product alerts",
                f"Losing products over {PRODUCT_ALERT_DAYS} days, and products without a cost price.",
                "warn", alert_items),
    ]
    return TodayOut(generated_at=now, counts={s.key: s.count for s in sections}, sections=sections)


@router.get("/today", response_model=TodayOut)
def today(
    store: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    products: ProductStore = Depends(get_product_store),
    ad_spend: AdSpendStore = Depends(get_ad_spend_store),
    runner: OrchestratorRunner = Depends(get_runner),
    bs: BusinessSettings = Depends(get_business_settings),
):
    now = datetime.now(timezone.utc)
    insights = build_insights(store, blocklist, bs, now)
    orders = [o for g in insights.groups.values() for o in g]
    recs, total = runner.store.list(status="needs_review", limit=MAX_ITEMS)
    profit14 = build_profit_report(store, products, ad_spend, bs, days=PRODUCT_ALERT_DAYS, now=now)
    return build_today(orders, insights, bs, (recs, total), products.list(), profit14, now)


@router.get("/search", response_model=SearchOut)
def search(
    q: str = Query(min_length=2, max_length=100),
    store: OrderStore = Depends(get_order_store),
    blocklist: BlocklistStore = Depends(get_blocklist_store),
    products: ProductStore = Depends(get_product_store),
    runner: OrchestratorRunner = Depends(get_runner),
    bs: BusinessSettings = Depends(get_business_settings),
):
    needle = q.strip().lower()
    insights = build_insights(store, blocklist, bs)
    order_recs, _ = store.list(q=q, limit=5)
    prod_recs = [p for p in products.list()
                 if needle in p.name.lower() or needle in (p.niche or "").lower()][:5]
    runs, _ = runner.store.list(limit=500)
    def run_text(r) -> str:  # request type + headline + the main input text the owner typed
        inp = r.input or {}
        return " ".join([r.request_type, to_summary(r).headline,
                         str(inp.get("query") or inp.get("product_name") or "")]).lower()

    run_hits = [to_summary(r) for r in runs
                if str(r.id).startswith(needle) or needle in run_text(r)][:5]
    return SearchOut(
        orders=[to_order_out(o, bs.phone_country_code, insights) for o in order_recs],
        products=[product_out(p, runner, store) for p in prod_recs],
        customers=list_customer_outs(insights, q)[:5],
        runs=run_hits)
