"""The signers a compute storefront's CLI sends its commands with.

An administrator command signs with an operator's own credential when the CLI's
configuration names one in ``[Administrator.credential]``, in the scheme
``[Administrator] scheme`` states, and otherwise as the storefront, from its
credential file, so one command runs the same on an
operator's machine and in the storefront's pod. Either way the answers it accepts
are the storefront's, signed by ``[Identity.principal]``: the storefront addressed
is pinned in configuration, never learned from an answer.

A seller command always signs as the storefront. The storefront never authorizes
its administrator as a party, so a seller's act has no administrator form, and a
seller command runs only where the storefront's own credential is, in its pod. It
is refused before anything is sent wherever an operator credential is configured,
rather than signing with a credential no seller route admits.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from pydantic_core import PydanticCustomError

from market_identity import (
    CredentialProviderError,
    CredentialProviderRegistry,
    CredentialReference,
    IdentityScheme,
    Signer,
    TrustedIdentitySet,
    create_signer,
    default_credential_registry,
)

from core_storefront.identity_config import IdentityConfig, resolve_storefront_signer

ADMINISTRATOR_SECTION = "[Administrator]"
"""The CLI's client-only section naming an operator's credential."""

ADMINISTRATOR_CREDENTIAL_SECTION = "[Administrator.credential]"
"""The reference to the operator's credential: its ``provider`` and ``locator``."""

GENERATED_ADMINISTRATOR_SCHEME = IdentityScheme.ED25519
"""The scheme ``administrator create-key`` generates a new key in. A key the
operator already holds is in whichever scheme ``[Administrator] scheme`` states."""


class AdministratorSigningError(RuntimeError):
    """The CLI cannot sign a command as its configuration asks. The message names
    a credential by its reference's fingerprint, never by its secret."""


class AdministratorConfig(BaseModel):
    """``[Administrator]``: a CLI's reference to an operator's credential, which
    belongs to the operator's own configuration, never a storefront's."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scheme: IdentityScheme | None = None
    """The scheme the credential's key signs in: a reference names where a key
    is, never what kind of key it is."""
    credential: CredentialReference | None = None

    @model_validator(mode="after")
    def _scheme_with_credential(self) -> AdministratorConfig:
        if self.credential is not None and self.scheme is None:
            raise PydanticCustomError(
                "scheme_missing",
                "credential is named without scheme: state the operator key's "
                "scheme, ed25519 or eip191",
            )
        if self.credential is None and self.scheme is not None:
            raise PydanticCustomError(
                "credential_missing", "scheme is named without credential"
            )
        return self


def _lowered(value: Any) -> Any:
    """Every mapping key lowercased, at every depth: a configuration's section
    names and keys are read in any case."""
    if isinstance(value, Mapping):
        return {str(key).lower(): _lowered(item) for key, item in value.items()}
    return value


def administrator_config(raw: Mapping[str, Any] | None) -> AdministratorConfig:
    """Read ``[Administrator]`` as a CLI's configuration states it, its keys in
    any case; absent, no operator credential is configured."""

    try:
        return AdministratorConfig.model_validate(_lowered(dict(raw or {})))
    except ValidationError as exc:
        problems = "; ".join(
            ": ".join(
                part
                for part in (".".join(str(loc) for loc in error["loc"]), error["msg"])
                if part
            )
            for error in exc.errors()
        )
        raise AdministratorSigningError(
            f"{ADMINISTRATOR_SECTION} is malformed: {problems}"
        ) from None


@dataclass(frozen=True)
class AdministratorSigning:
    """What an administrator command signs with, and whose answers it accepts."""

    signer: Signer
    expected_publishers: TrustedIdentitySet
    operator_reference: CredentialReference | None
    """The operator's credential the signer is built from; ``None`` when the
    command signs as the storefront."""


def administrator_signing(
    identity: IdentityConfig,
    administrator: AdministratorConfig,
    *,
    registry: CredentialProviderRegistry | None = None,
) -> AdministratorSigning:
    """The administrator signer: the operator's credential when one is
    configured, else the storefront's own, expecting the storefront's answers."""

    expected = TrustedIdentitySet(identities=(identity.principal,))
    reference, scheme = administrator.credential, administrator.scheme
    if reference is None:
        return AdministratorSigning(
            signer=resolve_storefront_signer(identity),
            expected_publishers=expected,
            operator_reference=None,
        )
    if scheme is None:
        raise AdministratorSigningError(
            f"{ADMINISTRATOR_CREDENTIAL_SECTION} reference {reference.fingerprint} "
            f"is named without {ADMINISTRATOR_SECTION} scheme"
        )
    return AdministratorSigning(
        signer=operator_signer(reference, scheme, registry=registry),
        expected_publishers=expected,
        operator_reference=reference,
    )


def seller_signer(
    identity: IdentityConfig, administrator: AdministratorConfig, *, command: str
) -> Signer:
    """The storefront's own signer for the seller command ``command``, refused
    when an operator credential is configured, before anything is sent."""

    refuse_seller_command(administrator, command=command)
    return resolve_storefront_signer(identity)


def refuse_seller_command(administrator: AdministratorConfig, *, command: str) -> None:
    """Refuse the seller command ``command`` where an operator credential is
    configured, for a command that does other work before it signs."""

    reference = administrator.credential
    if reference is not None:
        raise AdministratorSigningError(
            f"{command} acts as the storefront's seller, which no administrator "
            "credential may do, so it runs in the storefront's pod: run "
            f"`{command}` there, where the storefront's own credential is. This "
            f"configuration names an operator credential in "
            f"{ADMINISTRATOR_CREDENTIAL_SECTION} (reference {reference.fingerprint})."
        )


def operator_signer(
    reference: CredentialReference,
    scheme: IdentityScheme,
    *,
    registry: CredentialProviderRegistry | None = None,
) -> Signer:
    """The ``scheme`` signer an operator's credential at ``reference`` builds."""

    providers = registry or default_credential_registry()
    try:
        secret: bytes = providers.load(reference)
    except CredentialProviderError as exc:
        raise AdministratorSigningError(
            f"{ADMINISTRATOR_CREDENTIAL_SECTION} cannot be loaded: {exc}"
        ) from exc
    # Read as a credential file is: surrounding whitespace, a key file's trailing
    # newline among it, is no part of the encoded key. The scheme's own refusal
    # is dropped rather than chained: it is raised while decoding the secret, and
    # nothing raised there may reach a log.
    try:
        return create_signer(scheme, secret.strip())
    except (TypeError, ValueError):
        raise AdministratorSigningError(
            f"{ADMINISTRATOR_CREDENTIAL_SECTION} reference {reference.fingerprint} "
            f"({reference.provider.value}) does not hold a valid "
            f"{scheme.value} secret, the scheme {ADMINISTRATOR_SECTION} names"
        ) from None
