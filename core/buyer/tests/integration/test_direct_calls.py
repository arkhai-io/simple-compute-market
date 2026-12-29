"""The storefront calls over core's own transport, against a loopback seller."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from typing import Any

import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import (
    Ed25519Signer, TrustedIdentitySet, sign_market_response, verify_market_request,
)

from core_buyer.direct_calls import direct_storefront_calls
from core_buyer.negotiation_client import AuthenticatedHTTPError

# Public deterministic development identities; never use on a public network.
BUYER, SELLER = Ed25519Signer(b"\x11" * 32), Ed25519Signer(b"\x12" * 32)
NOW = 2_000_000_000


@pytest.fixture
def source(monkeypatch) -> Iterator[InjectedTime]:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    before = injected_time.installed()
    held = InjectedTime(start=NOW)
    injected_time.install(held)
    yield held
    injected_time.install(before)


@contextmanager
def seller(*statuses: int):
    """A seller answering each request with the next of ``statuses``, and what it received."""
    received: list[dict[str, Any]] = []
    answers = iter(statuses)

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            verified = verify_market_request(method=self.command, headers=dict(self.headers), body=body)
            assert verified.verified and verified.request is not None
            request = verified.request
            received.append({
                "path": self.path, "operation": request.operation, "resource": request.resource,
                "request_id": request.request_id, "origin": request.origin,
                "body": json.loads(body) if body else None,
            })
            status = next(answers)
            answer = json.dumps({"answered": len(received)}).encode()
            signed = sign_market_response(
                signer=SELLER, status=status, body=answer, request=request.binding,
                created=injected_time.now(),
            )
            self.send_response(status)
            for name, value in signed.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(answer)

        do_GET = do_POST = _answer

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/", received
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def trusted() -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=(SELLER.identity,))


def test_each_call_is_its_own_signed_operation(source) -> None:
    captured = []
    with seller(200, 200, 200, 200) as (url, received):
        calls = direct_storefront_calls(BUYER, capture=captured.append)(url, trusted)
        answers = [
            calls.negotiate_new({"listing_id": "L1"}, request_id="r1"),
            calls.negotiate_continue("N1", {"action": "exit"}, request_id="r2"),
            calls.settle_escrow("E1", {"negotiation_id": "N1"}, request_id="r3"),
            calls.settle_status("E1"),
        ]

    assert answers == [{"answered": n} for n in (1, 2, 3, 4)]
    assert [(one["path"], one["operation"], one["resource"], one["body"]) for one in received] == [
        ("/api/v1/negotiate/new", "negotiate_new", "L1", {"listing_id": "L1"}),
        ("/api/v1/negotiate/N1", "negotiate_continue", "N1", {"action": "exit"}),
        ("/api/v1/settle/E1", "settle_escrow", "E1", {"negotiation_id": "N1"}),
        ("/api/v1/settle/E1/status", "settle_status", "E1", None),
    ]
    assert [one["request_id"] for one in received[:3]] == ["r1", "r2", "r3"]
    # Each answer and the request it answers.
    assert len(captured) == 8


def test_a_repeat_carries_the_first_request_s_origin(source) -> None:
    with seller(400, 200, 200) as (url, received):
        calls = direct_storefront_calls(BUYER)(url, trusted)
        with pytest.raises(AuthenticatedHTTPError, match="HTTP 400"):
            calls.settle_escrow("E1", {}, request_id="r1")
        source.set(NOW + 5)
        calls.settle_escrow("E1", {}, request_id="r1")
        calls.settle_escrow("E1", {}, request_id="r2")

    assert [(one["request_id"], one["origin"]) for one in received] == [
        ("r1", NOW), ("r1", NOW), ("r2", NOW + 5),
    ]
