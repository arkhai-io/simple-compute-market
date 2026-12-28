"""Public storefront identity configuration: the signer its credential file builds,
and the administrator subjects it admits."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, ValidationError

from market_identity import Identity, IdentityScheme, Signer, TrustedIdentitySet
from market_identity.credential_file import CredentialFileError, load_credential_file

CREDENTIAL_FILE_SETTING = "Identity.credential_file"
"""The setting naming the file that holds the storefront's signing credential."""

ADMINISTRATORS_SECTION = "[Identity.administrators]"
"""The section naming a storefront's administrator subjects, as its compute
storefronts spell it."""


class AdministratorConfigurationError(ValueError):
    """Administrator subjects a storefront refuses to start with."""


def _principal_name(principal: Identity) -> str:
    return f"{principal.scheme.value}:{principal.identifier}"


@dataclass(frozen=True)
class AdministratorTrust:
    """Every configured administrator subject's principals, trusted in the
    ``admin`` role as configured.

    The trust is the union of each subject's own set, one principal or two during
    a rotation's overlap, so any number of subjects may administer. It is built
    only by :func:`administrator_trust`, which refuses a principal named under two
    subjects: a merged duplicate would leave two answers to which administrator
    acted.
    """

    subjects: Mapping[str, TrustedIdentitySet]

    @property
    def identities(self) -> tuple[Identity, ...]:
        """Every administrator principal, in subject order."""
        return tuple(
            principal
            for subject in sorted(self.subjects)
            for principal in self.subjects[subject].identities
        )

    def allows(self, identity: Identity) -> bool:
        return any(identity in principals for principals in self.subjects.values())


def administrator_trust(
    administrators: Mapping[str, Sequence[Identity]],
    *,
    section: str = ADMINISTRATORS_SECTION,
) -> AdministratorTrust:
    """Check a whole configured administrator map and build its trust.

    Each subject names one principal, or two distinct ones during a rotation's
    overlap; a subject naming none or more is refused, naming it. A principal
    named under two subjects is refused, naming both, before any trust is built
    or durable state is seeded from the map. Every problem is named in one error,
    so an operator fixes them together.
    """

    problems: list[str] = []
    subjects: dict[str, TrustedIdentitySet] = {}
    for subject, principals in administrators.items():
        try:
            subjects[subject] = TrustedIdentitySet(identities=tuple(principals))
        except ValidationError:
            problems.append(
                f"{section}.{subject} must name one principal, or two distinct "
                "principals during a rotation"
            )
    owners: dict[Identity, list[str]] = {}
    for subject, principals in administrators.items():
        for principal in dict.fromkeys(principals):
            owners.setdefault(principal, []).append(subject)
    for principal, named_by in owners.items():
        if len(named_by) > 1:
            problems.append(
                f"{section} names {_principal_name(principal)} under administrator "
                f"subjects {' and '.join(sorted(named_by))}; a principal belongs to one "
                "subject"
            )
    if problems:
        raise AdministratorConfigurationError("; ".join(problems))
    return AdministratorTrust(subjects=MappingProxyType(subjects))


class IdentityConfig(BaseModel):
    """The storefront's public principal and the path of its credential file.

    The path is public configuration; the credential stays in the file, read only
    when the signer is built, so no settings read, dump or log holds it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    scheme: IdentityScheme
    identifier: str
    credential_file: str | None = None

    @property
    def principal(self) -> Identity:
        return Identity(scheme=self.scheme, identifier=self.identifier)


def resolve_storefront_signer(config: IdentityConfig) -> Signer:
    """Build the storefront's signer from its credential file, refused unless the
    file names one and the credential it holds signs as the configured principal."""

    if not config.credential_file:
        raise CredentialFileError(
            f"{CREDENTIAL_FILE_SETTING} is required: the path of the file holding the "
            "storefront's signing credential"
        )
    return load_credential_file(config.credential_file, config.principal)
