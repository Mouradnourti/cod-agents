"""Runtime-editable business settings (unlike the .env settings, which only seed the first values)."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import Settings

LANGUAGES = ("darija_latin", "darija_arabic", "french", "english", "swahili", "arabic")


def _clean_cc(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip().lstrip("+")
        if not (v.isdigit() and 1 <= len(v) <= 4):
            raise ValueError("phone_country_code must be 1-4 digits, e.g. 212")
    return v


class BusinessSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shop_name: str = Field(default="our shop", min_length=1, max_length=80)
    currency: str = Field(default="MAD", min_length=1, max_length=8)
    phone_country_code: str = "212"
    default_language: str = "darija_latin"
    followup_after_hours: int = Field(default=24, ge=1, le=168)
    max_contact_attempts: int = Field(default=3, ge=1, le=10)
    default_shipping_cost: float = Field(default=25.0, ge=0, le=1_000_000)
    default_return_cost: float = Field(default=15.0, ge=0, le=1_000_000)
    cod_fee_percent: float = Field(default=0.0, ge=0, le=100)
    ship_reminder_hours: int = Field(default=24, ge=1, le=720)
    risk_block_returns: int = Field(default=2, ge=1, le=20)

    _cc = field_validator("phone_country_code", mode="before")(_clean_cc)

    @field_validator("default_language")
    @classmethod
    def _lang(cls, v: str) -> str:
        if v not in LANGUAGES:
            raise ValueError(f"default_language must be one of {', '.join(LANGUAGES)}")
        return v

    @classmethod
    def defaults_from_env(cls, s: Settings) -> "BusinessSettings":
        lang = s.default_message_language if s.default_message_language in LANGUAGES else "darija_latin"
        return cls(shop_name=s.shop_name or "our shop", currency=s.default_currency,
                   phone_country_code=_clean_cc(s.default_phone_country_code) or "212",
                   default_language=lang)


class BusinessSettingsPatch(BaseModel):
    """Partial update: only the fields that are sent change."""
    model_config = ConfigDict(extra="forbid")

    shop_name: str | None = None
    currency: str | None = None
    phone_country_code: str | None = None
    default_language: str | None = None
    followup_after_hours: int | None = None
    max_contact_attempts: int | None = None
    default_shipping_cost: float | None = None
    default_return_cost: float | None = None
    cod_fee_percent: float | None = None
    ship_reminder_hours: int | None = None
    risk_block_returns: int | None = None
