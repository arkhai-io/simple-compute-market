"""How a handler answers with the classes generated from its service's specification."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi.responses import JSONResponse
from pydantic import BaseModel


def _document(body: BaseModel) -> dict[str, Any]:
    return body.model_dump(mode="json", by_alias=True, exclude_unset=True)


def answer(
    body: BaseModel | Sequence[BaseModel], *, status_code: int = 200, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    """``body`` as its schema states it. A member it was not given is left out, since an
    absent member and a null one differ."""

    document = _document(body) if isinstance(body, BaseModel) else [_document(each) for each in body]
    return JSONResponse(document, status_code=status_code, headers=headers)
