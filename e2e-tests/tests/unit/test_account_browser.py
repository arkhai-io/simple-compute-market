"""The harness browser delivers the redirect to a real loopback listener."""

from __future__ import annotations

import ipaddress
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from e2e_harness.account_browser import MAX_REDIRECTS, BrowserRefused, follow_sign_in, main


@pytest.fixture(autouse=True)
def ignore_ambient_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")


@contextmanager
def _serve(
    status: int, *, location: str | None = None, tls: ssl.SSLContext | None = None,
) -> Iterator[tuple[str, list[str]]]:
    requests: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            self.send_response(status)
            if location is not None:
                self.send_header("Location", location)
            self.end_headers()

        def log_message(self, _format: str, *_args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        scheme = "http"
        if tls is not None:
            scheme = "https"
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"{scheme}://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def local_tls(tmp_path: Path) -> tuple[ssl.SSLContext, Path]:
    key = Ed25519PrivateKey.generate()
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "local browser test")])
    certificate = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
        .public_key(key.public_key()).serial_number(1)
        .not_valid_before(datetime(2020, 1, 1, tzinfo=UTC))
        .not_valid_after(datetime(2060, 1, 1, tzinfo=UTC))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, algorithm=None)
    )
    roots, secret = tmp_path / "local-ca.pem", tmp_path / "local-key.pem"
    roots.write_bytes(certificate.public_bytes(Encoding.PEM))
    secret.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(roots, secret)
    return context, roots


def test_sign_in_follows_the_redirect_once_to_the_loopback_listener() -> None:
    with _serve(200) as (callback, received):
        with _serve(302, location=f"{callback}/callback?code=synthetic-code") as (issuer, sent):
            assert main([f"{issuer}/authorize?state=synthetic-state"]) == 0
    assert sent == ["/authorize?state=synthetic-state"]
    assert received == ["/callback?code=synthetic-code"]


def test_sign_in_trusts_the_named_ca_and_refuses_an_untrusted_issuer(local_tls, capsys) -> None:
    tls, roots = local_tls
    with _serve(200) as (callback, received):
        with _serve(302, location=f"{callback}/callback", tls=tls) as (issuer, sent):
            assert main([f"{issuer}/authorize?state=synthetic-state"]) == 1
            assert main(["--ca-bundle", str(roots), f"{issuer}/authorize"]) == 0
    assert sent == ["/authorize"]
    assert received == ["/callback"]
    error = capsys.readouterr().err
    assert f"{issuer} (status unavailable)" in error
    assert "synthetic-state" not in error


def test_only_the_issuer_leg_uses_the_environment_proxy(monkeypatch) -> None:
    with _serve(200) as (callback, received):
        with _serve(302, location=f"{callback}/callback") as (proxy, requests):
            monkeypatch.setenv("http_proxy", proxy)
            monkeypatch.setenv("no_proxy", "")
            assert main(["http://127.0.0.1:1/authorize"]) == 0
    assert requests == ["http://127.0.0.1:1/authorize"]
    assert received == ["/callback"]


@pytest.mark.parametrize("status", [200, 302, 401])
def test_sign_in_with_no_callback_names_the_origin_and_status_only(status: int, capsys) -> None:
    with _serve(status) as (issuer, _):
        assert main([f"{issuer}/authorize?state=synthetic-state"]) == 1
    error = capsys.readouterr().err
    assert f"{issuer} (status {status})" in error
    assert "/authorize" not in error
    assert "synthetic-state" not in error


def test_a_refused_callback_is_not_followed_again(capsys) -> None:
    with _serve(302, location="https://ignored.example.net/") as (callback, calls):
        with _serve(302, location=f"{callback}/callback?code=synthetic-code") as (issuer, _):
            assert main([f"{issuer}/authorize"]) == 1
    error = capsys.readouterr().err
    assert calls == ["/callback?code=synthetic-code"]
    assert f"{callback} (status 302)" in error
    assert "synthetic-code" not in error


def test_a_redirect_loop_stops_after_ten_redirects() -> None:
    requests: list[httpx.URL] = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request.url)
        return httpx.Response(302, headers={"Location": "/again?state=synthetic-state"})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        with pytest.raises(BrowserRefused, match=r"too many.*https://accounts.example.net \(status 302\)") as refused:
            follow_sign_in(client, "https://accounts.example.net/authorize")
    assert len(requests) == MAX_REDIRECTS + 1
    assert "synthetic-state" not in str(refused.value)


def test_a_plain_http_redirect_to_a_non_loopback_host_is_refused(capsys) -> None:
    with _serve(302, location="http://elsewhere.example.net/callback?code=synthetic-code") as (issuer, _):
        assert main([f"{issuer}/authorize"]) == 1
    error = capsys.readouterr().err
    assert f"{issuer} (status 302)" in error
    assert "requires HTTPS" in error
    assert "synthetic-code" not in error


def test_a_transport_error_does_not_print_the_url_query() -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(str(request.url), request=request)

    with httpx.Client(transport=httpx.MockTransport(unreachable)) as client:
        with pytest.raises(BrowserRefused, match=r"https://accounts.example.net \(status unavailable\)") as refused:
            follow_sign_in(client, "https://accounts.example.net/authorize?state=synthetic-state")
    assert "synthetic-state" not in str(refused.value)
