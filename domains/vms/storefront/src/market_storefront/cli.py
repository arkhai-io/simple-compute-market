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
                 Check a dispute authority's access with the storefront's own
                 credential and trust, and the rule system its options name.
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
    PAID_CHECKS,
    CheckName,
    CheckOperation,
    CheckResult,
    CheckRun,
    access_result,
    combined_result,
    not_applicable_checks,
    run_storefront_checks,
    settlement_result,
)
from core_storefront.connection.endpoint import endpoint_check
from core_storefront.connection.inputs import (
    ConnectionInputError,
    check_connection_inputs,
    check_layer_files,
    configured_path_settings,
)
from core_storefront.connection.registry_write import (
    check_registry_write,
    seller_registry_clients,
)
from core_storefront.connection_config import StorefrontConnectionConfigError
from market_arkhai_mediation.access_check import (
    check_configured_mediation_access,
    check_each_mediation_access,
)
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments import ArkhaiPaymentsConfig, check_configured_payments_access
from market_arkhai_payments.models import AccountId
from market_config.explicit_layers import StorefrontLayerError, StorefrontLayers
from market_deal_lifecycle.configuration import (
    DisputeConfig,
    DisputeCredential,
    DisputeEntry,
    dispute_config,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_storefront_kit.dispute_configuration import offered_entry
from pydantic import ValidationError
from storefront_client import StorefrontClientError, SyncStorefrontClient

from .cli_administrator import administrator_app, status
from .cli_logs import logs_app
from .cli_publish import register as register_publish_command
from .groups.config import config_app
from .groups.deals import deals_app
from .groups.escrow import escrow_app
from .groups.network import network_app
from .groups.pool_overrides import pool_override_app
from .groups.settlement import settlement_app, settlement_readiness
from .settings_source import named_layers, settings_source
from .utils.zerotier import ZEROTIER_IP_TOKEN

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


def payments_section(source: Any = None) -> Any:
    """The storefront's ``[Settlement.arkhai_payments]`` section, read from
    ``source``, else from the configuration ``serve`` reads, or ``None`` when it
    configures none.

    A configuration that cannot be read raises ``ValueError``.
    """
    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from market_storefront.utils.config import settlement_config_mapping

    return settlement_config_mapping(source).get("arkhai_payments")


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
# check-mediation — prove the storefront's dispute authority access, and the rule
# system its options name there, from its own process
# ---------------------------------------------------------------------------


def dispute_preferences() -> DisputeConfig:
    """The storefront's dispute preferences and credentials, read from the
    configuration ``serve`` reads, its secret overlay included.
    """
    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from market_storefront.utils.config import settings

    return dispute_config(settings.as_dict(), role="seller")


def dispute_credentials() -> list[DisputeCredential]:
    """The storefront's ``[[DisputeCredential]]`` entries."""
    return list(dispute_preferences().credentials)


def registry_client() -> Any:
    """The client publication reads the storefront's registries through, signed as
    the storefront. A configuration it cannot be built from raises ``ValueError``."""
    # Imported only where a registry is read: publication's module loads the
    # storefront's listing code.
    from market_storefront.services.publication_service import build_registry_client
    # Imported when the command runs, as `dispute_preferences` imports the settings.
    from market_storefront.utils.config import resolve_marketplace_signer

    return build_registry_client(resolve_marketplace_signer())


async def offered_dispute_entry(authority: DisputeAuthority) -> DisputeEntry | None:
    """The entry the storefront's options under ``authority`` take."""
    return await offered_entry(dispute_preferences(), authority, registry_client)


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
    """Check the storefront's access to a dispute authority, and which of its rule
    systems a case under the storefront's options takes.

    Prints one JSON outcome, which never carries a credential, and exits 1
    naming the failing step: configuration, credential, transport, the
    authority's refusal, registry, or rule_system. Reads the authority's
    respondent listing with the storefront's own credential, where any listing
    is access, then its public description. The rule system is the one the
    storefront's [[Dispute]] entry names or, without an entry of its own, the
    one its registries recommend, which it reads as the storefront does at
    startup. Fails at rule_system where the authority does not hold the name.
    Starts no server, opens no database, changes nothing, and contacts nothing
    but the authority and, where no entry of its own settles it, the registries.
    """
    try:
        outcome = check_configured_mediation_access(
            dispute_credentials, offered_dispute_entry, origin,
            transport=mediation_transport(),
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


def _takes_payments(source: Any) -> bool:
    """Whether ``[Settlement.arkhai_payments]`` is configured and enabled. A
    section that cannot be read or does not validate is taken as configured,
    so the Payments check runs and reports it."""
    try:
        section = payments_section(source)
    except ValueError:
        return True
    if section is None:
        return False
    try:
        return ArkhaiPaymentsConfig.model_validate(section).enabled
    except ValidationError:
        return True


def _payments_check(source: Any, account: str | None) -> CheckOperation:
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
                lambda: payments_section(source), account, transport=payments_transport()
            ),
        )

    return run


def _mediation_check(source: Any) -> CheckOperation:
    """The Mediation access check of each ``arkhai.mediation.v1`` dispute
    credential."""

    def run() -> CheckResult:
        try:
            credentials = dispute_config(source.as_dict(), role="seller").credentials
        except ValueError:
            return CheckResult.failed(
                "mediation", CONFIGURATION,
                "the storefront's [[DisputeCredential]] entries cannot be read: correct them",
            )
        outcomes = check_each_mediation_access(credentials, transport=mediation_transport())
        if not outcomes:
            return CheckResult.failed(
                "mediation", CONFIGURATION,
                f"no {MEDIATION_INTERFACE} [[DisputeCredential]] is configured: configure the "
                "credential of the storefront's dispute authority",
            )
        return combined_result(
            "mediation", [access_result("mediation", outcome) for outcome in outcomes]
        )

    return run


def _settlement_check(source: Any) -> CheckOperation:
    """The settlement preflight ``settlement status`` runs: every enabled
    mechanism ready.

    It reads no database, as ``settlement status`` reads none: whether the
    database is migrated and the custody keyset covers its stored contacts is
    checked where the storefront starts."""

    def run() -> CheckResult:
        try:
            _config, statuses = settlement_readiness(source)
        except ValueError:
            # A settlement section that does not resolve, such as an enabled
            # mechanism missing from its priority; its text may quote a value.
            return CheckResult.failed(
                "settlement", CONFIGURATION,
                "the storefront's [Settlement] configuration does not resolve: run "
                "`market-storefront settlement status` to see why",
            )
        return settlement_result(statuses, inspect="market-storefront settlement status")

    return run


def _registry_write_check(source: Any) -> CheckOperation:
    def run() -> CheckResult:
        # Imported when the check runs: the module loads settings when first
        # imported, which ``check`` does inside ``named_layers``.
        from market_storefront.utils.config import (
            get_registry_authorities,
            resolve_marketplace_signer,
        )

        try:
            keys = {
                str(url): str(key)
                for url, key in dict(source.get("registry.auth") or {}).items()
            }
            authorities = get_registry_authorities(source)
            signer = resolve_marketplace_signer(source) if any(keys.values()) else None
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

    return run


def _endpoint_check(url: str, *, named_by: str) -> CheckOperation:
    def read_health() -> Any:
        with SyncStorefrontClient(url, transport=storefront_transport()) as client:
            return client.get_health_body()

    return endpoint_check(read_health, named_by=named_by, errors=(StorefrontClientError,))


def _unresolved_endpoint_check() -> CheckResult:
    return CheckResult.not_run(
        "endpoint", INPUT_NOT_GIVEN,
        f"base_url holds {ZEROTIER_IP_TOKEN}, which check does not resolve: pass "
        "--storefront-url",
    )


#: The path-valued settings ``check`` reads: the address books the settlement
#: preflight reads, and, for the paid checks, the CA bundles the Payments and
#: Mediation checks read.
_ADDRESS_BOOKS = ("Settlement.alkahest.address_books.*",)
_PAID_BUNDLES = (
    "Settlement.arkhai_payments.ca_bundle_path",
    "DisputeCredential.*.ca_bundle_path",
)


def _path_settings(source: Any, excluded: tuple[CheckName, ...]) -> list[tuple[str, str]]:
    paid = not set(PAID_CHECKS) <= set(excluded)
    return configured_path_settings(
        source.as_dict(), _ADDRESS_BOOKS + (_PAID_BUNDLES if paid else ())
    )


def check_operations(
    source: Any, *, account: str | None, storefront_url: str | None
) -> dict[CheckName, CheckOperation]:
    """The checks this storefront's ``check`` supplies, over the settings
    ``source`` resolves."""
    url = storefront_url or str(source.get("base_url"))
    # The running storefront fills the token from ZeroTier; a read-only command
    # starts no program to learn the address.
    unresolved = not storefront_url and ZEROTIER_IP_TOKEN in url
    named_by = "--storefront-url" if storefront_url else "base_url"
    return {
        "payments": _payments_check(source, account),
        "mediation": _mediation_check(source),
        "settlement": _settlement_check(source),
        "registry_write": _registry_write_check(source),
        "endpoint": (
            _unresolved_endpoint_check if unresolved
            else _endpoint_check(url, named_by=named_by)
        ),
    }


@app.command("check")
def check_cmd(
    context: typer.Context,
    config: Path = typer.Option(
        ..., "--config", help="The storefront's public configuration (.toml or .json)."
    ),
    secrets_file: Path = typer.Option(
        ..., "--secrets-file", help="The storefront's secret overlay (.toml)."
    ),
    credential_file: Path | None = typer.Option(
        None,
        "--credential-file",
        help="The storefront's credential (default: the configuration's "
        "[Identity] credential_file).",
    ),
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
        help="Storefront base URL whose endpoint is checked (default: the "
        "configuration's base_url).",
    ),
) -> None:
    """Check the storefront's readiness from its configuration, writing nothing.

    Reads the configuration `--config` and `--secrets-file` name, over the
    packaged defaults and the environment as the storefront merges them, and
    never the files under the configuration directory. Runs the Payments and
    Mediation access checks, the settlement preflight, the registry write-key
    check of each [registry.auth] key and the endpoint's reachability, and
    prints one JSON document with every check and no secret: a check this
    command does not run, or that does not apply, is not_run. The Payments and
    Mediation checks do not apply to a storefront connected for introductions,
    or unconnected and taking no Arkhai payments; a paid connection taking none
    fails them as configuration. The payout check applies only to a paid
    connection. Exits 1 on any failed check, having printed every one, and 2,
    before any check, on an input it cannot read. Nothing is written: no file,
    listing or storefront state, and at a registry only the replay record its
    admission keeps of the signed check.
    """
    if context.parent is not None and context.parent.params.get("config_file"):
        raise typer.BadParameter(
            "give the configuration as `check --config`", param_hint="--config"
        )
    if account is not None:
        try:
            AccountId.model_validate(account)
        except ValidationError as exc:
            raise typer.BadParameter("not a payments account id", param_hint="--account") from exc
    try:
        check_layer_files(config=config, secrets_file=secrets_file)
    except ConnectionInputError as exc:
        raise typer.BadParameter(str(exc)) from exc
    layers = StorefrontLayers(public=(config,), overlay=secrets_file)
    with named_layers(layers):
        run = _run_check(
            layers, config=config, secrets_file=secrets_file,
            credential_file=credential_file, account=account, storefront_url=storefront_url,
        )
    typer.echo(json.dumps(run.document(), indent=2))
    if run.failed:
        raise typer.Exit(code=1)


def _run_check(
    layers: StorefrontLayers,
    *,
    config: Path,
    secrets_file: Path,
    credential_file: Path | None,
    account: str | None,
    storefront_url: str | None,
) -> CheckRun:
    """Resolve the named files, refuse the inputs they name, and run the checks."""
    try:
        # Imported inside ``named_layers``: the module loads settings when first
        # imported, which are then the named files'.
        from market_storefront.utils.config import storefront_connection

        source = settings_source(layers)
        if credential_file is not None:
            source.set("identity.credential_file", str(credential_file))
        # Refused before use: a refusal or a check's action quotes these two,
        # and a table in either's place may hold a credential.
        configured_path_settings(source.as_dict(), ("Identity.credential_file",))
        if not isinstance(source.get("base_url"), str):
            raise ConnectionInputError(["base_url must be written as text"])
        connection = storefront_connection(source)
        takes_payments = _takes_payments(source)
        excluded = not_applicable_checks(connection.installed, takes_payments=takes_payments)
        credential = source.get("identity.credential_file")
        check_connection_inputs(
            config=config,
            secrets_file=secrets_file,
            credential=None if not credential else Path(str(credential)),
            path_settings=_path_settings(source, excluded),
            read_only=True,
        )
    except (ConnectionInputError, StorefrontConnectionConfigError, StorefrontLayerError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    except Exception:
        # A value of the wrong type surfaces as whatever its reader raises, and
        # that text, or a traceback, may quote it.
        raise typer.BadParameter(
            "the configuration `--config` and `--secrets-file` name cannot be read"
        ) from None
    return run_storefront_checks(
        check_operations(source, account=account, storefront_url=storefront_url),
        installed=connection.installed,
        takes_payments=takes_payments,
    )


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
