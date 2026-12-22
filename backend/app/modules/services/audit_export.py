"""Portable product screening report with the reviews behind its graph evidence."""
from datetime import UTC
from typing import Literal

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.models import AuditLog, Chunk, Document
from app.modules.services.compliance import Check, graph, report
from app.schemas import AuditEntry


class Entity(BaseModel):
    kind: Literal["object", "link"]
    id: str
    name: str
    status: str
    provenance: str
    chunk_ids: list[str]


class Source(BaseModel):
    id: str
    missing: bool
    document_id: str | None = None
    filename: str | None = None
    seq: int | None = None
    text: str | None = None


class AuditReport(BaseModel):
    schema_version: Literal["1"] = "1"
    version: str
    checked_at: AwareDatetime
    product_id: str
    market: str
    script: str
    use_llm: bool
    conclusion: str
    findings: list[dict]
    evidence: list[dict]
    entities: list[Entity]
    sources: list[Source]
    timeline: list[AuditEntry]


def build_export(db: Session, request: Check) -> AuditReport | None:
    context = graph(db, request.product_id)
    if context is None:
        return None
    product, facts = context
    entities = {}

    def add(kind, row, name, ids):
        entities[kind, row.id] = Entity(kind=kind, id=row.id, name=name, status=row.status,
                                        provenance=row.provenance, chunk_ids=ids)

    add("object", product, product.title, product.source_chunk_ids)
    for relation, link, target in facts:
        add("link", link, relation, [link.source_chunk_id] if link.source_chunk_id else [])
        add("object", target, target.title, target.source_chunk_ids)

    ids = sorted({key for entity in entities.values() for key in entity.chunk_ids})
    chunks = db.execute(
        select(Chunk.id, Chunk.document_id, Document.filename, Chunk.seq, Chunk.text)
        .join(Document, Chunk.document_id == Document.id).where(Chunk.id.in_(ids))
    ).mappings()
    sources = {row["id"]: Source(**row, missing=False) for row in chunks}
    events = db.scalars(
        select(AuditLog).where(
            AuditLog.action.in_(["approve", "reject"]),
            tuple_(AuditLog.entity, AuditLog.entity_id).in_(list(entities)),
        ).order_by(AuditLog.created_at, AuditLog.id)
    )
    timeline = [
        AuditEntry(id=e.id, actor=e.actor, action=e.action, entity=e.entity,
                   entity_id=e.entity_id, detail=e.detail, created_at=e.created_at.replace(tzinfo=UTC))
        for e in events
    ]
    db.close()  # Release the connection before optional model inference.
    return AuditReport(
        **report(request, product, facts), entities=list(entities.values()), timeline=timeline,
        sources=[sources.get(key) or Source(id=key, missing=True) for key in ids],
    )
