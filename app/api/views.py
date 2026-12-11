"""Pure helpers behind the dashboard endpoints: run headlines and stats aggregation."""
from datetime import datetime, timedelta, timezone
from typing import Any

from app.api.schemas import DayCount, RunSummary, StatsOut
from app.audit.reader import UsageRow
from app.core.config import MODEL_PRICES_USD_PER_MTOK
from app.db.run_store import RunRecord

_DONE_OK = ("succeeded", "reviewed", "needs_review")
_FINISHED = _DONE_OK + ("failed",)


def build_headline(rec: RunRecord) -> str:
    """Short human label for a run. Never raises: falls back to the request type."""
    try:
        inp: dict[str, Any] = rec.input or {}
        out: dict[str, Any] = rec.output or {}
        rt = rec.request_type
        if rt == "new_product":
            name = out.get("product_name") or inp.get("query") or rt
            if "recommendation" in out:
                return f"{name} — {out['recommendation']} ({out.get('product_score')})"
            return str(name)
        if rt == "generate_ad_copy":
            return f"{inp.get('product_name') or rt} · {out.get('language') or inp.get('language') or '?'}"
        if rt == "handle_whatsapp_message":
            order_id = out.get("order_id") or (inp.get("order") or {}).get("order_id") or "?"
            if "intent" in out:
                return f"Order {order_id} · {out['intent']} ({float(out.get('confidence', 0)) * 100:.0f}%)"
            return f"Order {order_id}"
        if rt == "analyze_campaign":
            if out:
                return f"{len(out.get('ad_metrics') or [])} ads · {len(out.get('underperformers') or [])} flagged"
            return rt
        return rt
    except Exception:
        return rec.request_type


def to_summary(rec: RunRecord) -> RunSummary:
    return RunSummary(
        run_id=rec.id, request_type=rec.request_type, status=rec.status, error_type=rec.error_type,
        error=rec.error, review_status=rec.review_status, product_id=rec.product_id,
        order_id=rec.order_id, created_at=rec.created_at,
        updated_at=rec.updated_at, headline=build_headline(rec),
    )


def _cost(model: str | None, in_tok: int, out_tok: int) -> float:
    prices = MODEL_PRICES_USD_PER_MTOK.get(model or "")
    if prices is None:
        return 0.0
    return (in_tok * prices[0] + out_tok * prices[1]) / 1_000_000


def build_stats(
    *, days: int, runs: list[tuple[str, str, datetime]], usage: list[UsageRow],
    needs_review_open: int, model: str, llm_kind: str, demo_mode: bool,
    today: datetime | None = None,
) -> StatsOut:
    today = (today or datetime.now(timezone.utc)).astimezone(timezone.utc)
    by_status: dict[str, int] = {}
    by_type: dict[str, int] = {}
    per_day: dict[str, int] = {}
    for i in range(days - 1, -1, -1):
        per_day[(today - timedelta(days=i)).strftime("%Y-%m-%d")] = 0
    for rt, status, created in runs:
        by_status[status] = by_status.get(status, 0) + 1
        by_type[rt] = by_type.get(rt, 0) + 1
        key = created.astimezone(timezone.utc).strftime("%Y-%m-%d")
        if key in per_day:
            per_day[key] += 1
    finished = sum(n for s, n in by_status.items() if s in _FINISHED)
    ok = sum(n for s, n in by_status.items() if s in _DONE_OK)
    in_tok = sum(u.input_tokens for u in usage)
    out_tok = sum(u.output_tokens for u in usage)
    cost_by_agent: dict[str, float] = {}
    for u in usage:
        c = _cost(u.model, u.input_tokens, u.output_tokens)
        if c:
            cost_by_agent[u.agent_name] = cost_by_agent.get(u.agent_name, 0.0) + c
    note = "Estimate from token counts; excludes web-search fees."
    if llm_kind == "fake":
        note += " Demo answers are free."
    return StatsOut(
        days=days, total_runs=len(runs), by_status=by_status, by_type=by_type,
        needs_review_open=needs_review_open,
        success_rate=(ok / finished) if finished else None,
        input_tokens=in_tok, output_tokens=out_tok,
        estimated_cost_usd=round(sum(cost_by_agent.values()), 6),
        cost_by_agent={k: round(v, 6) for k, v in cost_by_agent.items()},
        runs_per_day=[DayCount(date=d, count=c) for d, c in per_day.items()],
        model=model, llm_kind=llm_kind, demo_mode=demo_mode, cost_note=note,  # type: ignore[arg-type]
    )


def window_start(days: int, now: datetime | None = None) -> datetime:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
