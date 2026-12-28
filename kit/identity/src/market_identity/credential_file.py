"""A signing service's own credential, read from the file its configuration names.

Every signing service -- each registry, each storefront, the provisioning service --
holds its signing credential in a file and names only the file's path in its
configuration, so the credential is never a setting the loader reads, dumps or logs.
The file is read once, to build the signer, and the signer must sign as the principal
the configuration pins.

The path is read plainly, with no owner or mode check: a Kubernetes Secret volume is
owned by root and mounted read-only into a pod whose process runs as another user, so
the strict owner-only ``secret_file.v1`` provider would refuse every mounted Secret.
That provider stays the one an operator's own credential is loaded through.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from market_identity.models import Identity
from market_identity.registry import Signer, create_signer

RETIRED_CREDENTIAL_VARIABLE = "ARKHAI_IDENTITY_CREDENTIAL"
"""An environment variable no signing service reads: a storefront or the provisioning
service refuses to start while it is set."""

CREDENTIAL_FILE_SETTING = "credential_file"
"""The setting naming a signing service's credential file."""


class CredentialFileError(ValueError):
    """A credential file that cannot build the configured principal's signer.

    Its message names the path and the configured principal, never the file's
    content: a refusal is logged, and a credential in a log is a leaked credential.
    """


def load_credential_file(path: str | os.PathLike[str], principal: Identity) -> Signer:
    """Read ``path`` once and return the signer of ``principal`` it holds.

    The file holds the credential as its scheme encodes it -- unpadded base64url for
    ``ed25519``, hexadecimal for ``eip191`` -- and surrounding whitespace, a trailing
    newline included, is not part of it, as an editor or ``echo`` would add one.
    Refuses a missing, unreadable or empty file, a credential the scheme cannot read,
    and a credential signing as any principal but ``principal``.
    """

    location = Path(path)
    named = f"credential file {str(location)!r} for {principal.scheme.value}:{principal.identifier}"
    try:
        credential = location.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise CredentialFileError(f"{named} does not exist") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise CredentialFileError(f"{named} cannot be read: {type(exc).__name__}") from None
    if not credential:
        raise CredentialFileError(f"{named} is empty")
    # The scheme's own refusal is dropped rather than chained: it is raised while
    # decoding the credential, and nothing raised there may reach a log.
    try:
        signer = create_signer(principal.scheme, credential)
    except ValueError:
        raise CredentialFileError(
            f"{named} does not hold a {principal.scheme.value} credential"
        ) from None
    if signer.identity != principal:
        raise CredentialFileError(
            f"{named} holds the credential of another principal, not the configured one"
        )
    return signer


def refuse_retired_credential_variable(environ: Mapping[str, str] | None = None) -> None:
    """Refuse a process whose environment still sets the retired credential variable.

    An operator who sets the variable would believe it chooses the service's key,
    when the service signs with the key its ``credential_file`` names; refusing
    makes the mistake visible at startup. The refusal names that setting, never the
    variable's value.
    """

    active = os.environ if environ is None else environ
    if RETIRED_CREDENTIAL_VARIABLE in active:
        raise CredentialFileError(
            f"{RETIRED_CREDENTIAL_VARIABLE} is retired: move the credential into a file "
            f"and name its path in the {CREDENTIAL_FILE_SETTING!r} setting"
        )


__all__ = [
    "CREDENTIAL_FILE_SETTING",
    "RETIRED_CREDENTIAL_VARIABLE",
    "CredentialFileError",
    "load_credential_file",
    "refuse_retired_credential_variable",
]
