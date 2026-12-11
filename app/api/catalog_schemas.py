"""Pydantic models for the Products and Orders endpoints. Money is float (rounded to 2)."""
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.analytics.risk import Risk
from app.api.schemas import RunResponse, RunSummary
from app.db.extra_stores import PLATFORMS  # noqa: F401

ProductStage = Literal["idea", "testing", "scaling", "paused", "killed"]
OrderStatus = Literal["new", "awaiting_reply", "confirmed", "cancelled", "no_answer", "shipped",
                      "delivered", "returned"]


# ---- products -----------------------------------------------------------------------------

class ProductSummary(BaseModel):
    research_runs: int = 0
    latest_score: int | None = None
    latest_recommendation: str | None = None
    ad_copy_runs: int = 0
    orders: int = 0
    confirmed_orders: int = 0
    delivered_orders: int = 0
    delivered_revenue: float = 0.0
    confirmation_rate: float | None = None
    delivery_rate: float | None = None


class ProductOut(BaseModel):
    id: uuid.UUID
    name: str
    niche: str | None = None
    stage: ProductStage
    target_markets: list[str]
    selling_price: float | None = None
    cost_price: float | None = None
    currency: str
    notes: str | None = None
    position: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    margin: float | None = None
    margin_multiple: float | None = None
    shipping_cost: float | None = None
    return_cost: float | None = None
    summary: ProductSummary


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    niche: str | None = Field(default=None, max_length=200)
    stage: ProductStage = "idea"
    target_markets: list[str] = Field(default_factory=list, max_length=30)
    selling_price: float | None = Field(default=None, ge=0)
    cost_price: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=1, max_length=8)
    notes: str | None = None
    position: int = 0
    shipping_cost: float | None = Field(default=None, ge=0)
    return_cost: float | None = Field(default=None, ge=0)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    niche: str | None = Field(default=None, max_length=200)
    stage: ProductStage | None = None
    target_markets: list[str] | None = Field(default=None, max_length=30)
    selling_price: float | None = Field(default=None, ge=0)
    cost_price: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=1, max_length=8)
    notes: str | None = None
    position: int | None = None
    shipping_cost: float | None = Field(default=None, ge=0)
    return_cost: float | None = Field(default=None, ge=0)


# ---- orders -------------------------------------------------------------------------------

class OrderOut(BaseModel):
    id: uuid.UUID
    external_id: str
    product_id: uuid.UUID | None = None
    product_name: str
    customer_name: str
    phone: str
    quantity: int
    total_price: float
    currency: str
    city: str
    address: str | None = None
    language: str | None = None
    status: OrderStatus
    contact_attempts: int
    last_contact_at: datetime | None = None
    conversation: list[dict[str, Any]]
    last_run_id: uuid.UUID | None = None
    notes: str | None = None
    ordered_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    courier: str | None = None
    tracking_number: str | None = None
    shipping_cost: float | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    returned_at: datetime | None = None
    phone_masked: str
    whatsapp_ready: bool
    risk: Risk = Field(default_factory=Risk)
    duplicate_of: str | None = None
    follow_up_due: bool = False


class OrderPage(BaseModel):
    items: list[OrderOut]
    total: int
    limit: int
    offset: int


class OrderCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=100)
    customer_name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=1, max_length=40)
    product_name: str = Field(min_length=1, max_length=200)
    product_id: uuid.UUID | None = None
    quantity: int = Field(default=1, ge=1)
    total_price: float = Field(ge=0)
    currency: str | None = Field(default=None, min_length=1, max_length=8)
    city: str = Field(min_length=1, max_length=120)
    address: str | None = None
    language: str | None = Field(default=None, max_length=24)
    status: OrderStatus = "new"
    notes: str | None = None
    ordered_at: datetime | None = None


class OrderPatch(BaseModel):
    status: OrderStatus | None = None
    notes: str | None = None
    language: str | None = Field(default=None, max_length=24)
    product_id: uuid.UUID | None = None
    city: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = None
    phone: str | None = Field(default=None, min_length=1, max_length=40)
    courier: str | None = Field(default=None, max_length=80)
    tracking_number: str | None = Field(default=None, max_length=120)
    shipping_cost: float | None = Field(default=None, ge=0)
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    returned_at: datetime | None = None


class OrderBulkIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    status: OrderStatus | None = None
    courier: str | None = Field(default=None, min_length=1, max_length=80)
    tracking_prefix: str | None = Field(default=None, min_length=1, max_length=60)

    @model_validator(mode="after")
    def _something_to_change(self):
        if self.status is None and self.courier is None and self.tracking_prefix is None:
            raise ValueError("send at least one of status, courier, tracking_prefix")
        return self


class OrderBulkOut(BaseModel):
    updated: int


class OrderImportRow(BaseModel):
    """One CSV row. Empty strings count as missing so spreadsheet exports validate cleanly."""
    external_id: str = Field(min_length=1, max_length=100)
    customer_name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=1, max_length=40)
    product_name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(default=1, ge=1)
    total_price: float = Field(ge=0)
    currency: str | None = Field(default=None, max_length=8)
    city: str = Field(min_length=1, max_length=120)
    address: str | None = None
    language: str | None = Field(default=None, max_length=24)
    status: OrderStatus | None = None
    notes: str | None = None
    ordered_at: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def _blank_is_missing(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = {}
        for k, v in data.items():
            if isinstance(v, str):
                v = v.strip()
                if v == "":
                    continue
            elif v is None:
                continue
            out[k] = v
        return out


class OrderImportRequest(BaseModel):
    # Rows stay raw dicts so one malformed row is reported in `errors` instead of failing the batch.
    rows: list[dict[str, Any]] = Field(max_length=2000)
    update_existing: bool = True


class ImportRowError(BaseModel):
    row: int  # 1-based position in `rows`
    external_id: str | None = None
    message: str


class OrderImportResult(BaseModel):
    created: int = 0
    updated: int = 0
    skipped: int = 0
    flagged: int = 0  # imported/updated orders whose phone is blocked or high-risk (never rejected)
    errors: list[ImportRowError] = Field(default_factory=list)


ContactKind = Literal["confirmation", "followup", "shipped", "delivery_day", "review_request"]


class ContactOut(BaseModel):
    message: str
    whatsapp_url: str
    language: str
    kind: ContactKind = "confirmation"
    warning: str | None = None  # set when the customer is blocked / high risk


class ReplyIn(BaseModel):
    customer_message: str = Field(min_length=1, max_length=2000)


class ReplyOut(BaseModel):
    order: OrderOut
    run: RunResponse[dict[str, Any]]


class OrderStats(BaseModel):
    days: int
    total: int
    by_status: dict[str, int]
    pending_contact: int
    awaiting_reply: int
    confirmation_rate: float | None
    delivery_rate: float | None
    delivered_revenue: float
    currency: str


# ---- customers ----------------------------------------------------------------------------

class CustomerOut(BaseModel):
    phone_key: str
    phone_masked: str
    name: str
    city: str
    orders: int
    delivered: int
    returned: int
    cancelled: int
    revenue: float
    last_order_at: datetime | None = None
    risk: Risk
    blocked: bool


class CustomerPage(BaseModel):
    items: list[CustomerOut]
    total: int


class CustomerDetail(BaseModel):
    customer: CustomerOut
    orders: list[OrderOut]


class BlockIn(BaseModel):
    reason: str = Field(default="", max_length=500)


# ---- ad spend -----------------------------------------------------------------------------

AdPlatform = Literal["facebook", "instagram", "tiktok", "snapchat", "google", "other"]


class AdSpendIn(BaseModel):
    date: date
    product_id: uuid.UUID
    platform: AdPlatform
    amount: float = Field(ge=0, le=1_000_000_000)
    note: str | None = Field(default=None, max_length=500)


class AdSpendOut(BaseModel):
    id: uuid.UUID
    date: date
    product_id: uuid.UUID
    product_name: str | None = None
    platform: str
    amount: float
    currency: str | None = None
    note: str | None = None
    created_at: datetime | None = None


class AdSpendImportRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(max_length=5000)


class AdSpendImportResult(BaseModel):
    created: int = 0
    updated: int = 0
    errors: list[ImportRowError] = Field(default_factory=list)


class SearchOut(BaseModel):
    orders: list[OrderOut]
    products: list[ProductOut]
    customers: list[CustomerOut]
    runs: list[RunSummary]
