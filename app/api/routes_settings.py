"""Runtime-editable settings: business settings (E1) and message templates (E5)."""
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import (
    get_business_settings, get_business_store, get_order_store, get_template_store, load_business,
)
from app.core.business import LANGUAGES, BusinessSettings, BusinessSettingsPatch
from app.core.config import Settings, get_settings
from app.db.extra_stores import BusinessStore, TemplateStore
from app.db.order_store import OrderRecord, OrderStore
from app.integrations.message_templates import (
    KINDS, default_body, render_body, unknown_placeholders,
)

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/business", response_model=BusinessSettings)
def get_business(bs: BusinessSettings = Depends(get_business_settings)):
    return bs


@router.put("/business", response_model=BusinessSettings)
def put_business(
    body: BusinessSettingsPatch,
    store: BusinessStore = Depends(get_business_store),
    settings: Settings = Depends(get_settings),
):
    patch = body.model_dump(exclude_unset=True)
    nulls = [k for k, v in patch.items() if v is None]
    if nulls:
        raise HTTPException(status_code=422, detail=f"{', '.join(nulls)} cannot be null")
    current = load_business(store, settings).model_dump()
    try:
        merged = BusinessSettings.model_validate({**current, **patch})
    except Exception as e:  # pydantic ValidationError -> same 422 shape FastAPI uses
        from pydantic import ValidationError
        if isinstance(e, ValidationError):
            raise HTTPException(status_code=422, detail=[
                {"loc": ["body", *err["loc"]], "msg": err["msg"], "type": err["type"]}
                for err in e.errors(include_url=False, include_context=False, include_input=False)
            ]) from e
        raise
    store.set(merged.model_dump())
    return merged


# ---- message templates (E5) ----------------------------------------------------------------

TemplateKind = Literal["confirmation", "followup", "shipped", "delivery_day", "review_request"]
TemplateLanguage = Literal["darija_latin", "darija_arabic", "french", "english", "swahili", "arabic"]


class TemplateOut(BaseModel):
    kind: str
    language: str
    body: str
    is_default: bool


class TemplateIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)


class PreviewIn(BaseModel):
    kind: TemplateKind
    language: TemplateLanguage
    body: str | None = Field(default=None, min_length=1, max_length=1000)
    order_id: uuid.UUID | None = None


class PreviewOut(BaseModel):
    text: str


def _check_placeholders(body: str) -> None:
    bad = unknown_placeholders(body)
    if bad:
        raise HTTPException(status_code=422, detail={
            "message": "Unknown placeholders: " + ", ".join("{" + b + "}" for b in bad),
            "unknown": bad})


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(store: TemplateStore = Depends(get_template_store)):
    saved = store.all()
    out = []
    for kind in KINDS:
        for lang in LANGUAGES:
            custom = saved.get((kind, lang))
            out.append(TemplateOut(kind=kind, language=lang, body=custom or default_body(kind, lang),
                                   is_default=custom is None))
    return out


# registered before /templates/{kind}/{language} so "preview" is never parsed as a kind
@router.post("/templates/preview", response_model=PreviewOut)
def preview_template(
    body: PreviewIn,
    store: TemplateStore = Depends(get_template_store),
    orders: OrderStore = Depends(get_order_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    text = body.body or store.all().get((body.kind, body.language)) or default_body(body.kind, body.language)
    _check_placeholders(text)
    if body.order_id is not None:
        order = orders.get(body.order_id)
        if order is None:
            raise HTTPException(status_code=404, detail={"message": "order not found"})
    else:
        now = datetime.now(timezone.utc)
        order = OrderRecord(
            id=uuid.uuid4(), external_id="1042", customer_name="Salma Alaoui", phone="0612345678",
            product_name="LED Galaxy Projector", quantity=2, total_price=398.0, currency=bs.currency,
            city="Casablanca", courier="Amana", tracking_number="AM123456789MA",
            created_at=now, ordered_at=now)
    return PreviewOut(text=render_body(text, order, bs.shop_name))


@router.put("/templates/{kind}/{language}", response_model=TemplateOut)
def put_template(kind: TemplateKind, language: TemplateLanguage, body: TemplateIn,
                 store: TemplateStore = Depends(get_template_store)):
    _check_placeholders(body.body)
    store.set(kind, language, body.body)
    return TemplateOut(kind=kind, language=language, body=body.body, is_default=False)


@router.delete("/templates/{kind}/{language}", response_model=TemplateOut)
def reset_template(kind: TemplateKind, language: TemplateLanguage,
                   store: TemplateStore = Depends(get_template_store)):
    """Resets one template to its default and returns the default."""
    store.delete(kind, language)
    return TemplateOut(kind=kind, language=language, body=default_body(kind, language), is_default=True)
