from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select

from app.models import LinkType, ObjectType

ROOT = Path(__file__).resolve().parents[4] / "templates"
Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")]


class Named(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    display_name: str = Field(min_length=1)
    description: str = ""


class Property(Named):
    dtype: Literal["string", "number", "date", "boolean"]


class Entity(Named):
    properties: list[Property]


class Relation(Named):
    source: Name
    target: Name
    cardinality: Literal["many_to_many", "one_to_many", "one_to_one"] = "many_to_many"


class Template(Named):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")
    object_types: list[Entity] = Field(min_length=1)
    link_types: list[Relation]

    @model_validator(mode="after")
    def check_names(self):
        for items in [self.object_types, self.link_types, *(t.properties for t in self.object_types)]:
            if len({i.name for i in items}) != len(items):
                raise ValueError("duplicate name")
        names = {t.name for t in self.object_types}
        for link in self.link_types:
            if not {link.source, link.target} <= names:
                raise ValueError("unknown endpoint")
        return self


def catalog():
    result = {}
    for path in sorted(ROOT.glob("*.yaml")):
        pack = Template.model_validate(yaml.safe_load(path.read_text(encoding="utf8")))
        if pack.name != path.stem:
            raise ValueError("template name must match filename")
        result[pack.name] = pack
    return result


def install(db, pack):
    attrs = dict(owner=pack.name, provenance="template", status="approved")
    objects = {t.name: ObjectType(**t.model_dump(), **attrs) for t in pack.object_types}
    db.add_all(objects.values())
    db.flush()
    for link in pack.link_types:
        db.add(LinkType(**link.model_dump(exclude={"source", "target"}), **attrs,
                        source_object_type_id=objects[link.source].id,
                        target_object_type_id=objects[link.target].id))


def uninstall(db, name):
    # Foreign keys reject removal of types in use. Roll back both deletes together.
    for model in (LinkType, ObjectType):
        db.execute(delete(model).where(model.owner == name, model.provenance == "template"))


def vocabulary(db):
    terms = []
    for model in (ObjectType, LinkType):
        rows = db.scalars(select(model).where(model.owner.is_not(None),
                          model.status == "approved").order_by(model.name))
        terms.extend(f"{row.display_name}={row.name}" for row in rows)
    return "行业词表（优先复用这些类型，勿另造同义名）：" + "；".join(terms) if terms else ""
