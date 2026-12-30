"""How the harness's service clients send."""

from __future__ import annotations

import httpx

#: How long a client a scenario keeps holds an idle connection. A service closes
#: one idle for five seconds, its server's default, and httpx keeps one as
#: long by default, so a request sent about then meets a connection the server is
#: closing and fails with no answer, whether or not it may be sent again.
IDLE_CONNECTION_SECONDS = 2.0


def kept_transport() -> httpx.AsyncHTTPTransport:
    """The transport of a service client kept between stages: it drops an idle
    connection before the service does. httpx reads no proxy
    from the environment for a client given its transport."""
    return httpx.AsyncHTTPTransport(limits=httpx.Limits(keepalive_expiry=IDLE_CONNECTION_SECONDS))
