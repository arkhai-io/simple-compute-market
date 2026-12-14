"""What the compute storefronts' CLIs print for ``status`` and ``administrator
create-key``, so the VM and bare-metal CLIs print the same documents."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from core_storefront.administrator_key import CreatedAdministratorKey

#: What ``status`` says of a storefront whose status omits ``identity``, as one
#: built before the field does, which is not the empty report of one that
#: checked and found none.
NOT_REPORTED = "the storefront does not report inactive configured principals"

#: What ``administrator create-key`` says after printing the key's principal.
PIN_THE_PRINCIPAL = (
    "Pin the principal under an administrator subject of its own, "
    "Identity.administrators.<subject>, in the storefront's configuration."
)


class _Principal(Protocol):
    def model_dump(self, *, mode: str) -> dict[str, Any]: ...


class _InactiveConfiguredPrincipal(Protocol):
    @property
    def authority(self) -> str: ...
    @property
    def subject(self) -> str: ...
    @property
    def principal(self) -> _Principal: ...
    @property
    def cause(self) -> str: ...


class _IdentityReport(Protocol):
    @property
    def inactive_configured(self) -> Sequence[_InactiveConfiguredPrincipal]: ...


class SystemStatus(Protocol):
    """What ``status_document`` reads of a storefront's status, as the canonical
    client's ``HealthResponse`` gives it; this package takes the client as a
    development dependency alone, so the status is a port."""

    @property
    def status(self) -> str: ...
    @property
    def paused(self) -> bool | None: ...
    @property
    def checks(self) -> Mapping[str, str]: ...
    @property
    def identity(self) -> _IdentityReport | None: ...


def status_document(status: SystemStatus) -> dict[str, Any]:
    """The status ``status`` prints, from the canonical client's status: its
    health, and its identity report, or ``None`` when the storefront omits it."""
    report = status.identity
    return {
        "status": status.status,
        "paused": status.paused,
        "checks": status.checks,
        "identity": None
        if report is None
        else {
            "inactive_configured": [
                {
                    "authority": entry.authority,
                    "subject": entry.subject,
                    "principal": entry.principal.model_dump(mode="json"),
                    "cause": entry.cause,
                }
                for entry in report.inactive_configured
            ]
        },
    }


def created_key_document(created: CreatedAdministratorKey) -> dict[str, Any]:
    """What ``administrator create-key`` prints: the principal and the entry
    pinning it, nothing secret."""
    return {
        "principal": created.principal.model_dump(mode="json"),
        "administrator": created.administrator_entry,
    }
