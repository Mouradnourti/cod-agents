from pydantic import BaseModel


class Price(BaseModel):
    amount: float
    currency: str  # ISO-4217, e.g. "MAD", "KES", "USD"


class PriceRange(BaseModel):
    min: float
    max: float
    currency: str


class Source(BaseModel):
    title: str
    url: str
