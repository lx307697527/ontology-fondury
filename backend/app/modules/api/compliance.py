from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.modules.services.audit_export import AuditReport, build_export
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


@router.post("/export", response_model=AuditReport)
def export_report(request: Check, response: Response, db: Session = Depends(get_db)):
    """Download a fresh screening result and the supporting review history as JSON."""
    try:
        result = build_export(db, request)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(502, "无法生成报告，请检查证据和模型输出") from exc
    if result is None:
        raise HTTPException(404, "找不到已审核产品")
    response.headers["Content-Disposition"] = 'attachment; filename="audit-report.json"'
    response.headers["Cache-Control"] = "no-store"
    return result
