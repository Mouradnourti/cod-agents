import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.api.catalog_schemas import ProductCreate, ProductOut, ProductPatch
from app.api.catalog_views import to_product_out
from app.api.deps import get_ad_spend_store, get_business_settings, get_order_store, get_product_store, get_runner
from app.api.schemas import RunPage
from app.api.views import to_summary
from app.core.business import BusinessSettings
from app.db.extra_stores import AdSpendStore
from app.db.order_store import OrderStore
from app.db.product_store import ProductRecord, ProductStore
from app.orchestrator.runner import OrchestratorRunner

router = APIRouter(prefix="/products", tags=["products"])

_ALL = 1_000_000


def _must_get(store: ProductStore, product_id: uuid.UUID) -> ProductRecord:
    rec = store.get(product_id)
    if rec is None:
        raise HTTPException(status_code=404, detail={"message": "product not found",
                                                     "product_id": str(product_id)})
    return rec


def _out(rec: ProductRecord, runner: OrchestratorRunner, orders: OrderStore) -> ProductOut:
    runs, _ = runner.store.list(product_id=rec.id, limit=_ALL)
    return to_product_out(rec, runs, orders.all(product_id=rec.id))


@router.get("", response_model=list[ProductOut])
def list_products(
    store: ProductStore = Depends(get_product_store),
    orders: OrderStore = Depends(get_order_store),
    runner: OrchestratorRunner = Depends(get_runner),
):
    return [_out(p, runner, orders) for p in store.list()]


@router.post("", response_model=ProductOut, status_code=201)
def create_product(
    body: ProductCreate,
    store: ProductStore = Depends(get_product_store),
    orders: OrderStore = Depends(get_order_store),
    runner: OrchestratorRunner = Depends(get_runner),
    bs: BusinessSettings = Depends(get_business_settings),
):
    fields = body.model_dump()
    fields["currency"] = fields["currency"] or bs.currency
    return _out(store.create(**fields), runner, orders)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: uuid.UUID,
    store: ProductStore = Depends(get_product_store),
    orders: OrderStore = Depends(get_order_store),
    runner: OrchestratorRunner = Depends(get_runner),
):
    return _out(_must_get(store, product_id), runner, orders)


@router.patch("/{product_id}", response_model=ProductOut)
def patch_product(
    product_id: uuid.UUID, body: ProductPatch,
    store: ProductStore = Depends(get_product_store),
    orders: OrderStore = Depends(get_order_store),
    runner: OrchestratorRunner = Depends(get_runner),
):
    _must_get(store, product_id)
    fields = body.model_dump(exclude_unset=True)
    # name, stage, currency, position and target_markets are NOT NULL: an explicit null is a client error
    for k in ("name", "stage", "currency", "position", "target_markets"):
        if k in fields and fields[k] is None:
            raise HTTPException(status_code=422, detail=f"{k} cannot be null")
    return _out(store.update(product_id, **fields), runner, orders)  # type: ignore[arg-type]


@router.delete("/{product_id}", status_code=204)
def delete_product(
    product_id: uuid.UUID,
    store: ProductStore = Depends(get_product_store),
    orders: OrderStore = Depends(get_order_store),
    ad_spend: AdSpendStore = Depends(get_ad_spend_store),
):
    _must_get(store, product_id)
    orders.unlink_product(product_id)  # orders keep product_name; product_id becomes null
    ad_spend.delete_for_product(product_id)  # ad spend of a deleted product goes with it (FK cascade)
    store.delete(product_id)
    return Response(status_code=204)


@router.get("/{product_id}/runs", response_model=RunPage)
def product_runs(
    product_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    store: ProductStore = Depends(get_product_store),
    runner: OrchestratorRunner = Depends(get_runner),
):
    _must_get(store, product_id)
    recs, total = runner.store.list(product_id=product_id, limit=limit, offset=offset)
    return RunPage(items=[to_summary(r) for r in recs], total=total, limit=limit, offset=offset)
