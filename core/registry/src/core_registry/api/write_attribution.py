"""The registry's log of every signed write its write rule judges.

:func:`~core_registry.api.admission.admit_write` records its judgement on the
request's state; :class:`WriteAttribution`, a middleware of the registry's
application inside the admission core's wrapper, writes one line for it once the
route has answered, to the logger ``core_registry.writes``: the tag ``[WRITE]`` and
one JSON object, every field present on every line and ``null`` where it does not
apply.

``event`` is the rule's judgement, not a claim that anything was stored, and
``status`` is what became of the write. A 2xx took effect, now or before: a
publisher rotation repeated with its nonce, a retirement of a retired rotation, a
selection of a selected response and an end of an ended introduction are answered
as applied with a 2xx that writes nothing, and since the signature does not cover
the key, such a line names the key presented with the request, not necessarily the
one whose write applied. A 4xx, or the 503 a rotation answers while the registry's
authority is unset, was refused before anything was written, since every route
raises its refusals before its commit. A 500 is a route that raised, whose outcome
is unknown, since a route can raise after its commit. A request the rule never
judged writes no line: one the admission core refused before any route ran, and an
exact retry answered from its recorded outcome, whose first attempt's line already
attributes the write.

``resource`` is what the request binds, unless its route reported the target it
addresses or created (:func:`report_target`): a publication binds no resource, and
names its listing in its body, and an RFQ creation creates its RFQ's id. A line
names a key by its id and name alone, never its secret or hash. Admitted writes
and ``no_grant`` refusals log at INFO; a refused key, the misuse an operator looks
for, at WARNING.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import Request
from request_replay.asgi import ASGIApp, Message, Receive, Scope, Send

from core_registry.api.admission import WriteJudgement, WriteKey, recorded_judgement

#: The logger every line is written to, named on its own so that no module's move
#: moves it, and an operator filters on it.
WRITES_LOGGER = "core_registry.writes"
TAG = "[WRITE]"

logger = logging.getLogger(WRITES_LOGGER)

#: Where a route leaves the target it reported, in the request's state.
TARGET_KEY = "registry_write_target"

#: The refusals logged at WARNING: a key presented and refused.
_KEY_REFUSALS = frozenset({"unknown_key", "revoked_key", "read_scoped_key"})


def report_target(request: Request, resource: str) -> None:
    """Name the resource a write addresses or created, for its line's
    ``resource``, as soon as the route has it: before anything can stop the
    route, so a refusal or a failure names it too."""

    request.scope.setdefault("state", {})[TARGET_KEY] = resource


class WriteAttribution:
    """The middleware writing each judged write's line once its route has answered.

    It runs inside the admission core's wrapper, which signs and sends the answer,
    so it sees the status the route answered; a route that raised reaches it as the
    exception, logged with 500, which the wrapper answers as its signed 500.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status: int | None = None

        async def observe(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, observe)
        except Exception:
            _write(scope, 500)
            raise
        _write(scope, status)


def _write(scope: Scope, status: int | None) -> None:
    state = scope.get("state", {})
    judgement = recorded_judgement(state)
    if judgement is None:
        return
    target = state.get(TARGET_KEY)
    level = logging.WARNING if judgement.reason in _KEY_REFUSALS else logging.INFO
    logger.log(level, "%s %s", TAG, json.dumps(_fields(judgement, target, status)))


def _fields(judgement: WriteJudgement, target: object, status: int | None) -> dict[str, Any]:
    account = judgement.account
    return {
        "event": judgement.event,
        "reason": judgement.reason,
        "operation": judgement.operation,
        "resource": target if isinstance(target, str) else judgement.resource,
        "status": status,
        "principal": judgement.principal,
        "request_id": judgement.request_id,
        "exact_retry": judgement.exact_retry,
        "granted_by": judgement.granted_by,
        "key": _key(judgement.key),
        "account": None if account is None else {"issuer": account.issuer, "subject": account.subject},
    }


def _key(key: WriteKey | None) -> dict[str, Any] | None:
    return None if key is None else {"id": key.id, "name": key.name}
