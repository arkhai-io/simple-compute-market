"""The harness browser's redirect bound and its redaction, over an in-process
transport, and its printed failures read back without their origin.

Its exchanges with real loopback servers are the integration suite's
(`tests/integration/test_account_browser.py`).
"""

from __future__ import annotations

import httpx
import pytest

from e2e_harness.account_browser import (
    MAX_REDIRECTS,
    NO_LOOPBACK_REDIRECT,
    BrowserRefused,
    follow_sign_in,
    main,
    printed_failures,
)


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


def test_a_transport_error_does_not_print_the_url_query() -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(str(request.url), request=request)

    with httpx.Client(transport=httpx.MockTransport(unreachable)) as client:
        with pytest.raises(BrowserRefused, match=r"https://accounts.example.net \(status unavailable\)") as refused:
            follow_sign_in(client, "https://accounts.example.net/authorize?state=synthetic-state")
    assert "synthetic-state" not in str(refused.value)


@pytest.mark.parametrize("status", [200, 400])
def test_a_printed_failure_is_read_back_without_its_origin(status: int) -> None:
    def page(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status)

    with httpx.Client(transport=httpx.MockTransport(page)) as client:
        with pytest.raises(BrowserRefused) as refused:
            follow_sign_in(client, "https://accounts.example.net/authorize")
    output = f"Sign in to https://accounts.example.net in your browser: ...\n{refused.value}\n"
    assert printed_failures(output) == [(NO_LOOPBACK_REDIRECT, str(status))]


def test_main_prints_the_failure_its_reader_reads(capsys) -> None:
    assert main(["http://example.net/authorize"]) == 1
    assert printed_failures(capsys.readouterr().err) == [("sign-in requires HTTPS", "unavailable")]


def test_an_invalid_sign_in_url_is_read_back_as_a_failure() -> None:
    with httpx.Client() as client:
        with pytest.raises(BrowserRefused) as refused:
            follow_sign_in(client, "https://[::1/authorize")
    assert printed_failures(str(refused.value)) == [("invalid sign-in URL", "unavailable")]


def test_main_prints_unloadable_trust_roots_as_a_failure_its_reader_reads(
    tmp_path, capsys,
) -> None:
    missing = tmp_path / "missing.pem"
    assert main(["--ca-bundle", str(missing), "https://accounts.example.net/authorize"]) == 1
    assert printed_failures(capsys.readouterr().err) == [
        ("could not load the browser's trusted CA bundle", "unavailable")]
