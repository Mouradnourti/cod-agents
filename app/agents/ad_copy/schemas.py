from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import Price

Angle = Literal[
    "problem_solution", "social_proof", "curiosity", "price_value", "demonstration", "urgency"
]


class AgentValidationError(Exception):
    """The LLM output still failed deterministic validation after the retry."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Ad copy failed validation: " + "; ".join(errors))


class AdCopyInput(BaseModel):
    product_name: str = Field(min_length=1)
    product_description: str = Field(min_length=1)
    key_benefits: list[str] = Field(min_length=1)
    price: Price | None = None
    target_market: str = Field(min_length=2, max_length=2, description="ISO-3166 alpha-2")
    language: str = Field(min_length=2, description='Free text, e.g. "Darija", "Swahili", "French"')
    script_style: Literal["native", "latin"] = "native"  # latin = e.g. Arabizi
    tone: str = "ugc_casual"
    offer: str | None = None
    video_length_seconds: int = Field(default=30, ge=15, le=60)

    @field_validator("target_market")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


class Hook(BaseModel):
    text: str
    angle: Angle
    visual_direction: str


class Scene(BaseModel):
    start_s: int
    end_s: int
    visual: str
    voiceover: str
    on_screen_text: str | None = None


class VideoScript(BaseModel):
    format: Literal["9:16"] = "9:16"
    total_duration_seconds: int
    scenes: list[Scene]


class AdCopyOutput(BaseModel):
    """Also the LLM-facing model: counts/contiguity are checked in code, not in the schema."""

    language: str
    hooks: list[Hook]
    script: VideoScript
    cta: str
    caption: str
