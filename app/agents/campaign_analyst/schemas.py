from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Platform = Literal["meta", "tiktok"]
Severity = Literal["pause", "reduce", "watch"]


class NoDataError(Exception):
    """No ad performance rows are left after loading/filtering."""


class AdPerformanceRow(BaseModel):
    """One ad on one day. Also the shape the real Meta/TikTok loaders must produce."""

    date: date
    platform: Platform
    campaign_id: str
    ad_id: str
    ad_name: str
    hook: str
    angle: str
    spend: float = Field(ge=0)
    impressions: int = Field(ge=0)
    clicks: int = Field(ge=0)
    orders: int = Field(ge=0)
    confirmed_orders: int = Field(ge=0)
    delivered_orders: int = Field(ge=0)
    revenue_delivered: float = Field(ge=0)
    currency: str = "USD"


class CampaignAnalysisInput(BaseModel):
    source: Literal["mock", "inline"] = "mock"
    rows: list[AdPerformanceRow] | None = None
    platform: Platform | None = None
    date_from: date | None = None
    date_to: date | None = None
    target_cost_per_delivered: float | None = Field(default=None, gt=0)
    min_spend_for_judgement: float = Field(default=20.0, ge=0)

    @model_validator(mode="after")
    def _inline_needs_rows(self):
        if self.source == "inline" and not self.rows:
            raise ValueError("rows are required when source is 'inline'")
        return self


class MetricBlock(BaseModel):
    """Raw sums plus derived rates. Rates are None when the denominator is zero."""

    spend: float
    impressions: int
    clicks: int
    orders: int
    confirmed_orders: int
    delivered_orders: int
    revenue_delivered: float
    ctr: float | None = None  # clicks / impressions
    cpc: float | None = None  # spend / clicks
    cost_per_order: float | None = None  # spend / orders
    confirmation_rate: float | None = None  # confirmed / orders
    delivery_rate: float | None = None  # delivered / confirmed
    cost_per_delivered: float | None = None  # spend / delivered
    roas: float | None = None  # revenue_delivered / spend


class AdMetrics(MetricBlock):
    ad_id: str
    ad_name: str
    platform: Platform
    hook: str
    angle: str


class GroupMetrics(MetricBlock):
    name: str
    ad_count: int


class Totals(MetricBlock):
    currency: str  # "MIXED" if rows disagree


class RuleFlag(BaseModel):
    ad_id: str
    reasons: list[str]
    severity: Severity


class AnalysisTables(BaseModel):
    """The computed tables handed to the LLM (it never sees raw rows)."""

    period_start: date
    period_end: date
    target_cost_per_delivered: float | None
    min_spend_for_judgement: float
    totals: Totals
    ads: list[AdMetrics]
    hooks: list[GroupMetrics]
    angles: list[GroupMetrics]
    rule_flags: list[RuleFlag]


class BudgetMove(BaseModel):
    from_ad_id: str | None = None  # None = new/unallocated budget
    to_ad_id: str
    percent_of_from_budget: float
    rationale: str


class WinnerInsight(BaseModel):
    name: str  # a hook text or an angle exactly as it appears in the tables
    rationale: str


class CampaignInsightDraft(BaseModel):
    budget_reallocation: list[BudgetMove]
    winning_hook: WinnerInsight | None = None
    winning_angle: WinnerInsight | None = None
    extra_flags: list[RuleFlag] = Field(default_factory=list)
    summary: str
    recommendations: list[str]


class CampaignAnalysisOutput(BaseModel):
    period_start: date
    period_end: date
    target_cost_per_delivered: float | None
    totals: Totals
    ad_metrics: list[AdMetrics]
    hook_metrics: list[GroupMetrics]
    angle_metrics: list[GroupMetrics]
    underperformers: list[RuleFlag]
    budget_reallocation: list[BudgetMove]
    winning_hook: WinnerInsight | None = None
    winning_angle: WinnerInsight | None = None
    summary: str
    recommendations: list[str]
