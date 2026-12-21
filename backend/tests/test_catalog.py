from uuid import uuid4

from sqlalchemy import delete

from app.db import SessionLocal
from app.models import AuditLog, Document, ExtractionRun, LinkType, ObjectType


def test_catalog(client):
    base = "/api/ontology/"
    name = "demo_" + uuid4().hex
    obj = client.post(base + "object-types", json=dict(name=name, display_name="产品",
                      properties=[{"name": "sku"}]))
    assert obj.status_code == 201
    oid = obj.json()["id"]
    assert obj.json()["properties"][0]["name"] == "sku"
    link = client.post(base + "link-types", json=dict(name=name, display_name="关联",
                       source_object_type_id=oid, target_object_type_id=oid))
    assert link.status_code == 201
    lid = link.json()["id"]
    url = base + "link-types/" + lid
    assert client.patch(url, json={"display_name": "替代"}).json()["display_name"] == "替代"
    assert client.patch(url, json={"source_object_type_id": "bad"}).status_code == 422
    with SessionLocal.begin() as db:
        db.execute(delete(AuditLog).where(AuditLog.entity_id.in_([oid, lid])))
        db.execute(delete(LinkType).where(LinkType.id == lid))
        db.execute(delete(ObjectType).where(ObjectType.id == oid))


def test_progress(client):
    with SessionLocal.begin() as db:
        doc = Document(filename="demo.txt", status="processed")
        db.add(doc)
        db.flush()
        db.add(ExtractionRun(document_id=doc.id, stage="extraction", model="demo",
                             summary=dict(objects_upserted=2, links_upserted=1, failed_chunks=[{}])))
    url = f"/api/documents/{doc.id}/progress"
    assert client.get(url).json() == dict(status="processed", stage="extraction",
                                         objects=2, links=1, failed=1)
    with SessionLocal.begin() as db:
        db.delete(doc)
    assert client.get(url).status_code == 404
