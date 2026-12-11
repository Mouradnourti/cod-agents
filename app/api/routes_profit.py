"""Ad spend and the profit engine (E3)."""
import uuid
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ValidationError, model_validator
from pydantic import Field

from app.analytics.profit import ProfitConfig, ProfitReport, compute_profit
from app.api.catalog_schemas import (
    AdPlatform, AdSpendImportRequest, AdSpendImportResult, AdSpendIn, AdSpendOut, ImportRowError,
)
from app.api.deps import (
    get_ad_spend_store, get_business_settings, get_order_store, get_product_store,
)
from app.api.views import window_start
from app.core.business import BusinessSettings
from app.db.extra_stores import PLATFORMS, AdSpendRecord, AdSpendStore
from app.db.order_store import OrderStore
from app.db.product_store import ProductStore

router = APIRouter(tags=["profit"])


def profit_config(bs: BusinessSettings) -> ProfitConfig:
    return ProfitConfig(default_shipping_cost=bs.default_shipping_cost,
                        default_return_cost=bs.default_return_cost, cod_fee_percent=bs.cod_fee_percent)


def build_profit_report(orders: OrderStore, products: ProductStore, ad_spend: AdSpendStore,
                        bs: BusinessSettings, *, days: int, product_id: uuid.UUID | None = None,
                        now: datetime | None = None) -> ProfitReport:
    now = now or datetime.now(timezone.utc)
    since = window_start(days, now).date()
    return compute_profit(orders.all(product_id=product_id), products.list(),
                          ad_spend.list(product_id=product_id, since=since), profit_config(bs),
                          days=days, now=now, currency=bs.currency, product_id=product_id)


@router.get("/analytics/profit", response_model=ProfitReport)
def analytics_profit(
    days: int = Query(30, ge=1, le=365),
    product_id: uuid.UUID | None = None,
    orders: OrderStore = Depends(get_order_store),
    products: ProductStore = Depends(get_product_store),
    ad_spend: AdSpendStore = Depends(get_ad_spend_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    if product_id is not None and products.get(product_id) is None:
        raise HTTPException(status_code=404, detail={"message": "product not found"})
    return build_profit_report(orders, products, ad_spend, bs, days=days, product_id=product_id)


# ---- ad spend ------------------------------------------------------------------------------------

def _out(r: AdSpendRecord, names: dict[uuid.UUID, str]) -> AdSpendOut:
    return AdSpendOut(**r.model_dump(), product_name=names.get(r.product_id))


@router.get("/ad-spend", response_model=list[AdSpendOut])
def list_ad_spend(
    product_id: uuid.UUID | None = None,
    days: int = Query(30, ge=1, le=365),
    ad_spend: AdSpendStore = Depends(get_ad_spend_store),
    products: ProductStore = Depends(get_product_store),
):
    names = {p.id: p.name for p in products.list()}
    return [_out(r, names) for r in ad_spend.list(product_id=product_id,
                                                  since=window_start(days).date())]


@router.put("/ad-spend", response_model=AdSpendOut)
def put_ad_spend(
    body: AdSpendIn,
    ad_spend: AdSpendStore = Depends(get_ad_spend_store),
    products: ProductStore = Depends(get_product_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    """Upsert by (date, product, platform): writing the same day again overwrites the row."""
    prod = products.get(body.product_id)
    if prod is None:
        raise HTTPException(status_code=404, detail={"message": "product not found"})
    rec, _ = ad_spend.upsert(date=body.date, product_id=body.product_id, platform=body.platform,
                             amount=round(body.amount, 2), currency=prod.currency or bs.currency,
                             note=body.note)
    return _out(rec, {prod.id: prod.name})


@router.delete("/ad-spend/{spend_id}", status_code=204)
def delete_ad_spend(spend_id: uuid.UUID, ad_spend: AdSpendStore = Depends(get_ad_spend_store)):
    if not ad_spend.delete(spend_id):
        raise HTTPException(status_code=404, detail={"message": "ad spend row not found"})
    return Response(status_code=204)


class _ImportRow(BaseModel):
    """One CSV row. Blank cells count as missing; dates accept YYYY-MM-DD and DD/MM/YYYY."""
    date: date
    product: str = Field(min_length=1, max_length=200)
    platform: AdPlatform
    amount: float = Field(ge=0, le=1_000_000_000)
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="before")
    @classmethod
    def _prep(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for k, v in data.items():
            if isinstance(v, str):
                v = v.strip()
                if v == "":
                    continue
            elif v is None:
                continue
            out[k] = v
        if "product" not in out and "product_name" in out:
            out["product"] = out.pop("product_name")
        if isinstance(out.get("platform"), str):
            out["platform"] = out["platform"].lower()
        if isinstance(out.get("amount"), str):
            out["amount"] = out["amount"].replace(" ", "")
        d = out.get("date")
        if isinstance(d, str) and "/" in d:
            parts = d.split("/")
            if len(parts) == 3 and len(parts[2]) == 4:
                out["date"] = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
        return out


@router.post("/ad-spend/import", response_model=AdSpendImportResult)
def import_ad_spend(
    body: AdSpendImportRequest,
    ad_spend: AdSpendStore = Depends(get_ad_spend_store),
    products: ProductStore = Depends(get_product_store),
    bs: BusinessSettings = Depends(get_business_settings),
):
    by_name = {p.name.strip().lower(): p for p in products.list()}
    result = AdSpendImportResult()
    for i, raw in enumerate(body.rows, start=1):
        try:
            row = _ImportRow.model_validate(raw)
        except ValidationError as e:
            msg = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'row'}: {err['msg']}"
                            for err in e.errors()[:4])
            result.errors.append(ImportRowError(row=i, message=msg))
            continue
        prod = by_name.get(row.product.strip().lower())
        if prod is None:
            result.errors.append(ImportRowError(row=i, message=f"product: unknown product {row.product!r}"))
            continue
        _, created = ad_spend.upsert(date=row.date, product_id=prod.id, platform=row.platform,
                                     amount=round(row.amount, 2), currency=prod.currency or bs.currency,
                                     note=row.note)
        if created:
            result.created += 1
        else:
            result.updated += 1
    return result
