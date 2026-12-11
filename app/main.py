import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes_agents import router as agents_router
from app.api.routes_customers import router as customers_router
from app.api.routes_home import router as home_router
from app.api.routes_orders import router as orders_router
from app.api.routes_profit import router as profit_router
from app.api.routes_products import router as products_router
from app.api.routes_settings import router as settings_router
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id_ctx


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    description = ""
    llm_kind = None
    if settings.demo_mode:
        from app.demo import demo_llm_kind
        llm_kind = demo_llm_kind()
        saved = (f"history saved to {settings.demo_state_file}" if settings.demo_state_file
                 else "history is lost on restart")
        description = (f"**DEMO MODE is on**: no database or queue needed ({saved}).")
        if llm_kind == "fake":
            description += (" No API key found, so responses are canned sample data, "
                            "not real AI output.")
        logging.getLogger(__name__).warning(f"DEMO MODE: {saved}; LLM={llm_kind}")
    app = FastAPI(title="COD Agents", version="0.4.0", description=description)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_ctx.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = rid
        if llm_kind:
            response.headers["X-Demo-Mode"] = f"{llm_kind}-llm"
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        if llm_kind:
            return {"status": "ok", "mode": "demo", "llm": llm_kind}
        return {"status": "ok"}

    app.include_router(agents_router)
    app.include_router(products_router)
    app.include_router(orders_router)
    app.include_router(settings_router)
    app.include_router(profit_router)
    app.include_router(customers_router)
    app.include_router(home_router)

    # Dashboard: only mounted when the static build exists, so the API works without it.
    dashboard_dir = Path(__file__).parent / "static" / "dashboard"
    if (dashboard_dir / "index.html").is_file():
        app.mount("/dashboard", StaticFiles(directory=dashboard_dir, html=True), name="dashboard")

        @app.get("/", include_in_schema=False)
        def root() -> RedirectResponse:
            return RedirectResponse("/dashboard/", status_code=307)

    logging.getLogger(__name__).info("app created")
    return app


app = create_app()
