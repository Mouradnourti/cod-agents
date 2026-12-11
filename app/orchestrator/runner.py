"""Run lifecycle around the orchestrator graph: submit -> execute -> (resume) -> get."""
import logging
import time
import uuid
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

from app.audit.logger import DBAuditLogger
from app.core.config import get_settings
from app.core.logging import run_id_ctx
from app.db.run_store import RunRecord, RunStore
from app.orchestrator.graph import AGENT_SPECS, build_orchestrator
from app.orchestrator.state import RequestType

logger = logging.getLogger(__name__)

FINISHED = ("succeeded", "needs_review", "reviewed", "failed")


class RunFailed(Exception):
    def __init__(self, run_id: uuid.UUID, error_type: str | None, message: str | None):
        self.run_id = run_id
        self.error_type = error_type or "internal"
        self.message = message or ""
        super().__init__(f"run {run_id} failed ({self.error_type}): {self.message}")

    @classmethod
    def from_record(cls, rec: RunRecord) -> "RunFailed":
        return cls(rec.id, rec.error_type, rec.error)


class OrchestratorRunner:
    def __init__(self, store: RunStore, graph: Any):
        self.store = store
        self.graph = graph

    @staticmethod
    def _config(run_id: uuid.UUID) -> dict:
        return {"configurable": {"thread_id": str(run_id)}}

    def submit(self, request_type: RequestType | str, input: BaseModel, *,
               product_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None) -> uuid.UUID:
        rt = request_type.value if isinstance(request_type, RequestType) else str(request_type)
        if product_id is None and order_id is None:  # keep plain stores/test doubles working
            return self.store.create(rt, input)
        return self.store.create(rt, input, product_id=product_id, order_id=order_id)

    def get(self, run_id: uuid.UUID) -> RunRecord | None:
        return self.store.get(run_id)

    def _must_get(self, run_id: uuid.UUID) -> RunRecord:
        rec = self.store.get(run_id)
        if rec is None:
            raise KeyError(f"unknown run {run_id}")
        return rec

    def fail(self, run_id: uuid.UUID, error_type: str, message: str) -> RunRecord:
        self.store.finish(run_id, status="failed", output=None, error=message, error_type=error_type)
        return self._must_get(run_id)

    def _finish_from_state(self, run_id: uuid.UUID, rec: RunRecord, values: dict) -> RunRecord:
        status = values.get("status")
        if status not in FINISHED:
            return self.fail(run_id, "internal", f"orchestrator ended with status {status!r}")
        output = None
        result = values.get("result")
        if status != "failed" and result is not None:
            # Re-validate the stored JSON into the agent's typed output model.
            output = AGENT_SPECS[RequestType(rec.request_type)].output_model.model_validate(result)
        self.store.finish(run_id, status=status, output=output, error=values.get("error"),
                          error_type=values.get("error_type"))
        return self._must_get(run_id)

    def _invoke(self, run_id: uuid.UUID, rec: RunRecord, state: dict | None, verb: str) -> RunRecord:
        token = run_id_ctx.set(str(run_id))
        start = time.perf_counter()
        logger.info(f"run {verb}", extra={"request_type": rec.request_type})
        try:
            try:
                values = self.graph.invoke(state, config=self._config(run_id))
                out = self._finish_from_state(run_id, rec, values)
            except Exception as e:
                logger.exception("orchestrator crashed", extra={"request_type": rec.request_type})
                out = self.fail(run_id, "internal", f"{type(e).__name__}: {e}")
            logger.info("run finished", extra={
                "request_type": rec.request_type, "status": out.status, "error_type": out.error_type,
                "duration_ms": int((time.perf_counter() - start) * 1000)})
            return out
        finally:
            run_id_ctx.reset(token)

    def execute(self, run_id: uuid.UUID) -> RunRecord:
        rec = self._must_get(run_id)
        self.store.mark_running(run_id)
        state = {
            "run_id": str(run_id), "request_type": rec.request_type, "payload": rec.input,
            "result": None, "status": "running", "error": None, "error_type": None,
        }
        return self._invoke(run_id, rec, state, "started")

    def resume(self, run_id: uuid.UUID) -> RunRecord:
        rec = self._must_get(run_id)
        if rec.status in FINISHED:
            return rec
        snapshot = self.graph.get_state(self._config(run_id))
        if not snapshot.values:  # no checkpoint: run from scratch
            return self.execute(run_id)
        self.store.mark_running(run_id)
        if not snapshot.next:  # graph completed but the store was never updated
            token = run_id_ctx.set(str(run_id))
            try:
                return self._finish_from_state(run_id, rec, snapshot.values)
            finally:
                run_id_ctx.reset(token)
        return self._invoke(run_id, rec, None, "resumed")


@lru_cache
def build_default_runner() -> OrchestratorRunner:
    """Process-wide runner for the API and Celery worker. Connects to Postgres on first call."""
    from app.db.run_store import SqlRunStore
    from app.db.session import SessionLocal
    from app.llm.client import AnthropicLLM
    from app.orchestrator.checkpointer import get_postgres_checkpointer
    from app.orchestrator.knowledge import make_db_knowledge_saver

    settings = get_settings()
    graph = build_orchestrator(
        AnthropicLLM(), lambda rid: DBAuditLogger(SessionLocal, rid), settings,
        get_postgres_checkpointer(settings), make_db_knowledge_saver(SessionLocal),
    )
    return OrchestratorRunner(SqlRunStore(SessionLocal), graph)
