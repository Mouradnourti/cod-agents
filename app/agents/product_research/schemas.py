from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import Price, PriceRange, Source


class ProductResearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=200, description="Product name or niche")
    target_markets: list[str] = Field(default_factory=list, description="ISO-3166 alpha-2 codes")
    notes: str | None = None

    @field_validator("target_markets")
    @classmethod
    def _upper(cls, v: list[str]) -> list[str]:
        return [c.strip().upper() for c in v if c.strip()]


class DemandSignal(BaseModel):
    signal: str
    strength: Literal["low", "medium", "high"]
    source_url: str | None = None


class MarketSuggestion(BaseModel):
    country_code: str
    rationale: str


class ProductEvaluationDraft(BaseModel):
    """What the LLM produces: everything except `recommendation` and `sources`."""

    product_name: str
    product_score: int
    reasoning: str
    demand_signals: list[DemandSignal]
    price_range: PriceRange | None = None
    suggested_price: Price
    suggested_markets: list[MarketSuggestion]
    risks: list[str]


class ProductResearchOutput(ProductEvaluationDraft):
    product_score: int = Field(ge=0, le=100)
    recommendation: Literal["go", "test_small", "no_go"]
    sources: list[Source]
