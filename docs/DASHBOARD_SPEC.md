# v0.2 — Improvements + Dashboard (architect spec)

Two builders work in parallel on disjoint files. `docs/ARCHITECTURE.md` still applies.
Allowed dependencies are unchanged (no new pip packages, no CDN/npm for the dashboard).

---

## Part A — Backend improvements (builder A)

Files A owns: `app/api/**`, `app/db/**`, `app/core/config.py`, `app/demo.py`, `app/llm/demo_responses.py`,
`app/llm/fake.py`, `app/agents/order_confirmation/**`, `app/audit/reader.py`, `app/main.py`, `alembic/versions/0003_*`,
`tests/**`, `start.ps1`, `start.bat`, `.gitignore`, README sections about these features.
A must NOT create or edit anything under `app/static/`.

### A1. Run listing — `GET /agents/runs`
Query: `request_type`, `status`, `limit` (1–200, default 50), `offset` (≥0). Newest first.
Response `RunPage{items: list[RunSummary], total: int, limit: int, offset: int}`.
`RunSummary{run_id, request_type, status, error_type, error, review_status, created_at, updated_at, headline: str}`.
`headline` is built in the API layer from the stored input/output (never raises; falls back to request_type):
- new_product: `"<product_name or query> — <recommendation> (<score>)"`
- generate_ad_copy: `"<product_name> · <language>"`
- handle_whatsapp_message: `"Order <order_id> · <intent> (<confidence as %>)"`
- analyze_campaign: `"<n ads> ads · <n underperformers> flagged"`
Add `RunStore.list(...)` to the Protocol, SqlRunStore and InMemoryRunStore. Register this route BEFORE `/runs/{run_id}`.

### A2. Stats — `GET /agents/stats?days=7` (1–90)
`StatsOut{days, total_runs, by_status: dict[str,int], by_type: dict[str,int], needs_review_open: int,
success_rate: float | None (succeeded+reviewed+needs_review over finished runs), input_tokens: int,
output_tokens: int, estimated_cost_usd: float, cost_by_agent: dict[str, float],
runs_per_day: list[{date: "YYYY-MM-DD", count: int}] (one entry per day in the window, zeros included),
model: str, llm_kind: "real" | "fake", demo_mode: bool, cost_note: str}`.
Cost = Σ over agent_logs rows in the window with a known model: tokens × price.
Prices in `app/core/config.py` as a constant `MODEL_PRICES_USD_PER_MTOK`:
`claude-opus-5-5: (4.00, 20.00)`, `claude-sonnet-5-5: (2.00, 10.00)`, `claude-haiku-5-5: (0.10, 0.50)`,
`claude-fable-5-2: (8.00, 40.00)`. Unknown/null model → 0. `cost_note`: "Estimate from token counts; excludes web-search fees." (+ " Demo answers are free." when llm_kind is fake).
Implement aggregation for both SQL and memory readers (add `StatsReader` or methods on LogReader + RunStore — your call, keep it simple).

### A3. Human review of WhatsApp replies — `POST /agents/runs/{run_id}/review`
Body `ReviewAction{action: Literal["approve","reject"], final_reply: str | None (1–1000 chars when given), note: str | None}`.
- 404 unknown run; 409 if request_type != handle_whatsapp_message or status != "needs_review".
- approve: reply = final_reply or the stored draft_reply; call `mock_whatsapp.send_whatsapp_message(phone_from_run_input, reply)`
  (MOCK — never real); status → `"reviewed"`, review_status `"approved"`.
- reject: nothing sent; status → `"reviewed"`, review_status `"rejected"`.
- Store `review` JSON: `{action, final_reply, note, reviewed_at, message_id}`. Write one audit row
  `agent_name="human_review", node_name="review"` (no unmasked phone).
- Response: `RunResponse[dict]` of the updated run (result = output, plus top-level `review` field — extend the
  envelope with optional `review: dict | None` and `review_status: str | None`; GET /agents/runs/{id} returns them too).
- Migration `0003_run_review.py`: add `review_status String(16) NULL`, `review JSONB NULL` to agent_runs.
  RunRecord + both stores get `set_review(run_id, *, status, review_status, review)`.

### A4. Order guardrail: price mismatch
New deterministic rule in `apply_guardrails`: find money amounts in `draft_reply` (a number, allowing `.`/`,`
decimals and thin/normal spaces as thousand separators, adjacent — before or after, optional space — to a
currency token: `MAD, DH, DHS, dh, dhs, درهم, KES, KSh, Ksh, EUR, €, USD, $, XOF, FCFA, CFA, TND, DZD, EGP, NGN, ₦, GHS`
or the order's own currency code). If any amount ≠ the order total (tolerance 0.01), fire
`"Reply mentions an amount (<x>) that differs from the order total (<total>)."`. Plain numbers without a currency
(quantities, dates, order ids) never fire. Tests: matching amount OK, wrong amount fires, "2 pièces" OK,
Arabic-script currency fires/doesn't correctly, decimal-comma `199,00 DH` equals 199.

### A5. Public config — `GET /agents/config`
`{version: "0.2.0", demo_mode, llm_kind, model, whatsapp_auto_send, order_confidence_threshold, order_auto_handle_cancel}`.
Never include keys or URLs with credentials.

### A6. Serve the dashboard
In `create_app()`: if `app/static/dashboard/index.html` exists, mount `StaticFiles(directory=..., html=True)` at
`/dashboard`; `GET /` redirects (307) to `/dashboard/`. If it doesn't exist, skip silently (tests must pass either way).
Bump FastAPI app version to 0.2.0.

### A7. Better demo mode
- Canned responses ECHO the request where it matters, so the demo feels real: product name/query in research +
  ad copy; requested language and script style in ad copy (keep a small set of sample texts per language:
  Darija-latin, Darija-arabic, French, English, Swahili, fallback English with a note); order id, customer name,
  product, quantity, total + currency in the WhatsApp reply; intent still picked by keywords
  (confirm/cancel/question/injection/unclear) with confidence that makes some go to review.
  Implement with FakeLLM callables that parse the user prompt (the prompts are built by our own code — use the tagged
  sections they already contain).
- FakeLLM results report `model="demo-fake"` and plausible token counts (so stats tiles aren't all zero), but cost
  stays 0 because the model isn't priced.
- Persist demo state (runs + audit entries) to `.demo_state.json` at the project root after each write
  (thread-safe, atomic write via temp file + replace), loaded at startup, so history survives restarts.
  `DEMO_STATE_FILE` setting (default `.demo_state.json`; empty string disables). Add it to `.gitignore`.
  Checkpoints stay in memory (resume in demo after restart just re-runs).

### A8. One-click start (Windows)
`start.ps1`: checks `.venv` exists (else prints setup instructions and exits), starts uvicorn on port 8000, polls
`/health` up to 60 s, then opens `http://localhost:8000/dashboard/` in the default browser, and keeps the server in the
foreground (Ctrl+C stops it). `start.bat`: `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"` so
the owner can double-click it. README: add "One-click start" section.

### A9. Tests
Every item above gets tests (memory stores + FakeLLM; SQL paths only if they can run without Postgres — otherwise
leave them untested and say so). All existing tests keep passing.

---

## Part B — Dashboard frontend (builder B)

Files B owns: everything under `app/static/dashboard/` and nothing else.
Pure static files: `index.html`, `styles.css`, `app.js` (+ more ES modules in `js/` if you want). No build step, no
frameworks, no CDN, no web fonts — it must work offline. Served by FastAPI at `/dashboard/`; call the API with
relative URLs (`/agents/...`, `/health`).

### Security (non-negotiable)
All text from the API (model output, customer messages, product names) is untrusted: render with `textContent` /
`createElement`, never `innerHTML` with interpolated data. URLs from `sources` only rendered as links when they start
with `http://` or `https://`, with `rel="noopener noreferrer" target="_blank"`.

### API contract (existing + new from Part A)
Existing: `POST /agents/research-product` (body = ProductResearchInput + `async_mode`), `POST /agents/generate-ad-copy`,
`POST /agents/handle-message`, `POST /agents/analyze-campaign` (+ `async_mode`), `GET /agents/logs`,
`GET /agents/runs/{id}`, `POST /agents/runs/{id}/resume`, `GET /health`. Read the exact field names from
`app/agents/*/schemas.py`, `app/api/schemas.py`, `app/audit/reader.py`, `app/api/routes_agents.py`.
New (being built now by Part A, code against this contract exactly): `GET /agents/runs`, `GET /agents/stats`,
`POST /agents/runs/{id}/review`, `GET /agents/config` — see A1, A2, A3, A5 above for shapes; run envelopes gain optional
`review` and `review_status`; run status may be `"reviewed"`.
Errors: FastAPI returns `{detail: ...}`; detail is either a string, a list (422 validation — show field + msg), or a
dict `{error_type, message, run_id}`. Show a readable toast for each.

### Information architecture
Left sidebar (collapsible on small screens): **Overview, Product Research, Ad Studio, WhatsApp Inbox, Campaigns,
Activity Log, Settings**. Hash routing (`#/overview` …). Top bar: page title + mode badge from `/agents/config`:
"DEMO · sample answers" (amber) when llm_kind is fake, "DEMO · real Claude" when demo with key, "LIVE · <model>" (green)
otherwise; badge tooltip explains. Light/dark: follow `prefers-color-scheme`, plus a toggle saved in localStorage
(wrap storage in try/catch). Design tokens as CSS variables on `:root` with a dark override.

### Pages
1. **Overview** — KPI tiles from `/agents/stats?days=7`: runs, needs review (click → Inbox), success rate,
   estimated AI cost (+ cost_note as small text). Runs-per-day bar chart (inline SVG), cost by agent horizontal bars,
   recent runs table from `/agents/runs?limit=10` (headline, type chip, status pill, time ago); click a row → Run drawer.
   Period selector 7/30 days.
2. **Run drawer** (slide-over, used everywhere) — status, timestamps, error, the result rendered with the same
   component the agent page uses, collapsible raw input/output JSON, and the **audit timeline** from
   `/agents/logs?run_id=<id>&limit=200` ordered oldest→newest: one card per node (agent · node, status, duration,
   model, tokens, reasoning truncated with "more"). Resume button if status failed/running.
3. **Product Research** — form: query, target markets as chip input (2-letter codes, uppercase), notes, "Run in
   background" toggle (async_mode → 202 → poll `/agents/runs/{id}` every 2 s with a progress state, max 5 min).
   Result: score ring (0–100, colour by verdict: go green ≥70, test_small amber 50–69, no_go red <50), verdict badge,
   reasoning, demand signals with strength pills, price range + suggested price, suggested markets with rationale,
   risks list, sources as links. Right column: recent research runs (from `/agents/runs?request_type=new_product`),
   click loads it. Button "Write ads for this product" → Ad Studio pre-filled (name, description from reasoning,
   price = suggested price, market = first suggested market).
4. **Ad Studio** — form: product name, description, benefits (add/remove list), price + currency, target market,
   language (select: Darija, French, Arabic, English, Swahili, Spanish, Other…→ text), script style (native/latin,
   with hint "latin = Arabizi for Darija"), tone, offer, video length slider 15–60 s. Result: three hook cards
   (angle tag, hook text, visual direction, copy button); a 9:16 phone frame preview showing the scenes as a vertical
   timeline (time range, visual, voiceover, on-screen text) with a scene stepper; CTA + caption with copy buttons;
   "Copy full script" (plain-text export). `dir="auto"` on every text element so Arabic renders correctly.
5. **WhatsApp Inbox** — left: review queue (`/agents/runs?request_type=handle_whatsapp_message&status=needs_review`)
   + tabs for All / Reviewed. Right: conversation view in chat bubbles (customer message, AI draft as an editable
   bubble/textarea), intent badge, confidence bar with a marker at `order_confidence_threshold`, review reasons list,
   order card (order id, product, qty, total, city; phone shown masked ••••1234). Actions: **Approve & send (mock)**,
   **Reject** → `POST /agents/runs/{id}/review`, then refresh queue; clearly label "mock send — not connected to
   WhatsApp yet". Above the queue: **Test a message** composer (collapsible) with order fields + customer message +
   optional history, posting to `/agents/handle-message`; prefill buttons with 4 sample messages (Darija confirm,
   French question, cancel, unclear).
6. **Campaigns** — controls: "Analyze sample data" (source mock), "Upload CSV" (file input, parse client-side with a
   small RFC-4180-ish parser handling quotes; map headers to AdPerformanceRow fields; show row count + per-row errors;
   send as `source: "inline", rows`), "Download CSV template" (generated client-side with the exact headers), platform
   filter, target cost per delivered, date range. Result: totals tiles (spend, orders, delivered, cost per delivered,
   ROAS, confirmation rate), per-ad table (sortable columns, flag severity colour: pause red / reduce amber /
   watch blue, reasons on hover/expand), cost-per-delivered by hook and by angle bar charts (SVG), budget moves as
   "from → to · % · rationale" cards, winning hook/angle callouts, summary paragraph, recommendations checklist.
7. **Activity Log** — table from `/agents/logs` with filters (agent, status, run id, since/until), pagination,
   expandable rows (input/output JSON pretty-printed, reasoning), click run id → Run drawer.
8. **Settings** — read-only config from `/agents/config` + `/health`; a "How to go live" box: add ANTHROPIC_API_KEY to
   `.env`, optional `ANTHROPIC_MODEL=claude-sonnet-5-5` for lower cost, restart with start.bat; and what each toggle in
   `.env` means (auto-send, thresholds).

### Quality bar
- Looks like a polished SaaS product: consistent 8px spacing grid, clear hierarchy, cards, subtle borders/shadows,
  one accent colour, tabular numbers, good empty states ("No runs yet — try Product Research"), skeleton loaders,
  disabled buttons while loading, toasts for success/error.
- Responsive: usable at 1280px and 390px wide (sidebar becomes a top menu; tables scroll horizontally inside their card).
- Accessible: real `<label>`s, buttons are `<button>`, focus-visible styles, aria-live for toasts, contrast ≥ 4.5:1.
- Numbers: money with currency (Intl.NumberFormat), percents with 1 decimal, relative times ("3 min ago").
- Keep JS organised: `api.js` (fetch wrapper + error parsing), `ui.js` (DOM helpers `el(tag, attrs, ...children)`,
  toast, drawer, charts), one module per page.
