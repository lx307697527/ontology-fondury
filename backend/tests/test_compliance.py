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
