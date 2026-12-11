from typing import Literal

from pydantic import BaseModel, Field

from app.core.schemas import Price

Intent = Literal["confirm", "cancel", "question", "unclear"]


class PendingOrder(BaseModel):
    order_id: str = Field(min_length=1)
    customer_name: str
    phone: str  # personal data: never logged unmasked, never sent to the LLM
    product_name: str
    quantity: int = Field(ge=1)
    total_price: Price
    delivery_city: str
    delivery_address: str | None = None


class ChatTurn(BaseModel):
    role: Literal["customer", "agent"]
    text: str


class OrderConfirmationInput(BaseModel):
    customer_message: str = Field(min_length=1)
    order: PendingOrder
    conversation_history: list[ChatTurn] = Field(default_factory=list)


class OrderReplyDraft(BaseModel):
    """LLM-facing model. Guardrails (code) decide what actually happens, not these fields."""

    intent: Intent
    confidence: float
    detected_language: str
    draft_reply: str
    reasoning: str
    model_requests_review: bool
    review_note: str | None = None


class OrderConfirmationOutput(BaseModel):
    order_id: str
    intent: Intent
    confidence: float
    detected_language: str
    draft_reply: str
    needs_human_review: bool
    review_reasons: list[str]
    reasoning: str
    auto_sent: bool = False
