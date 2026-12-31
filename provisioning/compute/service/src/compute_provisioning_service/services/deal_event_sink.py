"""The storefront peer, and the capacity-released callback delivered to it.

Two consumers of the service's events deliver to the owning storefront: the
lease-end report consumer (``lease_end_reports``) and the capacity-released
consumer here. Each sends through a ``StorefrontPeer`` of its own, the
configured storefront's identity-pinned client, from a worker thread.

The capacity-released consumer delivers each ``site.capacity_released`` event
of a release the lease lifecycle made, recorded in the transaction of the
release that freed the capacity, as the signed capacity-released callback,
retrying with backoff until the storefront acknowledges it or refuses it. A
refusal — 400, 404 or 409, a reservation the storefront does not hold, say —
abandons that one callback to the finally sink, and the next follows; a 409
whose code is ``request_in_progress``, an exact retry the storefront's first
attempt still holds, is no refusal, and is retried. A release
a caller of the site's own release route asks for draws no callback. Its one
destination is the configured storefront, whichever URL configures it, so a
pending callback follows the storefront to a new URL; while no URL is
configured its callbacks stay pending.
"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx
import injected_time
from eventing import AbandonDelivery, Consumer, Envelope, RetryPolicy
from market_identity.wire import RefusalCode
from market_site.events import SITE_CAPACITY_RELEASED
from sqlalchemy.orm import Session, sessionmaker
from vm_storefront_client import (
    RefusalError,
    VmStorefrontClient,
    request_identity,
    signed_client,
)

from compute_provisioning_service.event_names import (
    CAPACITY_RELEASED_CONSUMER,
    CAPACITY_RELEASED_DESTINATION,
)
from compute_provisioning_service.identity import ProvisioningIdentityContext


def storefront_peer_url(settings: Any) -> str:
    """The configured storefront's base URL, without a trailing slash; empty
    when none is configured."""
    return str(getattr(settings, "storefront_url", "") or "").rstrip("/")


class StorefrontPeer:
    """The configured storefront, reached through one identity-pinned client.

    The client is the VM storefront's, for a bare-metal storefront too: both
    declare the four operations this service calls alike, but not every member
    of their answers, so a caller reads an answer's own JSON rather than the
    VM storefront's class for it. It signs as this service, and accepts a
    response from the seller principals the principal authority holds as each
    request is sent. A peer serves one consumer, whose cycles run one at a time
    in a worker thread, so no two threads build its client together.
    ``transport`` replaces the network for a test.
    """

    def __init__(
        self,
        url: str,
        identity: ProvisioningIdentityContext,
        principal_authority: Any,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.url = url
        self._identity = identity
        self._principal_authority = principal_authority
        self._transport = transport
        self._client: VmStorefrontClient | None = None

    def client(self) -> VmStorefrontClient:
        if not self.url:
            raise RuntimeError("no storefront is configured: storefront_url is empty")
        if self._client is None:
            self._client = signed_client(
                self.url,
                signer=self._identity.signer,
                role="service",
                trusted=lambda: self._principal_authority.active_principals("seller"),
                transport=self._transport,
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            client, self._client = self._client, None
            with client:
                pass  # Leaving the client's context closes its connections.


def capacity_release_request_id(capacity_reservation_id: str, released_at: str) -> str:
    """The callback's request identity, one per release: an uncertain
    acknowledgement is retried under it with the same body, which the
    storefront answers as the request it already took."""
    release = f"capacity_released:{capacity_reservation_id}:{released_at}"
    return "capacity-release-" + hashlib.sha256(release.encode("utf-8")).hexdigest()


def event_request_identity(request_id: str, envelope: Envelope) -> dict[str, str]:
    """The headers sending an event's request under ``request_id`` with, as its
    signed origin, the instant the event was recorded. Both are the same on every
    send, so a resend, after a restart too, is the same request re-signed, which
    the storefront re-runs, rather than a changed reuse of its request ID."""
    return request_identity(request_id=request_id, origin=int(envelope.occurred_at.timestamp()))


#: The storefront's answers refusing one callback outright: retrying it cannot
#: succeed.
REFUSED_CALLBACK_STATUSES = frozenset({400, 404, 409})


class CapacityReleasedDestination:
    """Delivers a ``site.capacity_released`` event as the storefront's signed
    capacity-released callback. A refusal abandons the callback; any other
    failure, an unconfigured storefront included, is retried."""

    def __init__(self, peer: StorefrontPeer) -> None:
        self._peer = peer

    def deliver(self, envelope: Envelope) -> None:
        details = envelope.details
        capacity_reservation_id = str(details["capacity_reservation_id"])
        released_at = str(details["released_at"])
        try:
            self._peer.client().report_capacity_released_sync_without_preload_content(
                {
                    "capacity_reservation_id": capacity_reservation_id,
                    "site_id": str(details["site_id"]),
                    "released_at": released_at,
                },
                _headers=event_request_identity(
                    capacity_release_request_id(capacity_reservation_id, released_at), envelope
                ),
            )
        except RefusalError as exc:
            # The admission core's 409 for an exact retry its first attempt
            # still holds refuses nothing: the same callback is retried once that
            # attempt has ended.
            in_progress = exc.code == RefusalCode.REQUEST_IN_PROGRESS.value
            if exc.status in REFUSED_CALLBACK_STATUSES and not in_progress:
                raise AbandonDelivery(f"refused: HTTP {exc.status}: {exc.reason}") from exc
            raise


def capacity_released_consumer(
    session_factory: sessionmaker[Session], peer: StorefrontPeer, *, runner: str
) -> Consumer:
    """The capacity-released consumer: each ``site.capacity_released`` event of
    a lease lifecycle's release to the configured storefront, retried with
    backoff until acknowledged or refused. Its destination is registered whether
    or not a storefront URL is configured, so a callback recorded or migrated
    while none is stays pending until one is."""
    destinations = {CAPACITY_RELEASED_DESTINATION: CapacityReleasedDestination(peer)}

    def select(envelope: Envelope, candidates: frozenset[str]) -> frozenset[str]:
        lifecycle = envelope.attributes.get("lease_lifecycle") is True
        return candidates if envelope.kind == SITE_CAPACITY_RELEASED.name and lifecycle else (
            frozenset()
        )

    return Consumer(
        CAPACITY_RELEASED_CONSUMER,
        session_factory=session_factory,
        destinations=destinations,
        clock=injected_time.now_datetime,
        retry=RetryPolicy(max_age=None),
        select=select,
        runner=runner,
    )


__all__ = [
    "CAPACITY_RELEASED_CONSUMER",
    "CAPACITY_RELEASED_DESTINATION",
    "CapacityReleasedDestination",
    "StorefrontPeer",
    "capacity_release_request_id",
    "capacity_released_consumer",
    "event_request_identity",
    "storefront_peer_url",
]
