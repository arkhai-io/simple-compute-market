"""Which host keys answer at each endpoint a fulfillment delivers.

``compute.endpoint-identity``, schema version 1, is a record of its own beside the
access delivery: for one job-backed fulfillment and its capacity reservation, each
endpoint the access delivery names, repeated exactly, bound to the OpenSSH public
host keys a buyer's client must see there and to the source the keys' reporter
asserts for them:

- ``guest_generated_at_create`` asserts the keys are a VM guest's host key pair,
  generated on the execution host at create and written into the guest's seed,
  whose public half the create reports;
- ``host_connection_pin`` asserts the keys are a bare-metal host's own sshd keys,
  the host connection's pin as it stood when access was granted, so a later pin
  change leaves the deal's record as it was.

A gated fulfillment's record also carries the public half of its gate key. The
record holds public keys only: no model here has a field for a private key or a
credential, and a value that is not one OpenSSH public key line is refused.

``EndpointIdentityReport`` is what a domain's codec reports for a successful create:
the endpoints and the gate key. The service records it with the create job's
success, and answers it as an ``EndpointIdentity`` for the fulfillment, with the
instant it was recorded. A fulfillment whose create recorded none has no record;
the service answers that as absent, never as an empty or inferred key.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: The kind and schema version of a fulfillment's endpoint identity.
ENDPOINT_IDENTITY_KIND = "compute.endpoint-identity"
ENDPOINT_IDENTITY_SCHEMA_VERSION = 1

#: Where an endpoint's host keys came from.
EndpointIdentitySource = Literal["guest_generated_at_create", "host_connection_pin"]

# How many length-prefixed fields each key type's blob holds, its type name first
# (RFC 4253, RFC 5656, RFC 8709): ed25519 its key; RSA its exponent and modulus;
# ECDSA its curve and point.
_BLOB_FIELDS = {
    "ssh-ed25519": 2,
    "ssh-rsa": 3,
    "ecdsa-sha2-nistp256": 3,
    "ecdsa-sha2-nistp384": 3,
    "ecdsa-sha2-nistp521": 3,
}

#: The OpenSSH public key types a host key or gate key may name.
OPENSSH_PUBLIC_KEY_TYPES = frozenset(_BLOB_FIELDS)


def _blob_fields(decoded: bytes) -> list[bytes]:
    fields: list[bytes] = []
    offset = 0
    while offset < len(decoded):
        if offset + 4 > len(decoded):
            raise ValueError("the public key's blob is truncated")
        length = int.from_bytes(decoded[offset:offset + 4], "big")
        offset += 4
        if offset + length > len(decoded):
            raise ValueError("the public key's blob is truncated")
        fields.append(decoded[offset:offset + length])
        offset += length
    return fields


def openssh_public_key(value: str) -> str:
    """``value`` when it is one OpenSSH public key line, ``<type> <base64>``.

    A comment after the key is refused: the line is compared byte for byte by
    whoever pins it, and a comment says nothing about the key. The key blob must
    decode into exactly the fields its type holds, the first naming the same type
    as the line, so a private key, a fingerprint or a truncated key cannot pass
    for a public one.
    """
    parts = value.split(" ")
    if len(parts) != 2 or parts[0] not in OPENSSH_PUBLIC_KEY_TYPES:
        raise ValueError("expected one OpenSSH public key line, '<type> <base64>'")
    key_type, blob = parts
    try:
        decoded = base64.b64decode(blob, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("the public key's blob is not base64") from exc
    fields = _blob_fields(decoded)
    if not fields or fields[0] != key_type.encode("ascii"):
        raise ValueError("the public key's blob names another key type than its line")
    if len(fields) != _BLOB_FIELDS[key_type] or not all(fields[1:]):
        raise ValueError("the public key's blob is truncated")
    return value


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("recorded_at must be timezone-aware")
    return value


class IdentifiedEndpoint(BaseModel):
    """One delivered endpoint, repeated exactly, and the host keys it presents."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: str = Field(min_length=1)
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    user: str | None = Field(default=None, min_length=1)
    host_keys: tuple[str, ...] = Field(min_length=1)
    source: EndpointIdentitySource

    @field_validator("host_keys")
    @classmethod
    def _public_keys(cls, keys: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(openssh_public_key(key) for key in keys)


class EndpointIdentityReport(BaseModel):
    """What a domain's codec reports of a successful create's endpoint identity."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    endpoints: tuple[IdentifiedEndpoint, ...] = Field(min_length=1)
    gate_public_key: str | None = None

    @field_validator("gate_public_key")
    @classmethod
    def _gate_key(cls, key: str | None) -> str | None:
        return None if key is None else openssh_public_key(key)


class EndpointIdentity(BaseModel):
    """A fulfillment's endpoint identity, as the service recorded it: the payload of
    a ``compute.endpoint-identity`` envelope."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fulfillment_id: str = Field(min_length=1)
    capacity_reservation_id: str = Field(min_length=1)
    endpoints: tuple[IdentifiedEndpoint, ...] = Field(min_length=1)
    recorded_at: datetime
    gate_public_key: str | None = None

    _recorded_at_is_aware = field_validator("recorded_at")(_aware)

    @field_validator("gate_public_key")
    @classmethod
    def _gate_key(cls, key: str | None) -> str | None:
        return None if key is None else openssh_public_key(key)


__all__ = [
    "ENDPOINT_IDENTITY_KIND",
    "ENDPOINT_IDENTITY_SCHEMA_VERSION",
    "EndpointIdentity",
    "EndpointIdentityReport",
    "EndpointIdentitySource",
    "IdentifiedEndpoint",
    "OPENSSH_PUBLIC_KEY_TYPES",
    "openssh_public_key",
]
