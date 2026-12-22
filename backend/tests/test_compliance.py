from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import Link, LinkType, Object, ObjectType
from app.modules.services.compliance import Check, LLM, report


@pytest.fixture
def product():
    with SessionLocal.begin() as db:
        types = [ObjectType(name=n, display_name=n, status="approved")
                 for n in ("product", "ingredient")]
        db.add_all(types)
        db.flush()
        p, i = [Object(object_type_id=t.id, title=n, title_key=n, status="approved")
                for t, n in zip(types, ("演示软糖", "演示原料"))]
        i.properties = {"restricted_markets": "eu, us"}
        lt = LinkType(name="contains_ingredient", display_name="含有", status="approved",
                      source_object_type_id=types[0].id, target_object_type_id=types[1].id)
        db.add_all([p, i, lt])
        db.flush()
        edge = Link(link_type_id=lt.id, source_object_id=p.id, target_object_id=i.id,
                    source_chunk_id="demo-chunk", status="approved")
        db.add(edge)
    yield p
    with SessionLocal.begin() as db:
        for model, ids in [(Link, [edge.id]), (LinkType, [lt.id]), (Object, [p.id, i.id]),
                           (ObjectType, [t.id for t in types])]:
            db.execute(delete(model).where(model.id.in_(ids)))


def test_demo(client, product):
    payload = dict(product_id=product.id, market="eu", script="这是最佳选择。治疗失眠，比药物更安全！")
    response = client.post("/api/compliance/check", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["checked_at"].endswith("Z")
    assert data["conclusion"] == "需人工复核"
    findings = data["findings"]
    assert [f["rule"] for f in findings] == [
        "absolute", "medical", "category", "restricted_market", "missing_evidence"]
    assert findings[1]["sentence"] == "治疗失眠，比药物更安全！"
    assert findings[3]["source"]["chunk_id"] == "demo-chunk"
    assert findings[4]["source"]["relation"] == "certified_by"
    payload["product_id"] = "missing"
    assert client.post("/api/compliance/check", json=payload).status_code == 404


def test_prompt_citation(monkeypatch):
    request = Check(product_id="demo", market="cn", script="吃了就能治好病", use_llm=True)
    hit = dict(line=1, rule="medical", quote="治好病")
    monkeypatch.setattr(LLM, "complete_json", lambda *_: {"hits": [hit]})
    product = SimpleNamespace(id="demo")
    assert report(request, product, [])["findings"][0]["method"] == "llm"
    hit["quote"] = "虚构"
    with pytest.raises(ValueError):
        report(request, product, [])


def test_audit_export(client, product):
    from app.models import AuditLog, Chunk, Document

    with SessionLocal.begin() as db:
        doc = Document(filename="来源.md")
        db.add(doc)
        db.flush()
        chunk = Chunk(document_id=doc.id, seq=0, text="演示软糖含有演示原料")
        db.add(chunk)
        db.flush()
        row = db.get(Object, product.id)
        row.source_chunk_ids = [chunk.id]
        row.status = "draft"
        db.add(AuditLog(entity="object_type", entity_id=product.id, action="approve", actor="other"))
    try:
        payload = dict(product_id=product.id, market="eu", script="这是最佳选择。")
        url = "/api/compliance/export"
        assert client.post(url, json=payload).status_code == 404
        for decision in ("reject", "approve"):
            result = client.post(f"/api/review/object/{product.id}/{decision}",
                                 json={"actor": "chen", "comment": decision})
            assert result.status_code == 200
        response = client.post(url, json=payload)
        assert response.status_code == 200
        assert response.headers["content-disposition"].startswith("attachment")
        assert response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["conclusion"] == "需人工复核"
        assert data["checked_at"].endswith("Z")
        assert data["findings"][0]["sentence"] == payload["script"]
        assert len(data["entities"]) == 3
        assert [e["action"] for e in data["timeline"]] == ["reject", "approve"]
        assert all(e["actor"] == "chen" for e in data["timeline"])
        sources = {s["id"]: s for s in data["sources"]}
        assert sources[chunk.id]["text"] == chunk.text
        assert sources["demo-chunk"]["missing"]
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(AuditLog).where(AuditLog.entity_id == product.id))
            db.delete(doc)
