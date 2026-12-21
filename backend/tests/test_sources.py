from app.db import SessionLocal
from app.models import Chunk, Document, Object, ObjectType


def test_object_sources(client):
    with SessionLocal.begin() as db:
        doc = Document(filename="demo.md")
        kind = ObjectType(name="source_demo", display_name="Demo")
        db.add_all([doc, kind])
        db.flush()
        chunk = Chunk(document_id=doc.id, seq=2, text="原文")
        db.add(chunk)
        db.flush()
        item = Object(title="A", title_key="a", object_type_id=kind.id,
                      source_chunk_ids=["gone", chunk.id])
        db.add(item)
    try:
        url = "/api/documents/sources/"
        assert client.get(url + item.id).json() == [
            {"id": "gone", "missing": True},
            {"id": chunk.id, "seq": 2, "text": "原文", "filename": "demo.md"},
        ]
        assert client.get(url + "unknown").status_code == 404
    finally:
        with SessionLocal.begin() as db:
            db.delete(item)
            db.flush()
            db.delete(kind)
            db.delete(doc)
