"""Which redirect URIs a native app's loopback listener may use (RFC 8252 §7.3)."""

from __future__ import annotations

import pytest

from account_lane_double.service import is_loopback_redirect


@pytest.mark.parametrize(("uri", "loopback"), [
    ("http://127.0.0.1:53682/callback", True),
    ("http://127.0.0.1/", True),
    ("http://[::1]:8080/cb", True),
    ("https://127.0.0.1:53682/callback", False),
    ("http://localhost:53682/callback", False),
    ("http://example.net/callback", False),
    ("http://127.0.0.1:53682/callback#fragment", False),
    ("com.example.app:/callback", False),
])
def test_only_an_http_loopback_literal_is_a_redirect(uri: str, loopback: bool) -> None:
    assert is_loopback_redirect(uri) is loopback
