"""A credits service in memory: it verifies each request as the service does, answers as it
is told to, and signs each answer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx
from apicredits_service_client import signed_client
from arkhai_apicredits.settlement import CreditIssuanceRequest
from market_identity import TrustedIdentitySet
from market_identity.fixtures.messages import development_authority, development_signer

from apicredits_storefront.services.credits_service_client import CreditsService
from tests.site_authority import signed_site_answer, verified_site_request

AUTHORITY = development_authority("ed25519")


def issued(request: CreditIssuanceRequest) -> dict:
    """The answer to ``request`` when it is first committed, with a new key's secret."""

    return {
        "schema": "arkhai.api-credits.issuance-result.v1",
        **request.model_dump(
            mode="json",
            include={
                "negotiation_id", "fulfillment_id", "owner", "service", "resource_id", "quantity", "request_digest",
            },
        ),
        "grant_id": request.fulfillment_id,
        "key_mode": "new",
        "key_id": "k1",
        "balance": request.quantity,
        "committed_at_unix": 2_000_000_000,
        "capacity_reservation_id": None,
        "already_issued": False,
        "secret": "k1.private",
    }


def declared_resource(resource_id: str, units: int) -> dict:
    """The quota resource ``resource_id``, as the service answers it, none of it taken."""

    return {
        "resource_id": resource_id,
        "pool_id": "default",
        "resource_type": "api_credits",
        "resource_subtype": None,
        "host_id": None,
        "unit": "unit",
        "value": units,
        "state": "available",
        "available_units": units,
        "capacity": {"units": units},
        "available": {"units": units},
        "attributes": {},
        "enabled": True,
    }


@dataclass
class CreditsAuthority:
    """Commits an issuance, and answers each signed operation ``answers`` names with its
    status and body; unsigned where ``signs`` is false. ``sent`` is each operation that
    reached it, with its body. The first ``lost`` answers are lost on the way back."""

    answers: dict[str, tuple[int, object]] = field(default_factory=dict)
    signs: bool = True
    lost: int = 0
    sent: list[tuple[str, object]] = field(default_factory=list)
    grants: dict[str, CreditIssuanceRequest] = field(default_factory=dict)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        operation = request.headers["Market-Operation"]
        verified = verified_site_request(
            request, authority=AUTHORITY, operation=operation, resource=request.headers.get("Market-Resource")
        )
        assert verified.role == "seller"
        body = json.loads(request.content) if request.content else None
        self.sent.append((operation, body))
        status, answer = self.answers[operation] if operation in self.answers else (200, self._issue(body))
        if self.lost:
            self.lost -= 1
            raise httpx.ReadError("the answer was lost")
        signed = signed_site_answer(verified, authority=AUTHORITY, status=status, body=answer)
        return signed if self.signs else httpx.Response(status, json=answer)

    def _issue(self, body: object) -> dict:
        request = CreditIssuanceRequest.model_validate_json(json.dumps(body))
        again = self.grants.setdefault(request.fulfillment_id, request) is not request
        return {**issued(request), "already_issued": again}

    def service(self) -> CreditsService:
        return CreditsService(
            signed_client(
                "http://credits-service:8082",
                signer=development_signer("ed25519"),
                role="seller",
                trusted=TrustedIdentitySet(identities=(AUTHORITY.identity,)),
                transport=httpx.MockTransport(self),
            )
        )
