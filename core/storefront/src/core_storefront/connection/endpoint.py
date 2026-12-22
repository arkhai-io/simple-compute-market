"""The endpoint check: whether the storefront answers its health check at the URL
its configuration names.

The storefront's CLI reads the health check's body as it was answered, through its
own storefront client; this operation knows only how the reading ends and the
health response's shape, a ``status`` string and a ``checks`` mapping, both
stated by the answer itself. An answer the client refuses as an error, or one that
is not JSON or not of that shape, is a service error, and no answer is the
endpoint unreachable. The URL is the storefront's public base URL; nothing else
of the answer is reported.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import httpx

from core_storefront.connection.checks import SERVICE_ERROR, UNREACHABLE, CheckOperation, CheckResult


#: What a health reading raises parsing an answer that is not JSON.
_UNREADABLE_ANSWER = (ValueError,)


def endpoint_check(
    url: str,
    read_health: Callable[[], object],
    *,
    errors: tuple[type[Exception], ...],
) -> CheckOperation:
    """The ``endpoint`` check of the storefront at ``url``, run by ``read_health``,
    which returns the health response's body as answered, and raises one of
    ``errors`` for an answer that is an error, or an ``httpx.TransportError``
    where none came."""

    def run() -> CheckResult:
        try:
            health = read_health()
        except httpx.TransportError:
            return CheckResult.failed(
                "endpoint", UNREACHABLE,
                f"no storefront answered at {url}: check base_url and that the "
                "storefront is running and reachable from here",
            )
        except errors:
            return CheckResult.failed(
                "endpoint", SERVICE_ERROR,
                f"the storefront at {url} answered its health check with an error: "
                "read its status and logs",
            )
        except _UNREADABLE_ANSWER:
            return _unreadable(url)
        if not (
            isinstance(health, Mapping)
            and isinstance(health.get("status"), str)
            and isinstance(health.get("checks"), Mapping)
        ):
            return _unreadable(url)
        return CheckResult.ok("endpoint")

    return run


def _unreadable(url: str) -> CheckResult:
    return CheckResult.failed(
        "endpoint", SERVICE_ERROR,
        f"the storefront at {url} answered its health check with something other "
        "than its health response: check that base_url names this storefront",
    )


__all__ = ["endpoint_check"]
