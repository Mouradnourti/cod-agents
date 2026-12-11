import itertools
import logging
import time
import traceback
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app.db.models import AgentLog

logger = logging.getLogger(__name__)


def _to_json(value: BaseModel | dict | None) -> dict | None:
    if value is None:
        return None
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value


class AuditLogger(Protocol):
    run_id: uuid.UUID | None

    def log(
        self, *, agent_name: str, node_name: str, input: BaseModel | dict,
        output: BaseModel | dict | None, reasoning: str | None = None,
        status: Literal["success", "error"] = "success", error: str | None = None,
        model: str | None = None, input_tokens: int | None = None,
        output_tokens: int | None = None, duration_ms: int | None = None,
    ) -> None: ...


class DBAuditLogger:
    """Writes one agent_logs row per call in its own short session; never raises."""

    def __init__(self, session_factory: Callable[[], Any], run_id: uuid.UUID | None = None):
        self.session_factory = session_factory
        self.run_id = run_id

    def log(self, *, agent_name: str, node_name: str, input: BaseModel | dict,
            output: BaseModel | dict | None, reasoning: str | None = None,
            status: Literal["success", "error"] = "success", error: str | None = None,
            model: str | None = None, input_tokens: int | None = None,
            output_tokens: int | None = None, duration_ms: int | None = None) -> None:
        try:
            row = AgentLog(
                run_id=self.run_id, agent_name=agent_name, node_name=node_name,
                input=_to_json(input), output=_to_json(output), reasoning=reasoning,
                status=status, error=error, model=model, input_tokens=input_tokens,
                output_tokens=output_tokens, duration_ms=duration_ms,
            )
            with self.session_factory() as session:
                session.add(row)
                session.commit()
        except Exception:  # audit must never break the agent
            logger.exception(
                "audit log write failed", extra={"agent_name": agent_name, "node_name": node_name}
            )


class MemoryAuditLogger:
    _ids = itertools.count(1)  # shared so ids increase across loggers, like a DB identity column

    def __init__(self, run_id: uuid.UUID | None = None):
        self.run_id = run_id
        self.entries: list[dict[str, Any]] = []

    def log(self, *, agent_name: str, node_name: str, input: BaseModel | dict,
            output: BaseModel | dict | None, reasoning: str | None = None,
            status: Literal["success", "error"] = "success", error: str | None = None,
            model: str | None = None, input_tokens: int | None = None,
            output_tokens: int | None = None, duration_ms: int | None = None) -> None:
        self.entries.append({
            "id": next(MemoryAuditLogger._ids), "created_at": datetime.now(timezone.utc),
            "run_id": self.run_id, "agent_name": agent_name, "node_name": node_name,
            "input": _to_json(input), "output": _to_json(output), "reasoning": reasoning,
            "status": status, "error": error, "model": model, "input_tokens": input_tokens,
            "output_tokens": output_tokens, "duration_ms": duration_ms,
        })


@contextmanager
def timed_node(audit: AuditLogger, agent_name: str, node_name: str,
               input: BaseModel | dict | None = None) -> Iterator[dict[str, int]]:
    """Measures duration (yielded dict gets `duration_ms` on exit). On exception logs an
    error row and re-raises. Nodes log their own success rows (reasoning/tokens)."""
    timing: dict[str, int] = {"duration_ms": 0}
    start = time.perf_counter()
    try:
        yield timing
    except Exception as exc:
        timing["duration_ms"] = int((time.perf_counter() - start) * 1000)
        summary = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        audit.log(
            agent_name=agent_name, node_name=node_name, input=input if input is not None else {},
            output=None, status="error", error=summary, duration_ms=timing["duration_ms"],
        )
        raise
    else:
        timing["duration_ms"] = int((time.perf_counter() - start) * 1000)
