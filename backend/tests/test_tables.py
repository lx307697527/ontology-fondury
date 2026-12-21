import io
import json
from uuid import uuid4

import pytest
from openpyxl import Workbook
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import AuditLog, Object, ObjectType


@pytest.fixture
def target(client):
    name = "sku_" + uuid4().hex
    response = client.post("/api/ontology/object-types", json={
        "name": name, "display_name": "产品", "properties": [{"name": "price", "dtype": "number"}]
    })
    assert response.status_code == 201
    item = response.json()
    yield item
    with SessionLocal.begin() as db:
        db.execute(delete(Object).where(Object.object_type_id == item["id"]))
        db.execute(delete(AuditLog).where(AuditLog.entity_id == item["id"]))
        db.execute(delete(ObjectType).where(ObjectType.id == item["id"]))


def upload(client, target, data, filename="items.csv", prop="price"):
    return client.post("/api/tables/import", files={"file": (filename, data)}, data={
        "object_type_id": target["id"], "title_column": "SKU", "mapping": json.dumps({"价格": prop})
    })


def test_batches_and_duplicates(client, target):
    data = "SKU,价格\n" + "".join(f"{i:04},1.5\n" for i in range(1001))
    events = [json.loads(line) for line in upload(client, target, data).iter_lines()]
    assert [e["processed"] for e in events[:-1]] == [250, 500, 750, 1000, 1001]
    assert events[-1] == dict(status="completed", processed=1001, inserted=1001, skipped=0)
    assert json.loads(upload(client, target, data).text.splitlines()[-1])["skipped"] == 1001
    items = client.get("/api/objects", params={"type_name": target["name"], "q": "0001"}).json()
    assert len(items) == 1
    assert items[0]["properties"] == {"price": 1.5}
    assert items[0]["provenance"] == "human"


def test_bad_row_rolls_back(client, target):
    data = "SKU,价格\n" + "".join(f"{i},1\n" for i in range(250)) + "bad,no\n"
    events = [json.loads(line) for line in upload(client, target, data).iter_lines()]
    assert [e["status"] for e in events] == ["pending", "failed"]
    assert client.get("/api/objects", params={"type_name": target["name"]}).json() == []
    assert upload(client, target, data, prop="unknown").status_code == 422
    assert upload(client, target, b"bad", "bad.xlsx").status_code == 422


def test_xlsx(client, target):
    book = Workbook()
    book.active.append(["SKU", "价格"])
    book.active.append(["A", 0])
    book.active.append([" a ", 42])
    buf = io.BytesIO()
    book.save(buf)
    result = upload(client, target, buf.getvalue(), "items.xlsx")
    assert json.loads(result.text.splitlines()[-1])["inserted"] == 1
    items = client.get("/api/objects", params={"type_name": target["name"]}).json()
    assert items[0]["properties"] == {"price": 0}
