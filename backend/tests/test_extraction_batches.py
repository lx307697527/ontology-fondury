from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import AuditLog, Document, Link, LinkType, Object, ObjectType
from app.modules.services import pipeline


def test_repeated_entities_across_batches(client, monkeypatch):
    with SessionLocal.begin() as db:
        kind = ObjectType(name="batch_demo", display_name="demo")
        doc = Document(filename="test.txt", raw_text="example")
        db.add_all([kind, doc])
        db.flush()
        relation = LinkType(name="batch_relation", display_name="demo",
                            source_object_type_id=kind.id, target_object_type_id=kind.id)
        db.add(relation)

    def extract(self, text, digest):
        if text == "1":
            raise RuntimeError("retry exhausted")
        if text not in {"0", "60"}:
            return {}
        score = 0.9 if text == "60" else 0.5
        edge = dict(link_type=relation.name, source_title="a b", target_title="C", confidence=score)
        return dict(objects=[
            dict(type=kind.name, title=" A  B ", properties={"sku": "01"}, confidence=score),
            dict(type=kind.name, title="a b", properties={"unit": "kg"}, confidence=0.4),
            dict(type=kind.name, title="C"),
        ], links=[edge, edge])

    monkeypatch.setattr(pipeline.parsing, "chunk_text", lambda _: list(map(str, range(61))))
    monkeypatch.setattr(pipeline.LLM, "induce_schema", lambda *args: {})
    monkeypatch.setattr(pipeline.LLM, "extract_instances", extract)
    try:
        for _ in range(2):
            result = pipeline.run_pipeline(doc.id)
            assert result.chunks == 61
            assert (result.objects_upserted, result.links_upserted) == (4, 2)
            with SessionLocal() as db:
                obj = db.scalars(select(Object).where(Object.object_type_id == kind.id,
                                                       Object.title_key == "a b")).one()
                assert obj.properties == {"sku": "01", "unit": "kg"}
                assert len(obj.source_chunk_ids) == 2
                edge = db.scalars(select(Link).where(Link.link_type_id == relation.id)).one()
                assert obj.confidence == edge.confidence == 0.9
                assert edge.source_chunk_id == obj.source_chunk_ids[-1]
                sources = client.get(f"/api/documents/sources/{obj.id}").json()
                assert [s["seq"] for s in sources] == [0, 60]
                assert client.get(f"/api/documents/{doc.id}/progress").json()["failed"] == 1
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(Link).where(Link.link_type_id == relation.id))
            db.execute(delete(Object).where(Object.object_type_id == kind.id))
            db.execute(delete(AuditLog).where(AuditLog.entity_id == doc.id))
            db.delete(relation)
            db.flush()
            db.delete(kind)
            db.delete(doc)
