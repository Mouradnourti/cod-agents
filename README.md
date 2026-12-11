# COD Agents

A FastAPI service that runs four Claude-powered agents for a cash-on-delivery (COD) e-commerce operator selling through short-form video ads: **product research** (web search + scoring), **ad copy** (hooks and 9:16 video scripts in any language, e.g. Darija), **order confirmation** (classify a customer's WhatsApp reply and draft an answer, with hard guardrails and a human-review queue) and **campaign analyst** (deterministic ad metrics plus an LLM interpretation). Every request goes through a LangGraph orchestrator that routes it to the right agent subgraph, persists the result, and writes one audit row per node so each run can be traced and resumed.

![Today: orders to contact, follow-ups, replies to review and risky orders](docs/screenshots/today.jpg)

▶ **[Watch the 56-second demo](docs/demo.mp4)** (demo mode, canned answers): the Today
to-do list, orders, a cancellation held for review in the WhatsApp inbox, product
research, ad copy in Darija, the campaign analyst, profit per product and the
product pipeline.

| WhatsApp inbox (human review) | Product research |
|---|---|
| ![A French cancellation held for review, with the AI draft and confidence](docs/screenshots/inbox.jpg) | ![Go / no-go score with price range](docs/screenshots/research.jpg) |

| Ad Studio | Campaign analyst |
|---|---|
| ![Hooks and a 9:16 video script in Darija](docs/screenshots/ads.jpg) | ![Ad metrics, winners and ads to pause](docs/screenshots/campaigns.jpg) |

| Profit | Orders |
|---|---|
| ![Daily revenue, spend and profit, and P&L per product](docs/screenshots/profit.jpg) | ![Order funnel with risk and duplicate flags](docs/screenshots/orders.jpg) |

```
 client
   |  POST /agents/...            (async_mode=true -> 202 + run_id, poll GET /agents/runs/{id})
   v
 FastAPI (app/api) ----------------------------------------------+
   |  runner.submit() -> agent_runs row (status=queued)            |  async_mode only
   v                                                               v
 OrchestratorRunner  <--------- execute(run_id) ---------  Celery worker  <--  Redis (broker)
   |
   v
 LangGraph orchestrator (thread_id = run_id)
   START -> route -> [ product_research | ad_copy | order_confirmation | campaign_analyst | reject ] -> persist -> END
                          (each agent is its own LangGraph subgraph; one audit row per node)
   |
   v
 Postgres 16 + pgvector
   agent_runs         run lifecycle: queued/running/succeeded/needs_review/failed, input, output, error
   agent_logs         one row per node: input, output, reasoning, model, tokens, duration
   knowledge_items    product-research results (embedding column, NULL until an embedder is wired)
   checkpoints*       LangGraph checkpoint tables (created at runtime by PostgresSaver.setup())
```

## Quick look (demo mode, no Docker or API key)

Run the whole API on your machine with no Postgres, no Redis and no Anthropic key, then click "Try it out" on every endpoint in the Swagger UI.

PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DEMO_MODE="true"
uvicorn app.main:app --reload
```

bash:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DEMO_MODE=true
uvicorn app.main:app --reload
```

Then open http://localhost:8000/docs.

- Without an API key, the answers are **canned sample data**, not real AI output (responses carry the header `X-Demo-Mode: fake-llm`).
- Set `ANTHROPIC_API_KEY` as well and the agents use real Claude, still with no database (`X-Demo-Mode: real-llm`).
- Runs and audit rows are kept in memory and saved to `.demo_state.json`, so history survives restarts (checkpoints do not). `async_mode` works (a background thread replaces Celery).

## One-click start (Windows)

Double-click `start.bat` (after the one-time venv setup below). It checks that `.venv` exists, starts the API on port 8000, waits for `/health` (up to 60 s) and opens the dashboard at http://localhost:8000/dashboard/. Closing the window or pressing Ctrl+C stops the server. With `DEMO_MODE=true` in `.env` no database, Redis or API key is needed. In demo mode, runs and audit rows are saved to `.demo_state.json` (setting `DEMO_STATE_FILE`; empty disables) so history survives restarts.

## Dashboard and v0.2 endpoints

- `GET /` redirects to `/dashboard/` (served from `app/static/dashboard/` when present).
- `GET /agents/runs` (filters `request_type`, `status`, `limit`, `offset`), `GET /agents/stats?days=7` (counts, tokens, estimated cost), `GET /agents/config` (public settings, never secrets).
- `POST /agents/runs/{id}/review` with `{"action": "approve" | "reject", "final_reply": "...", "note": "..."}` resolves a WhatsApp run in `needs_review`. Approving sends through the MOCK sender only (nothing reaches WhatsApp). Run `alembic upgrade head` to add the `review` columns (migration 0003).
- Order guardrail: a reply that states an amount different from the order total is sent to human review.

## Project layout

```
app/
  main.py                  create_app(): FastAPI app, request-id middleware, /health
  api/                     routes_agents.py (endpoints), schemas.py (RunResponse), deps.py (DI wiring)
  agents/
    product_research/      search -> evaluate -> finalize
    ad_copy/               generate -> validate -> (retry once)
    order_confirmation/    classify_and_draft -> guardrails -> dispatch
    campaign_analyst/      load_data -> compute_metrics -> analyze -> merge (metrics.py = pure rules)
  orchestrator/            graph.py (route/agent/persist), runner.py (submit/execute/resume),
                           checkpointer.py (Postgres + memory), knowledge.py, state.py
  audit/                   logger.py (agent_logs writer, never raises), reader.py (GET /agents/logs)
  db/                      SQLAlchemy models, session, run store (SQL + in-memory)
  integrations/            mock_ads.py, mock_whatsapp.py, embeddings.py  (all "# MOCK:" functions)
  llm/                     Anthropic client wrapper, FakeLLM for tests, error types
  worker/                  celery_app.py, tasks.py (execute_run_task)
  core/                    config.py (Settings), schemas.py (Price, Source...), logging.py
alembic/versions/          0001_initial (tables + pgvector), 0002_run_error_type
data/mock_ads.csv          sample ad performance rows (Meta + TikTok)
scripts/                   terminal test scripts, one per agent + orchestrator
tests/                     pytest suite (fakes only: no API key, no DB)
docs/ARCHITECTURE.md       the design spec
docker-compose.yml         optional dev Postgres (pgvector) + Redis
```

## Prerequisites

- **Python 3.12.** Python 3.15 currently cannot install some LangGraph dependencies (for example `zstandard`) without C++ build tools, so use 3.12.
- **PostgreSQL 16 with the pgvector extension**, and **Redis 7**. Or just Docker: the included `docker-compose.yml` starts `pgvector/pgvector:pg16` and `redis:7`.
- An **Anthropic API key** (only needed for real LLM calls; tests and `--fake` scripts do not need one).

## Setup

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env        # then edit .env and set ANTHROPIC_API_KEY
docker compose up -d               # Postgres (cod/cod, db cod_agents) + Redis
alembic upgrade head
```

**macOS / Linux (bash)**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env               # then edit .env and set ANTHROPIC_API_KEY
docker compose up -d
alembic upgrade head
```

Alembic creates `agent_runs`, `agent_logs`, `knowledge_items` (and `CREATE EXTENSION vector`). The **LangGraph checkpoint tables are not part of the migrations**: they are created automatically on first run by `PostgresSaver.setup()` (idempotent) when the API or worker first builds the default runner.

## Running

```bash
# API (Swagger UI at http://localhost:8000/docs)
uvicorn app.main:app --reload --port 8000
```

Celery worker (needed only for `async_mode=true`):

```bash
# macOS / Linux
celery -A app.worker.celery_app worker --loglevel=info
```

```powershell
# Windows: the default prefork pool is not supported, use the solo pool
celery -A app.worker.celery_app worker --loglevel=info --pool=solo
```

To skip Redis and the worker in development, set `CELERY_TASK_ALWAYS_EAGER=true`: `async_mode=true` requests then run inline inside the API process (the request blocks until the run finishes, but the response is still 202 with `status: "queued"`; polling then shows the final state). Postgres is still required.

## v0.3: products, orders, click-to-WhatsApp

- `/products` (CRUD, `GET /products/{id}/runs`): pipeline stages idea / testing / scaling / paused / killed, margin and per-product KPIs.
- `/orders`: list/search, create, `POST /orders/import` (batch upsert by `external_id`, per-row errors), `PATCH`, `DELETE`, `GET /orders/stats`.
- `POST /orders/{id}/contact` returns a pre-filled `https://wa.me/...` link in the customer's language and records the attempt (nothing is sent). `POST /orders/{id}/reply` runs the Order Confirmation agent on the pasted customer reply and updates the order status (confirm/cancel; cancels wait for review approval).
- The four agent POST endpoints take optional `?product_id=` (and `?order_id=` on `/agents/handle-message`); `GET /agents/runs` filters by both. Run `alembic upgrade head` (migration 0004).
- Demo mode seeds 3 sample products and 12 sample orders on the first start with an empty state (`DEMO_SEED=false` to skip); the state file also holds products, orders and a `seeded` flag.

## v0.4: profit, customer risk, follow-ups

New endpoints (all JSON; money is rounded to 2 decimals; in demo mode everything persists in the state file):

| Endpoint | What it does |
| --- | --- |
| `GET/PUT /settings/business` | Runtime-editable business settings (shop name, currency, phone country code, follow-up hours, shipping/return cost, COD fee, risk threshold). The `.env` values only seed the first defaults. |
| `GET /settings/templates`, `PUT/DELETE /settings/templates/{kind}/{language}`, `POST /settings/templates/preview` | Edit the 5 message kinds x 6 languages. Unknown `{placeholders}` are a 422. |
| `POST /orders/{id}/contact?kind=confirmation\|followup\|shipped\|delivery_day\|review_request` | Builds the message and `wa.me` link (sends nothing). `warning` is set for blocked / high-risk phones. |
| `POST /orders/bulk` | `{ids, status?, courier?, tracking_prefix?}` for up to 500 orders. |
| `GET /orders?follow_up_due=true&risk=high,blocked&has_duplicate=true` | Derived filters. Orders carry `risk`, `duplicate_of`, `follow_up_due` and the shipping fields. |
| `GET /ad-spend`, `PUT /ad-spend`, `POST /ad-spend/import`, `DELETE /ad-spend/{id}` | Daily ad spend per product and platform (one row per date/product/platform). |
| `GET /analytics/profit?days=30&product_id=` | Profit per product after ad spend, COGS, shipping, returns and COD fees, with a verdict (`scale`, `watch`, `fix`, `kill`, `not_enough_data`). Math lives in `app/analytics/profit.py`. |
| `GET /customers`, `GET /customers/{phone_key}`, `POST/DELETE /customers/{phone_key}/block` | Customers grouped by phone, risk level and the blocklist. |
| `GET /today` | The to-do list: orders to contact, follow-ups, replies to review, orders to ship, risky orders, product alerts. |
| `GET /search?q=` | Orders, products, customers and runs. |

Run `alembic upgrade head` for migration `0005_profit_risk`. Demo state files written by v0.3 get a one-time
top-up with sample ad spend and orders (flag `seed_v04` in the state file).

## Environment variables

Read from the process environment or `.env` (see `.env.example`). Names are case-insensitive; unknown variables are ignored.

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Anthropic API key. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Model used by every agent. |
| `LLM_REFUSAL_FALLBACK` | `true` | Use the server-side refusal fallback beta when the SDK supports it. |
| `EFFORT_PRODUCT_RESEARCH` | `high` | Reasoning effort (`low`/`medium`/`high`) for product research. |
| `EFFORT_AD_COPY` | `medium` | Effort for ad copy. |
| `EFFORT_ORDER_CONFIRMATION` | `low` | Effort for order confirmation. |
| `EFFORT_CAMPAIGN_ANALYST` | `medium` | Effort for the campaign analyst. |
| `RESEARCH_MAX_WEB_SEARCHES` | `5` | Max web searches per product research. |
| `DATABASE_URL` | `postgresql+psycopg://cod:cod@localhost:5432/cod_agents` | SQLAlchemy URL (the `+psycopg` part is stripped for the checkpointer DSN). |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker and result backend. |
| `CELERY_TASK_ALWAYS_EAGER` | `false` | Run Celery tasks inline (no Redis/worker needed). |
| `ORDER_CONFIDENCE_THRESHOLD` | `0.80` | Below this confidence an order reply needs human review. |
| `ORDER_AUTO_HANDLE_CANCEL` | `false` | If false, cancellations always go to a human. |
| `WHATSAPP_AUTO_SEND` | `false` | If true, replies that pass all guardrails are "sent" (mock sender today). |
| `EMBEDDING_DIM` | `1024` | Dimension of the `knowledge_items.embedding` vector column. Changing it after migrating needs a new migration. |
| `DEFAULT_PHONE_COUNTRY_CODE` | `212` | Prefix added to national numbers (leading 0) for wa.me links. |
| `DEFAULT_CURRENCY` | `MAD` | Currency for new products/orders without one. |
| `DEFAULT_MESSAGE_LANGUAGE` | `darija_latin` | Confirmation message language when the order has none. |
| `SHOP_NAME` | `our shop` | Shop name used in confirmation messages. |
| `DEMO_SEED` | `true` | Demo mode only: seed sample products/orders on the first run. |
| `LOG_LEVEL` | `INFO` | Log level. |

## Endpoints

Base URL below is `http://localhost:8000`. Every agent endpoint returns the envelope `{"run_id", "status", "result", "error"}`; `status` is one of `queued`, `running`, `succeeded`, `needs_review`, `failed`. Failed synchronous runs return an error body `{"detail": {"run_id", "error_type", "message"}}` with HTTP 422 (`refusal`, `validation`, `no_data`, `unknown_request`), 502 (`llm_error`) or 500 (`internal`). If enqueueing fails for `async_mode`, you get 503.

### POST /agents/research-product

Synchronous:

```bash
curl -X POST http://localhost:8000/agents/research-product \
  -H "Content-Type: application/json" \
  -d '{"query": "LED galaxy projector", "target_markets": ["MA", "KE"], "notes": "Budget under 60 MAD landed cost"}'
```

```json
{
  "run_id": "6f1c0a52-3b7e-4f0e-9d0b-2f1d8a4c7e11",
  "status": "succeeded",
  "result": {
    "product_name": "LED Galaxy Projector",
    "product_score": 72,
    "recommendation": "go",
    "reasoning": "Demand 15/20; margin 16/20; visual wow 18/20; competition 10/20; logistics 13/20. Total 72.",
    "demand_signals": [{"signal": "Active listings on Jumia MA", "strength": "high", "source_url": "https://www.jumia.ma/..."}],
    "price_range": {"min": 150, "max": 250, "currency": "MAD"},
    "suggested_price": {"amount": 199, "currency": "MAD"},
    "suggested_markets": [{"country_code": "MA", "rationale": "Proven demand"}],
    "risks": ["Market saturation"],
    "sources": [{"title": "Jumia Morocco", "url": "https://www.jumia.ma/..."}]
  },
  "error": null
}
```

Asynchronous (`async_mode`, returns **202** immediately; needs the Celery worker or `CELERY_TASK_ALWAYS_EAGER=true`), then poll:

```bash
curl -X POST http://localhost:8000/agents/research-product \
  -H "Content-Type: application/json" \
  -d '{"query": "LED galaxy projector", "target_markets": ["MA"], "async_mode": true}'
# -> {"run_id": "6f1c0a52-...", "status": "queued", "result": null, "error": null}

curl http://localhost:8000/agents/runs/6f1c0a52-3b7e-4f0e-9d0b-2f1d8a4c7e11
# -> {"run_id": "6f1c0a52-...", "status": "running", "result": null, "error": null}
# ... later: "status": "succeeded" with the same "result" as the sync call
```

`analyze-campaign` also accepts `async_mode`. `generate-ad-copy` and `handle-message` are always synchronous.

### POST /agents/generate-ad-copy

```bash
curl -X POST http://localhost:8000/agents/generate-ad-copy \
  -H "Content-Type: application/json" \
  -d '{
    "product_name": "LED galaxy projector",
    "product_description": "USB projector that turns any room into a starry night sky.",
    "key_benefits": ["7 colors", "Remote control", "USB powered"],
    "price": {"amount": 199, "currency": "MAD"},
    "target_market": "ma",
    "language": "Darija",
    "script_style": "latin",
    "tone": "ugc_casual",
    "offer": "Free delivery, pay on delivery",
    "video_length_seconds": 30
  }'
```

```json
{
  "run_id": "0c9e4c7a-...",
  "status": "succeeded",
  "result": {
    "language": "Darija (Latin / Arabizi)",
    "hooks": [{"text": "Chouf had l-ghorfa kifach tbeddlat f 5 dqayeq!", "angle": "demonstration", "visual_direction": "Dark room, projector on, stars fill the ceiling"}],
    "script": {
      "format": "9:16", "total_duration_seconds": 30,
      "scenes": [{"start_s": 0, "end_s": 3, "visual": "Ceiling fills with stars", "voiceover": "Wach chefti shi mera l-plafond kaykoun hakka?", "on_screen_text": "Wow!"}]
    },
    "cta": "Tleb daba, l-livraison mjanya w tkhelles mnin ytwesslek.",
    "caption": "Ghorfa dyalek ghadi tweli sma dyal njoum. #maroc #galaxy"
  },
  "error": null
}
```

(The real result has 3 hooks and scenes that run contiguously from 0 s to the video length; both are enforced, see "How the agents decide".)

### POST /agents/handle-message

A customer WhatsApp reply (Darija) for a pending order. The phone number is personal data: it is never logged unmasked and never sent to the LLM.

```bash
curl -X POST http://localhost:8000/agents/handle-message \
  -H "Content-Type: application/json" \
  -d '{
    "customer_message": "wakha, confirmi ghadi nkhelles mnin ytwesslni",
    "order": {
      "order_id": "ORD-1042",
      "customer_name": "Salma",
      "phone": "+212612345678",
      "product_name": "LED galaxy projector",
      "quantity": 1,
      "total_price": {"amount": 199, "currency": "MAD"},
      "delivery_city": "Casablanca",
      "delivery_address": "12 rue des Orangers"
    },
    "conversation_history": [
      {"role": "agent", "text": "Salam Salma, wach t2akdi talab dyalek: 1 LED galaxy projector b 199 MAD?"}
    ]
  }'
```

A French message works the same way (`"customer_message": "Bonjour, je ne veux plus la commande, annulez svp"`); that one comes back as `needs_review` because cancellations are held for a human by default.

```json
{
  "run_id": "b2a1d3f4-...",
  "status": "succeeded",
  "result": {
    "order_id": "ORD-1042",
    "intent": "confirm",
    "confidence": 0.96,
    "detected_language": "Darija (Arabizi)",
    "draft_reply": "Mrhba Salma! Talab dyalek: 1 LED galaxy projector b 199 MAD l Casablanca, tkhelles mnin ytwesslek. Choukran!",
    "needs_human_review": false,
    "review_reasons": [],
    "reasoning": "Explicit agreement ('wakha, confirmi').",
    "auto_sent": false
  },
  "error": null
}
```

`status` is `needs_review` (instead of `succeeded`) whenever `needs_human_review` is true. `auto_sent` stays `false` unless `WHATSAPP_AUTO_SEND=true` and no guardrail fired.

### POST /agents/analyze-campaign

From the bundled mock data (`data/mock_ads.csv`), optionally filtered:

```bash
curl -X POST http://localhost:8000/agents/analyze-campaign \
  -H "Content-Type: application/json" \
  -d '{"source": "mock", "platform": "tiktok", "target_cost_per_delivered": 10, "min_spend_for_judgement": 20}'
```

Inline rows (`source: "inline"` requires `rows`):

```bash
curl -X POST http://localhost:8000/agents/analyze-campaign \
  -H "Content-Type: application/json" \
  -d '{
    "source": "inline",
    "rows": [
      {"date": "2026-11-28", "platform": "meta", "campaign_id": "c1", "ad_id": "A1", "ad_name": "Demo ad",
       "hook": "Your room becomes a galaxy", "angle": "demonstration", "spend": 40.0, "impressions": 9000,
       "clicks": 270, "orders": 12, "confirmed_orders": 10, "delivered_orders": 7, "revenue_delivered": 161.0,
       "currency": "USD"},
      {"date": "2026-11-28", "platform": "tiktok", "campaign_id": "c2", "ad_id": "B1", "ad_name": "Price ad",
       "hook": "Only 199 MAD", "angle": "price_value", "spend": 60.0, "impressions": 20000, "clicks": 100,
       "orders": 5, "confirmed_orders": 2, "delivered_orders": 0, "revenue_delivered": 0, "currency": "USD"}
    ]
  }'
```

```json
{
  "run_id": "d41f...",
  "status": "succeeded",
  "result": {
    "period_start": "2026-11-28", "period_end": "2026-11-28",
    "target_cost_per_delivered": 5.71,
    "totals": {"spend": 100.0, "delivered_orders": 7, "cost_per_delivered": 14.29, "roas": 1.61, "currency": "USD"},
    "ad_metrics": [{"ad_id": "A1", "cost_per_delivered": 5.71, "ctr": 0.03, "...": "..."}],
    "hook_metrics": [], "angle_metrics": [],
    "underperformers": [{"ad_id": "B1", "severity": "pause", "reasons": ["Spent 60.00 with zero delivered orders."]}],
    "budget_reallocation": [{"from_ad_id": "B1", "to_ad_id": "A1", "percent_of_from_budget": 100, "rationale": "..."}],
    "winning_hook": {"name": "Your room becomes a galaxy", "rationale": "..."},
    "winning_angle": {"name": "demonstration", "rationale": "..."},
    "summary": "...", "recommendations": ["..."]
  },
  "error": null
}
```

If no rows survive the filters the run fails with HTTP 422 and `error_type: "no_data"`.

### GET /agents/logs

Newest first. Filters (all optional): `agent_name`, `run_id`, `status` (`success`|`error`), `since`, `until` (ISO 8601), `limit` (1-200, default 50), `offset`.

```bash
curl "http://localhost:8000/agents/logs?agent_name=order_confirmation&status=success&since=2026-11-28T00:00:00Z&limit=20&offset=0"
curl "http://localhost:8000/agents/logs?run_id=6f1c0a52-3b7e-4f0e-9d0b-2f1d8a4c7e11"
```

```json
{
  "items": [
    {"id": 412, "run_id": "6f1c0a52-...", "agent_name": "orchestrator", "node_name": "persist",
     "input": {"request_type": "new_product"}, "output": {"status": "succeeded", "knowledge_saved": true, "knowledge_error": null},
     "reasoning": null, "status": "success", "error": null, "model": null,
     "input_tokens": null, "output_tokens": null, "duration_ms": 12, "created_at": "2026-12-01T10:15:03.120Z"}
  ],
  "total": 8, "limit": 20, "offset": 0
}
```

### GET /agents/runs/{run_id} and POST /agents/runs/{run_id}/resume

```bash
curl http://localhost:8000/agents/runs/6f1c0a52-3b7e-4f0e-9d0b-2f1d8a4c7e11
curl -X POST http://localhost:8000/agents/runs/6f1c0a52-3b7e-4f0e-9d0b-2f1d8a4c7e11/resume
```

Both return the envelope (`result` is the raw agent output as JSON; `error` is the failure message). Unknown ids return 404. `resume` always answers 200 with the run's state; a failure is visible in `status`/`error`.

### GET /health

```bash
curl http://localhost:8000/health
# {"status":"ok"}
```

### PowerShell example

```powershell
$body = @{ query = "LED galaxy projector"; target_markets = @("MA", "KE") } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/agents/research-product `
  -ContentType "application/json" -Body $body

Invoke-RestMethod "http://localhost:8000/agents/logs?agent_name=product_research&limit=10"
Invoke-RestMethod http://localhost:8000/health
```

## Terminal test scripts

Run from the project root with the venv active. Each script prints the output and the audit entries. `--fake` uses a canned `FakeLLM` (no API key, no database); without it the script calls the real Anthropic API (needs `ANTHROPIC_API_KEY`), still without a database.

```bash
python -m scripts.test_product_research "LED galaxy projector" --markets MA KE --notes "COD only" --fake
python -m scripts.test_product_research "LED galaxy projector" --markets MA          # real API

python -m scripts.test_ad_copy --language Darija --script-style latin --market MA --length 30 --fake
python -m scripts.test_ad_copy --language Darija --script-style latin                # real API
#   also: --product --description --benefits --price --currency --tone --offer

python -m scripts.test_order_confirmation --sample confirm --fake
python -m scripts.test_order_confirmation "wakha, 3afak ba9i 3ndi mochkil f l'adresse" --fake
python -m scripts.test_order_confirmation --sample cancel                            # real API
#   --sample: confirm | cancel | question | unclear | injection
#   --auto-send (WHATSAPP_AUTO_SEND on, mock send)   --auto-cancel (ORDER_AUTO_HANDLE_CANCEL on)

python -m scripts.test_campaign_analyst --fake
python -m scripts.test_campaign_analyst --fake --platform tiktok --target-cpd 10
python -m scripts.test_campaign_analyst --min-spend 20                               # real API
#   also: --date-from --date-to (YYYY-MM-DD)

python -m scripts.test_orchestrator --fake     # all four request types through the graph, in-memory store + checkpointer
python -m scripts.test_orchestrator            # real LLM + Postgres (needs the DB up and migrated)
```

## Running tests

```bash
python -m pytest -q
```

The suite uses in-memory fakes only (FakeLLM, in-memory run store, MemorySaver, in-memory audit): no API key, Postgres or Redis needed.

## How the agents decide

**Product research** (`search` -> `evaluate` -> `finalize`). The LLM web-searches (up to `RESEARCH_MAX_WEB_SEARCHES`), then scores the product 0-100 as the sum of five criteria worth 0-20 each: demand evidence, margin potential (COD rule of thumb: sell price >= 3x landed cost, below 2.5x scores low), visual wow / demo-ability in 9:16, competition (inverse), and logistics/return risk. Code then clamps the score to 0-100 and derives the recommendation so label and number can never disagree: **>= 70 `go`, 50-69 `test_small`, < 50 `no_go`**. `sources` come only from what web search actually returned (the model cannot invent them). Web content is treated as untrusted data. A successful run also saves a `knowledge_items` row.

**Ad copy** (`generate` -> `validate`, one retry). Deterministic validation requires exactly 3 hooks with distinct angles, scenes starting at 0 s and contiguous (each scene's start equals the previous end), no empty voiceover, a non-empty CTA, and an end time within +/- 3 s of `video_length_seconds`. `total_duration_seconds` is silently corrected to the last scene's end. On failure the model is called once more with the list of errors as feedback; if it still fails the run fails with `error_type: "validation"` (HTTP 422).

**Order confirmation** (`classify_and_draft` -> `guardrails` -> `dispatch`). The LLM classifies intent (`confirm`/`cancel`/`question`/`unclear`) and drafts a reply in the customer's language; the code guardrails decide what happens. A human must review if any of these is true: confidence below `ORDER_CONFIDENCE_THRESHOLD` (0.80); intent is `unclear`; intent is `cancel` and `ORDER_AUTO_HANDLE_CANCEL` is false; the model itself asked for review; the draft is empty or over 600 characters. **Auto-send is off by default** (`WHATSAPP_AUTO_SEND=false`): even a clean reply is only left as a draft, and when enabled it is sent only if no guardrail fired (through the mock sender). The run status becomes `needs_review` when review is required.

**Campaign analyst** (`load_data` -> `compute_metrics` -> `analyze` -> `merge`). All numbers are deterministic code, never LLM output: per ad, hook and angle it computes spend, CTR, CPC, cost per order, confirmation rate (confirmed/orders), delivery rate (delivered/confirmed), **cost per delivered order** (spend/delivered) and ROAS (revenue_delivered/spend); rates are `null` when the denominator is zero. The target cost per delivered order is the one you pass, or else the median of ads that had deliveries. Rule flags (only for ads with spend >= `min_spend_for_judgement`): zero deliveries -> `pause`; cost per delivered > 1.5x target -> `pause`; > 1.0x target -> `reduce`; CTR < 0.8% -> `watch`; confirmation rate < 50% -> `watch`. The LLM only sees the computed tables and writes the interpretation (budget moves, winning hook/angle, extra flags, summary, recommendations). `merge` drops anything referencing unknown ads/hooks/angles, clamps percentages to 0-100, and rule flags win over model flags.

## Traceability

Every node of every agent (and the orchestrator's `route`, `reject`, `persist` nodes) writes **one row to `agent_logs`**: `run_id`, `agent_name`, `node_name`, `input`, `output`, `reasoning`, `status` (`success`/`error`), `error`, `model`, `input_tokens`, `output_tokens`, `duration_ms`, `created_at`. A failing node logs an error row before the run is marked failed. Audit writes never raise, so logging cannot break a run. Query them with `GET /agents/logs`. The order-confirmation agent logs only the `order_id`, never the phone number.

Run state lives in `agent_runs`, and LangGraph checkpoints each run under `thread_id = run_id`. To continue a run that was interrupted (for example a worker crash), call `POST /agents/runs/{run_id}/resume`: finished runs are returned as-is, a run with no checkpoint restarts from scratch, and otherwise execution continues from the last checkpoint.

## Swapping mocks for real APIs

Every mock is marked with a `# MOCK:` comment in the code:

| File | Function | Replace with |
|---|---|---|
| `app/integrations/mock_ads.py` | `load_ad_performance()` | Meta Marketing API (`GET /act_{ad_account_id}/insights`, `level=ad`, `time_increment=1`) and TikTok Business API (`GET /report/integrated/get/`), joined with your order system (orders / confirmed / delivered / revenue are not available from the ad platforms). Must return `AdPerformanceRow` objects. |
| `app/integrations/mock_whatsapp.py` | `send_whatsapp_message()` | WhatsApp Business Cloud API: `POST https://graph.facebook.com/v{N}/{phone_number_id}/messages` with `{"messaging_product": "whatsapp", "to": phone, "type": "text", "text": {"body": text}}`. |
| `app/integrations/embeddings.py` | `embed()` | An embeddings API returning a vector of length `EMBEDDING_DIM`. It returns `None` today, so `knowledge_items.embedding` stays NULL until an embedder is wired. Voyage AI is one option (pick a 1024-dimension model to match the default). |

## Model and cost notes

- Default model: `claude-opus-5-5`. Change it with `ANTHROPIC_MODEL` (applies to all agents; there is no per-agent model setting).
- Cost is driven mostly by product research (web search plus `EFFORT_PRODUCT_RESEARCH=high`). Tune per-agent effort with `EFFORT_PRODUCT_RESEARCH`, `EFFORT_AD_COPY`, `EFFORT_ORDER_CONFIRMATION`, `EFFORT_CAMPAIGN_ANALYST` (`low`/`medium`/`high`) and cap searches with `RESEARCH_MAX_WEB_SEARCHES`. Ad copy can call the model twice if validation fails.
- `LLM_REFUSAL_FALLBACK=true` enables the server-side refusal fallback when the installed SDK supports it. A refusal that still happens fails the run with `error_type: "refusal"` (HTTP 422).
- Token counts and model per node are in `agent_logs`, so you can compute spend from `GET /agents/logs`.

## Known limitations

Not yet verified against live infrastructure. In development these were only rendered offline or exercised through in-memory fakes:

- The Postgres LangGraph checkpointer (`PostgresSaver`, connection pool, `setup()`).
- `SqlRunStore` and `SqlLogReader` (tests use `InMemoryRunStore` and `MemoryLogReader`).
- Celery delivery through Redis (tests only record the enqueue call; the worker task was not run against a broker).
- Alembic migrations (`0001_initial`, `0002_run_error_type`) against a real database: SQL was only generated offline.
- The Anthropic client's real-API paths (web search, structured output, refusal fallback) beyond unit tests with stubbed responses.

Other limits: all external integrations are mocks (see above); embeddings are not generated, so there is no semantic search over `knowledge_items` yet; there is no authentication on the API.

## Fixes in this version

- The dashboard showed dates and money in the browser's language (a French
  browser showed "vendredi 11 décembre" in an English interface). Dates and
  numbers now use one English locale.
- "Write ads for this product" filled the ad description with the research
  agent's scoring rationale ("demand 15/20, margin 16/20…"), which then went
  into the ad prompt. The description is now left for you to write.

## Author

**Mourad Nourti** — [Portfolio](https://mouradnourti.github.io/Portfolio/) · [LinkedIn](https://www.linkedin.com/in/mourad-nourti-106b57246/)

