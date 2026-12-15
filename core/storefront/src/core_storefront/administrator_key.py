"""A new administrator key for an operator.

The key is generated exclusively at a reference an operator names, through the
identity kit's providers, and only its public principal leaves this module: the
operator pins that principal under an administrator subject of their own, and the
private key stays where it was generated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from market_identity import (
    CredentialProviderError,
    CredentialProviderKind,
    CredentialProviderRegistry,
    CredentialReference,
    Identity,
    default_credential_registry,
)

from core_storefront.administrator_signing import (
    GENERATED_ADMINISTRATOR_SCHEME,
    AdministratorSigningError,
    operator_signer,
)

class AdministratorKeyError(RuntimeError):
    """A key cannot be created at the reference named. The message names the
    reference by its fingerprint, never a secret."""


@dataclass(frozen=True)
class CreatedAdministratorKey:
    """A key generated for an operator: its reference and public principal."""

    reference: CredentialReference
    principal: Identity

    @property
    def administrator_entry(self) -> dict[str, Any]:
        """The ``Identity.administrators.<subject>`` entry pinning the principal."""
        return {"principals": [self.principal.model_dump(mode="json")]}


def parse_credential_reference(text: str) -> CredentialReference:
    """Read ``<provider>:<locator>``, the form ``--reference`` takes."""

    provider, separator, locator = text.partition(":")
    if not separator:
        raise AdministratorKeyError(
            f"a credential reference is <provider>:<locator>, one of "
            f"{', '.join(sorted(kind.value for kind in CredentialProviderKind))}"
        )
    try:
        return CredentialReference(provider=provider, locator=locator)
    except ValidationError as exc:
        problems = "; ".join(error["msg"] for error in exc.errors())
        raise AdministratorKeyError(
            f"the credential reference is malformed: {problems}"
        ) from None


def create_administrator_key(
    reference: CredentialReference,
    *,
    registry: CredentialProviderRegistry | None = None,
) -> CreatedAdministratorKey:
    """Generate an Ed25519 key exclusively at ``reference``.

    The provider decides what it refuses, before generating anything: the
    environment provider is read-only, since a process cannot set its caller's
    environment, and the file and keyring providers refuse an existing secret,
    leaving it untouched.
    """

    providers = registry or default_credential_registry()
    try:
        providers.generate(reference, scheme=GENERATED_ADMINISTRATOR_SCHEME)
    except CredentialProviderError as exc:
        raise AdministratorKeyError(str(exc)) from exc
    # The principal is read back through the loader administrator commands sign
    # with, so a key this creates is one they can load.
    try:
        signer = operator_signer(
            reference, GENERATED_ADMINISTRATOR_SCHEME, registry=providers
        )
    except AdministratorSigningError as exc:
        raise AdministratorKeyError(str(exc)) from exc
    return CreatedAdministratorKey(reference=reference, principal=signer.identity)
