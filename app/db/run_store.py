"""Persistence for agent runs behind a small Protocol so API tests need no database."""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy import func, select

from app.db.models import AgentRun


class RunRecord(BaseModel):
    id: uuid.UUID
    request_type: str
    status: str  # queued | running | succeeded | needs_review | reviewed | failed
    input: dict[str, Any]
    output: dict[str, Any] | None = None
    error: str | None = None
    error_type: str | None = None
    celery_task_id: str | None = None
    review_status: str | None = None
    review: dict[str, Any] | None = None
    product_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RunStore(Protocol):
    def create(self, request_type: str, input: BaseModel, *,
               product_id: uuid.UUID | None = None,
               order_id: uuid.UUID | None = None) -> uuid.UUID: ...
    def mark_running(self, run_id: uuid.UUID) -> None: ...
    def finish(self, run_id: uuid.UUID, *, status: str,
               output: BaseModel | None, error: str | None,
               error_type: str | None = None) -> None: ...
    def set_task_id(self, run_id: uuid.UUID, task_id: str) -> None: ...
    def get(self, run_id: uuid.UUID) -> RunRecord | None: ...
    def list(self, *, request_type: str | None = None, status: str | None = None,
             product_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None,
             limit: int = 50, offset: int = 0) -> tuple[list[RunRecord], int]: ...
    def set_review(self, run_id: uuid.UUID, *, status: str, review_status: str,
                   review: dict[str, Any]) -> None: ...
    def runs_since(self, since: datetime) -> list[tuple[str, str, datetime]]: ...


def _record(row: AgentRun) -> RunRecord:
    return RunRecord(
        id=row.id, request_type=row.request_type, status=row.status, input=row.input,
        output=row.output, error=row.error, error_type=row.error_type,
        celery_task_id=row.celery_task_id, review_status=row.review_status,
        review=row.review, product_id=row.product_id, order_id=row.order_id,
        created_at=row.created_at, updated_at=row.updated_at,
    )


class SqlRunStore:
    """Each method uses its own short session and commits immediately."""

    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def create(self, request_type: str, input: BaseModel, *, product_id: uuid.UUID | None = None,
               order_id: uuid.UUID | None = None) -> uuid.UUID:
        run_id = uuid.uuid4()
        with self.session_factory() as s:
            s.add(AgentRun(id=run_id, request_type=request_type, status="queued",
                           input=input.model_dump(mode="json"),
                           product_id=product_id, order_id=order_id))
            s.commit()
        return run_id

    def mark_running(self, run_id: uuid.UUID) -> None:
        with self.session_factory() as s:
            row = s.get(AgentRun, run_id)
            if row is not None:
                row.status = "running"
                s.commit()

    def finish(self, run_id: uuid.UUID, *, status: str,
               output: BaseModel | None, error: str | None,
               error_type: str | None = None) -> None:
        with self.session_factory() as s:
            row = s.get(AgentRun, run_id)
            if row is not None:
                row.status = status
                row.output = output.model_dump(mode="json") if output is not None else None
                row.error = error
                row.error_type = error_type
                s.commit()

    def set_task_id(self, run_id: uuid.UUID, task_id: str) -> None:
        with self.session_factory() as s:
            row = s.get(AgentRun, run_id)
            if row is not None:
                row.celery_task_id = task_id
                s.commit()

    def get(self, run_id: uuid.UUID) -> RunRecord | None:
        with self.session_factory() as s:
            row = s.get(AgentRun, run_id)
            return _record(row) if row is not None else None

    def list(self, *, request_type: str | None = None, status: str | None = None,
             product_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None,
             limit: int = 50, offset: int = 0) -> tuple[list[RunRecord], int]:
        conds = []
        if product_id is not None:
            conds.append(AgentRun.product_id == product_id)
        if order_id is not None:
            conds.append(AgentRun.order_id == order_id)
        if request_type is not None:
            conds.append(AgentRun.request_type == request_type)
        if status is not None:
            conds.append(AgentRun.status == status)
        with self.session_factory() as s:
            total = s.scalar(select(func.count()).select_from(AgentRun).where(*conds)) or 0
            rows = s.scalars(select(AgentRun).where(*conds)
                             .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
                             .limit(limit).offset(offset)).all()
            return [_record(r) for r in rows], total

    def set_review(self, run_id: uuid.UUID, *, status: str, review_status: str,
                   review: dict[str, Any]) -> None:
        with self.session_factory() as s:
            row = s.get(AgentRun, run_id)
            if row is not None:
                row.status = status
                row.review_status = review_status
                row.review = review
                s.commit()

    def runs_since(self, since: datetime) -> list[tuple[str, str, datetime]]:
        with self.session_factory() as s:
            rows = s.execute(select(AgentRun.request_type, AgentRun.status, AgentRun.created_at)
                             .where(AgentRun.created_at >= since)).all()
            return [(r[0], r[1], r[2]) for r in rows]


class InMemoryRunStore:
    """For tests."""

    def __init__(self) -> None:
        self.runs: dict[uuid.UUID, RunRecord] = {}

    def create(self, request_type: str, input: BaseModel, *, product_id: uuid.UUID | None = None,
               order_id: uuid.UUID | None = None) -> uuid.UUID:
        run_id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        self.runs[run_id] = RunRecord(
            id=run_id, request_type=request_type, status="queued",
            input=input.model_dump(mode="json"), created_at=now, updated_at=now,
            product_id=product_id, order_id=order_id,
        )
        return run_id

    def mark_running(self, run_id: uuid.UUID) -> None:
        self.runs[run_id].status = "running"

    def finish(self, run_id: uuid.UUID, *, status: str,
               output: BaseModel | None, error: str | None,
               error_type: str | None = None) -> None:
        rec = self.runs[run_id]
        rec.status = status
        rec.output = output.model_dump(mode="json") if output is not None else None
        rec.error = error
        rec.error_type = error_type
        rec.updated_at = datetime.now(timezone.utc)

    def set_task_id(self, run_id: uuid.UUID, task_id: str) -> None:
        self.runs[run_id].celery_task_id = task_id

    def get(self, run_id: uuid.UUID) -> RunRecord | None:
        return self.runs.get(run_id)

    def list(self, *, request_type: str | None = None, status: str | None = None,
             product_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None,
             limit: int = 50, offset: int = 0) -> tuple[list[RunRecord], int]:
        recs = [r for r in self.runs.values()
                if (product_id is None or r.product_id == product_id)
                and (order_id is None or r.order_id == order_id)
                and (request_type is None or r.request_type == request_type)
                and (status is None or r.status == status)]
        floor = datetime.min.replace(tzinfo=timezone.utc)
        # dict order = insertion order, used as the tiebreak for equal timestamps
        order = {r.id: i for i, r in enumerate(self.runs.values())}
        recs.sort(key=lambda r: (r.created_at or floor, order[r.id]), reverse=True)
        return recs[offset:offset + limit], len(recs)

    def set_review(self, run_id: uuid.UUID, *, status: str, review_status: str,
                   review: dict[str, Any]) -> None:
        rec = self.runs[run_id]
        rec.status = status
        rec.review_status = review_status
        rec.review = review
        rec.updated_at = datetime.now(timezone.utc)

    def runs_since(self, since: datetime) -> list[tuple[str, str, datetime]]:
        return [(r.request_type, r.status, r.created_at) for r in self.runs.values()
                if r.created_at is not None and r.created_at >= since]
