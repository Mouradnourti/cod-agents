"""Obviously fake sample data so every dashboard page has something to show on a first demo run.

`seed_demo_data` is the v0.3 base (3 products, 12 orders). `seed_v04` adds what the v0.4 pages need:
14 days of ad spend on 2 platforms, ~28 more orders spread over the last 14 days (profit and verdicts,
a high-risk and a blocked phone, a duplicate, overdue follow-ups, confirmed-not-shipped orders) and
runs once more as a top-up for state files that were already seeded with v0.3 data.
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import Settings
from app.db.extra_stores import InMemoryAdSpendStore, InMemoryBlocklistStore
from app.db.order_store import InMemoryOrderStore
from app.db.product_store import InMemoryProductStore, ProductRecord
from app.integrations.phones import phone_key

_PRODUCTS = [
    dict(name="Sample LED Galaxy Projector", niche="Home decor", stage="testing",
         target_markets=["ma", "ke"], selling_price=199.0, cost_price=45.0, position=0,
         notes="Sample product (demo data)."),
    dict(name="Sample Posture Corrector", niche="Health & wellness", stage="idea",
         target_markets=["ma"], selling_price=149.0, cost_price=30.0, position=0,
         notes="Sample product (demo data)."),
    dict(name="Sample Neck Massager", niche="Health & wellness", stage="scaling",
         target_markets=["ma", "sa"], selling_price=249.0, cost_price=70.0, position=0,
         notes="Sample product (demo data)."),
]
PRODUCT_NAMES = [p["name"] for p in _PRODUCTS]

# (status, product index, language, contacted?)
_ORDERS = [
    ("new", 0, "darija_latin", False), ("new", 0, "french", False), ("new", 2, "darija_arabic", False),
    ("awaiting_reply", 0, "darija_latin", True), ("awaiting_reply", 2, "french", True),
    ("confirmed", 0, "darija_latin", True), ("shipped", 2, "darija_latin", True),
    ("delivered", 0, "darija_latin", True), ("delivered", 2, "french", True),
    ("returned", 2, "darija_latin", True), ("cancelled", 1, "english", True),
    ("no_answer", 1, "darija_latin", True),
]
_CITIES = ["Casablanca", "Rabat", "Marrakech", "Tanger", "Fes", "Agadir"]
_COURIERS = ["Amana", "Cathedis", "Ozon Express"]


def seed_demo_data(products: InMemoryProductStore, orders: InMemoryOrderStore,
                   settings: Settings) -> None:
    now = datetime.now(timezone.utc)
    made = [products.create(currency=settings.default_currency, **p) for p in _PRODUCTS]
    for i, (status, pi, lang, contacted) in enumerate(_ORDERS, start=1):
        prod = made[pi]
        qty = 1 + (i % 2)
        ordered = now - timedelta(days=(len(_ORDERS) - i) // 2, hours=i)
        conv: list[dict] = []
        if contacted:
            at = (ordered + timedelta(minutes=20)).isoformat()
            conv.append({"role": "agent", "text": f"Sample confirmation message for Sample Customer {i}.",
                         "at": at})
        ship: dict = {}
        if status in ("shipped", "delivered", "returned"):
            courier = _COURIERS[i % len(_COURIERS)]
            shipped = min(ordered + timedelta(days=1), now - timedelta(hours=1))
            ship = dict(courier=courier, tracking_number=f"{courier[:3].upper()}{1000 + i}MA",
                        shipped_at=shipped)
            end = min(shipped + timedelta(days=2), now - timedelta(minutes=30))
            if status != "shipped":
                ship["delivered_at" if status == "delivered" else "returned_at"] = end
        orders.create(
            external_id=f"DEMO-{1000 + i}", product_id=prod.id, product_name=prod.name,
            customer_name=f"Sample Customer {i}", phone=f"06000000{i:02d}", quantity=qty,
            total_price=round((prod.selling_price or 0) * qty, 2), currency=prod.currency,
            city=_CITIES[i % len(_CITIES)], address=f"{i} Sample Street", language=lang,
            status=status, contact_attempts=1 if contacted else 0,
            last_contact_at=ordered + timedelta(minutes=20) if contacted else None,
            conversation=conv, ordered_at=ordered, created_at=ordered, **ship,
        )


# ---- v0.4 ------------------------------------------------------------------------------------------

# (product index, status, days ago, hours ago, extras)  -> see _scenarios()
def _scenarios() -> list[dict[str, Any]]:
    """The ~28 extra orders. Product indexes: 0 projector (will be a loser), 1 posture, 2 massager (winner)."""
    s: list[dict[str, Any]] = []

    def add(p, status, days=0.0, hours=0.0, **kw):
        s.append(dict(p=p, status=status, days=days, hours=hours, **kw))

    # Neck massager: healthy delivered orders over the first week -> "scale"
    for d in (13, 12, 11, 9, 7):
        add(2, "delivered", days=d)
    # Projector: a mixed bag that loses money after ad spend -> "fix" (low confirmation)
    for d in (10, 6):
        add(0, "delivered", days=d)
    for d in (11, 8, 5):
        add(0, "cancelled", days=d)
    add(0, "no_answer", days=3)
    # High-risk customer: two returns, then a fresh order today
    add(2, "returned", days=12, name="Sample Risky Customer", phone="0600000150")
    add(0, "returned", days=9, name="Sample Risky Customer", phone="0600000150")
    add(2, "new", hours=2, name="Sample Risky Customer", phone="0600000150")
    # Blocked customer (on the blocklist): an old cancel, then a fresh order today
    add(0, "cancelled", days=8, name="Sample Blocked Customer", phone="0600000160")
    add(0, "new", hours=3, name="Sample Blocked Customer", phone="0600000160")
    # Duplicate: same phone + same product within 48h
    add(0, "confirmed", hours=20, name="Sample Duplicate Customer", phone="0600000170", contact_ago_h=19,
        updated_ago_h=12)
    add(0, "new", hours=2, name="Sample Duplicate Customer", phone="0600000170")
    # Follow-ups: waiting longer than the follow-up window (24h); the last one is out of attempts
    add(2, "awaiting_reply", days=2, attempts=1, contact_ago_h=30)
    add(0, "awaiting_reply", days=3, attempts=2, contact_ago_h=52)
    add(1, "awaiting_reply", days=4, attempts=1, contact_ago_h=75)
    add(2, "awaiting_reply", days=5, attempts=3, contact_ago_h=100)
    # Confirmed but not shipped yet (older than the 24h ship reminder)
    add(2, "confirmed", days=2, contact_ago_h=60, updated_ago_h=40)
    add(0, "confirmed", days=3, contact_ago_h=80, updated_ago_h=70)
    # In transit
    add(2, "shipped", days=2)
    # New orders to contact
    add(1, "new", hours=1)
    add(2, "new", hours=4)
    add(2, "new", hours=6)
    return s


def _spend_amount(pi: int, platform: str, day_index: int) -> float:
    """Deterministic daily spend. The projector over-spends; the massager runs lean."""
    base = {(0, "facebook"): 45.0, (0, "tiktok"): 20.0, (2, "facebook"): 24.0, (2, "tiktok"): 12.0,
            (1, "tiktok"): 8.0, (1, "facebook"): 5.0}[(pi, platform)]
    return round(base + (day_index * 7) % 11, 2)


def seed_v04(products: dict[str, ProductRecord], orders: InMemoryOrderStore, ad_spend: InMemoryAdSpendStore,
             blocklist: InMemoryBlocklistStore, now: datetime | None = None) -> int:
    """Adds 14 days of ad spend and the scenario orders for whichever sample products exist.

    `products` maps product name -> record. Idempotent per order (skips existing external_ids).
    Returns the number of orders created."""
    now = now or datetime.now(timezone.utc)
    made: list[ProductRecord | None] = [products.get(n) for n in PRODUCT_NAMES]
    created = 0

    for pi, prod in enumerate(made):
        if prod is None:
            continue
        for day in range(14):
            date = (now - timedelta(days=13 - day)).date()
            for platform in ("facebook", "tiktok"):
                ad_spend.upsert(date=date, product_id=prod.id, platform=platform,
                                amount=_spend_amount(pi, platform, day), currency=prod.currency,
                                note="Sample ad spend (demo data)")

    for n, sc in enumerate(_scenarios(), start=13):
        prod = made[sc["p"]]
        ext = f"DEMO-{2000 + n}"
        if prod is None or orders.get_by_external_id(ext) is not None:
            continue
        status = sc["status"]
        ordered = now - timedelta(days=sc["days"], hours=sc["hours"])
        qty = sc.get("qty", 1)
        name = sc.get("name") or f"Sample Customer {n}"
        phone = sc.get("phone") or f"0600000{n:03d}"
        attempts = sc.get("attempts", 0 if status == "new" else 1)
        contact_at = None
        if status != "new":
            contact_at = now - timedelta(hours=sc["contact_ago_h"]) if "contact_ago_h" in sc \
                else ordered + timedelta(minutes=20)
        conv = ([{"role": "agent", "text": f"Sample confirmation message for {name}.",
                  "at": contact_at.isoformat()}] if contact_at else [])
        fields: dict[str, Any] = {}
        if status in ("shipped", "delivered", "returned"):
            courier = _COURIERS[n % len(_COURIERS)]
            shipped = min(ordered + timedelta(days=1), now - timedelta(hours=1))
            fields.update(courier=courier, tracking_number=f"{courier[:3].upper()}{ext[-4:]}MA",
                          shipped_at=shipped)
            end = min(shipped + timedelta(days=2), now - timedelta(minutes=30))
            if status == "delivered":
                fields["delivered_at"] = end
            elif status == "returned":
                fields["returned_at"] = end
        if "updated_ago_h" in sc:
            fields["updated_at"] = now - timedelta(hours=sc["updated_ago_h"])
        orders.create(
            external_id=ext, product_id=prod.id, product_name=prod.name, customer_name=name, phone=phone,
            quantity=qty, total_price=round((prod.selling_price or 0) * qty, 2), currency=prod.currency,
            city=_CITIES[n % len(_CITIES)], address=f"{n} Sample Street",
            language=["darija_latin", "french", "darija_arabic", "english"][n % 4], status=status,
            contact_attempts=attempts, last_contact_at=contact_at, conversation=conv,
            ordered_at=ordered, created_at=ordered, **fields)
        created += 1

    blocked_key = phone_key("0600000160", "212")
    if made[0] is not None and blocked_key not in blocklist.all():
        blocklist.add(blocked_key, "Sample: refused delivery twice and cancelled (demo data)")
    return created
