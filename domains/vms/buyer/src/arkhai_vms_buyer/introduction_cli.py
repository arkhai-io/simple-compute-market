"""Settlement by introduction for VM buyers.

``request-introduction`` negotiates one advertised rateless introduction option
in the VM market's own terms and records the accepted run. Starting and
re-reading the introduction are the contact-exchange mechanism's commands
(``market settlement contact …``); this module supplies the VM buyer's run
recovery, the storefront client the mechanism's buyer client signs with, the
run log, and sinks to them.
"""

from __future__ import annotations

from .evidence import evidence_store

import json
from typing import Any

import injected_time
import typer
from arkhai_vms import make_vm_provision_terms
from core_buyer import (
    DEFAULT_HTTP_TIMEOUT,
    deliver_introduction,
    load_buyer_delivery_sinks,
    report_delivery,
)
from core_buyer.buyer_config import resolve_fresh_buyer_identity
from core_buyer.deal_helpers import (
    accepted_seller_principal,
    settlement_acceptance_fields,
)
from market_contact_exchange import MECHANISM as CONTACT_MECHANISM
from market_contact_exchange import RecoveredIntroductionRun, SyncIntroductionBuyerClient
from market_core.schemas import SettlementOption, SettlementSelection
from market_identity import Signer, TrustedIdentitySet
from market_settlement_runtime import derive_obligation_ref
from pydantic_core import to_jsonable_python
from storefront_client import SyncStorefrontClient

from .buy_orchestrator import fetch_listing_dict
from .common import (
    resolve_discovery_timeout,
    resolve_indexer_urls,
    resolve_recovery_buyer_identity,
    resolve_registry_api_keys,
    resolve_registry_authorities,
)
from .buyer_client import negotiate_with_seller
from .deal_helpers import (
    load_deal_context,
    make_deal_publisher_trust_resolver,
    open_run_log,
)
from .run_log import RunLog


def _echo(value: Any) -> None:
    typer.echo(json.dumps(to_jsonable_python(value), ensure_ascii=True, sort_keys=True))


def _recovered_deal(run_id: str) -> tuple[Any, Any]:
    """The accepted run's deal and the buyer identity that recorded it."""

    identity = resolve_recovery_buyer_identity(run_id)
    return load_deal_context(run_id, signer=identity.signer), identity


def storefront_client(
    seller_url: str, signer: Signer, publishers: TrustedIdentitySet
) -> SyncStorefrontClient:
    """The storefront client one introduction command signs and verifies with."""

    return SyncStorefrontClient(
        seller_url,
        signer=signer,
        caller_role="buyer",
        expected_publishers=publishers,
        timeout=DEFAULT_HTTP_TIMEOUT,
    )


class IntroductionContext:
    """The VM buyer's run recovery and delivery for the introduction commands."""

    def recover(
        self, run_id: str, config: str | None, *, deliver: bool
    ) -> RecoveredIntroductionRun:
        sinks = load_buyer_delivery_sinks(config) if deliver else None
        deal, identity = _recovered_deal(run_id)
        # Each command makes one request, so resolving the seller's publishers
        # once here is resolving them per request: a rotation the registry
        # publishes is the set this command's answer is verified against, and
        # the resolver records it in the run log.
        publishers = make_deal_publisher_trust_resolver(run_id, deal, identity.signer)()
        client = SyncIntroductionBuyerClient(
            storefront_client(deal.seller_url, identity.signer, publishers)
        )

        def record(name: str, **fields: Any) -> None:
            open_run_log(
                run_id, signer=identity.signer, profile_id=identity.profile_id
            ).event(name, **fields)

        def deliver_copy(projection: Any) -> None:
            """The buyer's own copy, never fatal: the reveal is re-readable."""

            outcomes = deliver_introduction(
                projection,
                sinks=sinks,
                agreement_ref=deal.negotiation_id,
                counterparty=accepted_seller_principal(deal),
            )
            report_delivery(outcomes, sinks.warnings)
            if outcomes:
                record(
                    "introduction_delivered",
                    obligation_ref=projection.get("obligation_ref"),
                    outcomes=[
                        {"sink": outcome.sink, "delivered": outcome.delivered}
                        for outcome in outcomes
                    ],
                )

        return RecoveredIntroductionRun(
            negotiation_id=deal.negotiation_id,
            settlement_plan=deal.settlement_plan,
            client=client,
            record=record,
            deliver=deliver_copy if sinks is not None else None,
        )


def _trusted_listing(listing_id: str, signer: Any) -> tuple[dict[str, Any], str, str]:
    """The listing from the first configured registry that holds it."""
    urls = resolve_indexer_urls()
    authorities = resolve_registry_authorities(urls)
    api_keys = resolve_registry_api_keys()
    timeout = resolve_discovery_timeout()
    for url in urls:
        listing = fetch_listing_dict(
            url,
            listing_id,
            timeout=timeout,
            signer=signer,
            registry_authority=authorities[url],
            api_key=api_keys.get(url),
        )
        if listing is not None:
            return listing, url, authorities[url].authority
    raise typer.BadParameter(f"no configured registry holds listing {listing_id!r}")


def request_introduction(
    listing_id: str,
    option_id: str = typer.Option(...),
    duration_seconds: int = typer.Option(3600, min=1),
    expiration_seconds: int = typer.Option(3600, min=60),
    max_rounds: int = typer.Option(10, min=1),
) -> None:
    """Negotiate one exact introduction option: no payment, no provisioning."""

    identity = resolve_fresh_buyer_identity()
    listing, registry_url, registry_authority = _trusted_listing(
        listing_id, identity.signer
    )
    storefront_url = listing.get("storefront_url")
    principals = listing.get("publisher_principals")
    if not storefront_url or principals is None:
        raise typer.BadParameter("listing has no trusted storefront identity")
    publisher_principals = TrustedIdentitySet.model_validate(principals)
    options = [
        SettlementOption.model_validate(item)
        for item in listing.get("settlement_options") or ()
    ]
    matches = [option for option in options if option.option_id == option_id]
    if len(matches) != 1:
        raise typer.BadParameter("option_id must identify one advertised option")
    selected = matches[0]
    if selected.settlement_schema != CONTACT_MECHANISM or selected.price_rates:
        raise typer.BadParameter(
            "option is not a rateless introduction; use `buy` for priced options"
        )
    selection = SettlementSelection(
        option_id=selected.option_id,
        settlement={"schema": selected.settlement_schema},
        expiration_unix=injected_time.now() + expiration_seconds,
    )
    run_log = RunLog.start(
        command="market vm request-introduction",
        profile_id=identity.profile_id,
        principal=identity.principal,
        domain="vm",
        listing_id=listing_id,
        option_id=option_id,
        duration_seconds=duration_seconds,
        seller_url=storefront_url,
        storefront_url=storefront_url,
        publisher_id=str(listing.get("publisher_id") or ""),
        publisher_principals=publisher_principals.model_dump(mode="json"),
        source_registry_url=registry_url,
        source_registry_authority=registry_authority,
    )
    outcome = negotiate_with_seller(
        capture=evidence_store().capture,
        seller_url=storefront_url,
        principal=identity.principal,
        signer=identity.signer,
        listing_id=listing_id,
        resolve_seller_principals=lambda: publisher_principals,
        initial_price=0.0,
        max_price=0.0,
        # An introduction provisions nothing, so it carries no access key.
        provision_terms=make_vm_provision_terms(
            duration_seconds=duration_seconds, ssh_public_key=""
        ),
        settlement_selection=selection,
        policy_params={
            "_selected_settlement_option": selected.model_dump(mode="json")
        },
        max_rounds=max_rounds,
        validate_acceptance=None,
    )
    if outcome.status != "agreed" or outcome.negotiation_id is None:
        run_log.end("exited", reason=outcome.reason)
        _echo({"run_id": run_log.run_id, **outcome.to_dict()})
        return
    if outcome.settlement_plan is None or len(outcome.settlement_plan.obligations) != 1:
        raise RuntimeError("accepted introduction has no exact settlement plan")
    obligation = outcome.settlement_plan.obligations[0].model_dump(mode="json")
    obligation_ref = derive_obligation_ref(outcome.negotiation_id, 0, obligation)
    run_log.event(
        "agreement_accepted",
        negotiation_id=outcome.negotiation_id,
        agreement_ref=outcome.negotiation_id,
        obligation_ref=obligation_ref,
        seller_principals=publisher_principals.model_dump(mode="json"),
        storefront_url=storefront_url,
        accepted_plan=outcome.settlement_plan.model_dump(mode="json"),
    )
    run_log.end(
        "agreed",
        negotiation_id=outcome.negotiation_id,
        agreed_amount=outcome.agreed_amount,
        # The accepted Agreement names the seller a delivered introduction
        # identifies as its counterparty.
        agreement=(
            outcome.agreement.model_dump(mode="json", exclude_none=True)
            if outcome.agreement is not None
            else None
        ),
        agreement_bytes=outcome.agreement_bytes,
        accepted_provision_terms=(
            outcome.accepted_provision_terms.model_dump(mode="json")
            if outcome.accepted_provision_terms is not None
            else None
        ),
        **settlement_acceptance_fields(
            negotiation_id=outcome.negotiation_id,
            selection=outcome.settlement_selection,
            plan=outcome.settlement_plan,
        ),
    )
    _echo({"run_id": run_log.run_id, "obligation_ref": obligation_ref, **outcome.to_dict()})


__all__ = ["IntroductionContext", "request_introduction"]
