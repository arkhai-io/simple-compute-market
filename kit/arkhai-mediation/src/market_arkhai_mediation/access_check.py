"""Proof that a storefront can use its dispute authority, and which rules it takes.

A storefront builds its mediation client only when a deal first needs it, so the
credential's token, its CA bundle and the authority's origin are proven together
only by an authenticated read made from its own process. The check makes one
respondent read with exactly the client the storefront would build, and reads
nothing from the answer: an empty listing and a full one are both access.

The authority refuses no rule system's name, and rules a case under one it does
not hold by its default, so a wrong name shows only against the authority's public
description. The check then reads that, for the entry the storefront's options
under the authority take. Neither read changes any state at the authority.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from jsonschema.exceptions import ValidationError as SchemaValidationError
from market_deal_lifecycle.configuration import (
    DisputeCredential,
    DisputeEntry,
    RegistriesUnread,
)
from market_deal_lifecycle.terms import DisputeAuthority
from pydantic import ValidationError

from .client import (
    MediationAPIError,
    MediationAuthorityError,
    MediationClient,
    MediationCredential,
    MediationError,
    MediationProtocolError,
)
from .contract import INTERFACE
from .models import RespondentAfter
from .rule_systems import rule_system_taken

AccessStep = Literal[
    "configuration", "credential", "transport", "refused", "registry", "rule_system",
]

#: The entry a storefront's options under an authority take, or None where they do
#: not name it. It raises ``RegistriesUnread`` where a registry it could not read
#: decides that, and ``ValueError`` where the configuration cannot be read.
OfferedEntry = Callable[[DisputeAuthority], Awaitable[DisputeEntry | None]]

# The contract's form of an authority origin, a scheme and a host with an
# optional port and nothing after it, also refusing a user part, which an origin
# a credential is bound to never carries.
_ORIGIN = re.compile(r"^https?://[^/?#\s@]+$")


@dataclass(frozen=True)
class MediationAccessOutcome:
    """What one mediation access check found.

    ``rule_system`` is the one a case under the storefront's options takes, and
    ``mechanical_rules`` whether its chain holds the mechanical rules; both are
    absent where the options do not name the authority. No field ever carries a
    credential: every ``detail`` is composed here from fixed text, public
    configuration and the authority's public description, never from an
    exception's message, which may echo request material.
    """

    outcome: Literal["ok", "failed"]
    origin: str
    step: AccessStep | None = None
    code: str | None = None
    detail: str | None = None
    rule_system: str | None = None
    mechanical_rules: bool | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"

    def json_line(self) -> str:
        """The outcome as one JSON object on one line, unset fields omitted."""

        stated = {"step": self.step, "code": self.code, "rule_system": self.rule_system,
                  "mechanical_rules": self.mechanical_rules, "detail": self.detail}
        return json.dumps(
            {"check": "mediation", "outcome": self.outcome, "origin": self.origin}
            | {key: value for key, value in stated.items() if value is not None}
        )


def authority_origin(value: str) -> str:
    """``value`` as an authority origin, or ``ValueError`` when it is not one."""

    url = urlsplit(value)
    if not _ORIGIN.fullmatch(value) or not url.hostname:
        raise ValueError("an authority origin is a scheme and a host, with an optional port")
    return value


def check_mediation_access(
    credentials: Iterable[DisputeCredential],
    offered_entry: OfferedEntry,
    origin: str,
    *,
    environment: Mapping[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> MediationAccessOutcome:
    """Read the respondent listing at ``origin`` with the credential naming it, then
    the rule system a case takes there under the entry ``offered_entry`` resolves.

    ``credentials`` are the storefront's ``[[DisputeCredential]]`` entries. Exactly one
    ``arkhai.mediation.v1`` credential must name ``origin``; it supplies the
    authority's identity, the token and the CA bundle. Two that do bind two
    authorities at one origin, which the origin alone cannot choose between.
    ``offered_entry`` is asked only once the authenticated read has succeeded. A
    malformed origin is the caller's error and raises ``ValueError`` rather than
    producing an outcome.
    """

    origin = authority_origin(origin)
    built = _client(credentials, origin, environment=environment, transport=transport)
    if isinstance(built, MediationAccessOutcome):
        return built
    client, connect = built
    return asyncio.run(_check(client, connect, offered_entry))


def _client(
    credentials: Iterable[DisputeCredential],
    origin: str,
    *,
    environment: Mapping[str, str] | None,
    transport: httpx.AsyncBaseTransport | None,
) -> (
    MediationAccessOutcome
    | tuple[MediationClient, Callable[[DisputeAuthority], MediationClient]]
):
    """The client the storefront would build for the credential naming ``origin``,
    with the builder of another for the same credential, or why none can be built."""

    matches = [credential for credential in credentials
               if credential.origin == origin and credential.interface == INTERFACE]
    if not matches:
        return _failed(origin, "configuration",
                       "no arkhai.mediation.v1 dispute credential names the origin")
    if len(matches) > 1:
        return _failed(origin, "configuration",
                       "more than one arkhai.mediation.v1 dispute credential names the origin")
    credential = matches[0]
    try:
        token = MediationCredential(credential.identity, token=credential.resolve(environment))
    except ValueError:
        # The configuration refuses an unusable api_key, so only a variable fails here.
        return _failed(origin, "credential",
                       f"environment variable {credential.api_key_env} is unset, empty, "
                       "or not a single-line token")

    def connect(authority: DisputeAuthority) -> MediationClient:
        return MediationClient(authority, token, transport=transport,
                               ca_bundle=credential.ca_bundle_path)

    try:
        client = connect(DisputeAuthority.model_validate(
            credential.model_dump(include={"interface", "origin", "account", "record_key"})
            | {"params": {}}
        ))
    except (ValidationError, SchemaValidationError):
        return _failed(origin, "configuration",
                       "the dispute credential's account or record_key is not one "
                       "arkhai.mediation.v1 admits")
    except OSError:
        # The client loads its trust bundle when it is built, before any request,
        # so a missing, unreadable, or malformed bundle raises here (ssl.SSLError
        # is an OSError). A configured ca_bundle_path is the role's own setting;
        # without one, the bundle is the one SSL_CERT_FILE names for the process.
        if credential.ca_bundle_path is not None:
            return _failed(origin, "configuration",
                           "the CA bundle ca_bundle_path names could not be loaded")
        return _failed(origin, "transport",
                       "the trust bundle SSL_CERT_FILE names could not be loaded")
    except ValueError:
        return _failed(origin, "configuration", "mediation requires HTTPS outside loopback")
    return client, connect


def check_configured_mediation_access(
    read_credentials: Callable[[], Iterable[DisputeCredential]],
    offered_entry: OfferedEntry,
    origin: str,
    *,
    environment: Mapping[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> MediationAccessOutcome:
    """Check a storefront's mediation access from its own configuration.

    ``read_credentials`` reads the storefront's ``[[DisputeCredential]]`` entries
    from the configuration it serves with, and ``offered_entry`` resolves the entry
    from the same. A ``ValueError`` either raises is a configuration the storefront
    cannot read, reported as the ``configuration`` step without its message, which
    may quote a value. The origin is validated before the configuration is read, so
    a ``ValueError`` this raises is always the caller's malformed origin.
    """

    origin = authority_origin(origin)
    try:
        credentials = list(read_credentials())
    except ValueError:
        return _unreadable_configuration(origin)
    return check_mediation_access(credentials, offered_entry, origin,
                                  environment=environment, transport=transport)


def check_each_mediation_access(
    credentials: Iterable[DisputeCredential],
    *,
    environment: Mapping[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[MediationAccessOutcome, ...]:
    """Check every ``arkhai.mediation.v1`` credential on its own, at the origin it
    names, under its full binding.

    A role's whole mediation access is checked this way, since two authorities
    may share one origin. A binding more than one credential states is one failed
    ``configuration`` outcome and no read: the role's runtime refuses to choose
    between them, whichever of them the authority would accept. A failed outcome's
    ``detail`` names the authority by the binding's public fields, its ``account``
    and ``record_key``, never its key. Empty when no such credential is configured.
    A credential whose origin is not one raises ``ValueError``, as
    ``check_mediation_access`` does. Each credential is proven by its respondent
    read alone: no rule system is resolved or judged, so nothing but the
    authority is contacted.
    """

    bindings: dict[tuple[str, str, str, str], list[DisputeCredential]] = {}
    for credential in credentials:
        if credential.interface == INTERFACE:
            binding = (credential.interface, credential.origin,
                       credential.account, credential.record_key)
            bindings.setdefault(binding, []).append(credential)
    outcomes: list[MediationAccessOutcome] = []
    for stated in bindings.values():
        credential = stated[0]
        if len(stated) > 1:
            outcome = _failed(authority_origin(credential.origin), "configuration",
                              "more than one dispute credential binds the authority")
        else:
            outcome = _check_one_access(
                stated, credential.origin, environment=environment, transport=transport
            )
        if not outcome.ok:
            outcome = replace(
                outcome,
                detail=(
                    f"{outcome.detail} (the credential of account {credential.account}, "
                    f"record_key {credential.record_key}, at {credential.origin})"
                ),
            )
        outcomes.append(outcome)
    return tuple(outcomes)


def _check_one_access(
    credentials: list[DisputeCredential],
    origin: str,
    *,
    environment: Mapping[str, str] | None,
    transport: httpx.AsyncBaseTransport | None,
) -> MediationAccessOutcome:
    """The respondent read alone, with no rule system judged."""

    origin = authority_origin(origin)
    built = _client(credentials, origin, environment=environment, transport=transport)
    if isinstance(built, MediationAccessOutcome):
        return built
    client, _connect = built
    return asyncio.run(_read_respondent(client)) or MediationAccessOutcome(
        outcome="ok", origin=origin
    )


async def _read_respondent(client: MediationClient) -> MediationAccessOutcome | None:
    """One authenticated respondent read: the failed outcome, or None."""

    try:
        async with client:
            await client.respondent(RespondentAfter(after=""))
    except MediationError as exc:
        return _read_failed(client.authority.origin, "respondent read", exc)
    return None


async def _check(
    client: MediationClient,
    connect: Callable[[DisputeAuthority], MediationClient],
    offered_entry: OfferedEntry,
) -> MediationAccessOutcome:
    authority = client.authority
    origin = authority.origin
    failed = await _read_respondent(client)
    if failed is not None:
        return failed
    try:
        entry = await offered_entry(authority)
    except RegistriesUnread as exc:
        return _failed(origin, "registry",
                       f"could not read the recommendations of {', '.join(exc.urls)}, which "
                       "decide the rule system the storefront's options name")
    except ValueError:
        return _unreadable_configuration(origin)
    if entry is None:
        return MediationAccessOutcome(
            outcome="ok", origin=origin,
            detail="the storefront's options do not name the authority",
        )
    try:
        # The entry's authority is what the options name, its params included, which
        # a credential does not state, so the description is held to that.
        async with connect(entry.authority) as described:
            description = await described.describe()
    except MediationAuthorityError:
        return _failed(origin, "configuration",
                       "the authority describes itself with another account, record_key or "
                       "params than the entry the storefront's options take")
    except MediationError as exc:
        return _read_failed(origin, "public description", exc)
    named = entry.rule_system
    taken = rule_system_taken(description, named)
    if named not in (None, taken.id):
        return _failed(origin, "rule_system",
                       f"the authority does not hold rule system {named}; "
                       f"its cases would take {taken.id}")
    return MediationAccessOutcome(
        outcome="ok", origin=origin, rule_system=taken.id,
        mechanical_rules=taken.mechanical_rules is not None,
    )


def _read_failed(origin: str, read: str, exc: MediationError) -> MediationAccessOutcome:
    if isinstance(exc, MediationAPIError):
        return _failed(origin, "refused",
                       f"mediation authority refused the {read} with HTTP {exc.status}",
                       code=exc.code)
    if isinstance(exc, MediationProtocolError):
        return _failed(origin, "transport",
                       f"mediation authority answered the {read} outside its published contract")
    return _failed(origin, "transport",
                   "mediation authority could not be reached over a trusted connection")


def _unreadable_configuration(origin: str) -> MediationAccessOutcome:
    return _failed(origin, "configuration", "the storefront's configuration cannot be read")


def _failed(origin: str, step: AccessStep, detail: str, *,
            code: str | None = None) -> MediationAccessOutcome:
    return MediationAccessOutcome(outcome="failed", origin=origin, step=step, code=code,
                                  detail=detail)


__all__ = [
    "AccessStep",
    "MediationAccessOutcome",
    "OfferedEntry",
    "authority_origin",
    "check_configured_mediation_access",
    "check_each_mediation_access",
    "check_mediation_access",
]
