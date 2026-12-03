"""One accepted contact-exchange deal, as a storefront's reads answer it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from market_contact_exchange import (
    ContactSettlementConfig,
    IntroductionStart,
    contact_accepted_obligation_builder,
)
from market_contact_exchange_storefront import AuthorizedIntroductionRequest
from market_core.schemas import SettlementPlan, derive_settlement_option_id
from market_identity import Identity, IdentityScheme
from market_settlement_runtime import derive_obligation_ref

BUYER = Identity(scheme=IdentityScheme.EIP191, identifier="0x" + "11" * 20)
SELLER = Identity(scheme=IdentityScheme.EIP191, identifier="0x" + "22" * 20)
NEGOTIATION = "neg-1"


def contact_config(**overrides: Any) -> ContactSettlementConfig:
    section: dict[str, Any] = {
        "enabled": True,
        "origins": {
            "dc-west": {"contact_payload": {"email": "ops@west.example"}},
            "dc-east": {"contact_payload": {"email": "sales@east.example"}},
        },
        "profiles": {"default": {"channel": "email", "terms": "Quoted per engagement."}},
    }
    section.update(overrides)
    return ContactSettlementConfig.model_validate(section)


def accepted_plan() -> tuple[dict[str, Any], str]:
    params = {
        "profile": "default",
        "channel": "email",
        "terms": "Quoted per engagement.",
        "claimant_principal": SELLER.model_dump(mode="json"),
    }
    option = {
        "option_id": derive_settlement_option_id(
            settlement={"schema": "contact-exchange.v1", **(params or {})}
        ),
        "settlement": {"schema": "contact-exchange.v1", **(params or {})},
    }
    artifacts = contact_accepted_obligation_builder(
        contact_config(),
        option,
        {
            "buyer_principal": BUYER,
            "seller_principal": SELLER,
            "expiration_unix": 4_000_000_000,
        },
    )
    obligation = artifacts.obligation
    plan = {
        "obligations": [obligation],
        "service_terms": dict(artifacts.service_terms),
    }
    validated = SettlementPlan.model_validate(plan)
    ref = derive_obligation_ref(
        NEGOTIATION, 0, validated.obligations[0].model_dump(mode="json")
    )
    return validated.model_dump(mode="json"), ref


class Runtime:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def register_plan(self, *, agreement_ref: str, obligations: list[Any]) -> None:
        self.calls.append("register")

    async def materialize(self, **_: Any) -> None:
        self.calls.append("materialize")

    async def bind_fulfillment(self, *_: Any, **__: Any) -> None:
        self.calls.append("bind")

    async def check(self, **_: Any) -> None:
        self.calls.append("check")

    async def collect(self, **_: Any) -> None:
        self.calls.append("collect")


async def authorize(
    request_context: Any,
    operation: str,
    resource_id: str,
    allowed: tuple[Identity, ...],
    body: Mapping[str, Any] | None,
) -> AuthorizedIntroductionRequest:
    return AuthorizedIntroductionRequest(principal=request_context)


def start_request(ref: str) -> IntroductionStart:
    return IntroductionStart(
        negotiation_id=NEGOTIATION,
        obligation_ref=ref,
        contact_payload={"email": "buyer@example.com"},
    )


