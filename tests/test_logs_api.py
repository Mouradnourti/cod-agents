import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_log_reader
from app.audit.logger import MemoryAuditLogger
from app.audit.reader import MemoryLogReader
from app.main import app

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
RUN_A, RUN_B = uuid.uuid4(), uuid.uuid4()


@pytest.fixture
def client():
    audit = MemoryAuditLogger()
    # 10 rows, one per minute: i even -> agent "ad_copy"/RUN_A, odd -> "product_research"/RUN_B;
    # every 5th row is an error.
    for i in range(10):
        audit.run_id = RUN_A if i % 2 == 0 else RUN_B
        audit.log(agent_name="ad_copy" if i % 2 == 0 else "product_research", node_name=f"n{i}",
                  input={"i": i}, output=None, status="error" if i % 5 == 0 else "success",
                  error="boom" if i % 5 == 0 else None)
        audit.entries[-1]["created_at"] = T0 + timedelta(minutes=i)
    app.dependency_overrides[get_log_reader] = lambda: MemoryLogReader(audit)
    yield TestClient(app)
    app.dependency_overrides.clear()


def nodes(r):
    return [x["node_name"] for x in r.json()["items"]]


def test_newest_first_and_total(client):
    r = client.get("/agents/logs")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 10 and body["limit"] == 50 and body["offset"] == 0
    assert nodes(r) == [f"n{i}" for i in range(9, -1, -1)]
    assert {"id", "run_id", "agent_name", "node_name", "input", "output", "reasoning", "status",
            "error", "model", "input_tokens", "output_tokens", "duration_ms",
            "created_at"} <= set(body["items"][0])


def test_filter_agent_name(client):
    r = client.get("/agents/logs", params={"agent_name": "ad_copy"})
    assert r.json()["total"] == 5 and set(nodes(r)) == {"n0", "n2", "n4", "n6", "n8"}


def test_filter_run_id(client):
    r = client.get("/agents/logs", params={"run_id": str(RUN_B)})
    assert r.json()["total"] == 5 and all(x["run_id"] == str(RUN_B) for x in r.json()["items"])


def test_filter_status(client):
    r = client.get("/agents/logs", params={"status": "error"})
    assert nodes(r) == ["n5", "n0"]


def test_filter_since_until(client):
    r = client.get("/agents/logs", params={
        "since": (T0 + timedelta(minutes=3)).isoformat(), "until": (T0 + timedelta(minutes=6)).isoformat()})
    assert nodes(r) == ["n6", "n5", "n4", "n3"] and r.json()["total"] == 4


def test_combined_filters(client):
    r = client.get("/agents/logs", params={"agent_name": "ad_copy", "status": "error"})
    assert nodes(r) == ["n0"]


def test_pagination_total_unaffected(client):
    r = client.get("/agents/logs", params={"limit": 3, "offset": 3})
    body = r.json()
    assert nodes(r) == ["n6", "n5", "n4"]
    assert body["total"] == 10 and body["limit"] == 3 and body["offset"] == 3
    assert nodes(client.get("/agents/logs", params={"limit": 3, "offset": 9})) == ["n0"]
    assert nodes(client.get("/agents/logs", params={"offset": 50})) == []


@pytest.mark.parametrize("params", [{"limit": 201}, {"limit": 0}, {"offset": -1}])
def test_invalid_paging_422(client, params):
    assert client.get("/agents/logs", params=params).status_code == 422


def test_limit_200_allowed(client):
    assert client.get("/agents/logs", params={"limit": 200}).status_code == 200
