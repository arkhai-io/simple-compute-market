"""Verifying a deal's delivery at its own endpoint.

``DeliveryVerifier.verify`` checks, for the deal's recorded reservation and
fulfillment, that the endpoint provisioning delivers is the one its endpoint
identity names; that the server there presents a host key the identity binds; and
that it would accept the buyer's exact public key for the delivered tenant user,
asked without a signature. It reads provisioning's delivery and identity directly,
and discards what the delivery carries: the buyer's credential read is never used.

A pass records only those observations. It adds no key, opens no session, holds no
credential and says nothing of a workload or of the buyer's own path. A failure is a
reason, never a verdict on the deal.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from compute_provisioning_contracts import (
    ENDPOINT_IDENTITY_KIND,
    ENDPOINT_IDENTITY_SCHEMA_VERSION,
    EndpointIdentity,
)
from market_core import VersionedEnvelope
from market_identity import canonical_json
from pydantic import JsonValue, ValidationError

from .access_delivery import active_access_delivery
from .ports import AccessProbe, SiteFulfillment, VerificationTarget

SSH = "ssh"


@dataclass(frozen=True)
class VerificationResult:
    """A check's outcome: its canonical record on a pass, or the reason it failed."""

    record: Mapping[str, JsonValue] | None
    failure: str | None

    @property
    def passed(self) -> bool:
        return self.record is not None


def _failed(reason: str) -> VerificationResult:
    return VerificationResult(None, reason)


def agreement_digest(agreement_bytes: bytes) -> str:
    """The digest naming an Agreement to every party: the SHA-256 of its canonical JSON.

    A delivery-end claim states the same value, so a case matches a record or a
    read that carries it, whatever the field order of the bytes a storefront kept.
    """
    return _digest(json.loads(agreement_bytes))


def _digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _identity(envelope: VersionedEnvelope[Any]) -> EndpointIdentity:
    if envelope.kind != ENDPOINT_IDENTITY_KIND or envelope.schema_version != ENDPOINT_IDENTITY_SCHEMA_VERSION:
        raise ValueError(f"identity {envelope.kind!r} version {envelope.schema_version!r} is not read")
    payload = envelope.payload
    return payload if isinstance(payload, EndpointIdentity) else EndpointIdentity.model_validate(payload)


class DeliveryVerifier:
    """The check, over the fulfillment's reads and an access probe."""

    def __init__(self, *, fulfillment: SiteFulfillment, probe: AccessProbe, clock: Callable[[], int]) -> None:
        self._fulfillment = fulfillment
        self._probe = probe
        self._clock = clock

    async def verify(
        self, *, negotiation_id: str, target: VerificationTarget, capacity_reservation_id: str,
        fulfillment_id: str, site_id: str,
    ) -> VerificationResult:
        """Check the deal's delivery now; every failure to check is a reason, a pass a record."""
        try:
            identity_envelope = await self._fulfillment.get_fulfillment_endpoint_identity(
                fulfillment_id, capacity_reservation_id=capacity_reservation_id, site_id=site_id,
            )
            result = await self._fulfillment.get_fulfillment_result(
                fulfillment_id, capacity_reservation_id=capacity_reservation_id, site_id=site_id,
            )
            identity = _identity(identity_envelope)
            delivery = active_access_delivery(
                result, fulfillment_id=fulfillment_id, capacity_reservation_id=capacity_reservation_id,
            )
        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            return _failed(f"the delivery or its endpoint identity cannot be read: {type(exc).__name__}")
        except Exception as exc:  # a read that failed is a check that failed, never a deal that did
            return _failed(f"provisioning's read failed: {type(exc).__name__}")
        # The delivery is read to be compared and then dropped: its credentials go no further.
        endpoint = next((candidate for candidate in delivery.endpoints if candidate.protocol == SSH), None)
        if endpoint is None:
            return _failed("the delivery names no SSH endpoint")
        if endpoint.user is None:
            return _failed("the delivered SSH endpoint names no tenant user")
        if (identity.fulfillment_id, identity.capacity_reservation_id) != (fulfillment_id, capacity_reservation_id):
            return _failed("the endpoint identity names another fulfillment or reservation")
        bound = next((candidate for candidate in identity.endpoints if candidate.protocol == SSH), None)
        if bound is None or (bound.host, bound.port, bound.user) != (endpoint.host, endpoint.port, endpoint.user):
            return _failed("the endpoint identity's endpoint differs from the delivered endpoint")
        try:
            seen = await self._probe.probe(
                address=endpoint.host, port=endpoint.port, user=endpoint.user,
                pinned_server_keys=bound.host_keys, public_key=target.buyer_public_key,
            )
        except Exception as exc:
            return _failed(f"the endpoint could not be probed: {type(exc).__name__}")
        if not seen.pinned:
            return _failed("the endpoint presents a host key the identity does not bind")
        if seen.answer != "accepted":
            return _failed(f"the endpoint's answer to the buyer's key is {seen.answer}")
        record: dict[str, JsonValue] = {
            "negotiation_id": negotiation_id,
            "agreement_sha256": target.agreement_digest,
            "capacity_reservation_id": capacity_reservation_id,
            "fulfillment_id": fulfillment_id,
            "endpoint_sha256": _digest(endpoint.model_dump(mode="json", exclude_none=True)),
            "tenant_user_sha256": _digest(endpoint.user),
            "buyer_key_sha256": _digest(target.buyer_public_key),
            "host_key_fingerprint": seen.server_key_fingerprint,
            "identity_sha256": _digest(identity.model_dump(mode="json")),
            "answer": seen.answer,
            "instructions_retrievable": True,
            "observed_at": self._clock(),
        }
        return VerificationResult(record, None)
