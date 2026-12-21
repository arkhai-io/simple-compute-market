"""Storefront admin CLI — `market-storefront` console script.

Provider-side commands for managing a running storefront. Buyer
operations live in arkhai-vms-buyer (`market` console script). The two
ship as separate wheels; install both if you both buy and sell.

Subcommands:
    serve        Run the storefront HTTP server in-process.
    publish      Post listings from the agent DB. Mirror of
                 `market buy` on the buyer side.
    escrow       Seller-side escrow lifecycle (claim, refund, show).
    settlement    Inspect readiness and administer installed mechanisms.
    pool-override
                 Set, show, list, or delete the storefront's own terms and
                 listing shapes for one site's pool.
    check-payments
                 Read one account's balance from the payments service with the
                 storefront's own configuration, credential and trust.
    check-mediation
                 Read a dispute authority's respondent listing with the
                 storefront's own dispute credential and trust.
    check        Check the storefront's readiness from its configuration,
                 writing nothing, and print every check's result.
    network      Join the operator's ZeroTier network and list peers.
    config       Inspect or edit the user config.toml.
"""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import httpx
import typer
from core_storefront.connection.checks import (
    CONFIGURATION,
    INPUT_NOT_GIVEN,
    NOT_APPLICABLE,
    NOT_READY,
    CheckName,
    CheckOperation,
    CheckResult,
    access_result,
    combined_result,
    run_storefront_checks,
)
from core_storefront.connection.endpoint import endpoint_check
from core_storefront.connection.registry_write import (
    check_registry_write,
    seller_registry_clients,
)
from market_arkhai_mediation.access_check import check_configured_mediation_access
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments import ArkhaiPaymentsConfig, check_configured_payments_access
from market_arkhai_payments.models import AccountId
from market_deal_lifecycle.configuration import DisputeCredential, dispute_config
from pydantic import ValidationError
from storefront_client import StorefrontClientError, SyncStorefrontClient
from storefront_client.models import HealthResponse

from .cli_administrator import administrator_app, status
from .cli_common import resolve_storefront_url
from .cli_logs import logs_app
from .cli_publish import register as register_publish_command
from .groups.config import config_app
from .groups.deals import deals_app
from .groups.escrow import escrow_app
from .groups.network import network_app
from .groups.pool_overrides import pool_override_app
from .groups.settlement import settlement_app, settlement_readiness

app = typer.Typer(no_args_is_help=True)


def version_callback(value: bool) -> None:
    if value:
        try:
            __version__ = version("arkhai-vms-storefront")
        except PackageNotFoundError:
            __version__ = "unknown (not installed)"
        typer.echo(f"market-storefront version {__version__}")
        raise typer.Exit()


def _config_path_callback(value: str | None) -> str | None:
    """Override the TOML loader path before any subcommand body runs."""
    if value:
        from market_config.config_loader import set_user_config_path

        set_user_config_path(Path(value))
    return value


@app.callback()
def main(
    version_flag: bool = typer.Option(
        None,
        "--version",
        "-v",
        callback=version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
    config_file: str | None = typer.Option(
        None,
        "--config",
        callback=_config_path_callback,
        is_eager=True,
        help="Path to an explicit storefront.toml. Defaults to "
        "$XDG_CONFIG_HOME/arkhai/storefront.toml.",
    ),
) -> None:
    """market-storefront — provider-side admin CLI."""
    pass


# ---------------------------------------------------------------------------
# serve — run the storefront HTTP server in-process
# ---------------------------------------------------------------------------


@app.command("serve")
def serve_cmd(
    host: str = typer.Option(
        "0.0.0.0",
        "--host",
        help="Bind interface (default 0.0.0.0).",
    ),
    port: int | None = typer.Option(
        None,
        "--port",
        help="Override seller.port from config.toml.",
    ),
) -> None:
    """Run the storefront HTTP server (uvicorn, foreground).

    Listings advertise an optional max_duration_seconds ceiling
    (per-row CSV / [seller.pricing] default); buyers supply the actual
    duration at negotiation init.
    """
    from market_storefront.server import run_serve

    run_serve(host=host, port=port)


# ---------------------------------------------------------------------------
# check-payments — prove the storefront's payments access from its own process
# ---------------------------------------------------------------------------


def payments_section() -> Any:
    """The storefront's ``[Settlement.arkhai_payments]`` section, read from the
    configuration ``serve`` reads, or ``None`` when it configures none.

    A configuration that cannot be read raises ``ValueError``.
    """
    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from market_storefront.utils.config import settlement_config_mapping

    return settlement_config_mapping().get("arkhai_payments")


def payments_transport() -> httpx.BaseTransport | None:
    """The transport the check reaches the payments service through; ``None``
    gives the payments client its own."""
    return None


@app.command("check-payments")
def check_payments_cmd(
    account: str = typer.Option(
        ...,
        "--account",
        help="The payments account whose balance is read, normally the seller's "
        "payee account: the service answers only for the credential's own account.",
    ),
) -> None:
    """Read one account's balance with the storefront's payments configuration.

    Prints one JSON outcome, which never carries the credential, and exits 1
    naming the failing step: configuration, credential, transport, or the
    service's refusal. Starts no server, opens no database, and contacts
    nothing but the payments service.
    """
    try:
        outcome = check_configured_payments_access(
            payments_section, account, transport=payments_transport()
        )
    except ValueError as exc:
        raise typer.BadParameter("not a payments account id", param_hint="--account") from exc
    typer.echo(outcome.json_line())
    if not outcome.ok:
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# check-mediation — prove the storefront's dispute authority access from its
# own process
# ---------------------------------------------------------------------------


def dispute_credentials() -> list[DisputeCredential]:
    """The storefront's ``[[DisputeCredential]]`` entries, read from the
    configuration ``serve`` reads, its secret overlay included.

    A configuration that cannot be read raises ``ValueError``.
    """
    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from market_storefront.utils.config import settings

    return list(dispute_config(settings.as_dict(), role="seller").credentials)


def mediation_transport() -> httpx.AsyncBaseTransport | None:
    """The transport the check reaches the authority through; ``None`` gives
    the mediation client its own."""
    return None


@app.command("check-mediation")
def check_mediation_cmd(
    origin: str = typer.Option(
        ...,
        "--origin",
        help="The dispute authority's origin, as the storefront's dispute "
        "credential for it names it.",
    ),
) -> None:
    """Read the authority's respondent listing with the storefront's credential.

    Prints one JSON outcome, which never carries the credential, and exits 1
    naming the failing step: configuration, credential, transport, or the
    authority's refusal. The read changes nothing at the authority, and its
    answer is not judged: any listing is access. Starts no server, opens no
    database, and contacts nothing but the authority.
    """
    try:
        outcome = check_configured_mediation_access(
            dispute_credentials, origin, transport=mediation_transport()
        )
    except ValueError as exc:
        raise typer.BadParameter("not an authority origin", param_hint="--origin") from exc
    typer.echo(outcome.json_line())
    if not outcome.ok:
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# check — the storefront's readiness, checked without writing
# ---------------------------------------------------------------------------


def registry_transport() -> httpx.BaseTransport | None:
    """The transport ``check`` reaches each registry through; ``None`` gives
    the registry client its own."""
    return None


def storefront_transport() -> httpx.BaseTransport | None:
    """The transport ``check`` reaches the storefront's endpoint through;
    ``None`` gives the storefront client its own."""
    return None


def _takes_payments() -> bool:
    """Whether ``[Settlement.arkhai_payments]`` is configured and enabled. A
    section that cannot be read or does not validate is taken as configured,
    so the Payments check runs and reports it."""
    try:
        section = payments_section()
    except ValueError:
        return True
    if section is None:
        return False
    try:
        return ArkhaiPaymentsConfig.model_validate(section).enabled
    except ValidationError:
        return True


def _payments_check(account: str | None) -> CheckOperation:
    def run() -> CheckResult:
        if account is None:
            return CheckResult.not_run(
                "payments", INPUT_NOT_GIVEN,
                "pass --account, the payee account the storefront's Arkhai payments "
                "options name",
            )
        return access_result(
            "payments",
            check_configured_payments_access(
                payments_section, account, transport=payments_transport()
            ),
        )

    return run


def _mediation_check() -> CheckResult:
    """The Mediation access check at each origin an ``arkhai.mediation.v1``
    dispute credential names."""
    try:
        credentials = dispute_credentials()
    except ValueError:
        return CheckResult.failed(
            "mediation", CONFIGURATION,
            "the storefront's [[DisputeCredential]] entries cannot be read: correct them",
        )
    origins = list(
        dict.fromkeys(
            credential.origin
            for credential in credentials
            if credential.interface == MEDIATION_INTERFACE
        )
    )
    if not origins:
        return CheckResult.failed(
            "mediation", CONFIGURATION,
            f"no {MEDIATION_INTERFACE} [[DisputeCredential]] is configured: configure the "
            "credential of the storefront's dispute authority",
        )
    return combined_result(
        "mediation",
        [
            access_result(
                "mediation",
                check_configured_mediation_access(
                    lambda: credentials, origin, transport=mediation_transport()
                ),
            )
            for origin in origins
        ],
    )


def _settlement_check() -> CheckResult:
    """The settlement preflight ``settlement status`` runs: every enabled
    mechanism ready."""
    try:
        _config, statuses = settlement_readiness()
    except ValueError:
        # A settlement section that does not resolve, such as an enabled
        # mechanism missing from its priority; its text may quote a value.
        return CheckResult.failed(
            "settlement", CONFIGURATION,
            "the storefront's [Settlement] configuration does not resolve: run "
            "`market-storefront settlement status` to see why",
        )
    enabled = [status for status in statuses if status.enabled]
    if not enabled:
        return CheckResult.not_run("settlement", NOT_APPLICABLE)
    unready = [status for status in enabled if not status.ready]
    if unready:
        named = "; ".join(
            f"{status.mechanism} ({', '.join(blocker.code for blocker in status.blockers) or 'unready'})"
            for status in unready
        )
        return CheckResult.failed(
            "settlement", NOT_READY,
            f"not ready: {named}: run `market-storefront settlement status` for each blocker",
        )
    return CheckResult.ok("settlement")


def _registry_write_check() -> CheckResult:
    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from market_storefront.utils.config import (
        get_registry_authorities,
        resolve_marketplace_signer,
        settings,
    )

    try:
        keys = {str(url): str(key) for url, key in dict(settings.get("registry.auth") or {}).items()}
        authorities = get_registry_authorities()
        signer = resolve_marketplace_signer() if any(keys.values()) else None
    except (KeyError, TypeError, ValueError, OSError):
        # The credential loader refuses a missing or unreadable file as a
        # ValueError; an OSError from any other read is configuration too. No
        # refusal's text is reported, which may quote a value.
        return CheckResult.failed(
            "registry_write", CONFIGURATION,
            "correct [registry] and [Identity] in the storefront's configuration, "
            "and make the credential file it names readable here",
        )
    if signer is None:
        return CheckResult.not_run("registry_write", NOT_APPLICABLE)
    return check_registry_write(
        keys,
        authorities,
        client=seller_registry_clients(signer, transport=registry_transport()),
    )


def _endpoint_check(url: str) -> CheckOperation:
    def read_health() -> HealthResponse:
        with SyncStorefrontClient(url, transport=storefront_transport()) as client:
            return client.get_health()

    return endpoint_check(url, read_health, errors=(StorefrontClientError,))


def check_operations(*, account: str | None, storefront_url: str | None) -> dict[CheckName, CheckOperation]:
    """The checks this storefront's ``check`` supplies."""
    return {
        "payments": _payments_check(account),
        "mediation": _mediation_check,
        "settlement": _settlement_check,
        "registry_write": _registry_write_check,
        "endpoint": _endpoint_check(resolve_storefront_url(storefront_url, default_port=8001)),
    }


@app.command("check")
def check_cmd(
    account: str | None = typer.Option(
        None,
        "--account",
        help="The seller's payee account, whose balance the Payments check reads: "
        "the service answers only for the credential's own account.",
    ),
    storefront_url: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Storefront base URL whose endpoint is checked (default: base_url "
        "from storefront.toml).",
    ),
) -> None:
    """Check the storefront's readiness from its configuration, writing nothing.

    Runs the Payments and Mediation access checks, the settlement preflight,
    the registry write-key check of each [registry.auth] key and the endpoint's
    reachability, and prints one JSON document with every check and no secret:
    a check this command does not run, or that does not apply, is not_run. The
    Payments and Mediation checks do not apply to a storefront connected for
    introductions, or unconnected and taking no Arkhai payments; a paid
    connection taking none fails them as configuration. The payout check applies
    only to a paid connection. Exits 1 on any failed check, having printed every
    one. Nothing is written: no file, listing or storefront state, and at a
    registry only the replay record its admission keeps of the signed check.
    """
    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from market_storefront.utils.config import storefront_connection

    if account is not None:
        try:
            AccountId.model_validate(account)
        except ValidationError as exc:
            raise typer.BadParameter("not a payments account id", param_hint="--account") from exc
    try:
        connection = storefront_connection()
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    run = run_storefront_checks(
        check_operations(account=account, storefront_url=storefront_url),
        installed=connection.installed,
        takes_payments=_takes_payments(),
    )
    typer.echo(json.dumps(run.document(), indent=2))
    if run.failed:
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# Group registrations
# ---------------------------------------------------------------------------

app.add_typer(
    logs_app,
    name="logs",
    help="Inspect storefront stage events from the local SQLite log.",
)
app.add_typer(
    network_app,
    name="network",
    help="Join the operator's ZeroTier network and list peers.",
)
app.add_typer(
    config_app,
    name="config",
    help="Inspect or edit user config (path/show/get/set/init-user/migrate).",
)
app.add_typer(
    escrow_app, name="escrow", help="Seller-side escrow lifecycle (claim, refund)."
)
app.add_typer(
    settlement_app,
    name="settlement",
    help="Inspect readiness and administer installed settlement mechanisms.",
)
app.add_typer(
    pool_override_app,
    name="pool-override",
    help="Set, show, list, or delete the storefront's own terms for one site's pool.",
)
app.add_typer(deals_app, name="deals", help="Submit seller notice under the accepted Agreement.")
app.add_typer(
    administrator_app,
    name="administrator",
    help="Create an operator's administrator key.",
)
app.command("status")(status)
register_publish_command(app)


if __name__ == "__main__":
    app()
