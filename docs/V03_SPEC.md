# v0.3 — "From test to winner": Products, Orders, click-to-WhatsApp (architect spec)

Why: the agents work, but the owner's real daily loop is *product → ads → orders → confirm on WhatsApp →
delivered*. v0.3 makes the dashboard run that loop **today, without the WhatsApp Business API**: orders are imported
from the store's CSV export, each order gets a one-click `wa.me` link with a pre-filled confirmation message in the
customer's language, and when the customer replies the owner pastes the reply → the Order Confirmation agent drafts
the answer and the order status updates itself.

Previous specs (`ARCHITECTURE.md`, `DASHBOARD_SPEC.md`) still apply. No new dependencies. Two builders in parallel:
**C (backend)** and **D (frontend)** on disjoint files.

---

## Part C — Backend (builder C)

Files C owns: `app/**` except `app/static/**`; `alembic/versions/0004_*`; `tests/**`; `README.md`; `.env.example`.

### C1. Settings
`default_phone_country_code: str = "212"` (DEFAULT_PHONE_COUNTRY_CODE), `default_currency: str = "MAD"`
(DEFAULT_CURRENCY), `default_message_language: str = "darija_latin"` (DEFAULT_MESSAGE_LANGUAGE).
Expose all three in `GET /agents/config`.

### C2. Data model (migration `0004_products_orders.py` + `app/db/models.py`)
**products**: `id` UUID pk; `name` String(200) not null; `niche` String(200) null; `stage` String(16) not null default
`idea` — one of `idea | testing | scaling | paused | killed`; `target_markets` JSONB (list of ISO-2) default `[]`;
`selling_price` Numeric(12,2) null; `cost_price` Numeric(12,2) null (landed cost); `currency` String(8) not null;
`notes` Text null; `position` Integer default 0 (ordering inside a column); `created_at`, `updated_at`.

**orders**: `id` UUID pk; `external_id` String(100) not null **unique** (order number from the store);
`product_id` UUID FK→products ON DELETE SET NULL, null, indexed; `product_name` String(200) not null;
`customer_name` String(200) not null; `phone` String(40) not null; `quantity` Integer not null default 1;
`total_price` Numeric(12,2) not null; `currency` String(8) not null; `city` String(120) not null;
`address` Text null; `language` String(24) null (message language for this customer, else settings default);
`status` String(16) not null default `new` — one of
`new | awaiting_reply | confirmed | cancelled | no_answer | shipped | delivered | returned`;
`contact_attempts` Integer default 0; `last_contact_at` timestamptz null;
`conversation` JSONB default `[]` (list of `{role: "agent"|"customer", text, at}`); `last_run_id` UUID null;
`notes` Text null; `ordered_at` timestamptz null; `created_at`, `updated_at`. Index `(status, created_at)`.

**agent_runs**: add `product_id` UUID null and `order_id` UUID null (indexed, no FK needed).

Stores (same pattern as RunStore: Protocol + Sql + InMemory; demo mode uses InMemory and persists products + orders
in the existing demo state file): `ProductStore`, `OrderStore`. Phones are stored as given; logs/audit never print
them unmasked.

### C3. Products API (`app/api/routes_products.py`, prefix `/products`)
- `GET /products` → `list[ProductOut]` ordered by stage then position. `ProductOut` = all columns +
  `margin` (selling−cost, null if either missing) + `margin_multiple` (selling/cost) + `summary: ProductSummary`.
- `ProductSummary{research_runs: int, latest_score: int|None, latest_recommendation: str|None,
  ad_copy_runs: int, orders: int, confirmed_orders: int, delivered_orders: int, delivered_revenue: float,
  confirmation_rate: float|None, delivery_rate: float|None}` (from runs linked by product_id and orders linked by
  product_id; rate definitions as C6).
- `POST /products` (`ProductCreate`: name required, stage default idea, currency default settings.default_currency),
  `GET /products/{id}`, `PATCH /products/{id}` (any field incl. stage/position), `DELETE /products/{id}` (204; orders
  keep their product_name, product_id becomes null).
- `GET /products/{id}/runs` → `RunPage` of runs with that product_id (reuse RunSummary).

### C4. Link runs to products/orders
The four POST agent endpoints accept optional query params `product_id` and (handle-message only) `order_id`;
stored on the run (RunStore.create gets optional kwargs; RunSummary/RunResponse expose `product_id`, `order_id`).
Unknown product_id → 404 before running. `GET /agents/runs` gains `product_id` and `order_id` filters.

### C5. Orders API (`app/api/routes_orders.py`, prefix `/orders`)
- `GET /orders?status=&product_id=&q=&limit=50&offset=0` → `OrderPage{items: list[OrderOut], total, limit, offset}`;
  `q` matches external_id, customer_name, phone digits, city (case-insensitive). Newest first (ordered_at, then created_at).
  `OrderOut` = all columns + `phone_masked` (`••••1234`) + `whatsapp_ready: bool` (phone normalises).
- `POST /orders` single create (`OrderCreate`); 409 on duplicate external_id.
- `POST /orders/import` body `{rows: list[OrderImportRow] (max 2000), update_existing: bool = true}` →
  `{created: int, updated: int, skipped: int, errors: list[{row: int, external_id: str|None, message: str}]}`.
  Validate rows one by one (one bad row never fails the batch). Upsert by external_id. `product_id` resolved by
  case-insensitive exact match of product_name to a product's name; otherwise null. `status` in a row is optional and
  must be a valid status. Currency defaults to settings.default_currency.
- `PATCH /orders/{id}` (`status`, `notes`, `language`, `product_id`, `city`, `address`, `phone`) → OrderOut.
- `DELETE /orders/{id}` → 204.
- `POST /orders/{id}/contact` → builds the confirmation message and the click-to-chat link and records the attempt:
  `{message: str, whatsapp_url: str, language: str}`; side effects: append `{role:"agent", text, at}` to conversation,
  `contact_attempts += 1`, `last_contact_at = now`, status `new → awaiting_reply` (other statuses unchanged).
  `whatsapp_url = "https://wa.me/<digits>?text=<urlencoded message>"`. Phone normalisation (`app/integrations/phones.py`,
  pure + tested): strip spaces/dashes/parentheses/dots; `+212612…` → `212612…`; `00212…` → `212…`;
  leading single `0` (national) → `<default_phone_country_code><rest>`; result must be 8–15 digits else 422
  "Phone number can't be used for WhatsApp".
  This never sends anything: the owner's own WhatsApp opens with the text pre-filled.
- Message templates in `app/integrations/message_templates.py`: `render_confirmation(order, language) -> str` for
  `darija_latin`, `darija_arabic`, `french`, `english`, `swahili`, `arabic`. Short, warm, includes customer first name,
  product, quantity, total + currency, city, and asks to reply to confirm (e.g. Darija latin:
  "Salam {first_name} 👋 Hna {shop}… tlabti {qty}× {product} b {total} {currency}, livraison l {city}. Wach nconfirmiw
  lik l commande? Jawbna b 'ah' wla 'la' 🙏"). Shop name from new setting `shop_name: str = "our shop"` (SHOP_NAME).
  Unknown language → english.
- `POST /orders/{id}/reply` body `{customer_message: str (1–2000)}` → appends the customer turn to conversation, runs
  the Order Confirmation agent through the orchestrator with this order's details (+ conversation history, last 10
  turns), links the run (`order_id`, `product_id`), stores `last_run_id`, then applies **status automation**:
  - result not needing review: intent `confirm` → `confirmed`; intent `cancel` → `cancelled`; others unchanged.
  - needs review: unchanged (stays awaiting_reply).
  Returns `{order: OrderOut, run: RunResponse}`.
- Review hook: when `POST /agents/runs/{id}/review` approves a run that has `order_id`, apply the same automation using
  the run's intent, and append the final reply as an `agent` turn in that order's conversation. Reject → no change.
- `GET /orders/stats?days=30` → `{total, by_status: dict, pending_contact (new), awaiting_reply,
  confirmation_rate, delivery_rate, delivered_revenue, currency}` where
  confirmation_rate = (confirmed+shipped+delivered+returned) / (that + cancelled + no_answer) (None if 0),
  delivery_rate = delivered / (delivered + returned) (None if 0). Window on created_at.

### C6. Demo realism
- Product research demo answer: fully templated from the query — no projector-specific text, sources, or risks.
  Sources become clearly-labelled demo links built from the query (e.g. title "Demo: search '<query>' on Jumia",
  url `https://www.jumia.ma/catalog/?q=<urlencoded>`), and the reasoning starts with "[Demo sample]".
- Seed: when demo mode starts with an EMPTY state file (first run only), create 3 sample products across stages and
  ~12 sample orders in mixed statuses with obviously fake data (names like "Sample Customer 1", phones `0600000001`…),
  so every page has something to show. Setting `DEMO_SEED=true` (default true) controls it. Never seed outside demo mode.

### C7. Tests
Phone normalisation table, templates (each language contains name/product/total), products CRUD + summary numbers,
orders import (create/update/skip/errors, product matching), contact link + side effects, reply automation (confirm
auto-confirms; cancel stays awaiting_reply until review approve → cancelled; reject no change), stats math, run linking
filters, seed only once and only in demo. All existing tests keep passing.

---

## Part D — Frontend (builder D)

Files D owns: `app/static/dashboard/**` only. Same rules as before (vanilla ES modules, no CDN, `textContent` only,
`dir="auto"` on user/model text, light/dark, responsive, accessible). Code against Part C's contract exactly.

### D1. Navigation
Sidebar order: Overview, **Products**, Product Research, Ad Studio, **Orders**, WhatsApp Inbox, Campaigns, Activity Log,
Settings. Orders nav item shows a badge = `pending_contact + awaiting_reply` from `/orders/stats`.

### D2. Products page (`#/products`) — pipeline board
Columns: Idea · Testing · Scaling · Paused · Killed. Cards: name, niche, stage-colour stripe, latest research score
pill + verdict, selling price, margin (and ×multiple), orders / delivered / confirmation rate mini-stats.
Drag & drop between and within columns (HTML5 DnD → `PATCH {stage, position}`) **plus** an accessible "Move to…" menu
on each card (keyboard users). "+ New product" (modal form). Click a card → product drawer: editable fields, notes,
KPIs from summary, linked runs list (`/products/{id}/runs`) opening the run drawer, and action buttons
**Research this product** (→ Research page prefilled, linked via `product_id`), **Write ads** (→ Ad Studio prefilled,
linked), **See orders** (→ Orders filtered). Delete with confirm dialog.

### D3. Product links on agent pages
Research and Ad Studio get an optional "Product" select (from `/products`) — when set, POSTs send `?product_id=`.
After a research result with no product selected, show **Save as product** (creates the product with name, markets,
suggested price, stage `idea`, then links nothing retroactively — just creates it).

### D4. Orders page (`#/orders`)
- Funnel strip from `/orders/stats`: New → Awaiting reply → Confirmed → Shipped → Delivered (+ Cancelled, No answer,
  Returned), confirmation rate, delivery rate, delivered revenue.
- Status tabs + search + product filter; table: order #, customer, product, qty, total, city, status pill
  (select to change → PATCH), attempts, last contact (relative), actions.
- Row actions: **WhatsApp** → `POST /orders/{id}/contact` then `window.open(whatsapp_url, "_blank", "noopener")`
  (only if it starts with `https://wa.me/`); **Paste reply** → modal with the conversation so far + textarea →
  `POST /orders/{id}/reply` → shows intent, confidence, draft reply (copy button + "Open WhatsApp with this reply" =
  wa.me link with the draft text, built client-side from the order's normalised digits taken from the contact URL or
  re-requested), whether it needs review (link to Inbox), and the new status. Order drawer: all fields editable,
  conversation timeline, linked run link.
- **Import CSV**: file → client-side parse (reuse the campaigns parser) → **column mapping step**: for each target field
  (external_id, customer_name, phone, product_name, quantity, total_price, currency, city, address, status, ordered_at)
  a select of the file's headers, auto-guessed from common names (EN/FR: "order id", "commande", "numéro", "name",
  "nom", "client", "phone", "téléphone", "tel", "product", "produit", "qty", "quantité", "price", "prix", "total",
  "city", "ville", "address", "adresse", "status", "statut", "date") → preview first 5 mapped rows → Import → result
  summary with per-row errors. Download an orders CSV template.
- **Work the queue** button: opens the next `new` order's WhatsApp (contact), then the next on each click — a fast
  sequential calling flow with a small progress counter.
- Bulk select → change status for selected rows.
- Export current view as CSV (client-side).

### D5. Inbox + Overview tweaks
Inbox conversation view: when the run has `order_id`, show an "Order #… →" link opening the order drawer, and note
that approving will update the order status. Overview: add an "Orders" KPI row from `/orders/stats?days=7`
(confirmation rate, delivery rate, to contact, delivered revenue) and a "Products by stage" mini bar.

### D6. Exports (small)
Ad Studio: "Download script (.txt)". Campaigns: "Download per-ad metrics (.csv)".
