"""The double's identity as an account service, read from its committed fixture file.

The fixture's values are public development values. The signing key the fixture
states is checked against its seed, since a lane's registry pins the stated key:
a seed edited without it would sign certificates every registry refuses.
"""

from __future__ import annotations

import base64
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from joserfc import jwk


class FixtureError(ValueError):
    """A fixture file the double cannot serve from."""


@dataclass(frozen=True)
class ServiceFixture:
    #: The issuer URL, ``https`` with no path, that the metadata states.
    issuer: str
    #: The one OAuth public client the double serves.
    client_id: str
    #: The key certificates are signed with, its ``kid`` set.
    signing_key: jwk.OKPKey
    #: The bearer token of the control routes.
    control_token: str
    #: Seconds of the double's time, from the refresh that superseded a refresh
    #: token, within which its reuse revokes nothing; it is refused either way.
    refresh_reuse_grace_seconds: int


def load_fixture(path: Path) -> ServiceFixture:
    """Read and check the service fixture file."""

    with path.open("rb") as handle:
        return parse_fixture(tomllib.load(handle))


def parse_fixture(document: Mapping[str, Any]) -> ServiceFixture:
    try:
        issuer = _text(document, "issuer")
        client_id = _token(document, "client_id")
        kid = _token(document, "signing_kid")
        seed = _seed(document, "signing_seed")
        stated = _text(document, "signing_key_x")
        control_token = _token(document, "control_token")
        grace = document["refresh_reuse_grace_seconds"]
    except KeyError as missing:
        raise FixtureError(f"service fixture is missing {missing.args[0]!r}") from None
    parts = urlsplit(issuer)
    # RFC 8414 derives the metadata's location from the issuer, so an issuer with a
    # path, a query or a fragment would place it elsewhere than the double serves it.
    if parts.scheme != "https" or not parts.netloc or parts.path or parts.query or parts.fragment:
        raise FixtureError("issuer must be an https URL with no path, query or fragment")
    x = _b64(Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw))
    if stated != x:
        raise FixtureError("signing_key_x is not the key of signing_seed")
    if type(grace) is not int or grace < 0:
        raise FixtureError("refresh_reuse_grace_seconds must be a nonnegative integer")
    key = jwk.OKPKey.import_key(
        {"kty": "OKP", "crv": "Ed25519", "kid": kid, "x": x, "d": _b64(seed)})
    return ServiceFixture(issuer=issuer, client_id=client_id, signing_key=key,
                          control_token=control_token, refresh_reuse_grace_seconds=grace)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _seed(document: Mapping[str, Any], key: str) -> bytes:
    try:
        seed = bytes.fromhex(_text(document, key))
    except ValueError:
        raise FixtureError(f"{key} must be 32 bytes of hex") from None
    if len(seed) != 32:
        raise FixtureError(f"{key} must be 32 bytes of hex")
    return seed


def _token(document: Mapping[str, Any], key: str) -> str:
    value = _text(document, key)
    if any(character.isspace() for character in value):
        raise FixtureError(f"{key} must be nonempty text without whitespace")
    return value


def _text(document: Mapping[str, Any], key: str) -> str:
    value = document[key]
    if not isinstance(value, str) or not value:
        raise FixtureError(f"{key} must be nonempty text")
    return value


__all__ = ["FixtureError", "ServiceFixture", "load_fixture", "parse_fixture"]
