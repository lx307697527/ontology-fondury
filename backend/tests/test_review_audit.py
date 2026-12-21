from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import AuditLog, ObjectType

URL = "/api/review/audit-logs"


@pytest.fixture
def drafts():
    rows = [ObjectType(name=f"audit_{i}", display_name="草稿") for i in range(2)]
    with SessionLocal.begin() as db:
        db.add_all(rows)
    ids = [row.id for row in rows]
    yield ids
    with SessionLocal.begin() as db:
        db.execute(delete(AuditLog).where(AuditLog.entity_id.in_(ids)))
        db.execute(delete(ObjectType).where(ObjectType.id.in_(ids)))


def test_review_history(client, drafts):
    first, second = drafts
    response = client.post(f"/api/review/object_type/{first}/approve",
                           json={"actor": "chen", "comment": "已核对"})
    assert response.json()["provenance"] == "llm_approved"
    assert client.post(f"/api/review/object_type/{second}/reject",
                       json={"actor": "lin", "comment": "缺依据"}).json()["status"] == "archived"

    def logs(**params):
        response = client.get(URL, params=params)
        assert response.status_code == 200
        return response.json()

    approved, rejected = logs(actor="chen")[0], logs(actor="lin")[0]
    assert approved["action"] == "approve" and approved["detail"]["comment"] == "已核对"
    assert rejected["action"] == "reject" and rejected["detail"]["comment"] == "缺依据"
    assert logs(entity="object_type", entity_id=first) == [approved]
    assert logs(entity="link", entity_id=first) == []
    assert logs(actor="lin", entity_id=first) == []
    assert logs(limit=1) + logs(offset=1, limit=1) == [rejected, approved]
    local = datetime.fromisoformat(approved["created_at"]).astimezone(timezone(timedelta(hours=8)))
    assert logs(start=local.isoformat(), entity_id=first) == [approved]
    assert logs(end=local.isoformat(), entity_id=first) == []


@pytest.mark.parametrize("params", [
    {"start": "2026-01-01T12:00:00"}, {"offset": -1}, {"limit": 201},
    {"start": "2026-02-01T00:00:00Z", "end": "2026-01-01T00:00:00Z"},
])
def test_bad_filters(client, params):
    assert client.get(URL, params=params).status_code == 422
