from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ObjectType
from app.modules.services.tables import import_events, prepare

router = APIRouter()
LIMIT = 10 * 1024**2


@router.post("/import")
def import_table(file: UploadFile, object_type_id: str = Form(), title_column: str = Form(),
                 mapping: str = Form(), db: Session = Depends(get_db)):
    extension = Path(file.filename or "").suffix.lower().lstrip(".")
    if extension not in ("csv", "xlsx"):
        raise HTTPException(415, "请上传 CSV 或 XLSX")
    data = file.file.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise HTTPException(413, "文件最大 10 MiB")
    target = db.get(ObjectType, object_type_id)
    if not target or target.status != "approved":
        raise HTTPException(422, "请选择已批准的对象类型")
    schema = {p["name"]: p.get("dtype", "string") for p in target.properties}
    db.close()
    try:
        columns = TypeAdapter(dict[str, str]).validate_json(mapping)
        groups = prepare(data, extension, title_column, columns, schema)
    except ValueError as error:
        raise HTTPException(422, "请检查文件、表头和属性映射") from error
    return StreamingResponse(import_events(object_type_id, groups), media_type="application/x-ndjson")
