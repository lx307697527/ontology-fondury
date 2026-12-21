from typing import Literal

from fastapi import Query, APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Link, LinkType, Object, ObjectType
from app.schemas import GraphEdge, GraphNode, GraphOut, NeighborOut, ObjectDetailOut, ObjectOut

router = APIRouter()
Badge = Literal["human", "llm", "llm_approved"]


@router.get("", response_model=list[ObjectOut])
def list_objects(
    type_name: str | None = None,
    q: str | None = None,
    status: str | None = None,
    provenance: Badge | None = None,
    limit: int = Query(100, ge=1),
    db: Session = Depends(get_db),
):
    query = select(Object).order_by(Object.confidence.desc(), Object.created_at.desc())
    if type_name:
        query = query.join(ObjectType).where(ObjectType.name == type_name)
    if provenance:
        query = query.where(Object.provenance == provenance)
    if status:
        query = query.where(Object.status == status)
    if q:
        query = query.where(Object.title.ilike(f"%{q}%"))
    objs = db.scalars(query.limit(min(limit, 500))).all()
    type_names = _type_name_map(db)
    return [_with_type_name(o, type_names) for o in objs]


@router.get("/graph", response_model=GraphOut)
def get_graph(
    limit: int | None = Query(None, ge=1),
    type_name: str | None = None,
    provenance: Badge | None = None,
    db: Session = Depends(get_db),
):
    cap = min(limit or get_settings().max_objects_per_graph, 1000)
    filters = []
    if type_name:
        filters.append(Object.object_type_id == select(ObjectType.id).where(
            ObjectType.name == type_name).scalar_subquery())
    if provenance:
        filters.append(Object.provenance == provenance)
    ranked = (
        select(Object.id, func.count(Link.id).label("degree"))
        .outerjoin(Link, or_(Link.source_object_id == Object.id, Link.target_object_id == Object.id))
        .where(*filters)
        .group_by(Object.id)
        .subquery()
    )
    ids = db.scalars(
        select(ranked.c.id).order_by(ranked.c.degree.desc(), ranked.c.id).limit(cap)
    ).all()
    if not ids:
        return GraphOut(nodes=[], edges=[])
    nodes = db.scalars(select(Object).where(Object.id.in_(ids))).all()
    types = {t.id: t for t in db.scalars(select(ObjectType)).all()}
    edges = db.scalars(
        select(Link).where(Link.source_object_id.in_(ids), Link.target_object_id.in_(ids))
    ).all()
    link_types = {lt.id: lt for lt in db.scalars(select(LinkType)).all()}
    kept_ids = {o.id for o in nodes}
    return GraphOut(
        nodes=[
            GraphNode(
                id=o.id,
                title=o.title,
                object_type_id=o.object_type_id,
                object_type_name=types[o.object_type_id].name if o.object_type_id in types else "",
                provenance=o.provenance,
                confidence=o.confidence,
            )
            for o in nodes
        ],
        edges=[
            GraphEdge(
                id=e.id,
                link_type_id=e.link_type_id,
                link_type_name=link_types[e.link_type_id].name if e.link_type_id in link_types else "",
                source=e.source_object_id,
                target=e.target_object_id,
                confidence=e.confidence,
            )
            for e in edges
            if e.source_object_id in kept_ids and e.target_object_id in kept_ids
        ],
    )


@router.get("/{object_id}", response_model=ObjectDetailOut)
def get_object(
    object_id: str,
    depth: int = Query(1, ge=1, le=5),
    link_type: str | None = None,
    provenance: Badge | None = None,
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    obj = db.get(Object, object_id)
    if obj is None:
        raise HTTPException(404, "object not found")
    neighbors = traverse(db, object_id, depth, link_type, provenance, limit)
    return ObjectDetailOut(**_with_type_name(obj, _type_name_map(db)).model_dump(), neighbors=neighbors)


def traverse(db: Session, object_id: str, depth: int, link_type: str | None,
             provenance: Badge | None, limit: int) -> list[NeighborOut]:
    type_names = _type_name_map(db)
    neighbors = []
    frontier = seen = {object_id}
    # One query per direction per layer. Keep parallel shortest-path edges,
    # but expand each vertex once and never return to an earlier layer.
    for hop in range(1, depth + 1):
        following = set()
        for direction, parent, child in (
            ("out", Link.source_object_id, Link.target_object_id),
            ("in", Link.target_object_id, Link.source_object_id),
        ):
            query = (
                select(parent, LinkType, Object).select_from(Link)
                .join(LinkType, Link.link_type_id == LinkType.id)
                .join(Object, Object.id == child)
                .where(parent.in_(frontier), child.not_in(seen))
                .order_by(Link.id)
            )
            if link_type:
                query = query.where(LinkType.name == link_type)
            if provenance:
                query = query.where(Object.provenance == provenance)
            for previous, kind, other in db.execute(query.limit(limit - len(neighbors))):
                following.add(other.id)
                neighbors.append(NeighborOut(
                    depth=hop, parent_id=previous, direction=direction,
                    link_type_id=kind.id, link_type_name=kind.name,
                    object=_with_type_name(other, type_names),
                ))
            if len(neighbors) == limit:
                break
        if not following or len(neighbors) == limit:
            break
        seen = seen | following
        frontier = following
    return neighbors



def _type_name_map(db: Session) -> dict[str, str]:
    return {t.id: t.name for t in db.scalars(select(ObjectType)).all()}


def _with_type_name(obj: Object, type_names: dict[str, str]) -> ObjectOut:
    out = ObjectOut.model_validate(obj)
    out.object_type_name = type_names.get(obj.object_type_id, "")
    return out
