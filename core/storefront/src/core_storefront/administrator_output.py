"""What the compute storefronts' CLIs print for ``status`` and ``administrator
create-key``, so the VM and bare-metal CLIs print the same documents."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core_storefront.administrator_key import CreatedAdministratorKey
from core_storefront.administrator_signing import GENERATED_ADMINISTRATOR_SCHEME
from core_storefront.models.system_models import IdentityReportStatus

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


def status_document(sent: Mapping[str, Any]) -> dict[str, Any]:
    """The status ``status`` prints: every field of the status ``sent``, as the
    storefront sent it, with ``identity`` ``None`` only where the storefront left it out.

    It is given what was sent rather than a client's own class, which requires the field
    and so could not tell a storefront that does not report from one whose report is
    malformed. The latter raises ``ValueError``.
    """
    if "identity" not in sent:
        return {**sent, "identity": None}
    try:
        IdentityReportStatus.model_validate(sent["identity"])
    except ValueError as exc:
        raise ValueError(f"the status's identity field is malformed: {exc}") from exc
    return dict(sent)


def created_key_document(created: CreatedAdministratorKey) -> dict[str, Any]:
    """What ``administrator create-key`` prints: the principal and the entry
    pinning it, nothing secret."""
    return {
        "principal": created.principal.model_dump(mode="json"),
        "administrator": created.administrator_entry,
    }
