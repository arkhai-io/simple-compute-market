"""How an admitted body becomes the class its handler's service reads.

Unit: no application, no request.
"""

from __future__ import annotations

import pytest
from fastapi.exceptions import RequestValidationError
from pydantic import MISSING, BaseModel, model_validator

from market_authenticated_requests import body_as


class _Generated(BaseModel):
    lower: int
    upper: int | MISSING = MISSING
    note: str | None | MISSING = MISSING


class _Range(BaseModel):
    lower: int
    upper: int = 10
    note: str | None = "none given"

    @model_validator(mode="after")
    def ordered(self) -> _Range:
        if self.upper < self.lower:
            raise ValueError("a range ends after it begins")
        return self


def test_a_member_left_out_takes_the_class_s_default_and_a_null_stays_null() -> None:
    assert body_as(_Range, _Generated(lower=1)) == _Range(lower=1, upper=10, note="none given")
    assert body_as(_Range, _Generated(lower=1, note=None)).note is None


def test_what_the_class_refuses_is_refused_as_a_body_is() -> None:
    with pytest.raises(RequestValidationError) as refused:
        body_as(_Range, _Generated(lower=11))

    (problem,) = refused.value.errors()
    assert problem["loc"] == ("body",)
    assert "a range ends after it begins" in problem["msg"]
