from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ObjectType
from app.modules.services.templates import catalog, install, uninstall

router = APIRouter()


@router.get("")
def templates(db: Session = Depends(get_db)):
    owners = set(db.scalars(select(ObjectType.owner).distinct()))
    return [dict(name=p.name, display_name=p.display_name, loaded=p.name in owners)
            for p in catalog().values()]


@router.put("/{name}")
def load(name: str, db: Session = Depends(get_db)):
    pack = catalog().get(name)
    if not pack:
        raise HTTPException(404, "未知模板")
    if not db.scalar(select(ObjectType.id).where(ObjectType.owner == name)):
        try:
            install(db, pack)
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(409, "类型名称冲突，未覆盖已有类型") from error
    return dict(name=name, loaded=True)


@router.delete("/{name}", status_code=204)
def unload(name: str, db: Session = Depends(get_db)):
    if name not in catalog():
        raise HTTPException(404, "未知模板")
    try:
        uninstall(db, name)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "模板仍被引用，已保留全部类型") from error
