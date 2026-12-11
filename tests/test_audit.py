import pytest
from pydantic import BaseModel

from app.audit.logger import DBAuditLogger, MemoryAuditLogger, timed_node


class M(BaseModel):
    a: int


def test_memory_logger_serialises_models():
    audit = MemoryAuditLogger()
    audit.log(agent_name="ag", node_name="n", input=M(a=1), output={"k": 2}, reasoning="r")
    e = audit.entries[0]
    assert e["input"] == {"a": 1} and e["output"] == {"k": 2}
    assert e["status"] == "success"


def test_timed_node_success_measures_and_does_not_log():
    audit = MemoryAuditLogger()
    with timed_node(audit, "ag", "n") as t:
        pass
    assert t["duration_ms"] >= 0
    assert audit.entries == []


def test_timed_node_logs_error_and_reraises():
    audit = MemoryAuditLogger()
    with pytest.raises(ValueError):
        with timed_node(audit, "ag", "n", input={"q": 1}):
            raise ValueError("boom")
    e = audit.entries[0]
    assert e["status"] == "error" and "boom" in e["error"] and e["input"] == {"q": 1}


def test_db_logger_never_raises():
    def bad_factory():
        raise RuntimeError("db down")

    DBAuditLogger(bad_factory, None).log(agent_name="a", node_name="n", input={}, output=None)
