"""Offline demo. Only model responses are replaced with hand-labelled facts."""
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db import Base, SessionLocal, engine
from app.main import app
from app.modules.services.llm import LLM

DATA = Path(__file__).resolve().parents[2] / "samples" / "commerce-demo"
PRODUCT = "晨光维C片"
SCRIPT = "DEMO-LIVE"


def annotated(text, digest):
    def node(kind, title, **props):
        if title not in text:
            raise ValueError(title)
        return dict(type=kind, title=title, properties=props)

    def edge(source, relation, target):
        return dict(source_title=source, link_type=relation, target_title=target)

    if "DEMO-C" in text:
        return dict(objects=[node("product", PRODUCT), node("ingredient", "维生素C")],
                    links=[edge(PRODUCT, "contains_ingredient", "维生素C")])
    if "宣传复核卡" in text:
        return dict(objects=[node("regulation", "广告法"), node("regulation", "不可靠声明政策")],
                    links=[])
    return dict(objects=[node("script", SCRIPT, content=text), node("product", PRODUCT)],
                links=[edge(SCRIPT, "promotes", PRODUCT)])


def demo(client):
    def call(method, path, **kwargs):
        result = client.request(method, "/api/" + path, **kwargs)
        result.raise_for_status()
        return result.json()

    call("PUT", "templates/health-commerce")
    for name in ("product.md", "rules.md", "script.txt"):
        doc = call("POST", "documents", files={"file": (name, (DATA / name).read_bytes())})
        call("POST", f"documents/{doc['id']}/process")
        progress = call("GET", f"documents/{doc['id']}/progress")
        if progress["status"] != "processed" or progress["failed"]:
            raise RuntimeError(progress)

    queue = call("GET", "review/queue")
    for entity in ("object", "link"):
        for row in queue[entity + "s"]:
            call("POST", f"review/{entity}/{row['id']}/approve", json={"actor": "demo"})
    graph = call("GET", "objects/graph")
    nodes = {n["title"]: n["id"] for n in graph["nodes"]}
    script = call("GET", "documents/sources/" + nodes[SCRIPT])[0]
    policy = call("GET", "documents/sources/" + nodes["广告法"])[0]
    report = call("POST", "compliance/check", json=dict(
        product_id=nodes[PRODUCT], script=script["text"], market="cn"))
    for finding in report["findings"]:
        if "sentence" in finding:
            line = script["text"].splitlines().index(finding["sentence"]) + 1
            finding["origin"] = f"{script['filename']}:{line}"
    return dict(mode="annotated", nodes=sorted(nodes),
                edges=sorted(e["link_type_name"] for e in graph["edges"]),
                policy=policy["text"], report=report)


def run():
    # No startup hooks on the default schema. All application sessions use a fresh schema.
    schema = "commerce_" + uuid4().hex
    isolated = engine.execution_options(schema_translate_map={None: schema})
    with isolated.begin() as conn:
        conn.execute(CreateSchema(schema))
        Base.metadata.create_all(conn)
    try:
        with patch.dict(SessionLocal.kw, bind=isolated), patch.object(
            LLM, "induce_schema", return_value={}
        ), patch.object(LLM, "extract_instances", side_effect=annotated):
            return demo(TestClient(app))
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
