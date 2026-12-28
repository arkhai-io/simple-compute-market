"""Library integration of the shipped baseline editor against real files.

All tokens and addresses are deterministic public fixtures, never for a public network.
"""

import importlib.util
import json
from pathlib import Path
import stat
import subprocess
import sys
import tomllib

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "ansible/roles/relay-client/files/client_config.py"
spec = importlib.util.spec_from_file_location("client_config", MODULE)
client_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client_config)


def values():
    return {"serverAddr": "relay.example.invalid", "serverPort": 7000,
            "auth.token": "public-fixture-token", "webServer.port": 740}


def test_baseline_is_private_stable_and_preserves_proxy_blocks(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    assert client_config.prepare(config, values())
    first = tomllib.loads(config.read_text())
    assert stat.S_IMODE(config.stat().st_mode) == 0o600
    assert len(first["webServer"]["password"]) == 64
    assert first["webServer"]["addr"] == "127.0.0.1"
    assert first["webServer"]["port"] == 740
    assert not client_config.prepare(config, values())
    proxy = '# BEGIN ANSIBLE MANAGED RELAY PROXY tenant-example\n[[proxies]]\nname = "tenant-example"\nmetadatas.grant = "synthetic-grant"\n# END ANSIBLE MANAGED RELAY PROXY tenant-example\n'
    config.write_text(config.read_text() + proxy)
    changed = {**values(), "serverAddr": "relay-2.example.invalid", "auth.token": "rotated-fixture"}
    assert client_config.prepare(config, changed)
    assert config.read_text().endswith(proxy)
    data = tomllib.loads(config.read_text())
    assert data["serverAddr"] == changed["serverAddr"]
    assert data["auth"]["token"] == changed["auth.token"]
    assert data["webServer"]["password"] == first["webServer"]["password"]
    assert data["proxies"][0]["metadatas"]["grant"] == "synthetic-grant"
    assert not client_config.prepare(config, changed)
    assert client_config.credentials(config) == {"webServer.password": first["webServer"]["password"], "webServer.port": 740}


def test_a_client_naming_another_relay_is_pointed_at_the_jobs_and_keeps_its_proxies(tmp_path):
    """The command as the relay-client role runs it, the job's values on stdin
    and its answer on stdout, which the role reads as the task's change and so
    as the client's restart. The in-process editing is the test above's; what
    this adds is that contract, and the relay's port among the fields a job
    rewrites."""
    config = tmp_path / "frpc-buyers.toml"
    client_config.prepare(config, values())
    proxy = '# BEGIN ANSIBLE MANAGED RELAY PROXY tenant-example\n[[proxies]]\nname = "tenant-example"\nremotePort = 6100\n# END ANSIBLE MANAGED RELAY PROXY tenant-example\n'
    config.write_text(config.read_text() + proxy)
    jobs = {**values(), "serverAddr": "relay-r1.example.invalid", "serverPort": 7443,
            "auth.token": "relay-r1-fixture-token"}

    def run():
        return subprocess.run(
            [sys.executable, str(MODULE), "prepare", str(config)],
            input=json.dumps(jobs), capture_output=True, text=True, check=True,
        ).stdout.strip()

    assert run() == "changed"
    data = tomllib.loads(config.read_text())
    assert (data["serverAddr"], data["serverPort"], data["auth"]["token"]) == (
        "relay-r1.example.invalid", 7443, "relay-r1-fixture-token",
    )
    assert config.read_text().endswith(proxy)
    assert run() == "unchanged"


def test_each_host_has_its_own_password_and_mode_is_repaired(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    client_config.prepare(a, values())
    client_config.prepare(b, values())
    assert client_config.credentials(a) != client_config.credentials(b)
    a.chmod(0o644)
    assert not client_config.prepare(a, values())
    assert stat.S_IMODE(a.stat().st_mode) == 0o600


def run(action, config, stdin=None):
    """The command as the relay-client role runs it, values on stdin."""
    return subprocess.run(
        [sys.executable, str(MODULE), action, str(config)],
        input=None if stdin is None else json.dumps(stdin), capture_output=True, text=True, check=False,
    )


def test_the_check_names_each_differing_field_and_never_a_value(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    client_config.prepare(config, values())
    proxy = '# BEGIN ANSIBLE MANAGED RELAY PROXY tenant-example\n[[proxies]]\nname = "tenant-example"\nserverAddr = "proxy-field.example.invalid"\nmetadatas.grant = "synthetic-grant"\n# END ANSIBLE MANAGED RELAY PROXY tenant-example\n'
    config.write_text(config.read_text() + proxy)
    before = config.read_bytes()
    # A proxy block's own fields are not the baseline's.
    assert run("check", config, values()).stdout == "match\n"
    cases = {
        "serverAddr": {"serverAddr": "relay-2.example.invalid"},
        "serverPort": {"serverPort": 7443},
        "auth.token": {"auth.token": "rotated-fixture-token"},
        "webServer.port": {"webServer.port": 741},
        "serverAddr, auth.token": {"serverAddr": "relay-2.example.invalid", "auth.token": "rotated-fixture-token"},
    }
    for named, change in cases.items():
        checked = run("check", config, {**values(), **change})
        assert checked.returncode == 0, checked.stderr
        assert checked.stdout == named + "\n"
        for value in (*change.values(), "public-fixture-token", "relay.example.invalid"):
            assert str(value) not in checked.stdout + checked.stderr
    assert config.read_bytes() == before


def test_the_check_agrees_with_what_prepare_would_rewrite(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    client_config.prepare(config, values())
    text = config.read_text()
    edits = {
        "log.level": text.replace('log.level = "info"', 'log.level = "debug"'),
        "log.to": text.replace('log.to = "/var/log/frp/frpc-buyers.log"', 'log.to = "console"'),
        "log.maxDays": text.replace("log.maxDays = 30", "log.maxDays = 3"),
        "webServer.addr": text.replace('webServer.addr = "127.0.0.1"', 'webServer.addr = "0.0.0.0"'),
        "webServer.user": text.replace('webServer.user = "admin"', 'webServer.user = "root"'),
        "transport.tls.enable": text.replace("transport.tls.enable = true", "transport.tls.enable = false"),
        "webServer.password": "\n".join(line for line in text.splitlines() if not line.startswith("webServer.password")) + "\n",
        "auth.method": text.replace('auth.method = "token"\n', 'auth.method = "token"\nauth.method = "oidc"\n'),
    }
    for named, edited in edits.items():
        config.write_text(edited)
        assert client_config.check(config, values()) == [named]
        assert config.read_text() == edited
        assert client_config.prepare(config, values())
        assert client_config.check(config, values()) == []


def test_the_supplied_relay_address_is_taken_as_the_service_records_it(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    typed = {**values(), "serverAddr": " Relay.Example.Invalid "}
    client_config.prepare(config, typed)
    assert tomllib.loads(config.read_text())["serverAddr"] == "relay.example.invalid"
    assert client_config.check(config, values()) == []
    assert client_config.check(config, typed) == []
    # A file holding another spelling differs from what a grant passes.
    config.write_text(config.read_text().replace("relay.example.invalid", "Relay.Example.Invalid"))
    assert client_config.check(config, typed) == ["serverAddr"]


def test_the_check_of_a_host_with_no_baseline_writes_nothing(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    assert run("check", config, values()).stdout == "absent\n"
    assert not config.exists()


def test_the_relay_read_prints_the_address_and_port_and_never_the_token(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    client_config.prepare(config, values())
    config.write_text(config.read_text() + '# BEGIN ANSIBLE MANAGED RELAY PROXY tenant-example\n[[proxies]]\nname = "tenant-example"\nserverPort = 9\n# END ANSIBLE MANAGED RELAY PROXY tenant-example\n')
    before = config.read_bytes()
    read = run("dialled", config)
    assert read.returncode == 0, read.stderr
    assert json.loads(read.stdout) == [{"serverAddr": "relay.example.invalid", "serverPort": 7000}]
    assert "public-fixture-token" not in read.stdout + read.stderr
    assert config.read_bytes() == before
    for broken in ('serverPort = "7000"', "serverPort = 0", 'serverAddr = ""', "serverAddr", "serverPort"):
        key = broken.split(" ")[0]
        # A bare key stands for its line removed.
        config.write_text("\n".join(line for line in (
            (broken if " " in broken else None) if line.startswith(key + " ") else line
            for line in before.decode().splitlines()) if line is not None) + "\n")
        refused = run("dialled", config)
        assert refused.returncode != 0 and refused.stdout == "", broken
        assert "public-fixture-token" not in refused.stderr


def test_the_baseline_is_the_one_the_released_editor_writes(tmp_path):
    """A host prepared by marketplace 0.5.0 keeps its baseline under this
    editor, and the released editor would change nothing this one writes."""
    released = ROOT / "tests/fixtures/relay-client-0.5.0/client_config.py"

    def released_prepare(config):
        return subprocess.run([sys.executable, str(released), "prepare", str(config)],
                              input=json.dumps(values()), capture_output=True, text=True, check=True).stdout

    old, new = tmp_path / "old.toml", tmp_path / "new.toml"
    assert released_prepare(old) == "changed\n"
    before = old.read_bytes()
    assert not client_config.prepare(old, values())
    assert client_config.check(old, values()) == []
    assert old.read_bytes() == before
    assert client_config.prepare(new, values())
    assert released_prepare(new) == "unchanged\n"
    password = client_config.credentials(new)["webServer.password"]
    assert new.read_text() == before.decode().replace(client_config.credentials(old)["webServer.password"], password)


def test_a_pending_restart_keeps_every_endpoint_recorded_and_holds_no_secret(tmp_path):
    config = tmp_path / "frpc-buyers.toml"
    client_config.mark(config)
    assert client_config.pending_endpoints(config) == []
    client_config.prepare(config, values())
    first = {"serverAddr": "relay.example.invalid", "serverPort": 7000}
    client_config.mark(config)
    client_config.prepare(config, {**values(), "serverAddr": "relay-2.example.invalid"})
    client_config.mark(config)
    client_config.mark(config)
    second = {"serverAddr": "relay-2.example.invalid", "serverPort": 7000}
    assert client_config.pending_endpoints(config) == [first, second]
    assert client_config.dialled(config) == [second, first]
    record = client_config.pending_path(config)
    assert record.stat().st_mode & 0o777 == 0o600
    assert values()["auth.token"] not in record.read_text()


@pytest.mark.parametrize("text", [
    "", "{}", '{"version": 2, "endpoints": []}', '{"version": 1, "endpoints": {}}',
    '{"version": 1, "endpoints": [{"serverAddr": "", "serverPort": 7000}]}',
    '{"version": 1, "endpoints": [{"serverAddr": "relay.example.invalid", "serverPort": "7000"}]}',
    '{"version": true, "endpoints": []}', '{"version": 1.0, "endpoints": []}',
    '{"version": 1, "endpoints": [{"serverAddr": "relay.example.invalid", "serverPort": 7000}], "endpoints": []}',
    '{"version": 1, "endpoints": [{"serverAddr": "a.example.invalid", "serverAddr": "b.example.invalid", '
    '"serverPort": 7000}]}',
])
def test_a_damaged_pending_record_is_refused(tmp_path, text):
    config = tmp_path / "frpc-buyers.toml"
    client_config.prepare(config, values())
    client_config.pending_path(config).write_text(text)
    with pytest.raises(ValueError):
        client_config.dialled(config)
    with pytest.raises(ValueError):
        client_config.mark(config)
    assert client_config.pending_path(config).read_text() == text
