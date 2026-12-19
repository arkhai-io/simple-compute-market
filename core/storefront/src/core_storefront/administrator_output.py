"""What the compute storefronts' CLIs print for ``status`` and ``administrator
create-key``, so the VM and bare-metal CLIs print the same documents."""

from __future__ import annotations

from typing import Any, Protocol

from core_storefront.administrator_key import CreatedAdministratorKey
from core_storefront.administrator_signing import GENERATED_ADMINISTRATOR_SCHEME

#: What ``status`` says of a storefront whose status omits ``identity``, as one
#: built before the field does, which is not the empty report of one that
#: checked and found none.
NOT_REPORTED = "the storefront does not report inactive configured principals"

#: What ``administrator create-key`` says after printing the key's principal.
PIN_THE_PRINCIPAL = (
    "Pin the principal under an administrator subject of its own, "
    "Identity.administrators.<subject>, in the storefront's configuration, and "
    "name the key in your own as [Administrator] scheme = "
    f'"{GENERATED_ADMINISTRATOR_SCHEME.value}" with its [Administrator.credential] '
    "reference."
)


class SystemStatus(Protocol):
    """What ``status_document`` reads of a storefront's status, as the canonical
    client's ``HealthResponse`` gives it; this package takes the client as a
    development dependency alone, so the status is a port."""

    def to_dict(self) -> dict[str, Any]: ...


def status_document(status: SystemStatus) -> dict[str, Any]:
    """The status ``status`` prints: the whole signed status, every field the
    storefront reported, with ``identity`` and ``storefront_connection``
    ``None`` when the storefront omits them, as one that reads no storefront
    connection omits its id."""
    document = status.to_dict()
    document.setdefault("identity", None)
    document.setdefault("storefront_connection", None)
    return document


def created_key_document(created: CreatedAdministratorKey) -> dict[str, Any]:
    """What ``administrator create-key`` prints: the principal and the entry
    pinning it, nothing secret."""
    return {
        "principal": created.principal.model_dump(mode="json"),
        "administrator": created.administrator_entry,
    }
