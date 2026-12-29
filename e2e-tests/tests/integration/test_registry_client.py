"""The harness's registry client holds what a real server answers to the registry's API
specification.

Integration across a real boundary: a loopback HTTP server answers in the registry's
place, with no stack.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

import pytest
from market_identity import TrustedIdentitySet, create_signer
from market_signed_http.fixtures.answer_check import AnswerDisagrees

from tests.helpers.registry import checked_registry_client

# A deterministic offline fixture key; never use it on a public network.
SIGNER = create_signer("eip191", "0x" + "11" * 32)


@pytest.fixture(autouse=True)
def ignore_ambient_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")


@contextmanager
def _registry_answering(body: dict[str, Any]) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            content = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, _format: str, *_args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def _check_health(body: dict[str, Any]) -> Any:
    trusted = TrustedIdentitySet(identities=(SIGNER.identity,))
    with (
        _registry_answering(body) as url,
        checked_registry_client(url, signer=SIGNER, role="buyer", trusted=trusted) as client,
    ):
        return client.check_health_sync()


def test_an_answer_the_specification_declares_is_read() -> None:
    health = _check_health({"status": "ok", "checks": {"api": "ok", "database": "ok"}})

    assert (health.status, health.checks.database) == ("ok", "ok")


def test_an_answer_the_specification_does_not_declare_fails_naming_its_operation() -> None:
    with pytest.raises(AnswerDisagrees, match="check_health: 200 has a body its schema refuses"):
        _check_health({"status": "ok"})
