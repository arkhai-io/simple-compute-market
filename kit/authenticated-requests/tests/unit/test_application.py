"""The wrapper's own guards, over applications whose routes never reach a store."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from market_identity import Ed25519Signer, TrustedIdentitySet

from market_authenticated_requests import AdmissionCore, AuthenticatedApplication, install_service
from market_authenticated_requests.fixtures.shelf_service import ShelfService

# A well-known deterministic development key, never for a public network.
SIGNER = Ed25519Signer(bytes(range(32)))


class UnusedStore:
    """A replay store no test here reaches."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the store was used: {name}")


def core() -> AdmissionCore:
    return AdmissionCore(
        signer=lambda: SIGNER,
        trust=lambda role: TrustedIdentitySet(identities=(SIGNER.identity,)),
        store=UnusedStore(),  # type: ignore[arg-type]
    )


def test_a_caller_leaving_before_its_body_is_whole_is_answered_nothing() -> None:
    reached: list[str] = []
    sent: list[dict[str, Any]] = []

    async def application(scope: Any, receive: Any, send: Any) -> None:
        reached.append(scope["path"])

    routes = ShelfService().routes()
    wrapped = AuthenticatedApplication(application, core(), bind=routes.bind, unauthenticated=routes.unauthenticated)
    messages = [{"type": "http.request", "body": b"{", "more_body": True}, {"type": "http.disconnect"}]

    async def receive() -> dict[str, Any]:
        return messages.pop(0)

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(wrapped({"type": "http", "method": "POST", "path": "/items", "headers": []}, receive, send))

    assert (reached, sent) == ([], [])


def test_the_wrapper_reads_through_to_the_application_it_wraps() -> None:
    app = FastAPI()
    app.state.marker = "kept"
    wrapped = install_service(app, ShelfService().routes(), admission=core())

    assert wrapped.wrapped is app
    assert wrapped.state.marker == "kept"
    assert wrapped.routes is app.routes
    assert wrapped.dependency_overrides is app.dependency_overrides
    with pytest.raises(AttributeError):
        wrapped._private  # noqa: B018
