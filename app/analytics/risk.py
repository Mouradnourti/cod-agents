"""Customer risk assessment. Pure: takes a phone's order history, returns a Risk."""
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field

Level = Literal["low", "medium", "high", "blocked"]


class Risk(BaseModel):
    level: Level = "low"
    score: int = Field(default=0, ge=0, le=100)
    reasons: list[str] = Field(default_factory=list)
    orders: int = 0
    delivered: int = 0
    returned: int = 0
    cancelled: int = 0
    no_answer: int = 0


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def assess(history: Iterable[Any], blocked: bool = False, block_returns: int = 2) -> Risk:
    """Rules, in order:
    1. blocked phone -> blocked
    2. returned + cancelled-after-ship >= block_returns -> high
    3. any return, or 2+ cancels/no-answers -> medium
    4. 1+ delivered and no problems -> low ("Trusted repeat customer"); otherwise low.

    `history` is the phone's other orders (objects with `.status` and `.shipped_at`). A "cancelled after
    confirm" order is a cancelled one that had already shipped (the courier ran into a refusal).
    Score bands (monotone with level): low 0-29, medium 40-65, high 70-95, blocked 100.
    """
    orders = list(history)
    by = {"delivered": 0, "returned": 0, "cancelled": 0, "no_answer": 0}
    cancelled_after_confirm = 0
    for o in orders:
        st = getattr(o, "status", None)
        if st in by:
            by[st] += 1
        if st == "cancelled" and getattr(o, "shipped_at", None) is not None:
            cancelled_after_confirm += 1
    ret, canc, noans, deliv = by["returned"], by["cancelled"], by["no_answer"], by["delivered"]
    facts = dict(orders=len(orders), delivered=deliv, returned=ret, cancelled=canc, no_answer=noans)

    reasons: list[str] = []
    if ret:
        reasons.append(_plural(ret, "returned order"))
    if canc:
        reasons.append(_plural(canc, "cancelled order"))
    if noans:
        reasons.append(f"{noans} no-answer" if noans == 1 else f"{noans} no-answers")

    if blocked:
        return Risk(level="blocked", score=100, reasons=["On your blocklist", *reasons], **facts)
    bad_core = ret + cancelled_after_confirm
    if bad_core >= max(1, block_returns):
        return Risk(level="high", score=min(95, 70 + 5 * (bad_core - block_returns)),
                    reasons=reasons, **facts)
    if ret or canc + noans >= 2:
        return Risk(level="medium", score=min(65, 40 + 5 * (ret + canc + noans - 1)),
                    reasons=reasons, **facts)
    if deliv >= 1 and not (canc or noans):
        return Risk(level="low", score=0, reasons=["Trusted repeat customer"], **facts)
    return Risk(level="low", score=min(29, 5 * (canc + noans)) if (canc or noans) else 0,
                reasons=reasons, **facts)
