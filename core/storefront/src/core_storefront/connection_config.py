"""``[StorefrontConnection]``: where a storefront finds the marketplace's connection
service, and the connection its secret overlay holds.

The public part names the signed seller-services document, the environment it must
state, and the directory principals that sign it. None of the three has a packaged
default: a storefront trusts no service document its operator did not configure.
The payout probe's interval and step budget default as stated below. A ``paid``
connection whose two settings could never renew a payout status is refused.

``[StorefrontConnection.installed]`` is the installed marker, held in the secret
overlay beside the credentials a connection issued: the connection's id, its case,
and ``owns``, each setting the connection installed with the SHA-256 of the value
installed there. None of it is a secret, and none of it is the service's origin or
principals, which only the signed document gives, so a rotation at the service
leaves nothing stale here. A marker with no
connection id or with an unknown case is refused, so the storefront refuses to
start on it rather than run on a connection it cannot name.

A key the section does not read is ignored, so a storefront still starts on a
section a newer release wrote; the models' JSON Schema is closed nonetheless, so a
values schema generated from them refuses a misspelled key where the
configuration is written. A refusal names the setting at fault and never its
value: a ``ValidationError``'s own text carries the values it refused, so it is
never raised on.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from market_identity import Identity
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

#: Each model's configuration: an unread key ignored, its JSON Schema closed.
_MODEL_CONFIG = ConfigDict(
    extra="ignore", frozen=True, json_schema_extra={"additionalProperties": False}
)

SECTION = "StorefrontConnection"
"""The section's name, as both compute storefronts' configurations spell it."""

#: A connection's case: a ``paid`` connection installs a Payments and Mediation
#: credential beside its registry keys, an ``introductions`` one registry keys alone.
ConnectionCase = Literal["paid", "introductions"]

#: The longest a payout status lives, in seconds, from the instant the payments
#: service read it.
PAYOUT_STATUS_LIFETIME_SECONDS = 60


class StorefrontConnectionConfigError(ValueError):
    """``[StorefrontConnection]`` is malformed, naming each setting at fault and
    never a configured value."""


def require_renewable_payout_schedule(interval_seconds: float, budget_seconds: float) -> None:
    """Refuse a payout probe schedule that can renew no status, naming both
    settings and neither value.

    A step starts once per interval and may take its whole budget to read a
    status, so where the two together reach the longest a status lives, the one
    held has ended before the next can replace it.
    """

    if interval_seconds + budget_seconds >= PAYOUT_STATUS_LIFETIME_SECONDS:
        raise StorefrontConnectionConfigError(
            f"{SECTION}.payout_probe_interval_seconds and "
            f"{SECTION}.payout_probe_timeout_seconds together must be under "
            f"{PAYOUT_STATUS_LIFETIME_SECONDS} seconds, the longest a payout status lives"
        )


class OwnedSetting(BaseModel):
    """One setting a connection installed: its path in the configuration, and the
    SHA-256 of the value installed there, which reveals nothing of a random key."""

    model_config = _MODEL_CONFIG

    setting: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class InstalledConnection(BaseModel):
    """``[StorefrontConnection.installed]``: the connection the overlay holds.

    A value is the connection's only while its setting is listed in ``owns`` and
    its digest still matches; one the seller has since changed is the seller's.
    """

    model_config = _MODEL_CONFIG

    connection: str = Field(min_length=1)
    case: ConnectionCase
    owns: tuple[OwnedSetting, ...] = ()


class StorefrontConnectionConfig(BaseModel):
    """``[StorefrontConnection]``, its keys read in any case.

    ``service_document``, ``environment`` and ``directory_principals`` are ``None``
    where the configuration does not state them: there is no packaged service to
    fall back on. ``installed`` is ``None`` for a storefront with no connection.
    """

    model_config = _MODEL_CONFIG

    service_document: str | None = Field(default=None, min_length=1)
    environment: str | None = Field(default=None, min_length=1)
    directory_principals: tuple[Identity, ...] | None = Field(default=None, min_length=1)
    #: The time between the starts of two payout probe steps.
    payout_probe_interval_seconds: float = Field(default=30, gt=0)
    #: One step's whole budget: its document fetch, its status request and any
    #: retry.
    payout_probe_timeout_seconds: float = Field(default=10, gt=0)
    installed: InstalledConnection | None = None

    @model_validator(mode="after")
    def _a_paid_connection_can_renew_its_payout_status(self) -> StorefrontConnectionConfig:
        # Only a paid connection reads a payout status, so no other is refused
        # over settings nothing reads.
        if self.installed is not None and self.installed.case == "paid":
            require_renewable_payout_schedule(
                self.payout_probe_interval_seconds, self.payout_probe_timeout_seconds
            )
        return self

    @property
    def connection(self) -> str | None:
        """The id of the connection the overlay holds, ``None`` when it holds none."""
        return None if self.installed is None else self.installed.connection


def _lowered(value: Any) -> Any:
    """Every mapping key lowercased, at every depth, a principal's included: a
    configuration's section names and keys are read in any case."""
    if isinstance(value, Mapping):
        return {str(key).lower(): _lowered(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_lowered(item) for item in value]
    return value


def _location(location: tuple[Any, ...]) -> str:
    return ".".join([SECTION, *(str(part) for part in location)])


def storefront_connection_config(raw: Any) -> StorefrontConnectionConfig:
    """Read ``[StorefrontConnection]`` as a storefront's configuration states it,
    its keys in any case; absent, the storefront has no connection and resolves
    no service.

    A malformed section is refused naming each setting at fault and what is
    wrong with it, never the value it states.
    """

    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise StorefrontConnectionConfigError(f"[{SECTION}] is malformed: it must be a table")
    try:
        return StorefrontConnectionConfig.model_validate(_lowered(raw))
    except ValidationError as exc:
        problems = "; ".join(f"{_location(error['loc'])}: {error['msg']}" for error in exc.errors())
    # Raised outside the handler: the ValidationError keeps the values it
    # refused, so the refusal carries no context.
    raise StorefrontConnectionConfigError(f"[{SECTION}] is malformed: {problems}")


__all__ = [
    "PAYOUT_STATUS_LIFETIME_SECONDS",
    "SECTION",
    "ConnectionCase",
    "InstalledConnection",
    "OwnedSetting",
    "StorefrontConnectionConfig",
    "StorefrontConnectionConfigError",
    "require_renewable_payout_schedule",
    "storefront_connection_config",
]
