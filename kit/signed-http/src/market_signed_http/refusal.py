"""The one error a client raises for an answer that is not a verified success."""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any

_CODE = re.compile(r"[A-Za-z0-9_.-]+")


class Unverified(str, Enum):
    """Why an answer could not be verified."""

    #: It carried no response authentication: something other than the service answered,
    #: or the service refused the request before it knew what it was asked.
    UNAUTHENTICATED = "unauthenticated"
    #: It carried some, which proves nothing.
    PROOF_FAILED = "proof_failed"


class RefusalError(Exception):
    """An answer the service refused with, or one that could not be verified.

    ``status`` is the answer's. Of a refusal, ``body`` is its body, as JSON or else as
    text, and ``code`` the error code the body states; the body is verified wherever the
    operation's answers are signed. Of an answer that could not be verified,
    ``unverified`` says why, and neither the error nor its message holds any of its body
    or of its headers' values.
    """

    def __init__(
        self,
        message: str,
        *,
        operation_id: str,
        status: int,
        body: Any = None,
        code: str | None = None,
        unverified: Unverified | None = None,
    ) -> None:
        super().__init__(message)
        self.operation_id = operation_id
        self.status = status
        self.body = body
        self.code = code
        self.unverified = unverified

    @property
    def reason(self) -> str:
        """Why the service refused: the ``detail`` its body states, a body that is not an
        object as it is, and the error's message where it states neither."""

        if self.body is None:
            return str(self)
        return str(self.body.get("detail", self) if isinstance(self.body, dict) else self.body)


def refused(operation_id: str, status: int, content: bytes) -> RefusalError:
    """The error for a refusal whose body is ``content``."""

    body = read_body(content)
    code = error_code(body)
    return RefusalError(
        f"{operation_id} was refused with HTTP {status}" + (f": {code}" if code else ""),
        operation_id=operation_id, status=status, body=body, code=code,
    )


def unverifiable(operation_id: str, status: int, unverified: Unverified, reason: str) -> RefusalError:
    """The error for an answer that proves nothing, for ``reason``."""

    return RefusalError(
        f"{operation_id} was answered HTTP {status}, which {reason}",
        operation_id=operation_id, status=status, unverified=unverified,
    )


def read_body(content: bytes) -> Any:
    if not content:
        return None
    try:
        return json.loads(content)
    except ValueError:
        return content.decode("utf-8", errors="replace")


def error_code(body: Any) -> str | None:
    """The code a refusal's body states, in its ``code`` or ``error``, or in those of its
    ``detail``."""

    for holder in (body, body.get("detail") if isinstance(body, dict) else None):
        if isinstance(holder, dict):
            for name in ("code", "error"):
                code = holder.get(name)
                if isinstance(code, str) and _CODE.fullmatch(code):
                    return code
    return None
