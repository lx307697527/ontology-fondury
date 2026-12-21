from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.modules.services.compliance import Check, graph, report

router = APIRouter()


@router.post("/check")
def check(request: Check, db: Session = Depends(get_db)):
    context = graph(db, request.product_id)
    if context is None:
        raise HTTPException(404, "找不到已审核产品")
    db.close()
    try:
        return report(request, *context)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(502, "模型检查失败或引用无法验证") from exc
