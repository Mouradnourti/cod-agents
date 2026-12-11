"""LangGraph checkpointers: Postgres (one per process) and MemorySaver for tests."""
import threading

from langgraph.checkpoint.memory import MemorySaver

from app.core.config import Settings

_lock = threading.Lock()
_saver = None


def memory_checkpointer() -> MemorySaver:
    return MemorySaver()


def get_postgres_checkpointer(settings: Settings):
    """Lazily create ONE PostgresSaver per process (connects on first call, never at import)."""
    global _saver
    with _lock:
        if _saver is None:
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            pool = ConnectionPool(
                settings.checkpointer_dsn,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                open=True,
            )
            saver = PostgresSaver(pool)
            saver.setup()  # creates the checkpoint tables (idempotent)
            _saver = saver
        return _saver
