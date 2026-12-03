"""Asserting a refused operation wrote nothing."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Connection, Engine


def refused(engine: Engine, error: type[BaseException], operation: Callable[[Connection], Any]) -> pytest.ExceptionInfo[Any]:
    """Run ``operation`` in a transaction that commits once its refusal is caught.

    Custody's operations join the host's transaction, and a host may catch a
    refusal and commit, so a refusal must write nothing at all rather than leave
    a write a rollback happens to discard.
    """
    with engine.begin() as conn:
        with pytest.raises(error) as caught:
            operation(conn)
    return caught
