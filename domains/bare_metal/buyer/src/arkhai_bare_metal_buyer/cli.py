"""Bare-metal discovery, introduction and physical delivery commands."""

from __future__ import annotations

import base64
import json
import logging
import os
import webbrowser
from collections.abc import Callable, Mapping
from typing import Any

import injected_time
import typer
from arkhai_bare_metal import (
    BARE_METAL_OFFERING_MODE,
    BareMetalProvisionTerms,
)
from core_buyer import (
    BuyerActionHandler,
    ResolvedBuyerIdentity,
    deliver_introduction,
    load_buyer_delivery_sinks,
    report_delivery,
    resolve_buyer_action_policy,
    resolve_fresh_buyer_identity,
    resolve_recovery_buyer_identity,
)
from core_buyer.negotiation_client import negotiate_with_seller
from core_buyer.registry_config import RegistryAuthority, registry_account_certificates
from market_contact_exchange import MECHANISM as CONTACT_MECHANISM
from market_contact_exchange import (
    RecoveredIntroductionRun,
    create_contact_command_group,
)
from core_buyer.deal_helpers import (
    accepted_seller_principal,
    load_deal_context,
    open_run_log,
    settlement_acceptance_fields,
)
from core_buyer.run_log import RunLog
from core_buyer.storefront_calls import STOREFRONT_FAILURES, failure_text
from market_core.schemas import (
    SettlementOption,
    SettlementSelection,
)
from market_deal_lifecycle.configuration import authorities_by_registry
from market_identity import TrustedIdentitySet
from pydantic_core import to_jsonable_python
from registry_client import RegistryClient, publisher_trust, signed_client
from registry_client.query import compile_resource_query
from market_settlement_runtime import derive_obligation_ref

from .config import BareMetalBuyerConfig, load_bare_metal_buyer_config
from .evidence import evidence_store
from .lifecycle import buyer_lifecycle, run_sync
from market_arkhai_payments import PaymentApproval
from market_deal_lifecycle_buyer import (
    RUN_SPELLINGS, WATCHDOG_REJECTED_EXIT_CODE, EndTarget, Probe, WaitClock, WatchdogJournal,
    register_end_command, register_read_command,
    run_monitor, tcp_reachable, wait_until_available, watchdog_interval_option, watchdog_option,
    watchdog_settings, watchdog_threshold_option,
)

from .settlement_composition import (
    BUYER_STAGES, buyer_compute_disclosure, buyer_lifecycle_disclosure,
    buyer_settlement_registry, buyer_terms_policy, validate_authority,
)
from market_settlement_runtime.buyer_terms import (
    BuyerTermsPolicy, UNPROTECTED_TERMS_FLAG, UNPROTECTED_TERMS_HELP, WAIVERS_BY_TERM, option_quote, term_waivers,
    waiver_flags,
)
from market_settlement_runtime.horizon import check_accepted_horizon
from .settlement_stages import purchase_quote, require_quoted_agreement, requested_duration
from .storefront_calls import (
    BareMetalDeliveryCalls,
    BareMetalIntroductionCalls,
    bare_metal_storefront_calls,
)

# The commands build their collaborators through the factories below: a Typer
# command has no constructor to inject through, so these are the seam a test
# replaces.


class AgreementOffQuote(Exception):
    """The seller accepted an Agreement that does not pay this run's quote."""

    def __init__(self, reason: str, negotiation_id: str | None) -> None:
        super().__init__(reason)
        self.negotiation_id = negotiation_id


def fresh_identity() -> ResolvedBuyerIdentity:
    """Resolve the active profile signer for new buyer work."""

    return resolve_fresh_buyer_identity()


def recovery_identity(run_id: str) -> ResolvedBuyerIdentity:
    """Resolve the exact retained signer recorded for one run."""

    return resolve_recovery_buyer_identity(run_id)


def registry_client(
    config: BareMetalBuyerConfig,
    identity: ResolvedBuyerIdentity,
) -> RegistryClient:
    """Create a signed registry client without accepting secrets in domain config."""

    return signed_client(
        config.registry_url,
        timeout=config.timeout_seconds,
        signer=identity.signer,
        role="buyer",
        trusted=config.registry_trust,
        certificates=registry_account_certificates(
            config.registry_url,
            signer=identity.signer,
            registry_authority=RegistryAuthority(
                authority=config.registry_authority, principals=config.registry_trust
            ),
            timeout=config.timeout_seconds,
            api_key=None,
        ),
    )


def payment_approval(
    config: BareMetalBuyerConfig, *, terms_policy: BuyerTermsPolicy | None = None,
) -> PaymentApproval:
    """Approve payments from the configured payer account, and nothing else.

    A purchase passes its run's ``terms_policy`` so approval honours the terms
    the run waived and holds the Agreement to the dispute authorities it accepts;
    without one, approval refuses every term a default buyer does.
    """

    return PaymentApproval(
        config.arkhai_payments, config.payer_account, terms_policy=terms_policy,
        registry_url=config.registry_url,
    )


bare_metal_app = typer.Typer(
    no_args_is_help=True, help="Discover and settle trusted bare-metal listings."
)
settlement_app = typer.Typer(
    no_args_is_help=True,
    help="Mechanism-owned settlement utilities.",
)


def _json(value: Any) -> None:
    if hasattr(value, "to_dict"):
        value = value.to_dict()
    typer.echo(
        json.dumps(
            to_jsonable_python(value),
            ensure_ascii=True,
            sort_keys=True,
        )
    )


def _safe_projection(projection: dict[str, Any]) -> dict[str, Any]:
    safe = dict(projection)
    action = safe.pop("action", None)
    if isinstance(action, dict):
        safe["action_required"] = {
            key: action[key] for key in ("kind", "expires_at_unix") if key in action
        }
    return safe


def _recovered_deal(
    run_id: str,
    config_path: str | None,
) -> tuple[Any, Any, Callable[[], TrustedIdentitySet]]:
    identity = recovery_identity(run_id)
    buyer_config = load_bare_metal_buyer_config(config_path)
    expected_seller_url: list[str] = []

    def refresh(
        listing_id: str,
        publisher_id: str,
        source_registry_url: str,
        source_registry_authority: str,
    ) -> TrustedIdentitySet:
        if (
            source_registry_url != buyer_config.registry_url
            or source_registry_authority != buyer_config.registry_authority
        ):
            raise typer.BadParameter(
                "run-log registry authority does not match bare-metal buyer config"
            )
        with registry_client(buyer_config, identity) as client:
            listing = client.get_listing_sync(listing_id).listing
        principals = publisher_trust(listing)
        if str(listing.publisher_id) != publisher_id or principals is None:
            raise typer.BadParameter(
                "trusted listing publisher no longer matches the accepted deal"
            )
        if expected_seller_url and listing.additional_properties.get("storefront_url") != expected_seller_url[0]:
            raise typer.BadParameter(
                "trusted listing storefront no longer matches the accepted deal"
            )
        return principals

    deal = load_deal_context(
        run_id,
        signer=identity.signer,
        refresh_publisher_principals=refresh,
    )
    expected_seller_url.append(deal.seller_url)
    return (
        deal,
        identity,
        lambda: refresh(
            deal.listing_id,
            deal.publisher_id,
            deal.source_registry_url,
            deal.source_registry_authority,
        ),
    )


def _recovered_delivery(run_id: str, config_path: str | None) -> tuple[Any, BareMetalDeliveryCalls]:
    """The run's deal, and the reads of what its storefront delivered."""

    deal, identity, trust = _recovered_deal(run_id, config_path)
    return deal, BareMetalDeliveryCalls(deal.seller_url, signer=identity.signer, trusted=trust)


@bare_metal_app.command("list")
def list_bare_metal(
    config: str | None = typer.Option(None, "--config"),
    limit: int = typer.Option(50, min=1, max=200),
    resource: str | None = typer.Option(
        None,
        "--resource",
        help=(
            "Filter by hardware and region in the registry's own query vocabulary, "
            "e.g. 'gpu_model=H200 gpu_count>=8'."
        ),
    ),
) -> None:
    """List authenticated bare-metal listings from the configured registry.

    A resource query is compiled against the registry's published filter
    specification and sent with its ETag, so a field the registry does not
    declare is refused before any listing is read, and a specification that
    changed since is refused by the registry rather than silently reinterpreted.
    """

    buyer_config = load_bare_metal_buyer_config(config)
    identity = fresh_identity()
    with registry_client(buyer_config, identity) as client:
        params = bare_metal_listing_params(client, resource, registry_url=buyer_config.registry_url)
        page = client.list_listings_sync(limit=limit, **params)
    _json(
        {
            "listings": [listing.to_dict() for listing in page.items],
            "count": page.count,
            "total": page.total_after_filter,
        }
    )


def bare_metal_listing_params(
    client: Any, resource: str | None, *, registry_url: str
) -> dict[str, Any]:
    """The query parameters one bare-metal listing read sends.

    Always restricted to bare metal; with ``resource``, also the compiled query
    and the ETag of the filter specification it was compiled against.
    """
    filters = {"offering_mode": BARE_METAL_OFFERING_MODE}
    if resource is None:
        return {"filters": filters}
    try:
        compiled = compile_resource_query(
            resource, filter_spec=client.get_filter_spec_sync(), registry_url=registry_url
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--resource") from exc
    return {"filters": {**filters, **compiled.as_params()}, "filter_spec_etag": compiled.etag}


@bare_metal_app.command("show")
def show_bare_metal(
    listing_id: str,
    config: str | None = typer.Option(None, "--config"),
) -> None:
    """Retrieve one authenticated listing without selecting seller-owned facts."""

    buyer_config = load_bare_metal_buyer_config(config)
    identity = fresh_identity()
    with registry_client(buyer_config, identity) as client:
        listing = client.get_listing_sync(listing_id).listing
    _json(listing.to_dict())


def _handle_action(action: dict[str, Any], requested: str | None) -> None:
    policy = resolve_buyer_action_policy(
        requested,
        interactive=os.isatty(0) and os.isatty(1),
    )
    BuyerActionHandler(
        policy,
        open_url=webbrowser.open,
        print_url=typer.echo,
    ).handle(action)


def _read_delivery(read: Callable[[str], dict[str, Any]], negotiation_id: str) -> dict[str, Any]:
    """The answer of ``read``, or the command's exit where the storefront gave none."""

    try:
        return read(negotiation_id)
    except STOREFRONT_FAILURES as exc:
        typer.secho(f"Delivery read failed: {failure_text(exc)}", err=True, fg=typer.colors.RED)
        raise typer.Exit(1) from exc


@bare_metal_app.command("result")
def fulfillment_result(
    run_id: str = typer.Option(...),
    config: str | None = typer.Option(None, "--config"),
) -> None:
    """Retrieve the durable buyer-safe physical result."""

    deal, delivery = _recovered_delivery(run_id, config)
    _json(_read_delivery(delivery.result, deal.negotiation_id))


@bare_metal_app.command("access")
def fulfillment_access(
    run_id: str = typer.Option(...),
    config: str | None = typer.Option(None, "--config"),
) -> None:
    """Retrieve transient buyer-authorized SSH coordinates."""

    deal, delivery = _recovered_delivery(run_id, config)
    _json(_read_delivery(delivery.access, deal.negotiation_id))


def _run_lifecycle(run_id: str, config_path: str | None):
    deal, identity, trust = _recovered_deal(run_id, config_path)
    config = load_bare_metal_buyer_config(config_path)
    if not deal.agreement_bytes:
        raise typer.BadParameter("run has no retained accepted Agreement bytes")
    return deal, buyer_lifecycle(
        agreement_bytes=base64.b64decode(deal.agreement_bytes, validate=True),
        settlement_data=deal.settlement_data, seller_url=deal.seller_url,
        signer=identity.signer, publishers=trust(), config=config,
        approval=payment_approval(config) if config.arkhai_payments else None,
    ), identity


def end_target(run_id: str, config: str | None) -> EndTarget:
    """The run's deal, its lifecycle, and its run log for the ``end`` and read verbs."""
    deal, context, identity = _run_lifecycle(run_id, config)
    log = open_run_log(run_id, signer=identity.signer, profile_id=identity.profile_id)
    return EndTarget(
        negotiation_id=deal.negotiation_id, lifecycle=context,
        record=lambda name, fields: log.event(name, **fields),
    )


def watchdog_journal() -> WatchdogJournal:
    """The buyer's per-deal watchdog record, in its evidence store."""
    return evidence_store().watchdog


def wait_clock() -> WaitClock:
    """The clock ``buy``'s waits run on: its commit, availability and watchdog."""
    return WaitClock()


def watchdog_probe(access: Mapping[str, Any]) -> Probe:
    """Reachability of the host's SSH endpoint, as the storefront disclosed it.

    ``access`` is the deal's access as the storefront's access route served
    it, read once by the caller when the monitor starts: each probe then
    reaches the host alone, so a storefront outage is never read as the host's
    loss. The probe asks only whether the endpoint accepts a connection.
    """
    host, port = access.get("host"), access.get("port")
    if not host or not port:
        raise ValueError("the storefront disclosed no SSH endpoint for the watchdog to probe")
    return lambda: tcp_reachable(str(host), int(port))


# ``end`` is the buyer's canonical verb in every compute domain. ``teardown`` is
# its deprecated alias and keeps the output scripts written against it parse.
register_end_command(
    bare_metal_app, lambda run_id, config: end_target(run_id, config),
    configurable=True, deprecated_alias="teardown",
)
# The deal read is ``delivery``, taking any run spelling and ``--config``; the
# watchdog's status sits beside the lifecycle read.
register_read_command(
    bare_metal_app, lambda run_id, config: end_target(run_id, config), configurable=True,
)


#: The exit status of a purchase that ran out of a wait: its commit's, or, with
#: ``--watchdog``, its deal's availability. VM's ``buy`` exits 4 the same way.
UNAVAILABLE_EXIT_CODE = 4


def _deliver_and_watch(run_id: str, config: str | None, *, timeout: float, poll_interval: float) -> dict[str, Any]:
    """Wait for the run's deal to become available, then run its watchdog.

    Reached only for a deal that opted in. A deal never available within
    ``timeout`` is left unmonitored, with nothing probed and nothing sent.
    """
    target = end_target(run_id, config)
    clock = wait_clock()
    waited = run_sync(lambda: wait_until_available(
        target, timeout=timeout, poll_interval=poll_interval, clock=clock,
    ))
    if waited != "available":
        # An ended deal needs no watchdog; one never available is left unmonitored.
        return {"run_id": run_id, "negotiation_id": target.negotiation_id, "available": False,
                "watchdog": "ended" if waited == "ended" else None}
    try:
        deal, delivery = _recovered_delivery(run_id, config)
        probe = watchdog_probe(_read_delivery(delivery.access, deal.negotiation_id))
    except ValueError as exc:
        typer.echo(f"Watchdog not running: {exc}; the deal is unmonitored.", err=True)
        outcome = None
    else:
        outcome = run_monitor(end_target(run_id, config), probe=probe, clock=clock)
    return {
        "run_id": run_id, "negotiation_id": target.negotiation_id, "available": True,
        "watchdog": outcome.reason if outcome is not None else None,
    }


def _resume_buy(run_id: str, config: str | None, *, timeout: float, poll_interval: float) -> None:
    """Re-enter the watchdog of a committed run's deal that opted in and still runs."""
    try:
        target = end_target(run_id, config)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    state = watchdog_journal().state(target.negotiation_id)
    if state is None:
        _json({"run_id": run_id, "negotiation_id": target.negotiation_id, "watchdog": None})
        return
    if state.stop is not None:
        # The journaled stop is carried to the authority with no availability
        # wait or probe: the storefront may be the party that is down.
        outcome = run_monitor(target, probe=None, clock=wait_clock())
        result = {"run_id": run_id, "negotiation_id": target.negotiation_id,
                  "watchdog": outcome.reason if outcome is not None else None}
        _json(result)
        _exit_on_refused_stop(result)
        return
    result = _deliver_and_watch(run_id, config, timeout=timeout, poll_interval=poll_interval)
    _json(result)
    _exit_on_refused_stop(result)
    if not result["available"] and result["watchdog"] != "ended":
        raise typer.Exit(UNAVAILABLE_EXIT_CODE)


def _exit_on_refused_stop(result: Mapping[str, Any]) -> None:
    # A stop the payment authority refused leaves the deal billing; the command
    # fails as ``end`` does on a stop it did not accept.
    if result["watchdog"] == "rejected":
        raise typer.Exit(WATCHDOG_REJECTED_EXIT_CODE)


class _IntroductionContext:
    """The bare-metal buyer's run recovery and delivery for the introduction commands."""

    def recover(
        self, run_id: str, config: str | None, *, deliver: bool
    ) -> RecoveredIntroductionRun:
        sinks = load_buyer_delivery_sinks(config) if deliver else None
        deal, identity, trust = _recovered_deal(run_id, config)
        # The seller's publishers are resolved as the command's request is sent: a
        # rotation the registry publishes is the set its answer is verified against.
        calls = BareMetalIntroductionCalls(deal.seller_url, signer=identity.signer, trusted=trust)

        def record(name: str, **fields: Any) -> None:
            open_run_log(
                run_id, signer=identity.signer, profile_id=identity.profile_id
            ).event(name, **fields)

        def deliver_copy(projection: Any) -> None:
            """The buyer's own copy, never fatal: the reveal is re-readable."""

            assert sinks is not None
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
            calls=calls,
            record=record,
            deliver=deliver_copy if sinks is not None else None,
        )


settlement_app.add_typer(
    create_contact_command_group(_IntroductionContext),
    name="contact",
)


def _failed_negotiation(run_log: RunLog, what: str, exc: BaseException) -> typer.Exit:
    """End the run of a negotiation that ``exc`` stopped, and give the command's exit."""

    error = failure_text(exc)
    run_log.end("error", error=error)
    typer.secho(f"{what} failed: {error}", err=True, fg=typer.colors.RED)
    return typer.Exit(1)


@bare_metal_app.command("buy")
def buy_bare_metal(
    listing_id: str | None = typer.Argument(None, help="The listing to buy from; omitted when resuming a run."),
    option_id: str | None = typer.Option(None, help="The advertised option to buy; required for a new purchase."),
    ssh_public_key: str | None = typer.Option(
        None, "--ssh-public-key", help="The SSH key the host is provisioned with; required for a new purchase.",
    ),
    from_run: str | None = typer.Option(
        None, *RUN_SPELLINGS,
        help="Resume a committed run: wait for its deal to become available and re-enter the "
        "watchdog it opted into, where the deal still runs.",
    ),
    watchdog: bool = watchdog_option(),
    watchdog_interval: int = watchdog_interval_option(),
    watchdog_threshold: int = watchdog_threshold_option(),
    delivery_timeout_seconds: float = typer.Option(
        600.0, "--delivery-timeout-seconds", min=1.0,
        help="With --watchdog, how long to wait for the deal to become available; the command "
        "then exits 4, leaving the deal unmonitored.",
    ),
    poll_interval: float = typer.Option(5.0, "--poll-interval", min=0.01,
                                        help="Seconds between delivery reads while waiting."),
    duration_seconds: int | None = typer.Option(
        None, min=1,
        help="Lease duration in seconds. A reserved option defaults to the buyer "
        "configuration's default_duration_seconds; a recurring option takes the seller's "
        "finite bound when omitted.",
    ),
    allow_no_delivery_deadline: bool = typer.Option(
        False, WAIVERS_BY_TERM["no_delivery_deadline"].flag,
        help=WAIVERS_BY_TERM["no_delivery_deadline"].help,
    ),
    allow_no_penalty: bool = typer.Option(
        False, WAIVERS_BY_TERM["no_penalty"].flag, help=WAIVERS_BY_TERM["no_penalty"].help,
    ),
    allow_charged_preemption: bool = typer.Option(
        False, WAIVERS_BY_TERM["charged_preemption"].flag,
        help=WAIVERS_BY_TERM["charged_preemption"].help,
    ),
    allow_charged_term_end: bool = typer.Option(
        False, WAIVERS_BY_TERM["charged_term_end"].flag,
        help=WAIVERS_BY_TERM["charged_term_end"].help,
    ),
    allow_unprotected_terms: bool = typer.Option(
        False, UNPROTECTED_TERMS_FLAG, help=UNPROTECTED_TERMS_HELP,
    ),
    payment_timeout_seconds: float = typer.Option(300.0, min=1.0, max=3600.0),
    config: str | None = typer.Option(None, "--config"),
) -> None:
    """Approve one exact Arkhai option and provision after its receipt verifies.

    With ``--watchdog`` the command stays in the foreground: it waits for the
    deal to become available, then probes whether the host's disclosed SSH
    endpoint accepts connections and sends the ordinary rate stop after
    ``--watchdog-threshold`` consecutive failed probes. Only while it runs, if
    that endpoint stops accepting connections, the loss is detected within at
    most interval x threshold + probe timeout; the authority's acknowledgement
    and any priced notice come after that, and billing continues until the stop
    lands. ``--from <run>``
    resumes that wait and watchdog after a restart.
    """
    waivers = term_waivers(
        no_delivery_deadline=allow_no_delivery_deadline, no_penalty=allow_no_penalty,
        charged_preemption=allow_charged_preemption, charged_term_end=allow_charged_term_end,
        unprotected_terms=allow_unprotected_terms,
    )
    if from_run is not None:
        if (listing_id is not None or option_id is not None or ssh_public_key is not None
                or duration_seconds is not None or waivers or watchdog):
            raise typer.BadParameter(
                "a resume names its run, not a purchase: it re-enters the watchdog its deal "
                "opted into, with the interval and threshold that deal persisted"
            )
        _resume_buy(from_run, config, timeout=delivery_timeout_seconds, poll_interval=poll_interval)
        return
    if listing_id is None or option_id is None or ssh_public_key is None:
        raise typer.BadParameter("a new purchase names its listing, --option-id and --ssh-public-key")
    monitor = watchdog_settings(watchdog, watchdog_interval, watchdog_threshold)
    buyer_config = load_bare_metal_buyer_config(config)
    if buyer_config.payer_account is None:
        raise typer.BadParameter("bare-metal buyer config requires payer_account")
    if buyer_config.arkhai_payments is None or not buyer_config.arkhai_payments.enabled:
        raise typer.BadParameter(
            "bare-metal buyer config requires enabled arkhai_payments"
        )
    identity = fresh_identity()
    with registry_client(buyer_config, identity) as client:
        recommendations = []
        if buyer_config.disputes.use_registry_dispute_authorities:
            try:
                descriptor = client.read_descriptor_sync()
                recommendations = descriptor.recommended_dispute_authorities or []
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "registry descriptor unavailable (%s)", type(exc).__name__
                )
        buyer_config = buyer_config.model_copy(update={
            "dispute_authorities_by_registry": authorities_by_registry(
                buyer_config.disputes,
                {buyer_config.registry_url: recommendations},
                role="buyer",
                report=logging.getLogger(__name__).warning,
            ),
        })
        listing = client.get_listing_sync(listing_id).listing
    seller_principals = publisher_trust(listing)
    published = listing.additional_properties
    seller_url = published.get("storefront_url")
    if not seller_url or seller_principals is None:
        raise typer.BadParameter("listing has no trusted storefront identity")
    options = [
        SettlementOption.model_validate(item) for item in published.get("settlement_options", ())
    ]
    matches = [option for option in options if option.option_id == option_id]
    if len(matches) != 1:
        raise typer.BadParameter("option_id must identify one advertised option")
    selected = matches[0]
    try:
        stage = BUYER_STAGES[selected.settlement_schema]
        stage.validate_option(selected)
        validate_authority(selected, buyer_config, waivers=waivers)
    except (KeyError, ValueError) as exc:
        raise typer.BadParameter(
            f"buy requires a supported priced settlement option: {exc}"
        ) from exc
    try:
        registry = buyer_settlement_registry()
        duration_seconds, default_duration = requested_duration(
            selected, duration_seconds, registry=registry,
            default_duration_seconds=buyer_config.default_duration_seconds,
        )
        quote = option_quote(selected, duration_seconds, registry=registry)
        amount = purchase_quote(selected, duration_seconds, registry=registry)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    bounds = {
        "max_duration_seconds": published.get("max_duration_seconds"),
        "available_until_utc": published.get("available_until_utc"),
    }
    typer.echo(f"Selected option {selected.option_id}: price, horizon and lifecycle terms", err=True)
    for name, value in buyer_compute_disclosure(
        selected, listing=bounds, duration_seconds=duration_seconds,
        default_duration=default_duration,
    ) + buyer_lifecycle_disclosure(selected, waivers=waivers):
        typer.echo(f"  {name}: {value}", err=True)
    approval = payment_approval(buyer_config, terms_policy=buyer_terms_policy(buyer_config, waivers=waivers))

    def validate_acceptance(accepted: Any) -> None:
        try:
            if accepted.agreement is None or accepted.agreement.settlement != selected:
                raise ValueError("seller Agreement changed the selected option")
            require_quoted_agreement(
                accepted, amount=amount, duration_seconds=duration_seconds, quote=quote, registry=registry,
            )
            # The seller's resolver guards only the seller's own mistakes; the
            # buyer holds the signed horizon to what it asked and was offered.
            check_accepted_horizon(
                start_utc=accepted.agreement.start_utc,
                duration_seconds=accepted.agreement.duration_seconds,
                requested_duration_seconds=duration_seconds, **bounds,
            )
        except ValueError as exc:
            raise AgreementOffQuote(str(exc), accepted.negotiation_id) from exc
        stage.validate_acceptance(accepted, approval)
    run_log = RunLog.start(
        profile_id=identity.profile_id,
        principal=identity.principal,
        domain="bare_metal",
        listing_id=listing_id,
        option_id=option_id,
        duration_seconds=duration_seconds,
        default_duration=default_duration,
        compute_term_waivers=list(waiver_flags(waivers)),
        seller_url=seller_url,
        storefront_url=seller_url,
        publisher_id=str(listing.publisher_id),
        publisher_principals=seller_principals.model_dump(mode="json"),
        source_registry_url=buyer_config.registry_url,
        source_registry_authority=buyer_config.registry_authority,
    )
    selection = SettlementSelection(
        option_id=selected.option_id,
        settlement={
            "schema": selected.settlement_schema,
            "payer_account": buyer_config.payer_account,
        },
    )
    try:
        outcome = negotiate_with_seller(
            seller_url=seller_url,
            principal=identity.principal,
            storefront_calls=bare_metal_storefront_calls(
                identity.signer, capture=evidence_store().capture
            ),
            listing_id=listing_id,
            resolve_seller_principals=lambda: seller_principals,
            # The quote is one total or one period; neither scales by lease hours.
            initial_price=amount,
            max_price=amount,
            unit_count=1,
            provision_terms=BareMetalProvisionTerms(
                payload={
                    **({"duration_seconds": duration_seconds} if duration_seconds is not None else {}),
                    "access_method": "ssh",
                    "ssh_public_key": ssh_public_key,
                },
            ),
            decode_provision_terms=BareMetalProvisionTerms.model_validate,
            settlement_selection=selection,
            # The opening policy reads from the selected option whether it bargains
            # an amount; without it the opening carries none, and the amount this
            # buyer derived from the option's rate never enters the negotiation.
            policy_params={"_selected_settlement_option": selected.model_dump(mode="json")},
            max_rounds=buyer_config.default_max_rounds,
            validate_acceptance=validate_acceptance,
        )
        if outcome.status != "agreed" or outcome.negotiation_id is None:
            run_log.end("exited", reason=outcome.reason)
            _json({"run_id": run_log.run_id, **outcome.to_dict()})
            return
        validate_acceptance(outcome)
    except AgreementOffQuote as refused:
        # Refused inside the negotiation or after it: nothing is approved, and the
        # run ends here rather than staying open with no outcome.
        reason = f"agreement_off_quote: {refused}"
        run_log.end("exited", reason=reason, negotiation_id=refused.negotiation_id)
        _json({"run_id": run_log.run_id, "status": "exited", "reason": reason,
               "negotiation_id": refused.negotiation_id})
        raise typer.Exit(code=1) from None
    except STOREFRONT_FAILURES as exc:
        raise _failed_negotiation(run_log, "Buy", exc) from exc
    run_log.event(
        "negotiation_completed",
        status="agreed",
        negotiation_id=outcome.negotiation_id,
        agreement_ref=outcome.negotiation_id,
        settlement_data=outcome.settlement_data,
        agreement_bytes=outcome.agreement_bytes,
        **settlement_acceptance_fields(
            negotiation_id=outcome.negotiation_id,
            selection=outcome.settlement_selection,
            plan=outcome.settlement_plan,
        ),
    )
    typer.echo("Accepted Agreement: price, horizon and lifecycle terms before approval", err=True)
    for name, value in buyer_compute_disclosure(
        outcome.agreement.settlement, agreement=outcome.agreement,
    ) + buyer_lifecycle_disclosure(outcome.agreement.settlement, waivers=waivers):
        typer.echo(f"  {name}: {value}", err=True)
    if monitor is not None:
        # Persisted before approval and commit, so a restart's resume finds it;
        # it records only that the buyer asked for a monitor.
        watchdog_journal().opt_in(outcome.negotiation_id, monitor)
        run_log.event("watchdog_opted_in", negotiation_id=outcome.negotiation_id, **monitor.to_json())
    try:
        transaction, fulfillment = stage.settle(
            outcome=outcome,
            approval=approval,
            seller_url=seller_url,
            signer=identity.signer,
            publishers=seller_principals,
            config=buyer_config,
            timeout=payment_timeout_seconds,
            run_log=run_log,
            clock=wait_clock(),
        )
    except TimeoutError as exc:
        # A wait that runs out, the approval's poll or the commit's, ends the
        # run ``timeout``. A payment approved by then stays held at the
        # authority, where the buyer's ``end`` stops it.
        run_log.end("timeout", negotiation_id=outcome.negotiation_id, reason=str(exc))
        _json({"run_id": run_log.run_id, "status": "timeout", "reason": str(exc),
               "negotiation_id": outcome.negotiation_id})
        raise typer.Exit(code=UNAVAILABLE_EXIT_CODE) from None
    run_log.end(
        "agreed",
        negotiation_id=outcome.negotiation_id,
        agreed_amount=outcome.agreed_amount,
        transaction_id=transaction,
        fulfillment=fulfillment,
        agreement_bytes=outcome.agreement_bytes,
        settlement_data=outcome.settlement_data,
        accepted_provision_terms=outcome.to_dict().get("accepted_provision_terms"),
        **settlement_acceptance_fields(
            negotiation_id=outcome.negotiation_id,
            selection=outcome.settlement_selection,
            plan=outcome.settlement_plan,
        ),
    )
    _json(
        {
            "run_id": run_log.run_id,
            "transaction_id": transaction,
            "fulfillment": fulfillment,
        }
    )
    if monitor is None:
        return
    # ``buy`` returns at commit; the watchdog runs only from availability.
    watched = _deliver_and_watch(
        run_log.run_id, config, timeout=delivery_timeout_seconds, poll_interval=poll_interval,
    )
    _json(watched)
    _exit_on_refused_stop(watched)
    if not watched["available"] and watched["watchdog"] != "ended":
        raise typer.Exit(UNAVAILABLE_EXIT_CODE)


@bare_metal_app.command("request-introduction")
def request_introduction(
    listing_id: str,
    option_id: str = typer.Option(...),
    duration_seconds: int = typer.Option(3600, min=1),
    expiration_seconds: int = typer.Option(3600, min=60),
    config: str | None = typer.Option(None, "--config"),
) -> None:
    """Negotiate one exact introduction option: no payment, no provisioning."""

    buyer_config = load_bare_metal_buyer_config(config)
    identity = fresh_identity()
    with registry_client(buyer_config, identity) as client:
        listing = client.get_listing_sync(listing_id).listing
    publisher_principals = publisher_trust(listing)
    published = listing.additional_properties
    seller_url = published.get("storefront_url")
    if not seller_url or publisher_principals is None:
        raise typer.BadParameter("listing has no trusted storefront identity")
    options = [
        SettlementOption.model_validate(item) for item in published.get("settlement_options", ())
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
        profile_id=identity.profile_id,
        principal=identity.principal,
        domain="bare_metal",
        listing_id=listing_id,
        option_id=option_id,
        duration_seconds=duration_seconds,
        seller_url=seller_url,
        storefront_url=seller_url,
        publisher_id=str(listing.publisher_id),
        publisher_principals=publisher_principals.model_dump(mode="json"),
        source_registry_url=buyer_config.registry_url,
        source_registry_authority=buyer_config.registry_authority,
    )
    try:
        outcome = negotiate_with_seller(
            seller_url=seller_url,
            principal=identity.principal,
            storefront_calls=bare_metal_storefront_calls(
                identity.signer, capture=evidence_store().capture
            ),
            listing_id=listing_id,
            resolve_seller_principals=lambda: publisher_principals,
            initial_price=0.0,
            max_price=0.0,
            unit_count=duration_seconds / 3600,
            provision_terms=BareMetalProvisionTerms(
                payload={
                    "duration_seconds": duration_seconds,
                    "access_method": "none",
                },
            ),
            decode_provision_terms=BareMetalProvisionTerms.model_validate,
            settlement_selection=selection,
            # The seller's accept reply is checked against the option the listing
            # advertised; without it the buyer has nothing to hold the plan to.
            policy_params={"_selected_settlement_option": selected.model_dump(mode="json")},
            max_rounds=buyer_config.default_max_rounds,
        )
    except STOREFRONT_FAILURES as exc:
        raise _failed_negotiation(run_log, "Introduction request", exc) from exc
    if outcome.status != "agreed" or outcome.negotiation_id is None:
        run_log.end("exited", reason=outcome.reason)
        _json({"run_id": run_log.run_id, **outcome.to_dict()})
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
        storefront_url=seller_url,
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
        accepted_provision_terms=outcome.to_dict().get("accepted_provision_terms"),
        **settlement_acceptance_fields(
            negotiation_id=outcome.negotiation_id,
            selection=outcome.settlement_selection,
            plan=outcome.settlement_plan,
        ),
    )
    _json(
        {
            "run_id": run_log.run_id,
            "obligation_ref": obligation_ref,
            **outcome.to_dict(),
        }
    )


# Bare metal's settlement utilities sit under its own command, beside
# ``request-introduction``, so it registers no root ``settlement`` group: the
# core application refuses a root command two installed domains register.
bare_metal_app.add_typer(settlement_app, name="settlement")


def register_commands(app: object) -> None:
    """Register the bare-metal group on the core market application."""

    add_typer = getattr(app, "add_typer")
    add_typer(bare_metal_app, name="bare-metal")
