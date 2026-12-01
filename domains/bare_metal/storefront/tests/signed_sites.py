"""Site authorities that sign their answers as a principal a test chooses.

A storefront verifies each site's responses against the site's service-peer
principals, so a test that follows a rotation needs a site whose signing
principal it can change between calls. Each :class:`SignedSite` answers the
resource-pool projection and its version, as the capacity client reads them,
and a lease read, as the provisioning client does. It admits a request as the
site's admission core does, under ``kit/identity``'s version 3 profile: verified
over the exact query and body bytes received, stating the route's own operation
and resource, and addressed to the site's current ``signer``; and it signs every
answer, a refusal included, as that signer over the request.
:class:`SignedSites` serves several by host through one transport, and builds
the storefront's site clients over it, the production clients with only their
transport replaced.

Every signer a caller passes is a development fixture, never for use on a
public network.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx
import injected_time
from compute_provisioning_client import ComputeProvisioningClient
from compute_provisioning_contracts import PROVISIONING_ROUTE_TABLE
from market_identity import (
    RequestBinding,
    Signer,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)
from market_site_client import SiteCapacityClient
from market_site_client.client import resolve_capacity_route

from arkhai_bare_metal_storefront.site_clients import SiteClientFactories
from source_sites import listing_source_projection

_CAPACITY_PREFIX = "/api/v1/capacity/"


class SignedSite:
    """One site authority, signing every answer as ``signer``."""

    def __init__(self, signer: Signer, projection: dict[str, Any] | None = None) -> None:
        self.signer = signer
        self.projection = projection if projection is not None else listing_source_projection()

    def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        sent = json.loads(request.content) if request.content else None
        if path.startswith(_CAPACITY_PREFIX):
            if path.endswith("/version"):
                body: Any = {
                    "revision": self.projection["revision"],
                    "digest": self.projection["digest"],
                }
            else:
                body = self.projection
            operation, resource = resolve_capacity_route(request.method, path, sent)
        else:
            reservation = path.rstrip("/").rsplit("/", 1)[-1]
            body = {
                "capacity_reservation_id": reservation,
                "deal_ref": {"negotiation_id": "negotiation-1"},
                "offering_mode": "bare_metal",
                "executor_target": "machine-1",
                "lease_end_utc": "2030-01-01T00:00:00+00:00",
                "status": "active",
            }
            contract, resource = PROVISIONING_ROUTE_TABLE.resolve(request.method, path, sent)
            operation = contract.operation
        stated = stated_request_binding(method=request.method, headers=request.headers)
        if stated is None:
            return httpx.Response(400, json={"detail": "no request identity"})
        binding = RequestBinding(
            method=request.method,
            operation=operation,
            resource=resource,
            request_id=stated.request_id,
        )
        raw_query = request.url.query.decode("ascii")
        verification = verify_market_request(
            method=request.method,
            headers=request.headers,
            body=request.content,
            query="?" + raw_query if raw_query else "",
        )
        verified = verification.request
        if verified is None:
            return self._signed(binding, 401, {"detail": verification.code.value})
        if (verified.operation, verified.resource) != (operation, resource):
            return self._signed(binding, 400, {"code": "operation_mismatch"})
        if not verified.addressed_to(self.signer.identity):
            return self._signed(binding, 421, {"code": "audience_mismatch"})
        return self._signed(binding, 200, body)

    def _signed(self, binding: RequestBinding, status: int, payload: Any) -> httpx.Response:
        content = json.dumps(payload).encode()
        signature = sign_market_response(
            signer=self.signer,
            status=status,
            body=content,
            request=binding,
            created=injected_time.now(),
        )
        return httpx.Response(
            status,
            content=content,
            headers={"content-type": "application/json", **signature.headers},
        )


class SignedSites:
    """Several site authorities, each answering requests to its own host."""

    def __init__(self, sites: Mapping[str, SignedSite]) -> None:
        self.sites = dict(sites)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(lambda request: self.sites[request.url.host].answer(request))

    def factories(self) -> SiteClientFactories:
        """The storefront's production site clients, over this transport."""
        transport = self.transport()
        return SiteClientFactories(
            capacity=lambda url, signer, authorities: SiteCapacityClient(
                url, signer, authorities, transport=transport
            ),
            fulfillment=lambda url, signer, authorities: ComputeProvisioningClient(
                url,
                signer=signer,
                caller_role="seller",
                expected_authorities=authorities,
                transport=transport,
            ),
        )
