"""Follow-up rules. Pure."""
from datetime import datetime, timedelta, timezone
from typing import Literal

FollowUp = Literal["due", "exhausted"]


def as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def follow_up_state(status: str, last_contact_at: datetime | None, attempts: int, now: datetime,
                    after_hours: int, max_attempts: int) -> FollowUp | None:
    """`due` when an awaiting_reply order has been quiet for longer than `after_hours` and attempts are left;
    `exhausted` (suggest marking no_answer) when it is overdue but attempts >= max; otherwise None."""
    if status != "awaiting_reply" or last_contact_at is None:
        return None
    if as_utc(now) - as_utc(last_contact_at) <= timedelta(hours=after_hours):
        return None
    return "due" if attempts < max_attempts else "exhausted"
