"""Manual imports share object identity with the extraction pipeline."""
import io
import json
import math
from datetime import date, datetime
from zipfile import ZipFile

import pandas as pd
from openpyxl import load_workbook
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import Object
from app.modules.services.pipeline import _title_key


def rows(data, extension):
    stream = io.BytesIO(data)
    if extension == "csv":
        with pd.read_csv(stream, header=None, dtype=str, keep_default_na=False,
                         encoding="utf-8-sig", engine="python", chunksize=250) as chunks:
            for chunk in chunks:
                yield from chunk.fillna("").itertuples(index=False, name=None)
    else:
        with ZipFile(stream) as archive:
            if sum(info.file_size for info in archive.infolist()) > 64 * 1024**2:
                raise ValueError("expanded workbook too large")
        book = load_workbook(stream, read_only=True, data_only=True)
        try:
            yield from book.worksheets[0].values
        finally:
            book.close()


def convert(value, dtype):
    if dtype == "number":
        number = float(value)
        if not math.isfinite(number):
            raise ValueError
        return number
    if dtype == "boolean":
        return {"true": True, "false": False, "1": True, "0": False}[str(value).lower()]
    if dtype == "date":
        if isinstance(value, datetime):
            value = value.date()
        return date.fromisoformat(str(value)).isoformat()
    return str(value)


def prepare(data, extension, title_column, mapping, schema):
    source = rows(data, extension)
    try:
        headers = [str(x or "").strip() for x in next(source)]
        if not all(headers) or len(set(headers)) != len(headers):
            raise ValueError
        if title_column not in headers or not mapping or not mapping.keys() <= set(headers):
            raise ValueError
        if len(set(mapping.values())) != len(mapping) or not set(mapping.values()) <= schema.keys():
            raise ValueError
    except Exception as error:
        raise ValueError("请检查文件、表头和属性映射") from error
    return batches(source, headers, title_column, mapping, schema)


def batches(source, headers, title_column, mapping, schema):
    batch = []
    for row in source:
        if all(v in ("", None) for v in row):
            continue
        record = dict(zip(headers, row, strict=True))
        title = str(record[title_column] if record[title_column] is not None else "").strip()
        if not title or len(title.encode()) > 2000:
            raise ValueError
        props = {
            key: convert(record[col], schema[key])
            for col, key in mapping.items() if record[col] not in ("", None)
        }
        batch.append(dict(title=title, title_key=_title_key(title), properties=props,
                          provenance="human", confidence=1.0, status="approved"))
        if len(batch) == 250:
            yield batch
            batch = []
    if batch:
        yield batch


def import_events(type_id, groups):
    processed = inserted = 0
    statement = insert(Object).on_conflict_do_nothing(
        constraint="uq_object_identity"
    ).returning(Object.id)
    try:
        with SessionLocal.begin() as db:
            for group in groups:
                for item in group:
                    item["object_type_id"] = type_id
                inserted += len(db.scalars(statement, group).all())
                processed += len(group)
                yield json.dumps(dict(status="pending", processed=processed)) + "\n"
            if not processed:
                raise ValueError
    except SQLAlchemyError:
        yield '{"status":"failed","error":"database error"}\n'
    except Exception:
        yield '{"status":"failed","error":"invalid table or cell"}\n'
    else:
        yield json.dumps(dict(status="completed", processed=processed, inserted=inserted,
                              skipped=processed - inserted)) + "\n"
