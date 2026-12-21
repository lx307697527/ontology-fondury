import pytest
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import Link, LinkType, Object, ObjectType


@pytest.fixture
def chain():
    with SessionLocal.begin() as db:
        kind = ObjectType(name="company", display_name="Company")
        db.add(kind)
        db.flush()
        relation = LinkType(name="supplies", display_name="Supplies",
                            source_object_type_id=kind.id, target_object_type_id=kind.id)
        rows = [Object(object_type_id=kind.id, title=n, title_key=n,
                       provenance="human" if n != "C" else "llm") for n in "ABC"]
        db.add_all([relation, *rows])
        db.flush()
        for source in (rows[0], rows[2]):
            db.add(Link(link_type_id=relation.id, source_object_id=source.id,
                        target_object_id=rows[1].id))
    yield [row.id for row in rows]
    with SessionLocal.begin() as db:
        db.execute(delete(Link).where(Link.link_type_id == relation.id))
        db.execute(delete(Object).where(Object.object_type_id == kind.id))
        db.delete(relation)
        db.flush()
        db.delete(kind)


def test_both_directions(client, chain):
    a, b, c = chain
    url = f"/api/objects/{a}"

    def neighbors(**params):
        return client.get(url, params=params).json()["neighbors"]

    assert len(neighbors()) == 1
    result = neighbors(depth=5, link_type="supplies")
    assert [(r["depth"], r["parent_id"], r["direction"], r["object"]["id"]) for r in result] == [
        (1, a, "out", b), (2, b, "in", c)]
    assert neighbors(depth=2, limit=1) == neighbors()
    assert neighbors(depth=2, provenance="human") == neighbors()
    assert neighbors(depth=2, provenance="llm") == []
    assert neighbors(link_type="missing") == []
    assert client.get(url, params={"depth": 6}).status_code == 422


def test_filter_before_limit(client, chain):
    a, b, c = chain
    url = "/api/objects/graph"
    data = client.get(url, params=dict(type_name="company", provenance="human")).json()
    assert {n["id"] for n in data["nodes"]} == {a, b}
    assert len(data["edges"]) == 1
    assert client.get(url + "?type_name=missing").json()["nodes"] == []
    assert client.get(url + "?provenance=llm&limit=1").json()["nodes"][0]["id"] == c
    assert client.get("/api/objects?provenance=llm").json()[0]["id"] == c
    assert client.get(url + "?limit=0").status_code == 422
