"""How a handler answers with the classes of the service's specification."""

from __future__ import annotations

from fastapi.responses import JSONResponse
from pydantic import BaseModel


def answer(body: BaseModel, *, status_code: int = 200) -> JSONResponse:
    """``body`` as its schema states it. A member it was not given is left out, since an
    absent member and a null one differ."""

    return JSONResponse(body.model_dump(mode="json", by_alias=True, exclude_unset=True), status_code=status_code)
