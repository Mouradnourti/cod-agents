import uuid
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

from app.audit.reader import LogOut, LogPage  # noqa: F401  (re-export)

T = TypeVar("T")


class RunResponse(BaseModel, Generic[T]):
    run_id: uuid.UUID
    status: str
    result: T | None = None
    error: str | None = None
    review: dict[str, Any] | None = None
    review_status: str | None = None
    input: dict[str, Any] | None = None  # stored run input (GET run / review only)
    product_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None


class RunSummary(BaseModel):
    run_id: uuid.UUID
    request_type: str
    status: str
    error_type: str | None = None
    error: str | None = None
    review_status: str | None = None
    product_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    headline: str


class RunPage(BaseModel):
    items: list[RunSummary]
    total: int
    limit: int
    offset: int


class ReviewAction(BaseModel):
    action: Literal["approve", "reject"]
    final_reply: str | None = Field(default=None, min_length=1, max_length=1000)
    note: str | None = Field(default=None, max_length=2000)


class DayCount(BaseModel):
    date: str  # YYYY-MM-DD
    count: int


class StatsOut(BaseModel):
    days: int
    total_runs: int
    by_status: dict[str, int]
    by_type: dict[str, int]
    needs_review_open: int
    success_rate: float | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    cost_by_agent: dict[str, float]
    runs_per_day: list[DayCount]
    model: str
    llm_kind: Literal["real", "fake"]
    demo_mode: bool
    cost_note: str


class PublicConfig(BaseModel):
    version: str
    demo_mode: bool
    llm_kind: Literal["real", "fake"]
    model: str
    whatsapp_auto_send: bool
    order_confidence_threshold: float
    order_auto_handle_cancel: bool
    default_phone_country_code: str = "212"
    default_currency: str = "MAD"
    default_message_language: str = "darija_latin"
