from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_core import RegistryDescriptor

_ED25519 = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def _descriptor(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "access": {"posture": "public"},
        "authority": {
            "name": "registry-a",
            "principals": [{"scheme": "ed25519", "identifier": _ED25519}],
        },
        "baseUrl": "https://registry.example/",
        "displayName": " Example Compute Registry ",
        "operatorIdentity": " Example Operator ",
        "schema": {"id": "compute.market", "version": "1"},
        "accountIssuers": ["https://accounts.example.net"],
        "writeAdmission": {"gated": True},
        "rfqs": {"offered": False},
    }
    value.update(overrides)
    return value


def test_descriptor_emits_exact_portable_wire_shape() -> None:
    descriptor = RegistryDescriptor.model_validate(_descriptor())

    assert descriptor.to_wire() == {
        "access": {"posture": "public"},
        "authority": {
            "name": "registry-a",
            "principals": [{"scheme": "ed25519", "identifier": _ED25519}],
        },
        "baseUrl": "https://registry.example",
        "displayName": "Example Compute Registry",
        "operatorIdentity": "Example Operator",
        "schema": {"id": "compute.market", "version": "1"},
        "accountIssuers": ["https://accounts.example.net"],
        "writeAdmission": {"gated": True},
        "rfqs": {"offered": False},
    }


def test_key_gated_descriptor_requires_http_acquisition_pointer() -> None:
    descriptor = RegistryDescriptor.model_validate(
        _descriptor(
            access={
                "posture": "key-gated",
                "acquisitionPointer": "https://registry.example/access",
            }
        )
    )

    assert descriptor.to_wire()["access"] == {
        "posture": "key-gated",
        "acquisitionPointer": "https://registry.example/access",
    }
    with pytest.raises(ValidationError, match="HTTP or HTTPS"):
        RegistryDescriptor.model_validate(
            _descriptor(
                access={
                    "posture": "key-gated",
                    "acquisitionPointer": "mailto:operator@example.com",
                }
            )
        )


@pytest.mark.parametrize(
    "authority",
    [
        {"name": "registry-a", "principals": []},
        {
            "name": "registry-a",
            "principals": [
                {"scheme": "ed25519", "identifier": _ED25519},
                {"scheme": "ed25519", "identifier": _ED25519},
            ],
        },
        {
            "name": "registry-a",
            "principals": [{"scheme": "eip191", "identifier": "0x" + "AB" * 20}],
        },
        {
            "name": "registry-a",
            "principals": [{"scheme": "ed25519", "identifier": "A" * 42 + "B"}],
        },
    ],
)
def test_descriptor_rejects_invalid_authority_pins(authority: object) -> None:
    with pytest.raises(ValidationError):
        RegistryDescriptor.model_validate(_descriptor(authority=authority))


def test_descriptor_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        RegistryDescriptor.model_validate(_descriptor(contact="operator@example.com"))


def test_a_registry_trusting_no_issuer_states_an_empty_list_and_its_gate() -> None:
    descriptor = RegistryDescriptor.model_validate(
        _descriptor(accountIssuers=[], writeAdmission={"gated": False})
    )

    assert descriptor.to_wire()["accountIssuers"] == []
    assert descriptor.to_wire()["writeAdmission"] == {"gated": False}


@pytest.mark.parametrize("field", ["accountIssuers", "writeAdmission", "rfqs"])
def test_a_descriptor_missing_any_statement_is_refused(field: str) -> None:
    value = _descriptor()
    del value[field]

    with pytest.raises(ValidationError, match=field):
        RegistryDescriptor.model_validate(value)


@pytest.mark.parametrize(
    "issuers",
    [
        ["http://accounts.example.net"],
        ["accounts.example.net"],
        ["https://accounts.example.net", "https://accounts.example.net"],
        ["https://"],
        ["https://accounts.example.net/" + "a" * 2_048],
    ],
    ids=["plain-http", "no-scheme", "repeated", "no-host", "too-long"],
)
def test_account_issuers_are_distinct_https_urls(issuers: list[str]) -> None:
    with pytest.raises(ValidationError, match="account issuer"):
        RegistryDescriptor.model_validate(_descriptor(accountIssuers=issuers))


@pytest.mark.parametrize("admission", [{"gated": "true"}, {"gated": 1}, {}, {"gated": True, "accepts": []}])
def test_write_admission_states_gated_alone_as_a_boolean(admission: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RegistryDescriptor.model_validate(_descriptor(writeAdmission=admission))


def test_at_most_64_account_issuers_are_stated() -> None:
    issuers = [f"https://accounts-{index}.example.net" for index in range(65)]

    assert len(RegistryDescriptor.model_validate(_descriptor(accountIssuers=issuers[:64])).account_issuers) == 64
    with pytest.raises(ValidationError, match="64"):
        RegistryDescriptor.model_validate(_descriptor(accountIssuers=issuers))


_RETENTION = {"window_seconds": 2_592_000, "basis": "current_policy", "scope": "introduction_record"}


def test_a_registry_offering_rfqs_states_their_retention() -> None:
    descriptor = RegistryDescriptor.model_validate(
        _descriptor(rfqs={"offered": True, "retention": _RETENTION})
    )

    assert descriptor.to_wire()["rfqs"] == {"offered": True, "retention": _RETENTION}


@pytest.mark.parametrize(
    "rfqs",
    [
        {"offered": False, "retention": _RETENTION},
        {"offered": False, "retention": None},
        {"offered": True},
        {"offered": "false"},
        {},
        {"offered": True, "retention": _RETENTION | {"window_seconds": 0}},
        {"offered": True, "retention": _RETENTION | {"window_seconds": "2592000"}},
        {"offered": True, "retention": {"window_seconds": 2_592_000, "basis": "current_policy"}},
        {"offered": True, "retention": _RETENTION | {"note": "kept a month"}},
    ],
    ids=[
        "retention-while-not-offered",
        "null-retention-while-not-offered",
        "offered-without-retention",
        "offered-as-text",
        "nothing-stated",
        "zero-window",
        "window-as-text",
        "no-scope",
        "unknown-retention-field",
    ],
)
def test_the_rfqs_statement_is_refused_unless_offered_fixes_its_fields(rfqs: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match="rfqs"):
        RegistryDescriptor.model_validate(_descriptor(rfqs=rfqs))
