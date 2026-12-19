"""A fulfillment's endpoint identity, and the access delivery it leaves unchanged."""

import base64
import hashlib
import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from compute_provisioning_contracts import (
    ENDPOINT_IDENTITY_KIND,
    ENDPOINT_IDENTITY_SCHEMA_VERSION,
    ACCESS_DELIVERY_SCHEMA_VERSION,
    AccessDelivery,
    EndpointIdentity,
    EndpointIdentityReport,
    IdentifiedEndpoint,
)


def _line(key_type: str, blob: bytes) -> str:
    return f"{key_type} {base64.b64encode(blob).decode('ascii')}"


def _fields(*values: bytes) -> bytes:
    return b"".join(len(value).to_bytes(4, "big") + value for value in values)


def _public_key(key_type: str, *body: bytes) -> str:
    return _line(key_type, _fields(key_type.encode("ascii"), *body))


_HOST_KEY = _public_key("ssh-ed25519", b"\x01" * 32)
_GATE_KEY = _public_key("ssh-ed25519", b"\x02" * 32)
_RECORDED = datetime(2026, 12, 18, 8, 41, 2, tzinfo=timezone.utc)
_ENDPOINT = {
    "protocol": "ssh", "host": "relay.example.net", "port": 42017, "user": "vmneg3d9a",
    "host_keys": [_HOST_KEY], "source": "guest_generated_at_create",
}
_IDENTITY = {
    "fulfillment_id": "ful_8c21", "capacity_reservation_id": "res_5e07",
    "endpoints": [_ENDPOINT], "recorded_at": _RECORDED.isoformat(),
    "gate_public_key": None,
}


def test_the_record_is_kind_and_version_one():
    assert (ENDPOINT_IDENTITY_KIND, ENDPOINT_IDENTITY_SCHEMA_VERSION) == (
        "compute.endpoint-identity", 1)


def test_an_identity_round_trips():
    identity = EndpointIdentity.model_validate(_IDENTITY)

    assert EndpointIdentity.model_validate(identity.model_dump(mode="json")) == identity
    assert identity.endpoints[0].host_keys == (_HOST_KEY,)
    assert identity.recorded_at == _RECORDED


def test_a_gated_fulfillment_carries_its_gate_keys_public_half():
    identity = EndpointIdentity.model_validate({**_IDENTITY, "gate_public_key": _GATE_KEY})

    assert identity.gate_public_key == _GATE_KEY


@pytest.mark.parametrize(
    "endpoint",
    [
        {**_ENDPOINT, "host_keys": []},
        {**_ENDPOINT, "source": "first_seen"},
        {**_ENDPOINT, "host_keys": ["SHA256:" + "A" * 43]},
        {**_ENDPOINT, "host_keys": [_HOST_KEY + " root@guest"]},
        {**_ENDPOINT, "host_keys": ["ssh-rsa " + _HOST_KEY.split(" ")[1]]},
        {**_ENDPOINT, "host_keys": ["-----BEGIN OPENSSH PRIVATE KEY-----"]},
        {**_ENDPOINT, "private_key": "-----BEGIN OPENSSH PRIVATE KEY-----"},
        {**_ENDPOINT, "host_keys": [_public_key("ssh-ed25519")]},
        {**_ENDPOINT, "host_keys": [_line(
            "ssh-ed25519", _fields(b"ssh-ed25519", b"\x01" * 32)[:-8])]},
        {**_ENDPOINT, "host_keys": [_line(
            "ssh-ed25519", _fields(b"ssh-ed25519", b"\x01" * 32) + b"\x00")]},
        {**_ENDPOINT, "host_keys": [_public_key("ssh-rsa", b"\x01\x00\x01")]},
    ],
    ids=["no-host-key", "unknown-source", "a-fingerprint", "a-comment",
         "another-type", "a-private-key", "a-private-key-field",
         "cut-after-its-type", "cut-inside-its-key", "trailing-bytes",
         "an-rsa-key-without-its-modulus"],
)
def test_an_endpoint_without_a_usable_pin_is_refused(endpoint):
    with pytest.raises(ValidationError):
        IdentifiedEndpoint.model_validate(endpoint)


@pytest.mark.parametrize(
    "host_key",
    [
        _public_key("ssh-rsa", b"\x01\x00\x01", b"\x00" + b"\xc3" * 256),
        _public_key("ecdsa-sha2-nistp256", b"nistp256", b"\x04" + b"\x05" * 64),
    ],
    ids=["rsa", "ecdsa"],
)
def test_each_key_type_is_admitted_with_its_fields(host_key):
    endpoint = IdentifiedEndpoint.model_validate({**_ENDPOINT, "host_keys": [host_key]})

    assert endpoint.host_keys == (host_key,)


def test_a_report_carries_the_endpoints_and_the_gate_key():
    report = EndpointIdentityReport.model_validate(
        {"endpoints": [_ENDPOINT], "gate_public_key": _GATE_KEY})

    assert report.endpoints == (IdentifiedEndpoint.model_validate(_ENDPOINT),)
    assert EndpointIdentityReport.model_validate(report.model_dump(mode="json")) == report


def test_no_field_holds_a_private_key_or_a_credential():
    with pytest.raises(ValidationError):
        EndpointIdentityReport.model_validate(
            {"endpoints": [_ENDPOINT], "gate_private_key": "secret"})
    with pytest.raises(ValidationError):
        EndpointIdentity.model_validate({**_IDENTITY, "credentials": []})
    with pytest.raises(ValidationError):
        EndpointIdentity.model_validate({**_IDENTITY, "gate_public_key": "secret"})
    with pytest.raises(ValidationError):
        EndpointIdentity.model_validate({**_IDENTITY, "recorded_at": "2026-12-18T08:41:02"})


#: The SHA-256 of the version 1 access delivery's JSON schema, keys sorted: what a
#: deployed storefront reads. The endpoint identity is a record of its own, so
#: nothing it adds may change this.
ACCESS_DELIVERY_SCHEMA_DIGEST = "6d68fd2a351e9e6b35b7ef11ee8c3b5c87d96288db7319f24ecf9d3ab75f3c29"


def test_the_access_deliverys_schema_is_unchanged():
    schema = json.dumps(AccessDelivery.model_json_schema(), sort_keys=True).encode()

    assert ACCESS_DELIVERY_SCHEMA_VERSION == 1
    assert hashlib.sha256(schema).hexdigest() == ACCESS_DELIVERY_SCHEMA_DIGEST
