"""The read-only maintenance read host and relay preparation make.

``compute-provisioning-maintenance-read`` asks the provisioning service whether
the maintenance window an operator holds is open before preparation restarts a
relay service: ``host`` for a host's buyer-facing tunnel client, ``relay`` for a
relay's frps. It prints one JSON verdict to stdout and exits 0 when the window
is proven and 1 when it is not, a failed read included, so nothing is ever read
as a window that was not proven. It signs with the operator's own administrator
key, read from the file ``--credential-file`` names, and never prints or writes
the key.

The verdict carries identities, counts, drain states and reasons. The window is
held by the operator, not by the service: a proven window is what the service
read at that moment. See the physical-provisioning specification, "Host
preparation restarts a relay service only inside a checked maintenance window".
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence
from typing import Any

import httpx
from compute_provisioning_contracts import (
    HostResponse,
    RelayLeaseListResponse,
    RelayLeaseView,
    RelayResponse,
)
from market_identity import (
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    Identity,
    IdentityScheme,
    Signer,
    TrustedIdentitySet,
    create_signer,
    default_credential_registry,
)
from pydantic import ValidationError

from .client import ComputeProvisioningClient
from .errors import ComputeProvisioningAuthenticationError, ComputeProvisioningError

#: One read's bound. A read that exceeds it proves nothing, so it refuses.
_TIMEOUT_SECONDS = 30.0


class MaintenanceReadError(Exception):
    """A read that could not be made or trusted. Its message is safe to print."""


async def host_verdict(
    client: ComputeProvisioningClient,
    *,
    host_id: str,
    run_relay_id: str,
    installed_relay_addr: str,
    installed_relay_port: int,
) -> dict[str, Any]:
    """Whether a host's buyer-facing client may be restarted now.

    ``installed_relay_addr`` and ``installed_relay_port`` are what the host's
    installed client dials, which may differ from the run's relay. The window
    is proven when the host is disabled and either no active lease on any relay
    names it and every active lease on the installed relay records its host, or
    the installed relay is drained.
    """

    # The service records each relay address trimmed and lowercased, so an
    # address spelled otherwise by a host's configuration is compared that way.
    recorded_addr = installed_relay_addr.strip().lower()
    verdict: dict[str, Any] = {
        "subcommand": "host",
        "host_id": host_id,
        "run_relay_id": run_relay_id,
        "installed_relay_addr": installed_relay_addr,
        "installed_relay_port": installed_relay_port,
        "installed_relay_id": None,
        "host_enabled": None,
        "relays": [],
    }
    try:
        host: HostResponse = await _read(f"host {host_id}", client.get_host(host_id))
        if host.host_id != host_id:
            raise MaintenanceReadError(
                f"the service answered the read of host {host_id} with host {host.host_id}"
            )
        verdict["host_enabled"] = host.enabled
        relays = (await _read("the relay list", client.list_relays())).relays
        if run_relay_id not in {relay.id for relay in relays}:
            raise MaintenanceReadError(f"the service records no relay {run_relay_id}")
        installed = [
            relay for relay in relays
            if (relay.relay_addr, relay.relay_port)
            == (recorded_addr, installed_relay_port)
        ]
        if len(installed) != 1:
            named = ", ".join(sorted(relay.id for relay in installed)) or "none"
            raise MaintenanceReadError(
                f"the installed client dials {installed_relay_addr}:{installed_relay_port}, "
                f"which must match exactly one recorded relay; matching: {named}"
            )
        verdict["installed_relay_id"] = installed[0].id
        naming: list[tuple[str, int]] = []
        unattributed: list[int] = []
        installed_active = 0
        for relay in sorted(relays, key=lambda item: item.id):
            active = await _active_leases(client, relay.id)
            named_here = [lease for lease in active if lease.host_id == host_id]
            without_host = [lease.remote_port for lease in active if lease.host_id is None]
            naming.extend((relay.id, lease.remote_port) for lease in named_here)
            if relay.id == installed[0].id:
                unattributed, installed_active = without_host, len(active)
            verdict["relays"].append({
                "relay_id": relay.id,
                "active_lease_count": relay.active_lease_count,
                "drained": relay.drained,
                "leases_naming_host": len(named_here),
                "unattributed_leases": len(without_host),
            })
    except MaintenanceReadError as exc:
        return _decided(verdict, [str(exc)])

    reasons = []
    if host.enabled:
        reasons.append("the host is enabled")
    if not installed[0].drained:
        if naming:
            where = ", ".join(f"{relay_id} port {port}" for relay_id, port in naming)
            reasons.append(f"{len(naming)} active lease(s) name this host: {where}")
        if unattributed:
            ports = ", ".join(str(port) for port in unattributed)
            reasons.append(
                f"{len(unattributed)} active lease(s) on relay {installed[0].id} record no "
                f"host (port {ports}), and the relay is not drained; draining it would "
                f"prove the window"
            )
    elif installed_active:
        reasons.append(
            f"relay {installed[0].id} reads drained and lists {installed_active} active lease(s)"
        )
    return _decided(verdict, reasons)


async def relay_verdict(
    client: ComputeProvisioningClient, *, relay_id: str
) -> dict[str, Any]:
    """Whether the frps serving a recorded relay may be restarted now.

    The relay and every other record with its address and port must be drained,
    since any of them allocates on the same server. The caller holds the
    relay's ``relay_port`` to the bind port of the frps it prepares.
    """

    verdict: dict[str, Any] = {
        "subcommand": "relay",
        "relay_id": relay_id,
        "relay_addr": None,
        "relay_port": None,
        "enabled": None,
        "active_lease_count": None,
        "drained": None,
        "shared_relays": [],
    }
    try:
        relay: RelayResponse = await _read(f"relay {relay_id}", client.get_relay(relay_id))
        if relay.id != relay_id:
            raise MaintenanceReadError(
                f"the service answered the read of relay {relay_id} with relay {relay.id}"
            )
        verdict.update(
            relay_addr=relay.relay_addr,
            relay_port=relay.relay_port,
            enabled=relay.enabled,
            active_lease_count=relay.active_lease_count,
            drained=relay.drained,
        )
        relays = (await _read("the relay list", client.list_relays())).relays
    except MaintenanceReadError as exc:
        return _decided(verdict, [str(exc)])

    listed = [other for other in relays if other.id == relay_id]
    shared = sorted(
        (
            other for other in relays
            if other.id != relay_id
            and (other.relay_addr, other.relay_port) == (relay.relay_addr, relay.relay_port)
        ),
        key=lambda item: item.id,
    )
    verdict["shared_relays"] = [
        {"relay_id": other.id, "drained": other.drained} for other in shared
    ]
    reasons = []
    if not relay.drained:
        reasons.append(
            f"relay {relay_id} is not drained "
            f"(enabled: {str(relay.enabled).lower()}, active leases: {relay.active_lease_count})"
        )
    elif [other.drained for other in listed] != [True]:
        reasons.append(f"relay {relay_id} is not drained in the relay list")
    reasons.extend(
        f"relay {other.id}, recorded at the same address and port, is not drained"
        for other in shared if not other.drained
    )
    return _decided(verdict, reasons)


def _decided(verdict: dict[str, Any], reasons: list[str]) -> dict[str, Any]:
    return {**verdict, "window": not reasons, "reasons": reasons}


async def _active_leases(
    client: ComputeProvisioningClient, relay_id: str
) -> list[RelayLeaseView]:
    listing: RelayLeaseListResponse = await _read(
        f"the leases of relay {relay_id}", client.list_relay_leases(relay_id)
    )
    if listing.relay_id != relay_id:
        raise MaintenanceReadError(
            f"the service answered the leases of relay {relay_id} with relay {listing.relay_id}"
        )
    return [lease for lease in listing.leases if lease.released_at is None]


async def _read(what: str, call: Any) -> Any:
    """Await one typed read, turning any way it can fail into a safe message."""

    try:
        return await call
    except ValidationError as exc:
        fields = ", ".join(
            sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})
        )
        raise MaintenanceReadError(
            f"the service's answer to the read of {what} is malformed or lacks a field: {fields}"
        ) from None
    except ComputeProvisioningAuthenticationError as exc:
        # The client's own reason: a request it may not sign, or an answer that
        # did not verify against the pinned principals.
        raise MaintenanceReadError(f"the read of {what} was refused: {exc}") from None
    except ComputeProvisioningError as exc:
        status = f"HTTP {exc.status_code}" if exc.status_code is not None else str(exc)
        raise MaintenanceReadError(f"the read of {what} was refused: {status}") from None
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise MaintenanceReadError(
            f"the provisioning service could not be read ({what}): {type(exc).__name__}"
        ) from None


def operator_signer(credential_file: str, scheme: IdentityScheme) -> Signer:
    """The operator's administrator signer, from an owner-only credential file."""

    try:
        reference = CredentialReference(
            provider=CredentialProviderKind.SECRET_FILE, locator=credential_file
        )
    except ValidationError:
        # The value is not repeated: an operator may have passed the key itself.
        raise MaintenanceReadError("--credential-file does not name a file") from None
    try:
        secret = default_credential_registry().load(reference)
    except CredentialProviderError as exc:
        raise MaintenanceReadError(f"the credential file cannot be read: {exc}") from None
    try:
        return create_signer(scheme, secret.strip())
    except (TypeError, ValueError):
        # Nothing the scheme raised while decoding the key is repeated.
        raise MaintenanceReadError(
            f"the credential file does not hold a valid {scheme.value} key"
        ) from None


def provisioning_client(
    service_url: str,
    signer: Signer,
    authorities: TrustedIdentitySet,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ComputeProvisioningClient:
    """The command's typed client, signing as the administrator."""

    return ComputeProvisioningClient(
        service_url, signer, "admin", authorities,
        timeout=_TIMEOUT_SECONDS, transport=transport,
    )


def _principal(value: str) -> Identity:
    scheme, separator, identifier = value.partition(":")
    if not separator:
        raise argparse.ArgumentTypeError("expected SCHEME:IDENTIFIER")
    try:
        return Identity(scheme=IdentityScheme(scheme), identifier=identifier)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a {scheme} principal") from None


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--service-url", required=True, help="the provisioning service's address")
    common.add_argument(
        "--service-principal", required=True, action="append", type=_principal,
        metavar="SCHEME:IDENTIFIER",
        help="a principal the service's answers are accepted from; repeatable",
    )
    common.add_argument(
        "--credential-file", required=True,
        help="your administrator key, in a file only you can read",
    )
    common.add_argument(
        "--credential-scheme", default=IdentityScheme.ED25519.value,
        choices=[scheme.value for scheme in IdentityScheme],
        help="the scheme the key signs in (default: %(default)s)",
    )
    parser = argparse.ArgumentParser(
        prog="compute-provisioning-maintenance-read",
        description="Read whether a relay maintenance window is open. Changes nothing.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    host = commands.add_parser("host", parents=[common], help="a host's buyer-facing client")
    host.add_argument("--host", required=True, help="the host's id")
    host.add_argument("--relay", required=True, help="the id of the relay the run names")
    host.add_argument(
        "--installed-relay-addr", required=True, help="the relay address the client dials now"
    )
    host.add_argument(
        "--installed-relay-port", required=True, type=int,
        help="the relay port the client dials now",
    )
    relay = commands.add_parser("relay", parents=[common], help="a relay's frps")
    relay.add_argument("--relay", required=True, help="the relay's id")
    return parser


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    signer = operator_signer(args.credential_file, IdentityScheme(args.credential_scheme))
    authorities = TrustedIdentitySet(identities=tuple(dict.fromkeys(args.service_principal)))
    async with provisioning_client(args.service_url, signer, authorities) as client:
        if args.command == "host":
            return await host_verdict(
                client,
                host_id=args.host,
                run_relay_id=args.relay,
                installed_relay_addr=args.installed_relay_addr,
                installed_relay_port=args.installed_relay_port,
            )
        return await relay_verdict(client, relay_id=args.relay)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        verdict = asyncio.run(_run(args))
    except MaintenanceReadError as exc:
        asked = (
            {"host_id": args.host, "run_relay_id": args.relay}
            if args.command == "host" else {"relay_id": args.relay}
        )
        verdict = _decided({"subcommand": args.command, **asked}, [str(exc)])
    print(json.dumps(verdict, sort_keys=True))
    return 0 if verdict["window"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
