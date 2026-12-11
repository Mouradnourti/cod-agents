"""Read side of the audit log (GET /agents/logs)."""
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.audit.logger import MemoryAuditLogger
from app.db.models import AgentLog


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: uuid.UUID | None
    agent_name: str
    node_name: str
    input: Any
    output: Any
    reasoning: str | None
    status: str
    error: str | None
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int | None
    created_at: datetime


class LogPage(BaseModel):
    items: list[LogOut]
    total: int
    limit: int
    offset: int


class UsageRow(BaseModel):
    agent_name: str
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class LogReader(Protocol):
    def usage_since(self, since: datetime) -> list[UsageRow]: ...

    def query(self, agent_name: str | None = None, run_id: uuid.UUID | None = None,
              status: str | None = None, since: datetime | None = None,
              until: datetime | None = None, limit: int = 50, offset: int = 0) -> LogPage: ...


class SqlLogReader:
    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    def query(self, agent_name=None, run_id=None, status=None, since=None, until=None,
              limit: int = 50, offset: int = 0) -> LogPage:
        conds = []
        if agent_name is not None:
            conds.append(AgentLog.agent_name == agent_name)
        if run_id is not None:
            conds.append(AgentLog.run_id == run_id)
        if status is not None:
            conds.append(AgentLog.status == status)
        if since is not None:
            conds.append(AgentLog.created_at >= since)
        if until is not None:
            conds.append(AgentLog.created_at <= until)
        with self.session_factory() as s:
            total = s.scalar(select(func.count()).select_from(AgentLog).where(*conds)) or 0
            rows = s.scalars(
                select(AgentLog).where(*conds)
                .order_by(AgentLog.created_at.desc(), AgentLog.id.desc())
                .limit(limit).offset(offset)
            ).all()
            items = [LogOut.model_validate(r) for r in rows]
        return LogPage(items=items, total=total, limit=limit, offset=offset)

    def usage_since(self, since: datetime) -> list[UsageRow]:
        with self.session_factory() as s:
            rows = s.execute(
                select(AgentLog.agent_name, AgentLog.model, AgentLog.input_tokens,
                       AgentLog.output_tokens)
                .where(AgentLog.created_at >= since, AgentLog.model.is_not(None))
            ).all()
        return [UsageRow(agent_name=r[0], model=r[1], input_tokens=r[2] or 0,
                         output_tokens=r[3] or 0) for r in rows]


class MemoryLogReader:
    """Reads entries of one or more MemoryAuditLogger instances (tests)."""

    def __init__(self, *audits: MemoryAuditLogger):
        self.audits = audits

    def query(self, agent_name=None, run_id=None, status=None, since=None, until=None,
              limit: int = 50, offset: int = 0) -> LogPage:
        entries = [e for a in self.audits for e in a.entries]
        entries = [
            e for e in entries
            if (agent_name is None or e["agent_name"] == agent_name)
            and (run_id is None or e["run_id"] == run_id)
            and (status is None or e["status"] == status)
            and (since is None or e["created_at"] >= since)
            and (until is None or e["created_at"] <= until)
        ]
        entries.sort(key=lambda e: (e["created_at"], e["id"]), reverse=True)
        items = [LogOut.model_validate(e) for e in entries[offset:offset + limit]]
        return LogPage(items=items, total=len(entries), limit=limit, offset=offset)

    def usage_since(self, since: datetime) -> list[UsageRow]:
        return [
            UsageRow(agent_name=e["agent_name"], model=e["model"],
                     input_tokens=e["input_tokens"] or 0, output_tokens=e["output_tokens"] or 0)
            for a in self.audits for e in a.entries
            if e["model"] is not None and e["created_at"] >= since
        ]
