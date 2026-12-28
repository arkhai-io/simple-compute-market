"""Follow account sign-in redirects to the buyer CLI's loopback listener.

The scenario supplies this command through ``BROWSER``. It sends the sign-in
request without a local account credential and follows the given redirects
under the scenario's trust roots. Only the loopback request may use plain HTTP.
Its errors show origins and status codes, so a redirect's code and state stay
out of the harness logs.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import ssl
import sys
from collections.abc import Sequence

import httpx

MAX_REDIRECTS = 10
#: The failure an answer that is no redirect ends the sign-in with.
NO_LOOPBACK_REDIRECT = "no loopback redirect"
#: The origin a failure names when it has none to name.
_NO_ORIGIN = "<unavailable>"
#: A failure as ``main`` prints it, read back without its origin.
_PRINTED_FAILURE = re.compile(r"^(?P<reason>.+?) at \S+ \(status (?P<status>[^)]+)\)$")


class BrowserRefused(Exception):
    """The browser did not reach the CLI's sign-in callback."""


def _is_loopback(url: httpx.URL) -> bool:
    try:
        return ipaddress.ip_address(url.host).is_loopback
    except ValueError:
        return False


def _failure(url: httpx.URL, status: int | str, reason: str) -> BrowserRefused:
    host = f"[{url.host}]" if ":" in url.host else url.host
    port = f":{url.port}" if url.port is not None else ""
    return BrowserRefused(f"{reason} at {url.scheme}://{host}{port} (status {status})")


def _unlocated(reason: str) -> BrowserRefused:
    """A failure that has no origin to name, printed in the form its reader reads."""
    return BrowserRefused(f"{reason} at {_NO_ORIGIN} (status unavailable)")


def _get(client: httpx.Client, url: httpx.URL) -> httpx.Response:
    try:
        return client.get(url, follow_redirects=False)
    except httpx.HTTPError:
        raise _failure(url, "unavailable", "sign-in request failed") from None


def follow_sign_in(client: httpx.Client, url: str, *, loopback: httpx.Client | None = None) -> None:
    """Follow at most ten redirects and make a single request to the callback."""
    try:
        current = httpx.URL(url)
    except httpx.InvalidURL:
        raise _unlocated("invalid sign-in URL") from None
    if current.username or current.password or current.fragment:
        raise _failure(current, "unavailable", "invalid sign-in URL")
    if current.scheme != "https" and not (current.scheme == "http" and _is_loopback(current)):
        raise _failure(current, "unavailable", "sign-in requires HTTPS")

    for followed in range(MAX_REDIRECTS + 1):
        response = _get(client, current)
        location = response.headers.get("location")
        if not response.has_redirect_location or not location:
            raise _failure(current, response.status_code, NO_LOOPBACK_REDIRECT)
        if followed == MAX_REDIRECTS:
            raise _failure(current, response.status_code, "too many sign-in redirects")
        try:
            target = current.join(location)
        except httpx.InvalidURL:
            raise _failure(current, response.status_code, "invalid sign-in redirect") from None
        if target.username or target.password or target.fragment:
            raise _failure(current, response.status_code, "invalid sign-in redirect")
        if _is_loopback(target) and target.scheme in {"http", "https"}:
            callback = _get(loopback if loopback is not None else client, target)
            if not callback.is_success:
                raise _failure(target, callback.status_code, "loopback callback did not succeed")
            return
        if target.scheme != "https":
            raise _failure(current, response.status_code, "sign-in redirect requires HTTPS")
        current = target


def printed_failures(output: str) -> list[tuple[str, str]]:
    """Each failure this command printed in ``output``, a process's error output
    it shared: its reason and status, the origin left out."""
    return [(match["reason"], match["status"]) for line in output.splitlines()
            if (match := _PRINTED_FAILURE.match(line.strip()))]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ca-bundle", help="PEM trust roots, defaulting to system roots")
    parser.add_argument("url", help="account service sign-in URL")
    args = parser.parse_args(argv)
    try:
        roots = ssl.create_default_context(cafile=args.ca_bundle)
        # The issuer can be reached through the topology's HTTPS_PROXY. The
        # authorization code goes directly to the CLI's loopback listener.
        with (
            httpx.Client(verify=roots, timeout=5) as issuer,
            httpx.Client(verify=roots, trust_env=False, timeout=5) as loopback,
        ):
            follow_sign_in(issuer, args.url, loopback=loopback)
    except BrowserRefused as exc:
        print(exc, file=sys.stderr)
        return 1
    except OSError:
        print(_unlocated("could not load the browser's trusted CA bundle"), file=sys.stderr)
        return 1
    return 0
