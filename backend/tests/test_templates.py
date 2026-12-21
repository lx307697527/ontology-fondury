import pytest
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import Document, Link, LinkType, Object, ObjectType
from app.modules.services.llm import LLM
from app.modules.services.pipeline import run_pipeline
from app.modules.services.templates import Template, catalog

NAME = "health-commerce"
URL = "/api/templates/" + NAME


def test_invalid_pack():
    data = catalog()[NAME].model_dump()
    data["link_types"][0]["target"] = "missing"
    with pytest.raises(ValueError, match="unknown endpoint"):
        Template.model_validate(data)
    data = catalog()[NAME].model_dump()
    data["object_types"][0]["properties"] *= 2
    with pytest.raises(ValueError, match="duplicate name"):
        Template.model_validate(data)


def test_collision(client):
    with SessionLocal.begin() as db:
        existing = ObjectType(name="product", display_name="custom")
        db.add(existing)
    try:
        assert client.put(URL).status_code == 409
        with SessionLocal() as db:
            assert db.get(ObjectType, existing.id).display_name == "custom"
            assert not db.scalar(select(ObjectType.id).where(ObjectType.owner == NAME))
    finally:
        with SessionLocal.begin() as db:
            db.delete(existing)


def test_template_pipeline(client, monkeypatch):
    prompts = []

    def respond(self, system, user):
        prompts.append(system + user)
        if len(prompts) == 1:
            return {"object_types": [], "link_types": []}
        return dict(objects=[dict(type="script", title="SC-MEL-DY-01"),
                             dict(type="product", title="褪黑素软糖")],
                    links=[dict(source_title="SC-MEL-DY-01", link_type="promotes",
                                target_title="褪黑素软糖")])

    monkeypatch.setattr(LLM, "complete_json", respond)
    assert client.put(URL).status_code == client.put(URL).status_code == 200
    assert any(t["name"] == NAME and t["loaded"] for t in client.get("/api/templates").json())
    with SessionLocal.begin() as db:
        doc = Document(filename="demo.txt", raw_text="话术脚本 SC-MEL-DY-01 推广褪黑素软糖。")
        db.add(doc)
    try:
        run_pipeline(doc.id)
        assert len(prompts) == 2 and all("话术脚本=script" in p for p in prompts)
        assert client.delete(URL).status_code == 409
        with SessionLocal() as db:
            kind = db.scalar(select(LinkType).where(LinkType.name == "promotes"))
            assert kind.owner == NAME and kind.provenance == "template"
            assert db.scalar(select(Link.id).where(Link.link_type_id == kind.id))
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(Link).where(Link.link_type_id.in_(
                select(LinkType.id).where(LinkType.owner == NAME))))
            db.execute(delete(Object).where(Object.object_type_id.in_(
                select(ObjectType.id).where(ObjectType.owner == NAME))))
        assert client.delete(URL).status_code == 204
