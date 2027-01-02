"""Holding every whole answer a test receives to the service's API specification.

``AnswerCheck`` is an ``httpx`` transport to put beneath whatever the test calls the
service with: a generated client, a hand-written one, or requests of the test's own::

    transport = AnswerCheck(httpx.ASGITransport(app), document)

The first way an answer disagrees raises ``AnswerDisagrees``, naming the operation and the
field. A schema's ``format`` is an annotation and is not held. A request the test sends to
be refused names what it expects instead::

    client.post("/items", content=b"{", extensions=rejection_test(400, "malformed"))
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from market_signed_http.operations import Operations, UnknownOperation
from market_signed_http.refusal import error_code, read_body

_REJECTION = "market_signed_http.rejection"


class AnswerDisagrees(AssertionError):
    """An answer its specification does not declare."""


def rejection_test(status: int, code: str | None = None) -> dict[str, Any]:
    """The request ``extensions`` of a rejection test: the status and error code it must
    be answered with."""

    return {_REJECTION: (status, code)}


class AnswerCheck(httpx.AsyncBaseTransport, httpx.BaseTransport):
    """Passes requests to ``inner`` and holds its answers to ``document``, served beneath
    ``base_url``'s path."""

    def __init__(
        self, inner: httpx.AsyncBaseTransport | httpx.BaseTransport, document: Mapping[str, Any], base_url: str = ""
    ) -> None:
        self._inner = inner
        self._document = document
        self._operations = Operations(document, base_url)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert isinstance(self._inner, httpx.AsyncBaseTransport)
        response = await self._inner.handle_async_request(request)
        await response.aread()
        self._hold(request, response)
        return response

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        assert isinstance(self._inner, httpx.BaseTransport)
        response = self._inner.handle_request(request)
        response.read()
        self._hold(request, response)
        return response

    async def aclose(self) -> None:
        assert isinstance(self._inner, httpx.AsyncBaseTransport)
        await self._inner.aclose()

    def close(self) -> None:
        assert isinstance(self._inner, httpx.BaseTransport)
        self._inner.close()

    def _hold(self, request: httpx.Request, response: httpx.Response) -> None:
        status = response.status_code
        if (rejection := request.extensions.get(_REJECTION)) is not None:
            answered = (status, error_code(read_body(response.content)))
            if answered != rejection:
                raise AnswerDisagrees(
                    f"{request.method} {request.url.path}: was answered {_told(*answered)}, not {_told(*rejection)}"
                )
            return
        try:
            operation, _ = self._operations.of(request)
        except UnknownOperation as unknown:
            raise AnswerDisagrees(f"{unknown}, and it was sent as no rejection test") from unknown
        problem = self._problem(operation.stated["responses"], response)
        if problem is not None:
            raise AnswerDisagrees(f"operation {operation.operation_id}: {status} {problem}")

    def _problem(self, declared: Mapping[str, Any], response: httpx.Response) -> str | None:
        status = str(response.status_code)
        stated = declared.get(status) or declared.get(f"{status[0]}XX") or declared.get("default")
        if stated is None:
            return f"is not among the statuses it declares, {', '.join(declared)}"
        stated = self._resolved(stated)
        for name, header in stated.get("headers", {}).items():
            if self._resolved(header).get("required") and name not in response.headers:
                return f"lacks the header {name}"
        content = stated.get("content", {})
        if not content:
            return "has a body, and declares none" if response.content else None
        media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type not in content:
            return f"has the content type {media_type or 'of nothing'!r}, not {' or '.join(content)}"
        schema = content[media_type].get("schema")
        if schema is None or not media_type.endswith("json"):
            return None
        try:
            body = json.loads(response.content)
        except ValueError:
            return "has a body that is not JSON"
        # Beside the schema's own keywords, so that its references into the document resolve.
        validator = Draft202012Validator({"allOf": [schema], "components": self._document.get("components", {})})
        error = best_match(validator.iter_errors(body))
        if error is None:
            return None
        field = ".".join(str(part) for part in error.absolute_path)
        return f"has a body its schema refuses: {f'{field}: ' if field else ''}{error.message}"

    def _resolved(self, stated: Mapping[str, Any]) -> Mapping[str, Any]:
        while "$ref" in stated:
            target: Any = self._document
            for part in stated["$ref"].removeprefix("#/").split("/"):
                target = target[part]
            stated = target
        return stated


def _told(status: int, code: str | None) -> str:
    return f"{status} with the code {code}" if code else f"{status} with no code"
