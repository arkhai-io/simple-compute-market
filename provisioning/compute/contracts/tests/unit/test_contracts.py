"""The family's contract models."""

import pytest
from pydantic import ValidationError
import compute_provisioning_contracts as contracts
from compute_provisioning_contracts import (
    ConnectivityHostKey,
    ConnectivityResult,
    HostKeyCaptureRequest,
    HostCreate,
    HostResponse,
    HostUpdate,
    LeaseTermination,
    RelayCreate,
    RelayGrantKeyActivate,
    RelayGrantKeyStage,
    RelayResponse,
)


def _termination(**overrides):
    return LeaseTermination(**overrides)


@pytest.mark.parametrize("version", ["1.0", "2.0", "2.1", "4.0"])
def test_a_model_of_another_major_is_refused_naming_the_supported_one(version):
    """A 2.x model names no scheduled host and carries a retired lease state,
    and a 1.x one the retired offering-mode spelling: each is refused by its
    version, naming the major this contract supports, never coerced."""
    with pytest.raises(ValidationError, match="supported majors: 3"):
        _termination(contract_version=version)


def test_a_model_of_the_supported_major_is_accepted():
    assert _termination().contract_version == "3.0"
    assert _termination(contract_version="3.1").contract_version == "3.1"


def _schedule(**overrides):
    return contracts.FulfillmentScheduleResponse(
        settlement_resource_id="resource-1",
        pool_id="pool-1",
        resource_kind="compute.gpu",
        provider="bare_metal.ansible",
        **overrides,
    )


def test_a_schedule_response_names_its_host_and_keeps_the_machine_in_its_attributes():
    response = _schedule(host_id="bm-host-1", attributes={"physical_host_id": "machine-1"})

    wire = response.model_dump(mode="json")
    assert wire["host_id"] == "bm-host-1"
    assert wire["attributes"]["physical_host_id"] == "machine-1"
    assert contracts.FulfillmentScheduleResponse.model_validate(wire) == response


def test_a_schedule_response_for_a_hostless_resource_omits_the_host():
    response = _schedule()

    wire = response.model_dump(mode="json")
    assert "host_id" not in wire
    assert contracts.FulfillmentScheduleResponse.model_validate(wire).host_id is None


def test_the_schedule_response_schema_still_names_the_host():
    """Omitting an absent host leaves the published schema whole."""
    schema = contracts.FulfillmentScheduleResponse.model_json_schema(mode="serialization")
    assert {"settlement_resource_id", "host_id", "attributes"} <= set(schema["properties"])


def test_the_lease_state_has_no_provisioning_failure():
    assert "provisioning_failed" not in {state.value for state in contracts.LeaseState}
    for retired in ("provisioning", "provisioning_failed"):
        with pytest.raises(ValueError, match="unsupported reservation state"):
            contracts.lease_state_for_reservation_state(retired)


#: A relay read as a service from ``marketplace-v0.3.0`` answers it: no
#: ``active_lease_count`` and no ``drained``. Documentation values only.
_RELAY_READ_WITHOUT_THE_DRAIN = {
    "id": "site-a",
    "label": "Site A buyers",
    "relay_addr": "relay.example.com",
    "relay_port": 7000,
    "vm_port_range_start": 6100,
    "vm_port_range_count": 100,
    "enabled": False,
    "token_configured": True,
    "grant_keys": {"active": None, "staged": None, "retired": []},
}


@pytest.mark.parametrize("missing", ["active_lease_count", "drained", "both"])
def test_a_relay_read_that_does_not_report_the_drain_is_refused(missing):
    """Both fields are required: a client reading a service that does not
    report them fails to parse, rather than reading an unknown as drained or
    not drained, since ``drained`` gates the removal of a relay server."""
    body = dict(_RELAY_READ_WITHOUT_THE_DRAIN, active_lease_count=0, drained=True)
    for field in (["active_lease_count", "drained"] if missing == "both" else [missing]):
        del body[field]

    with pytest.raises(ValidationError) as excinfo:
        RelayResponse.model_validate(body)

    assert {error["loc"] for error in excinfo.value.errors()} == {
        (field,) for field in ("active_lease_count", "drained") if field not in body
    }


def test_a_relay_read_reporting_the_drain_is_accepted():
    relay = RelayResponse.model_validate(
        dict(_RELAY_READ_WITHOUT_THE_DRAIN, active_lease_count=0, drained=True)
    )

    assert (relay.active_lease_count, relay.drained) == (0, True)


def test_a_staged_private_key_is_masked_in_the_model():
    """The request holds the key as a secret value: neither its repr nor its
    serialization shows it, so logging the model discloses nothing."""
    body = RelayGrantKeyStage(private_key="c3VwcGxpZWQta2V5")

    assert "c3VwcGxpZWQta2V5" not in repr(body)
    assert "c3VwcGxpZWQta2V5" not in body.model_dump_json()
    assert body.private_key.get_secret_value() == "c3VwcGxpZWQta2V5"


_RELAY_CREATE = {
    "relay_addr": "203.0.113.9",
    "relay_port": 7000,
    "vm_port_range_start": 6100,
    "vm_port_range_count": 10,
}


@pytest.mark.parametrize("relay_id", [None, ""], ids=["absent", "empty"])
def test_a_relay_create_names_its_relay(relay_id):
    """The identifier is how a repeated create is recognised, so a create
    without one is refused rather than given a generated one."""
    fields = dict(_RELAY_CREATE) if relay_id is None else dict(_RELAY_CREATE, id=relay_id)

    with pytest.raises(ValidationError, match="id"):
        RelayCreate(**fields)
    assert RelayCreate(**_RELAY_CREATE, id="site-a").id == "site-a"


@pytest.mark.parametrize("body", [{}, {"kid": ""}], ids=["absent", "empty"])
def test_an_activation_names_the_staged_key(body):
    with pytest.raises(ValidationError, match="kid"):
        RelayGrantKeyActivate(**body)
    assert RelayGrantKeyActivate(kid="k1").kid == "k1"


def test_no_contract_registers_a_lease():
    """No route writes a lease: commit records its window, provisioning its
    target at activation, and the lease lifecycle its release."""
    assert not hasattr(contracts, "LeaseRegistration")


def _lease_view(**overrides):
    fields = {
        "capacity_reservation_id": "res-7f3c",
        "deal_ref": {},
        "offering_mode": "vm",
        "executor_target": "tenant-1",
        "lease_start_utc": "2026-11-10T12:00:00Z",
        "lease_end_utc": "2026-12-10T12:00:00Z",
        "status": contracts.LeaseState.ACTIVE,
        **overrides,
    }
    return contracts.LeaseView(**fields)


def test_a_lease_view_carries_its_activation_instant_across_the_wire():
    view = _lease_view(activated_at_utc="2026-11-10T12:07:41.204118Z")

    wire = view.model_dump(mode="json")

    assert wire["contract_version"] == "3.0"
    assert wire["activated_at_utc"] == "2026-11-10T12:07:41.204118Z"
    assert contracts.LeaseView.model_validate(wire) == view


def test_a_lease_view_without_the_field_reads_as_no_activation_recorded():
    wire = _lease_view().model_dump(mode="json")
    del wire["activated_at_utc"]

    assert contracts.LeaseView.model_validate(wire).activated_at_utc is None


def test_a_lease_view_carries_its_activation_deadline_across_the_wire():
    view = _lease_view(activation_deadline_utc="2026-11-10T12:30:00Z")

    wire = view.model_dump(mode="json")

    assert wire["activation_deadline_utc"] == "2026-11-10T12:30:00Z"
    assert contracts.LeaseView.model_validate(wire) == view


def test_a_reader_of_the_current_major_reads_a_view_without_the_deadline():
    wire = _lease_view().model_dump(mode="json")
    del wire["activation_deadline_utc"]

    assert wire["contract_version"] == "3.0"
    assert contracts.LeaseView.model_validate(wire).activation_deadline_utc is None


_GPU_FIELDS = {"gpu_count": 8, "gpu_model": "H200"}
_CONNECTION = {"kind": "ssh", "version": 3, "public": {"ssh_host": "192.0.2.1"}}


@pytest.mark.parametrize("model", [HostCreate, HostUpdate])
def test_a_connection_stating_no_version_is_refused_naming_version(model):
    """A connection's version is required: nothing reads an unversioned
    submission as some default version."""
    unversioned = {key: value for key, value in _CONNECTION.items() if key != "version"}
    body = {"connection": unversioned}
    if model is HostCreate:
        body["host_id"] = "kvm1"

    with pytest.raises(ValidationError) as refused:
        model.model_validate(body)

    assert [(error["loc"], error["type"]) for error in refused.value.errors()] == [
        (("connection", "version"), "missing")
    ]


@pytest.mark.parametrize(
    "model, body",
    [
        (HostCreate, {"host_id": "kvm1", "connection": _CONNECTION}),
        (HostUpdate, {"enabled": False}),
        (
            HostResponse,
            {
                "host_id": "kvm1",
                "connection": {"kind": "ssh", "version": 1, "public": {}},
                "enabled": True,
                "pool_id": None,
                "created_at": "2026-10-28T00:00:00Z",
                "updated_at": "2026-10-28T00:00:00Z",
            },
        ),
    ],
    ids=["create", "update", "response"],
)
def test_a_host_model_ignores_gpu_fields(model, body):
    """A host describes no hardware: a body still carrying the GPU fields
    parses, and the model exposes and serializes neither."""
    parsed = model.model_validate({**body, **_GPU_FIELDS})

    assert parsed == model.model_validate(body)
    assert not set(_GPU_FIELDS) & set(type(parsed).model_fields)
    assert not set(_GPU_FIELDS) & set(parsed.model_dump(mode="json"))


def test_an_update_carrying_only_gpu_fields_sets_nothing():
    """An update naming only the GPU fields sets no field, so it changes
    nothing on the host."""
    assert HostUpdate.model_validate(_GPU_FIELDS).model_fields_set == set()

def test_connectivity_distinguishes_no_ssh_handshake_from_a_kind_that_presents_no_key():
    fields = dict(host="fixture", reachable=False, detail="unreachable")
    assert "host_key" not in ConnectivityResult(**fields).model_dump(mode="json")
    assert ConnectivityResult(**fields, host_key=None).model_dump(mode="json")["host_key"] is None
    observed = ConnectivityResult(
        **fields,
        host_key=ConnectivityHostKey(
            endpoint="[192.0.2.1]:22", pinned=False, presented="ssh-ed25519 SHA256:fixture",
        ),
    )
    assert observed.model_dump(mode="json")["host_key"]["presented"] == "ssh-ed25519 SHA256:fixture"


@pytest.mark.parametrize("value", ["", "SHA256:YWJj", "MD5:abcd", "SHA256:!invalid"])
def test_capture_rejects_malformed_fingerprints(value):
    with pytest.raises(ValueError, match="fingerprint"):
        HostKeyCaptureRequest(fingerprint=value)
