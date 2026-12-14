"""Public storefront identity configuration and the signer its credential file builds."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from market_identity import Identity, IdentityScheme, Signer
from market_identity.credential_file import CredentialFileError, load_credential_file

CREDENTIAL_FILE_SETTING = "Identity.credential_file"
"""The setting naming the file that holds the storefront's signing credential."""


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
