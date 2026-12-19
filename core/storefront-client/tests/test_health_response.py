"""The status model reads the fields a storefront reports and keeps the rest."""

from __future__ import annotations

import pytest
from market_identity import Identity

from storefront_client.fixtures.system_status import (
    build_identity_report,
    build_inactive_configured_entry,
    build_storefront_connection_status,
    validate_storefront_connection,
)
from storefront_client.models import (
    HealthResponse,
    IdentityReport,
    InactiveConfiguredPrincipal,
)

_ENTRY = build_inactive_configured_entry()


def test_the_parked_settlement_count_is_read_when_reported():
    status = HealthResponse.from_dict(
        {"status": "ok", "settlement_manual_required": 2, "custom": True}
    )

    assert status.settlement_manual_required == 2
    assert status.extra == {"custom": True}


def test_the_parked_settlement_count_is_absent_when_not_reported():
    status = HealthResponse.from_dict({"status": "ok"})

    assert status.settlement_manual_required is None
    assert "settlement_manual_required" not in status.extra


def test_the_loaded_storefront_connection_is_read_and_given_back():
    status = HealthResponse.from_dict(
        {"status": "ok", "storefront_connection": "sc_01JF8Q2W7KEXAMPLE"}
    )

    assert status.storefront_connection == "sc_01JF8Q2W7KEXAMPLE"
    assert "storefront_connection" not in status.extra
    assert status.to_dict() == {"status": "ok", "storefront_connection": "sc_01JF8Q2W7KEXAMPLE"}


def test_a_storefront_that_loaded_no_connection_or_omits_it_is_read_as_none():
    assert HealthResponse.from_dict({"status": "ok", "storefront_connection": None}).storefront_connection is None
    assert HealthResponse.from_dict({"status": "ok"}).storefront_connection is None


@pytest.mark.parametrize("connection", ["sc_01JF8Q2W7KEXAMPLE", None])
def test_the_fixture_s_status_is_one_the_client_reads_and_its_validator_accepts(connection):
    status = build_storefront_connection_status(connection)

    assert HealthResponse.from_dict(status).storefront_connection == connection
    assert validate_storefront_connection(status) == connection


@pytest.mark.parametrize("status", [{"status": "ok"}, {"status": "ok", "storefront_connection": ""}])
def test_the_fixture_refuses_a_status_omitting_the_connection_or_naming_an_empty_one(status):
    with pytest.raises(AssertionError):
        validate_storefront_connection(status)


def test_the_lifecycle_loops_are_read_when_reported():
    loops = {"publication": {"name": "publication", "state": "running", "last_outcome": None}}
    status = HealthResponse.from_dict({"status": "ok", "lifecycle": loops})

    assert status.lifecycle == loops
    assert "lifecycle" not in status.extra


def test_the_lifecycle_loops_are_absent_when_not_reported():
    assert HealthResponse.from_dict({"status": "ok"}).lifecycle is None


def test_the_time_section_is_read_in_either_mode():
    injected = HealthResponse.from_dict(
        {"status": "ok", "time": {"source": "injected", "now": 1794822300}}
    )
    wall = HealthResponse.from_dict({"status": "ok", "time": {"source": "wall"}})

    assert injected.time == {"source": "injected", "now": 1794822300}
    assert wall.time == {"source": "wall"}
    assert "time" not in injected.extra
    assert HealthResponse.from_dict({"status": "ok"}).time is None


def test_an_absent_identity_report_is_read_as_not_reported():
    status = HealthResponse.from_dict({"status": "ok"})

    assert status.identity is None
    assert "identity" not in status.extra


@pytest.mark.parametrize(
    "entries",
    [
        [],
        [_ENTRY, build_inactive_configured_entry(subject="first", cause="not_active")],
    ],
    ids=["empty", "two"],
)
def test_a_well_formed_identity_report_is_read(entries):
    status = HealthResponse.from_dict(
        {"status": "ok", "identity": build_identity_report(*entries)}
    )

    assert status.identity == IdentityReport(
        inactive_configured=tuple(
            InactiveConfiguredPrincipal(
                authority=entry["authority"],
                subject=entry["subject"],
                principal=Identity.model_validate(entry["principal"]),
                cause=entry["cause"],
            )
            for entry in entries
        )
    )
    assert "identity" not in status.extra


def _without(name: str) -> dict:
    return {key: value for key, value in _ENTRY.items() if key != name}


_ENTRY_0 = "identity.inactive_configured[0]"


@pytest.mark.parametrize(
    ("identity", "problem"),
    [
        pytest.param(None, "it is not an object", id="null"),
        pytest.param("none", "it is not an object", id="a-string"),
        pytest.param([], "it is not an object", id="a-list"),
        pytest.param({}, "identity.inactive_configured is not a list", id="no-list"),
        pytest.param(
            {"inactive_configured": None},
            "identity.inactive_configured is not a list",
            id="a-null-list",
        ),
        pytest.param(
            {"inactive_configured": {"operator": _ENTRY}},
            "identity.inactive_configured is not a list",
            id="an-object-list",
        ),
        pytest.param(
            {"inactive_configured": ["operator"]},
            f"{_ENTRY_0} is not an object",
            id="an-entry-not-an-object",
        ),
        pytest.param(
            {"inactive_configured": [_without("authority")]},
            f"{_ENTRY_0}.authority is missing or not a string",
            id="no-authority",
        ),
        pytest.param(
            {"inactive_configured": [{**_ENTRY, "authority": 5}]},
            f"{_ENTRY_0}.authority is missing or not a string",
            id="a-mistyped-authority",
        ),
        pytest.param(
            {"inactive_configured": [_without("subject")]},
            f"{_ENTRY_0}.subject is missing or not a string",
            id="no-subject",
        ),
        pytest.param(
            {"inactive_configured": [_without("principal")]},
            f"{_ENTRY_0}.principal is missing or not a principal",
            id="no-principal",
        ),
        pytest.param(
            {"inactive_configured": [_without("cause")]},
            f"{_ENTRY_0}.cause is missing or not a string",
            id="no-cause",
        ),
        pytest.param(
            {"inactive_configured": [{**_ENTRY, "principal": {"scheme": "ed25519"}}]},
            f"{_ENTRY_0}.principal is missing or not a principal",
            id="a-malformed-principal",
        ),
        pytest.param(
            {"inactive_configured": [{**_ENTRY, "cause": "pending"}]},
            f"{_ENTRY_0}.cause is 'pending', not never_bound or not_active",
            id="an-unknown-cause",
        ),
    ],
)
def test_a_present_but_malformed_identity_report_is_refused_naming_the_field(
    identity, problem
):
    with pytest.raises(ValueError) as refused:
        HealthResponse.from_dict({"status": "ok", "identity": identity})

    assert str(refused.value) == f"the status's identity field is malformed: {problem}"


def test_the_wire_form_is_every_reported_field_and_none_omitted():
    reported = {
        "status": "ok",
        "checks": {"database": "ok"},
        "chain_id": 31337,
        "lifecycle": {"publication": {"state": "running", "last_outcome": None}},
        "time": {"source": "wall"},
        "disclosures": {},
        "identity": build_identity_report(_ENTRY),
        "custom": {"nested": [1, 2]},
    }

    assert HealthResponse.from_dict(reported).to_dict() == reported


def test_the_wire_form_omits_an_identity_the_storefront_omitted():
    assert "identity" not in HealthResponse.from_dict({"status": "ok"}).to_dict()


def test_the_wire_form_adds_no_default_for_a_key_the_storefront_omitted():
    assert HealthResponse.from_dict({"status": "ok"}).to_dict() == {"status": "ok"}


def test_the_wire_form_keeps_a_field_the_storefront_sent_as_null():
    reported = {"status": "ok", "provisioning_contract_version": None, "pool_overrides": None}

    assert HealthResponse.from_dict(reported).to_dict() == reported


def test_a_status_built_in_code_gives_back_each_field_it_holds():
    assert HealthResponse(status="ok", chain_id=1).to_dict() == {
        "status": "ok",
        "checks": {},
        "chain_id": 1,
        "disclosures": {},
    }
