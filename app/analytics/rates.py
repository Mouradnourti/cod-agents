"""Confirmation / delivery rate definitions (shared by v0.3 stats and the v0.4 profit engine)."""
CONFIRMED_SIDE = ("confirmed", "shipped", "delivered", "returned")
REJECTED_SIDE = ("cancelled", "no_answer")
SHIPPED_SIDE = ("shipped", "delivered", "returned")


def rates(by_status: dict[str, int]) -> tuple[float | None, float | None]:
    """(confirmation_rate, delivery_rate); None when the denominator is 0.

    confirmation = (confirmed+shipped+delivered+returned) / (that + cancelled + no_answer)
    delivery     = delivered / (delivered + returned)
    """
    pos = sum(by_status.get(s, 0) for s in CONFIRMED_SIDE)
    neg = sum(by_status.get(s, 0) for s in REJECTED_SIDE)
    deliv, ret = by_status.get("delivered", 0), by_status.get("returned", 0)
    return ((pos / (pos + neg)) if pos + neg else None,
            (deliv / (deliv + ret)) if deliv + ret else None)
