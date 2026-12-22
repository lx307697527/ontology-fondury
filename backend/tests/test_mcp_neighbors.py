"""Independent stdio client using hand-labelled facts from the demo handbook."""
import asyncio
import os
from pathlib import Path
import sys

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import Link, LinkType, Object, ObjectType

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def handbook():
    text = (ROOT / "samples/health-commerce/konuo-product-compliance-handbook.md").read_text()
    titles = ["睡眠研究所·老周", "褪黑素软糖", "柠檬酸"]
    assert all(t in text for t in titles)
    with SessionLocal.begin() as db:
        types = [ObjectType(name=name, display_name=name) for name in ("anchor", "product", "ingredient")]
        db.add_all(types)
        db.flush()
        objects = [Object(object_type_id=t.id, title=name, title_key=name, provenance=badge)
                   for t, name, badge in zip(types, titles, ["human", "llm_approved", "llm"])]
        kinds = [LinkType(name=name, display_name=name, source_object_type_id=types[i].id,
                          target_object_type_id=types[i+1].id)
                 for i, name in enumerate(["promotes", "contains_ingredient"])]
        db.add_all(objects + kinds)
        db.flush()
        db.add_all([Link(link_type_id=k.id, source_object_id=objects[i].id,
                         target_object_id=objects[i+1].id) for i, k in enumerate(kinds)])
    yield titles
    with SessionLocal.begin() as db:
        db.execute(delete(Link).where(Link.link_type_id.in_([k.id for k in kinds])))
        for model, rows in [(LinkType, kinds), (Object, objects), (ObjectType, types)]:
            db.execute(delete(model).where(model.id.in_([r.id for r in rows])))


def test_stdio(handbook):
    async def ask():
        transport = StdioTransport(command=sys.executable, args=["-m", "app.mcp_main"],
                                   cwd=str(ROOT / "backend"), env={"DATABASE_URL": os.environ["DATABASE_URL"]})
        async with Client(transport) as client:
            found = (await client.call_tool("search_objects", {"q": handbook[0]})).data
            args = {"object_id": found[0]["id"]}
            detail = (await client.call_tool("get_object_detail", args)).data
            assert detail["object"]["provenance"] == "human"
            args["depth"] = 2
            result = (await client.call_tool("get_object_neighbors", args)).data
            first, second = result["neighbors"]
            print([(n["depth"], n["link_type_name"], n["object"]["title"],
                    n["object"]["provenance"]) for n in (first, second)])
            assert detail["neighbors"] == [first]
            assert first["object"]["title"] == handbook[1]
            assert second["parent_id"] == first["object"]["id"]
            assert second["depth"] == 2 and second["object"]["title"] == handbook[2]
            assert second["object"]["provenance"] == "llm"
            filtered = await client.call_tool("get_object_neighbors", dict(args, link_type="promotes"))
            assert filtered.data["neighbors"] == [first]
            missing = await client.call_tool("get_object_neighbors", {"object_id": "unknown"})
            assert "error" in missing.data
    asyncio.run(ask())
