from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


# (input, output) USD per million tokens. Unknown models cost 0.
MODEL_PRICES_USD_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    llm_refusal_fallback: bool = True

    effort_product_research: str = "high"
    effort_ad_copy: str = "medium"
    effort_order_confirmation: str = "low"
    effort_campaign_analyst: str = "medium"

    research_max_web_searches: int = 5

    database_url: str = "postgresql+psycopg://cod:cod@localhost:5432/cod_agents"
    redis_url: str = "redis://localhost:6379/0"
    celery_task_always_eager: bool = False

    order_confidence_threshold: float = 0.80
    order_auto_handle_cancel: bool = False
    whatsapp_auto_send: bool = False

    embedding_dim: int = 1024
    demo_mode: bool = False
    demo_state_file: str = ".demo_state.json"  # empty string disables persistence
    demo_seed: bool = True  # demo mode only: seed sample products/orders on first start
    log_level: str = "INFO"

    default_phone_country_code: str = "212"
    default_currency: str = "MAD"
    default_message_language: str = "darija_latin"
    shop_name: str = "our shop"

    @property
    def checkpointer_dsn(self) -> str:
        """Plain postgresql:// DSN (the psycopg/langgraph checkpointer does not want +psycopg)."""
        return self.database_url.replace("+psycopg", "")


@lru_cache
def get_settings() -> Settings:
    return Settings()
