"""The maintenance read's verdicts, over the typed client and a doubled service.

The command reads through the real typed client, whose requests the doubled
authority admits as the service does; only the service's answers are
programmed. Every signer seed here (a repeated byte) is a deterministic
development key that must never be used on a public network, and the addresses
are documentation placeholders.

The doubled service deviates from the producer in one way: it can hold two
relays at one address and port, or answers that disagree with each other, which
the service's unique endpoint and a single state do not produce; the command's
refusals of them are what such tests show.
"""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import pytest
from compute_provisioning_client import ComputeProvisioningClient, maintenance_read
from compute_provisioning_contracts import RelayGrantKeys
from doubled_authority import DoubledAuthority
from market_identity import Ed25519Signer, TrustedIdentitySet

_OPERATOR_SEED = b"\x41" * 32
_CALLER = Ed25519Signer(_OPERATOR_SEED)
_AUTHORITY = Ed25519Signer(b"\x42" * 32)
_ADDR = "relay.example.com"


def _relay(relay_id, *, addr=_ADDR, port=7000, enabled=True, leases=0):
    return {
        "id": relay_id, "relay_addr": addr, "relay_port": port,
        "vm_port_range_start": 6100, "vm_port_range_count": 10,
        "enabled": enabled, "token_configured": True,
        "active_lease_count": leases, "drained": not enabled and leases == 0,
        "grant_keys": RelayGrantKeys().model_dump(),
    }


def _lease(port, host_id, *, released=False):
    return {
        "lease_id": f"lease-{port}", "remote_port": port, "host_id": host_id,
        "owner_kind": "reservation", "owner_id": f"owner-{port}",
        "allocated_at": "2030-01-01T00:00:00Z",
        "released_at": "2030-01-02T00:00:00Z" if released else None,
    }


class Service:
    """The doubled service's records: one host, relays, and their leases."""

    def __init__(self, *, enabled=False, relays=None, leases=None, host_id="host-1"):
        self.host_enabled = enabled
        self.host_id = host_id
        self.relays = relays if relays is not None else [_relay("relay-a")]
        self.leases = leases or {}
        self.authority = DoubledAuthority(_AUTHORITY, _CALLER, answer=self.answer)

    def answer(self, admission):
        path = admission.request.url.path
        if path.startswith("/api/v1/hosts/"):
            return {
                "host_id": self.host_id,
                "connection": {"kind": "ssh", "version": 1, "public": {}},
                "enabled": self.host_enabled, "pool_id": None,
                "created_at": "2030-01-01T00:00:00Z",
                "updated_at": "2030-01-01T00:00:00Z",
            }
        if path.rstrip("/") == "/api/v1/relays":
            return {"relays": self.relays}
        parts = path.split("/")
        if parts[-1] == "leases":
            return {"relay_id": parts[-2], "leases": self.leases.get(parts[-2], [])}
        (relay,) = [relay for relay in self.relays if relay["id"] == parts[-1]]
        return relay

    def client(self):
        return ComputeProvisioningClient(
            "http://provisioning.test", _CALLER, "admin",
            TrustedIdentitySet(identities=(_AUTHORITY.identity,)),
            transport=self.authority.transport,
        )


async def _host(service, *, addr=_ADDR, port=7000, run="relay-a"):
    async with service.client() as client:
        return await maintenance_read.host_verdict(
            client, host_id="host-1", run_relay_id=run,
            installed_relay_addr=addr, installed_relay_port=port,
        )


async def _relay_read(service, relay_id="relay-a"):
    async with service.client() as client:
        return await maintenance_read.relay_verdict(client, relay_id=relay_id)


async def test_a_disabled_host_named_by_no_lease_is_in_a_window():
    service = Service(
        relays=[_relay("relay-a", leases=1), _relay("relay-b", addr="other.example.com")],
        leases={"relay-a": [_lease(6100, "host-2"), _lease(6101, "host-1", released=True)]},
    )

    verdict = await _host(service, run="relay-b")

    assert verdict["window"] is True and verdict["reasons"] == []
    assert (verdict["host_id"], verdict["installed_relay_id"], verdict["run_relay_id"]) == (
        "host-1", "relay-a", "relay-b",
    )
    assert verdict["relays"] == [
        {"relay_id": "relay-a", "active_lease_count": 1, "drained": False,
         "leases_naming_host": 0, "unattributed_leases": 0},
        {"relay_id": "relay-b", "active_lease_count": 0, "drained": False,
         "leases_naming_host": 0, "unattributed_leases": 0},
    ]


async def test_an_enabled_host_is_refused_whatever_its_relay_holds():
    service = Service(enabled=True, relays=[_relay("relay-a", enabled=False)])

    verdict = await _host(service)

    assert verdict["window"] is False
    assert verdict["reasons"] == ["the host is enabled"]
    assert verdict["host_enabled"] is True


async def test_a_lease_naming_the_host_on_another_relay_is_refused():
    service = Service(
        relays=[_relay("relay-a", leases=1), _relay("relay-b", addr="other.example.com", leases=1)],
        leases={"relay-a": [_lease(6100, "host-2")], "relay-b": [_lease(6200, "host-1")]},
    )

    verdict = await _host(service)

    assert verdict["window"] is False
    assert verdict["reasons"] == ["1 active lease(s) name this host: relay-b port 6200"]


async def test_an_unattributed_lease_on_an_undrained_installed_relay_is_refused():
    service = Service(
        relays=[_relay("relay-a", leases=2)],
        leases={"relay-a": [_lease(6100, None), _lease(6101, None)]},
    )

    verdict = await _host(service)

    assert verdict["window"] is False
    assert verdict["reasons"] == [
        "2 active lease(s) on relay relay-a record no host (port 6100, 6101), "
        "and the relay is not drained; draining it would prove the window"
    ]


async def test_a_drained_installed_relay_proves_the_window_of_a_disabled_host():
    # The drained relay is the fallback: a lease elsewhere naming the host does
    # not use the tunnel the client holds to the relay it dials.
    service = Service(
        relays=[
            _relay("relay-a", enabled=False),
            _relay("relay-b", addr="other.example.com", leases=1),
        ],
        leases={"relay-b": [_lease(6200, "host-1")]},
    )

    verdict = await _host(service)

    assert verdict["window"] is True


@pytest.mark.parametrize(
    ("relays", "matching"),
    [
        ([_relay("relay-a", addr="other.example.com")], "none"),
        ([_relay("relay-a"), _relay("relay-b")], "relay-a, relay-b"),
    ],
)
async def test_an_installed_address_matching_no_one_relay_is_refused(relays, matching):
    verdict = await _host(Service(relays=relays))

    assert verdict["window"] is False and verdict["installed_relay_id"] is None
    (reason,) = verdict["reasons"]
    assert f"{_ADDR}:7000" in reason and reason.endswith(f"matching: {matching}")


async def test_the_installed_address_is_compared_as_the_service_records_it():
    verdict = await _host(Service(), addr=" Relay.Example.COM ")

    assert verdict["installed_relay_id"] == "relay-a"


async def test_a_run_relay_the_service_does_not_record_is_refused():
    verdict = await _host(Service(), run="relay-z")

    assert verdict["reasons"] == ["the service records no relay relay-z"]


async def test_an_answer_for_another_host_is_refused():
    verdict = await _host(Service(host_id="host-9"))

    assert verdict["reasons"] == [
        "the service answered the read of host host-1 with host host-9"
    ]


async def test_a_relay_answer_lacking_drained_is_refused():
    relay = _relay("relay-a")
    del relay["drained"]

    verdict = await _host(Service(relays=[relay]))

    assert verdict["window"] is False
    (reason,) = verdict["reasons"]
    assert "lacks a field" in reason and "drained" in reason


async def test_an_absent_host_is_refused_by_its_status():
    service = Service()
    service.authority = DoubledAuthority(_AUTHORITY, _CALLER, status=404, answer={"detail": "x"})

    verdict = await _host(service)

    assert verdict["reasons"] == ["the read of host host-1 was refused: HTTP 404"]


async def test_answers_that_disagree_about_the_drain_are_not_a_window():
    # A drain lifted between two reads of one verdict.
    drained = Service(
        relays=[_relay("relay-a", enabled=False)],
        leases={"relay-a": [_lease(6100, "host-2")]},
    )
    assert (await _host(drained))["reasons"] == [
        "relay relay-a reads drained and lists 1 active lease(s)"
    ]

    lifted = Service(relays=[_relay("relay-a")])
    answer = lifted.answer
    lifted.answer = lambda admission: (
        _relay("relay-a", enabled=False)
        if admission.request.url.path.endswith("/relays/relay-a") else answer(admission)
    )
    lifted.authority = DoubledAuthority(_AUTHORITY, _CALLER, answer=lifted.answer)
    assert (await _relay_read(lifted))["reasons"] == [
        "relay relay-a is not drained in the relay list"
    ]


async def test_a_drained_relay_and_its_shared_endpoint_records_are_a_window():
    service = Service(relays=[
        _relay("relay-a", enabled=False, port=7001),
        _relay("relay-b", enabled=False, port=7001),
        _relay("relay-c"),
    ])

    verdict = await _relay_read(service)

    assert verdict["window"] is True
    # The bind port is reported for the caller to hold to the frps it prepares.
    assert (verdict["relay_id"], verdict["relay_port"]) == ("relay-a", 7001)
    assert verdict["shared_relays"] == [{"relay_id": "relay-b", "drained": True}]


async def test_an_undrained_shared_endpoint_record_refuses_the_relay_window():
    service = Service(relays=[_relay("relay-a", enabled=False), _relay("relay-b")])

    verdict = await _relay_read(service)

    assert verdict["window"] is False
    assert verdict["reasons"] == [
        "relay relay-b, recorded at the same address and port, is not drained"
    ]


async def test_an_undrained_relay_is_refused_with_its_lease_count():
    verdict = await _relay_read(Service(relays=[_relay("relay-a", enabled=False, leases=2)]))

    assert verdict["reasons"] == [
        "relay relay-a is not drained (enabled: false, active leases: 2)"
    ]


def _command(tmp_path, monkeypatch, service, *, mode=0o600, encoded=None):
    credential = base64.urlsafe_b64encode(_OPERATOR_SEED).decode().rstrip("=")
    key_file = tmp_path / "administrator.key"
    key_file.write_text((encoded or credential) + "\n")
    key_file.chmod(mode)
    build = maintenance_read.provisioning_client
    monkeypatch.setattr(
        maintenance_read, "provisioning_client",
        lambda url, signer, authorities: build(
            url, signer, authorities, transport=service.authority.transport,
        ),
    )
    principal = f"ed25519:{_AUTHORITY.identity.identifier}"
    return credential, [
        "relay", "--relay", "relay-a", "--service-url", "http://provisioning.test",
        "--service-principal", principal, "--credential-file", str(key_file),
    ]


def test_the_command_prints_its_verdict_and_never_the_credential(
    tmp_path, monkeypatch, capsys
):
    service = Service(relays=[_relay("relay-a", enabled=False)])
    credential, argv = _command(tmp_path, monkeypatch, service)

    status = maintenance_read.main(argv)

    out, err = capsys.readouterr()
    assert status == 0
    assert json.loads(out)["window"] is True
    assert credential not in out + err
    assert [item.verified.principal for item in service.authority.admitted] == (
        [_CALLER.identity, _CALLER.identity]
    )


def test_the_command_exits_non_zero_on_a_refusal(tmp_path, monkeypatch, capsys):
    credential, argv = _command(tmp_path, monkeypatch, Service())

    status = maintenance_read.main(argv)

    out, err = capsys.readouterr()
    assert status == 1
    assert json.loads(out)["window"] is False
    assert credential not in out + err


@pytest.mark.parametrize(
    "fault", [{"mode": 0o644}, {"encoded": "not-a-key-" + "z" * 8}], ids=["readable", "malformed"]
)
def test_an_unusable_credential_file_refuses_before_any_request(
    tmp_path, monkeypatch, capsys, fault
):
    service = Service(relays=[_relay("relay-a", enabled=False)])
    credential, argv = _command(tmp_path, monkeypatch, service, **fault)

    status = maintenance_read.main(argv)

    out, err = capsys.readouterr()
    verdict = json.loads(out)
    assert status == 1 and verdict["window"] is False
    assert verdict["relay_id"] == "relay-a"
    assert fault.get("encoded", credential) not in out + err
    assert service.authority.admitted == []


def test_the_host_command_passes_what_it_was_asked(tmp_path, monkeypatch, capsys):
    service = Service()
    _, argv = _command(tmp_path, monkeypatch, service)
    argv = [
        "host", "--host", "host-1", "--relay", "relay-a",
        "--installed-relay-addr", _ADDR, "--installed-relay-port", "7000",
        *argv[3:],
    ]

    status = maintenance_read.main(argv)

    verdict = json.loads(capsys.readouterr().out)
    assert status == 0
    assert (verdict["host_id"], verdict["run_relay_id"], verdict["installed_relay_id"]) == (
        "host-1", "relay-a", "relay-a",
    )
    assert {item.verified.role for item in service.authority.admitted} == {"admin"}


@pytest.mark.parametrize("value", ["relative.key", "k" * 5000], ids=["relative", "not-a-path"])
def test_a_credential_file_value_naming_no_file_is_refused_unrepeated(
    tmp_path, monkeypatch, capsys, value
):
    _, argv = _command(tmp_path, monkeypatch, Service())
    argv[-1] = value

    status = maintenance_read.main(argv)

    out, err = capsys.readouterr()
    assert status == 1 and json.loads(out)["window"] is False
    assert value[-20:] not in out + err


# Host and relay preparation's tests fake this command from a committed file of
# its options and verdicts; the cases below hold that file to the command.
_PREPARATION_CONTRACT = json.loads(
    (Path(__file__).parents[3] / "iac" / "tests" / "maintenance_read_contract.json").read_text()
)


@pytest.mark.parametrize("subcommand", ["host", "relay"])
def test_preparation_tests_pass_the_options_the_command_takes(subcommand):
    (commands,) = [
        action for action in maintenance_read._parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    options = {
        option for action in commands.choices[subcommand]._actions
        for option in action.option_strings if option.startswith("--") and option != "--help"
    }
    arguments = _PREPARATION_CONTRACT["arguments"]
    assert options == set(arguments["common"] + arguments[subcommand])


async def test_preparation_tests_fake_the_host_verdict_the_command_returns():
    verdict = await _host(Service(enabled=False, relays=[_relay("relay-a", enabled=False)]))
    fixture = _PREPARATION_CONTRACT["verdicts"]["host"]
    assert verdict["window"] is True
    assert {key: type(value) for key, value in fixture.items() if key != "relays"} == {
        key: type(value) for key, value in verdict.items() if key != "relays"
    }
    assert set(fixture) == set(verdict)


async def test_preparation_tests_fake_the_relay_verdict_the_command_returns():
    service = Service(relays=[_relay("relay-a", enabled=False)])
    async with service.client() as client:
        verdict = await maintenance_read.relay_verdict(client, relay_id="relay-a")
    fixture = _PREPARATION_CONTRACT["verdicts"]["relay"]
    assert verdict["window"] is True
    assert {key: type(value) for key, value in verdict.items()} == {
        key: type(value) for key, value in fixture.items()
    }
