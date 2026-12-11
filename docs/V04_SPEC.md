# v0.4: "Know your real profit, never miss a follow-up" (architect spec)

Why: in COD, the numbers that decide whether a product lives are **the profit per delivered order after ad spend, shipping
and returns**, plus **how many orders actually get confirmed and delivered**. Fake or repeat-refusing customers and
forgotten follow-ups kill margins. v0.4 adds:
- a profit engine
- customer risk and a blocklist
- follow-up automation
- shipping tracking
- editable message templates
- a "Today" to-do home page
- global search
- a full visual redesign

Earlier specs still apply. No new dependencies. Two builders work in parallel on disjoint files: **E (backend)** and
**F (frontend)**. Version becomes **0.4.0**: update the constants and the tests that pin the version.

---

## Part E: Backend (builder E)

Files E owns: `app/**` except `app/static/**`, plus `alembic/versions/0005_*`, `tests/**`, `README.md` and `.env.example`.
Every new store follows the existing pattern: Protocol + Sql + InMemory, with demo mode persisting it in the demo state
file. Older state files must still load. Money values in the API are floats rounded to 2 decimals.

### E1. Business settings (runtime-editable, unlike the .env settings)
Store a single row with a JSONB `data` column in table `business_settings` (in demo mode it goes in the state file).
`BusinessSettings` model, with defaults:
- `shop_name`: str. Default `settings.shop_name`.
- `currency`: str. Default `settings.default_currency`.
- `phone_country_code`: str. Default `settings.default_phone_country_code`.
- `default_language`: str.
- `followup_after_hours`: int = 24. Allowed range 1–168.
- `max_contact_attempts`: int = 3. Allowed range 1–10.
- `default_shipping_cost`: float = 25. This is what you pay the courier for each shipped order.
- `default_return_cost`: float = 15. This is the extra cost for each returned order.
- `cod_fee_percent`: float = 0. This is the courier's COD fee as a percentage of the delivered revenue.
- `ship_reminder_hours`: int = 24. A confirmed order that is not shipped after this long shows up in Today.
- `risk_block_returns`: int = 2. This many returned or refused orders auto-flags a phone as high risk.

Endpoints:
- `GET /settings/business` returns the settings.
- `PUT /settings/business` takes a partial update, validates it and returns the settings.

From now on, the templates (E5) and the phone and contact logic (v0.3 C5) must use these values. The env settings only
seed the first values.

### E2. Shipping fields and product costs (migration `0005_profit_risk.py`)
`orders` gains these columns:
- `courier`: String(80), nullable.
- `tracking_number`: String(120), nullable.
- `shipping_cost`: Numeric, nullable. A null value means `default_shipping_cost` is used.
- `shipped_at`: timestamptz, nullable.
- `delivered_at`: timestamptz, nullable.
- `returned_at`: timestamptz, nullable.

PATCH accepts all of them. When a PATCH, bulk change or automation sets status to `shipped`, `delivered` or `returned`,
the matching timestamp is filled in if it is empty.

`products` gains these columns:
- `shipping_cost`: Numeric, nullable. Overrides the default.
- `return_cost`: Numeric, nullable. Overrides the default.

`OrderOut` and `ProductOut` expose all of the above.

New endpoint `POST /orders/bulk`. It takes `{ids: list[UUID] (max 500), status?, courier?, tracking_prefix?}` and
returns `{updated: int}`. When `tracking_prefix` is set, each order's `tracking_number` becomes
`tracking_prefix + external_id`.

### E3. Ad spend and the profit engine
New table `ad_spend`:
- `id`: uuid.
- `date`: Date, not null.
- `product_id`: uuid, FK to products ON DELETE CASCADE, not null, indexed.
- `platform`: String(16), not null. One of `facebook|instagram|tiktok|snapchat|google|other`.
- `amount`: Numeric(12,2), not null, ≥0.
- `currency`: String(8).
- `note`: Text, nullable.
- `created_at`.
- A unique key on (date, product_id, platform), so writing again for the same day overwrites the row.

Endpoints:
- `GET /ad-spend?product_id=&days=30` returns a list.
- `PUT /ad-spend` takes `{date, product_id, platform, amount, note?}` and upserts the row.
- `POST /ad-spend/import` takes `{rows: list[dict] (max 5000)}`. Rows carry date, product (name, matched without regard
  to case), platform and amount. Each row is validated on its own and the result reports per-row errors, as in the
  v0.3 import.
- `DELETE /ad-spend/{id}`.

`GET /analytics/profit?days=30&product_id=` returns `{currency, days, totals: ProfitRow, products: list[ProfitRow],
daily: list[{date, spend, revenue, profit, orders, delivered}]}`. The days window applies to
`coalesce(ordered_at, created_at)` for orders and to `date` for spend.

`ProfitRow` fields:
- `product_id` and `product_name`. On the totals row both are null and the name is "All products".
- `stage`.
- `spend`: the sum of ad spend.
- `orders`: every order.
- `confirmed`: orders with status confirmed, shipped, delivered or returned.
- `shipped`: orders with status shipped, delivered or returned.
- `delivered`.
- `returned`.
- `revenue`: the sum of `total_price` over delivered orders.
- `cogs`: `delivered × quantity × product.cost_price`. Use 0 when the cost is missing, and add the product id to a
  top-level `missing_cost_products` list.
- `shipping_costs`: over shipped orders (shipped, delivered or returned), the order's `shipping_cost`, else the
  product's, else the default.
- `return_costs`: `returned × (product.return_cost or the default)`.
- `cod_fees`: `revenue × cod_fee_percent / 100`.
- `profit`: `revenue − spend − cogs − shipping_costs − return_costs − cod_fees`.
- `margin_percent`: profit / revenue, or null.
- `roas`: revenue / spend, or null.
- `cpo`: spend / orders, or null. This is the cost per order.
- `cpd`: spend / delivered, or null. This is the cost per delivered order.
- `confirmation_rate`: same definition as v0.3.
- `delivery_rate`: same definition as v0.3.
- `profit_per_delivered`: profit / delivered, or null.
- `breakeven_cpo`: the most you can pay in ads per order and still break even. Compute it as the average profit per
  order before ad spend:
  `(revenue − cogs − shipping_costs − return_costs − cod_fees) / orders`, or null when there are no orders.
- `verdict`, one of:
  - `"scale"` when profit > 0 and roas ≥ 2.
  - `"watch"` when profit > 0.
  - `"fix"` when profit ≤ 0 and confirmation_rate < 0.6.
  - `"kill"` when profit ≤ 0 and orders ≥ 20.
  - `"not_enough_data"` otherwise. This also applies whenever orders < 10, and that check comes first.
- `verdict_reason`: a short English sentence.

All of this math lives in a pure module, `app/analytics/profit.py`, which is unit-tested with hand-computed numbers.

### E4. Customers, risk and blocklist
A customer key is the normalised phone (`app/integrations/phones.py`, using the business phone_country_code). If the
phone can't be normalised, fall back to the digits only.

New table `blocked_phones`:
- `phone_key`: String(20), primary key.
- `reason`: Text.
- `created_at`.

`app/analytics/risk.py` provides `assess(history, blocked) -> Risk`, where `Risk` is
`{level: low|medium|high|blocked, score: 0-100, reasons: list[str], orders, delivered, returned, cancelled,
no_answer}`. Rules, applied in order:
- A blocked phone gives `blocked`.
- returned + cancelled-after-confirm ≥ `risk_block_returns` gives `high`.
- Any return, or 2 or more cancels or no-answers, gives `medium`.
- 1 or more delivered with no problems gives `low` with the reason "Trusted repeat customer".
- Otherwise the level is `low`.

The score is monotone with the level. The reasons are plain English, for example "2 returned orders".

`OrderOut` gains:
- `risk`: Risk, computed from this phone's other orders, not counting this one.
- `duplicate_of`: str or null. This is the `external_id` of another order with the same phone key and the same product
  (product_id, or the same name without regard to case) created within 48 hours before this one and not cancelled.
- `follow_up_due`: bool. See E6.

Endpoints:
- `GET /customers?q=&risk=&limit=50&offset=0` returns `{items: list[CustomerOut], total}`. Customers are grouped by
  phone key. `CustomerOut` is `{phone_key, phone_masked, name (most recent), city (most recent), orders, delivered,
  returned, cancelled, revenue (delivered), last_order_at, risk: Risk, blocked: bool}`. Sort by last_order_at, newest
  first.
- `GET /customers/{phone_key}` returns `{customer: CustomerOut, orders: list[OrderOut]}`.
- `POST /customers/{phone_key}/block` takes `{reason}` and returns 204.
- `DELETE /customers/{phone_key}/block` returns 204.

Contacting a blocked customer (`/orders/{id}/contact`) still works but the response carries a `warning` string. The
same applies to `high` risk. Import never rejects blocked phones; it counts them in a new `flagged` count in the import
result.

### E5. Editable message templates
Kinds and when each one is used:
- `confirmation`: the v0.3 confirmation message.
- `followup`: a reminder when there has been no reply.
- `shipped`: includes `{courier}` and `{tracking_number}`.
- `delivery_day`: "your order arrives today, keep your phone on".
- `review_request`: sent after delivery to ask for a photo or review.

The languages are the 6 from v0.3. Default text for every kind × language goes in `message_templates.py`. Keep it short,
warm and natural; Darija latin should read like a real Moroccan seller.

Placeholders: `{first_name} {customer_name} {product} {quantity} {total} {currency} {city} {shop} {order_id} {courier}
{tracking_number}`. Unknown placeholders are a 422 error naming the bad ones. Missing values render as an empty string,
never "None".

Overrides are stored in table `message_templates`:
- `kind`.
- `language`.
- `body`: Text.
- `updated_at`.
- Primary key (kind, language).

Endpoints:
- `GET /settings/templates` returns `[{kind, language, body, is_default}]` for all 30.
- `PUT /settings/templates/{kind}/{language}` takes `{body}` (1–1000 characters).
- `DELETE /settings/templates/{kind}/{language}` resets that template to the default.
- `POST /settings/templates/preview` takes `{kind, language, body?, order_id?}` and returns `{text}`. Without an
  order_id it uses a realistic sample order.

`POST /orders/{id}/contact` gains a query parameter `kind`, with default `confirmation`. Behaviour by kind:
- `confirmation` and `followup` keep the v0.3 side effects: attempts+1, last_contact_at, and new→awaiting_reply.
- The other kinds only append the message to the conversation and set last_contact_at.

### E6. Follow-ups
An order has `follow_up_due` when all of these hold:
- its status is `awaiting_reply`,
- `last_contact_at` is older than `followup_after_hours`,
- `contact_attempts < max_contact_attempts`.

When attempts ≥ max and it is overdue, the order is `follow_up_due = false` and is instead listed in Today as
`suggest_no_answer`.

`GET /orders` gains filters `follow_up_due=true`, `risk=high|blocked|medium` and `has_duplicate=true`.

### E7. Today
`GET /today` returns `{generated_at, counts: {...}, sections: list[TodaySection]}`.
`TodaySection` is `{key, title, hint, severity: info|warn|danger, count, items: list[TodayItem] (max 8)}`.
`TodayItem` is `{kind: order|run|product, id, title, subtitle, action: contact|followup|reply|review|ship|open|research}`.

Sections, in this order:
- `to_contact`: new orders.
- `follow_ups`: follow_up_due.
- `suggest_no_answer`.
- `inbox_review`: runs with needs_review.
- `to_ship`: confirmed for longer than ship_reminder_hours.
- `risky_orders`: new or awaiting orders with high or blocked risk, or with a duplicate_of.
- `product_alerts`: products in `testing` or `scaling` whose profit row over 14 days has verdict `kill` or `fix`, plus
  products with a missing cost_price.

Empty sections are still returned with count 0. The frontend hides them.

### E8. Global search
`GET /search?q=` (q has at least 2 characters) returns `{orders: OrderOut[≤5], products: ProductOut[≤5],
customers: CustomerOut[≤5], runs: RunSummary[≤5]}`. Runs match on request_type, summary text and id prefix.

### E9. Demo seed and tests
Extend the demo seed so that it runs only on the first run, using the same seeded flag:
- Give the sample products cost prices.
- Add 14 days of ad spend across 2 platforms.
- Add enough orders (about 40 in total) that profit, verdicts, risk (one high-risk and one blocked phone), a duplicate,
  overdue follow-ups and confirmed-not-shipped orders all show up. Spread them over the last 14 days.

Existing demo state files that were already seeded with v0.3 data get a one-time `seed_v04` top-up, tracked by its own
flag.

Tests:
- profit math, with a hand-computed fixture
- risk rules
- duplicate detection
- follow-up due and the no-answer suggestion
- templates: CRUD, preview, and the unknown-placeholder 422
- contact kinds
- bulk updates
- ad-spend upsert and import
- the customers list, block and unblock
- Today sections
- search
- business settings validation
- the seed top-up running once

All existing tests must keep passing.

---

## Part F: Frontend redesign and new pages (builder F)

Files F owns: `app/static/dashboard/**` only. The rules from earlier specs still apply: vanilla ES modules, no CDN, no
innerHTML with data, `dir="auto"`, accessible, responsive and light/dark. Code against Part E exactly. When an endpoint
returns 404, degrade gracefully.

### F1. Visual redesign (the whole app)
- **Design tokens.** Rewrite the token layer in `styles.css`:
  - A refined neutral scale (cool slate).
  - One brand accent (deep indigo-violet) plus semantic colours (success, warning, danger, info), each with a soft
    background variant.
  - A radius scale (6/10/14/20).
  - Elevation shadows (sm/md/lg), which in dark mode become subtle borders and glow.
  - A spacing scale.
  - A system font stack with tabular numbers for figures.
  - Dark mode tuned separately, not just inverted.
- **Shell.**
  - Collapsible sidebar. Collapsed, it is icons-only with tooltips; the state is remembered in localStorage.
  - Grouped navigation with small section labels:
    - **Work:** Today, Orders, WhatsApp Inbox, Customers.
    - **Grow:** Products, Profit, Product Research, Ad Studio, Campaigns.
    - **System:** Activity Log, Settings.
  - The active item gets an accent bar.
  - The top bar holds the page title, a search trigger ("Search… Ctrl K"), the mode badge and the theme toggle.
  - On mobile there is a bottom tab bar with the 5 most used items (Today, Orders, Inbox, Products, More).
- **Components.** Polish every component consistently:
  - cards with a header, actions and a body
  - KPI tiles with a delta and a sparkline
  - tables: sticky header, zebra hover, right-aligned numbers, tabular-nums
  - pills: one colour map used everywhere
  - buttons: primary, secondary, ghost, danger, icon; focus rings
  - inputs: consistent heights
  - modals and drawers with enter and exit animation
  - toasts stacked bottom-right
  - skeletons
  - empty states with a small inline SVG illustration and a clear next action

  Respect `prefers-reduced-motion`.
- **Charts.** Upgrade the chart helpers in ui.js: line or area with a hover tooltip and crosshair, bars, stacked bars,
  donut, funnel and sparkline. All are SVG and use theme colours. Follow good dataviz practice: few colours, labelled
  axes, no chart junk.
- Default route becomes `#/today`.

### F2. Today page (`#/today`), the new home
- A greeting with the date.
- A KPI strip: to contact, follow-ups due, to review, to ship, and profit over the last 7 days (from
  `/analytics/profit?days=7`).
- One card per non-empty section from `/today`, ordered by severity. Each item row has a one-click action button:
  - contact or followup: calls `/orders/{id}/contact?kind=…`, then opens wa.me.
  - reply: opens the paste-reply modal.
  - review: opens the Inbox run.
  - ship: opens an order drawer focused on the shipping fields.
  - research: goes to Research prefilled.
  - open: opens the drawer.
- After an action, the section refreshes in place.
- "All clear 🎉" state when every section is empty.

### F3. Profit page (`#/profit`)
- Period selector: 7, 14, 30 or 90 days. Product filter.
- KPI tiles: revenue, ad spend, profit (coloured by sign), ROAS, CPD and margin.
- A daily chart with revenue, spend and profit lines and a tooltip.
- **Product P&L table**, one row per product, with these columns:
  - Spend, Orders, Conf. rate, Delivered, Deliv. rate, Revenue, COGS, Shipping, Returns, Profit, ROAS, CPO.
  - Break-even CPO, shown as a gauge-like bar comparing the actual CPO to break-even.
  - The verdict pill. Hovering it or tapping it shows the reason.

  Clicking a row expands a waterfall chart: revenue → −COGS → −shipping → −returns → −COD fees → −ads → profit.
- A warning banner listing products with a missing cost price, with an inline "Set cost" control that sends a PATCH to
  the product.
- **Ad spend** card:
  - A quick-add form (date defaults to today, product, platform, amount).
  - A small editable table of recent entries with a delete control.
  - Import CSV, reusing the importer mapping wizard with the target fields date, product, platform and amount.
  - A downloadable template.

### F4. Customers page (`#/customers`)
- Search and a risk filter.
- Table columns: customer, phone (masked), city, orders, delivered, returned, revenue, risk pill, last order.
- The customer drawer shows a risk explanation (the reasons), the order history (opening an order drawer), a
  Block/Unblock control (block asks for a reason) and a WhatsApp link.

### F5. Orders upgrades
- Risk pill next to the customer, with the reasons in a tooltip.
- A "Possible duplicate of #…" warning chip.
- A follow-up-due clock icon.
- New filter chips: Follow-up due, Risky, Duplicates.
- The row action menu offers Confirmation / Follow-up / Shipped / Delivery day / Review request, each sending via
  `contact?kind=`. Show the API `warning` in a confirm dialog before opening WhatsApp.
- The order drawer gets a Shipping section (courier, tracking number, shipping cost, and the timestamps read-only) and a
  risk box.
- Bulk actions:
  - Mark shipped, with a courier and an optional tracking prefix, via `/orders/bulk`.
  - Change status.
  - Export.

### F6. Settings upgrade (`#/settings`)
Tabs:
- **Business:** a form for `/settings/business`, with inline help on each field.
- **Message templates:** pick a kind and a language, then edit the body. Placeholder chips insert at the cursor. Show a
  live preview from `/settings/templates/preview`, debounced. Reset to default. A "customised" marker appears in the
  kind×language grid.
- **System:** the existing config info.

### F7. Command palette and shortcuts
- `Ctrl/Cmd+K` or the search trigger opens a palette. Typing at least 2 characters calls `/search` (debounced),
  grouping orders, products, customers and runs. Without a query it shows the navigation commands ("Go to Orders"…)
  and actions ("Import orders", "Add ad spend", "New product", "Toggle theme").
- Arrow keys and Enter navigate the results; Esc closes the palette.
- `?` shows a shortcuts sheet. `g` then a letter jumps between pages: g t Today, g o Orders, g p Products, g f Profit,
  g c Customers, g i Inbox.

### F8. Overview
Keep the page, but restyle it with the new chart components. Add a profit sparkline tile linking to Profit.
