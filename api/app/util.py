from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import inspect

from .audit import SECRET_FIELDS, jsonable


def to_dict(obj, exclude: set[str] = frozenset()) -> dict:
    mapper = inspect(obj).mapper
    return {
        c.key: jsonable(getattr(obj, c.key))
        for c in mapper.column_attrs
        if c.key not in SECRET_FIELDS and c.key not in exclude
    }


def check_version(obj, row_version: int | None):
    """Optimistic locking: the client sends the row_version it edited."""
    if row_version is not None and obj.row_version != row_version:
        raise HTTPException(409, f"This record was changed by someone else (version {obj.row_version}). Reload and retry.")


def apply(obj, data: dict, allowed: set[str]):
    for k, v in data.items():
        if k in allowed:
            setattr(obj, k, v)
