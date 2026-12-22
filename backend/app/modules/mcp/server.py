"""MCP server：把知识图谱暴露为 LLM 工具，供外部客户端（Claude Desktop / opencode / Cursor）挂载。

工具（5 个）：
- list_object_types()：本体目录（LLM 先调此了解有哪些实体类型）
- list_link_types()：关系类型目录（了解有哪些关系可遍历）
- search_objects(q, type_name?, limit?)：按标题 ILIKE 搜索 + 可选类型过滤
- get_object_neighbors：按关系和徽章遍历最多五跳
- get_object_detail(object_id)：对象详情 + 邻居遍历（出/入方向，带 link_type_name）

复用 app.db.SessionLocal（手动开 session，不走 FastAPI Depends）。查询逻辑与
app.modules.api.objects / search 对齐。入口：python -m app.mcp_main（stdio 传输）。
"""

from typing import Annotated

from pydantic import Field
from sqlalchemy import select

from app.modules.api.objects import Badge, traverse

from app.db import SessionLocal
from app.models import LinkType, Object, ObjectType
from fastmcp import FastMCP

mcp = FastMCP("ontology-fondry")


@mcp.tool
def list_object_types() -> list[dict]:
    """列出全部 object type（本体目录）。返回每项含 name/display_name/description/
    properties/status/provenance。LLM 回答问题前先调此工具，了解图谱中有哪些实体类型。"""
    with SessionLocal() as db:
        rows = db.scalars(select(ObjectType).order_by(ObjectType.name)).all()
        return [
            {
                "id": t.id,
                "name": t.name,
                "display_name": t.display_name,
                "description": t.description,
                "properties": t.properties,
                "status": t.status,
                "provenance": t.provenance,
            }
            for t in rows
        ]


@mcp.tool
def list_link_types() -> list[dict]:
    """列出全部 link type（关系类型目录）。返回每项含 name/display_name/description/
    source_object_type_id/target_object_type_id/cardinality/status/provenance。
    LLM 调此了解图谱中有哪些关系可遍历（如"推广""含原料""合规分级"）。"""
    with SessionLocal() as db:
        rows = db.scalars(select(LinkType).order_by(LinkType.name)).all()
        return [
            {
                "id": t.id,
                "name": t.name,
                "display_name": t.display_name,
                "description": t.description,
                "source_object_type_id": t.source_object_type_id,
                "target_object_type_id": t.target_object_type_id,
                "cardinality": t.cardinality,
                "status": t.status,
                "provenance": t.provenance,
            }
            for t in rows
        ]


@mcp.tool
def search_objects(q: str, type_name: str = "", limit: int = 20) -> list[dict]:
    """按标题全文（ILIKE）搜索对象，可按 object type 的 name 过滤。返回 [{id, title,
    object_type_name, properties, provenance, confidence}]。用于回答"有哪些 X"类问题，
    如"有哪些达人推广褪黑素软糖""有哪些原料"。q 为空时按置信度返回顶部对象。"""
    with SessionLocal() as db:
        query = select(Object).order_by(Object.confidence.desc())
        if type_name:
            query = query.join(ObjectType).where(ObjectType.name == type_name)
        if q:
            query = query.where(Object.title.ilike(f"%{q}%"))
        rows = db.scalars(query.limit(min(limit, 100))).all()
        type_names = {t.id: t.name for t in db.scalars(select(ObjectType)).all()}
        return [
            {
                "id": o.id,
                "title": o.title,
                "object_type_name": type_names.get(o.object_type_id, ""),
                "properties": o.properties,
                "provenance": o.provenance,
                "confidence": o.confidence,
            }
            for o in rows
        ]


@mcp.tool
def get_object_detail(object_id: str) -> dict:
    """取对象详情 + 邻居遍历。返回 {object: {...}, neighbors: [{link_type_name,
    direction, object: {id, title, object_type_name, provenance}}]}。direction 为
    out（该对象为源）/ in（该对象为目标）。用于回答关系型问题，如"褪黑素软糖用了哪些原料"
    "有哪些达人推广它""合规话术分级"。"""
    with SessionLocal() as db:
        obj = db.get(Object, object_id)
        if obj is None:
            return {"error": f"object {object_id} not found"}
        type_names = {t.id: t.name for t in db.scalars(select(ObjectType)).all()}
        neighbors = _neighbors(db, object_id, 1, None, None, 200)
        return {
            "object": {
                "id": obj.id,
                "title": obj.title,
                "object_type_name": type_names.get(obj.object_type_id, ""),
                "properties": obj.properties,
                "provenance": obj.provenance,
                "confidence": obj.confidence,
            },
            "neighbors": neighbors,
        }

def _neighbors(db, object_id, depth, link_type, provenance, limit):
    return [
        {
            "parent_id": edge.parent_id,
            "depth": edge.depth,
            "link_type_name": edge.link_type_name,
            "direction": edge.direction,
            "object": edge.object.model_dump(include={
                "id", "title", "object_type_name", "provenance", "confidence", "source_chunk_ids"
            }),
        }
        for edge in traverse(db, object_id, depth, link_type, provenance, limit)
    ]


@mcp.tool
def get_object_neighbors(
    object_id: str,
    depth: Annotated[int, Field(ge=1, le=5)] = 1,
    link_type: str | None = None,
    provenance: Badge | None = None,
    limit: Annotated[int, Field(ge=1, le=1000)] = 200,
) -> dict:
    """按对象 ID 双向遍历 1–5 跳。按关系名和邻居来源逐跳过滤，最多返回 limit 条关系。
    每条含 parent_id、depth、相对父节点的 direction、link_type_name 和带来源徽章的 object。
    用于多跳问题，如从达人经产品找到原料。先用 search_objects 确定起点。
    """
    with SessionLocal() as db:
        if db.get(Object, object_id) is None:
            return {"error": f"object {object_id} not found"}
        return {"neighbors": _neighbors(db, object_id, depth, link_type, provenance, limit)}
