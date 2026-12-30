"""How a handler takes a body its service reads through a class of its own."""

from __future__ import annotations

from typing import TypeVar

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def body_as(contract: type[T], body: BaseModel) -> T:
    """``body``, which its schema admitted, as the hand-written ``contract`` class, which
    may check more than a schema can state.

    A member the caller left out takes the class's own default. What the class refuses is
    answered as a body its schema refuses is, naming the member.
    """

    try:
        return contract.model_validate(body.model_dump(mode="json", by_alias=True, exclude_unset=True))
    except ValidationError as refused:
        raise RequestValidationError(
            [
                {**problem, "loc": ("body", *problem["loc"])}
                for problem in refused.errors(include_url=False, include_context=False)
            ]
        ) from refused
