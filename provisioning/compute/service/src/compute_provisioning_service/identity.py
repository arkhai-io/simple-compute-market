"""Marketplace identity composition for the provisioning authority.

The service's public principal and its callers' trust pins are ordinary
configuration. Its signing credential is not: configuration names only the file
holding it, ``identity.credential_file``, read once to build the signer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from market_identity import Identity, Signer
from market_identity.credential_file import (
    CredentialFileError,
    load_credential_file,
    refuse_retired_credential_variable,
)

from compute_provisioning_service.config import RetiredSettingsError

CREDENTIAL_FILE_SETTING = "identity.credential_file"


def refuse_retired_signing_variable(environ: Mapping[str, str] | None = None) -> None:
    """Refuse an environment that still sets ``ARKHAI_IDENTITY_CREDENTIAL``.

    The service signs only with the key ``identity.credential_file`` names, so the
    variable, set even to nothing, is refused as a retired setting is, naming
    that setting. ``environ`` is the process environment unless given.
    """

    try:
        refuse_retired_credential_variable(environ)
    except CredentialFileError as exc:
        raise RetiredSettingsError(str(exc)) from None


@dataclass(frozen=True, slots=True)
class ProvisioningIdentityContext:
    """The authority signer and exact seller/admin caller trust pins."""

    signer: Signer
    storefront_principal: Identity
    admin_principal: Identity
    storefront_site_id: str


def resolve_identity_context(settings: Any) -> ProvisioningIdentityContext:
    """Resolve the public principals and the signer the credential file holds.

    Raises ``RuntimeError`` naming what is missing or wrong; a credential file
    that cannot be read, or holds any key but ``identity``'s, is named by its
    path and the principal, never by its content.
    """

    identity = _principal(settings, "identity")
    storefront = _principal(settings, "storefront_identity")
    admin = _principal(settings, "admin_identity")
    if admin in {identity, storefront} or identity == storefront:
        raise RuntimeError(
            "identity, storefront_identity, and admin_identity must be distinct"
        )
    source = getattr(settings, "_source", settings)
    storefront_site_id = str(source.get("storefront_site_id", "") or "").strip()
    if not storefront_site_id:
        raise RuntimeError("storefront_site_id is required")
    credential_file = str(source.get(CREDENTIAL_FILE_SETTING, "") or "").strip()
    if not credential_file:
        raise RuntimeError(
            f"{CREDENTIAL_FILE_SETTING} is required: the path of the file holding "
            "the service's signing credential"
        )
    try:
        signer = load_credential_file(credential_file, identity)
    except CredentialFileError as exc:
        raise RuntimeError(str(exc)) from None
    return ProvisioningIdentityContext(
        signer=signer,
        storefront_principal=storefront,
        admin_principal=admin,
        storefront_site_id=storefront_site_id,
    )


def _principal(settings: Any, namespace: str) -> Identity:
    source = getattr(settings, "_source", settings)
    scheme = str(source.get(f"{namespace}.scheme", "") or "").strip()
    identifier = str(source.get(f"{namespace}.identifier", "") or "").strip()
    if not scheme or not identifier:
        raise RuntimeError(
            f"{namespace}.scheme and {namespace}.identifier are required"
        )
    try:
        return Identity(scheme=scheme, identifier=identifier)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"{namespace} principal is invalid") from exc
