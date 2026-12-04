"""The harness browser's redirect bound and its redaction, over an in-process transport.

Its exchanges with real loopback servers are the integration suite's
(`tests/integration/test_account_browser.py`).
"""

from __future__ import annotations

import httpx
import pytest

from e2e_harness.account_browser import MAX_REDIRECTS, BrowserRefused, follow_sign_in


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
