"""The steps of a first deployment change only what they are given, and nothing
that exists.

`kubectl`, `helm`, `ssh-keygen` and the storefront's CLI are a recorder here, whose
answers are the ones each step reads: which Secrets a namespace holds, and an exit
status. The registry is a loopback HTTP server. That the commands work against the
real programs is a deployment's to show.
"""

from __future__ import annotations

import http.server
import json
import shlex
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

import operator_release

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTEXT = "example-context"


class Programs:
    """Records each command run and answers it."""

    def __init__(self, secrets: tuple[str, ...] = (), failing: str = "") -> None:
        self.commands: list[list[str]] = []
        self._secrets = secrets
        self._failing = failing

    def run(self, command: list[str], check: bool = False, **_: object):
        self.commands.append(command)
        status = 1 if self._failing and self._failing in command else 0
        if check and status:
            raise subprocess.CalledProcessError(status, command, stderr="refused")
        output = ""
        if "current-context" in command:
            output = f"{CONTEXT}\n"
        elif "get" in command:
            output = "".join(f"secret/{name}\n" for name in self._secrets)
        return subprocess.CompletedProcess(command, status, output, "")

    def changes(self) -> list[list[str]]:
        """The commands that are not a read."""
        return [command for command in self.commands
                if "current-context" not in command and "get" not in command]


def run(programs: Programs, *arguments: str, without: str = "") -> int:
    absent = set(without.split())
    return operator_release.main(
        arguments, run=programs.run, which=lambda name: None if name in absent else f"/bin/{name}"
    )


@pytest.fixture
def seller(tmp_path: Path) -> Path:
    (tmp_path / "keys").mkdir()
    for name in ("keys/storefront.credential", "keys/provisioning.credential",
                 "keys/id_ed25519", "storefront.secrets.toml", "provisioning-values.yaml",
                 "storefront-values.yaml", "site-values.yaml"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("target, named", [
    ("seller-keys", "DIR"),
    ("seller-secrets", "DIR, NAMESPACE"),
    ("seller-install", "SELLER, DIR, NAMESPACE"),
    ("seller-check-host", "SELLER, NAMESPACE, HOST, HOST_USER, HOST_KEY"),
    ("registry-keys", "DIR"),
    ("registry-secrets", "DIR, NAMESPACE"),
    ("registry-install", "DIR, NAMESPACE"),
    ("registry-mint-key", "DIR, URL, NAME, SCOPE"),
])
def test_a_target_run_bare_refuses_whatever_the_environment_holds(
    target: str, named: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in named.split(", "):
        monkeypatch.setenv(name, "from-the-environment")
    # A run started by make hands its own variables on.
    monkeypatch.delenv("MAKEFLAGS", raising=False)
    monkeypatch.delenv("MAKEOVERRIDES", raising=False)

    result = subprocess.run(["make", "-C", str(REPO_ROOT), target], capture_output=True, text=True)

    assert result.returncode != 0
    assert f"ERROR: {named} not given; nothing was changed" in result.stderr


#: A value for each parameter, no two alike, with what a shell would read in some.
GIVEN = {
    "DIR": "/srv/a directory",
    "NAMESPACE": "example-namespace",
    "SELLER": "bare-metal",
    "HOST": "192.0.2.5",
    "HOST_PORT": "2222",
    "HOST_USER": "example-user",
    "HOST_KEY": "ssh-ed25519 AAAA+/=",
    "URL": "https://registry.example.com",
    "NAME": """the `buyer`'s "first" key; and, others""",
    "SCOPE": "write",
}


@pytest.mark.parametrize("target, step, parameters", [
    ("seller-keys", ["keys", "seller"], ["DIR"]),
    ("seller-secrets", ["secrets", "seller"], ["DIR", "NAMESPACE"]),
    ("seller-install", ["install", "seller"], ["SELLER", "DIR", "NAMESPACE"]),
    ("seller-check-host", ["check-host"],
     ["SELLER", "HOST", "HOST_PORT", "HOST_USER", "HOST_KEY", "NAMESPACE"]),
    ("registry-keys", ["keys", "registry"], ["DIR"]),
    ("registry-secrets", ["secrets", "registry"], ["DIR", "NAMESPACE"]),
    ("registry-install", ["install", "registry"], ["DIR", "NAMESPACE"]),
    ("registry-mint-key", ["mint-key"], ["DIR", "URL", "NAME", "SCOPE"]),
])
def test_a_target_hands_each_parameter_to_its_own_option(
    target: str, step: list[str], parameters: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HELM_CONTEXT", "exported-context")
    monkeypatch.delenv("MAKEFLAGS", raising=False)
    monkeypatch.delenv("MAKEOVERRIDES", raising=False)

    recipe = subprocess.run(
        ["make", "--no-print-directory", "-n", "-C", str(REPO_ROOT), target,
         *(f"{name}={GIVEN[name]}" for name in parameters)],
        capture_output=True, text=True, check=True,
    ).stdout

    options = [word for name in parameters
               for word in (f"--{name.lower().replace('_', '-')}", GIVEN[name])]
    if "NAMESPACE" in parameters:
        options += ["--context", "exported-context"]
    assert shlex.split(recipe) == ["python3", "scripts/operator_release.py", *step, *options]


def test_a_seller_s_keys_are_generated_in_a_directory_of_its_owner_s(tmp_path: Path) -> None:
    programs = Programs()

    assert run(programs, "keys", "seller", "--dir", str(tmp_path)) == 0

    keys = tmp_path / "keys"
    assert keys.stat().st_mode & 0o777 == 0o700
    assert [command[-1] for command in programs.commands] == [
        f"secret_file.v1:{keys}/storefront.credential",
        f"secret_file.v1:{keys}/provisioning.credential",
        f"secret_file.v1:{keys}/administrator.credential",
        f"{keys}/id_ed25519",
    ]


def test_an_existing_key_is_kept(seller: Path) -> None:
    programs = Programs()

    assert run(programs, "keys", "seller", "--dir", str(seller)) == 0

    assert [command[-1] for command in programs.commands] == [
        f"secret_file.v1:{seller}/keys/administrator.credential"
    ]


def test_either_storefront_s_cli_generates_the_keys(tmp_path: Path) -> None:
    programs = Programs()

    assert run(programs, "keys", "registry", "--dir", str(tmp_path),
               without="market-storefront") == 0

    assert programs.commands == [[
        "bare-metal-storefront", "administrator", "create-key",
        "--reference", f"secret_file.v1:{tmp_path}/keys/registry.credential",
    ]]


def test_keys_without_a_cli_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    programs = Programs()

    assert run(programs, "keys", "seller", "--dir", str(tmp_path),
               without="market-storefront bare-metal-storefront") == 1

    assert "market-storefront or bare-metal-storefront is not installed" in capsys.readouterr().err
    assert not (tmp_path / "keys").exists()


def test_a_directory_inside_the_checkout_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    programs = Programs()

    assert run(programs, "keys", "seller", "--dir", str(REPO_ROOT / "docs")) == 1

    assert "inside the checkout" in capsys.readouterr().err
    assert programs.commands == []


def test_each_missing_secret_is_created_from_its_file(seller: Path) -> None:
    programs = Programs(secrets=("storefront-identity", "provisioning-ssh"))

    assert run(programs, "secrets", "seller", "--dir", str(seller), "--namespace", "example") == 0

    create = ["kubectl", "--context", CONTEXT, "--namespace", "example",
              "create", "secret", "generic"]
    assert programs.changes() == [
        [*create, "storefront-runtime",
         f"--from-file=storefront.secrets.toml={seller}/storefront.secrets.toml"],
        [*create, "provisioning-identity",
         f"--from-file=credential={seller}/keys/provisioning.credential"],
        [*create, "provisioning-runtime", "--from-literal=config-provisioning-secrets.yml={}"],
    ]


def test_a_stated_provisioning_settings_file_is_used(seller: Path) -> None:
    (seller / "config-provisioning-secrets.yml").write_text("{}", encoding="utf-8")
    programs = Programs()

    run(programs, "secrets", "seller", "--dir", str(seller), "--namespace", "example")

    assert (f"--from-file=config-provisioning-secrets.yml={seller}/config-provisioning-secrets.yml"
            in [command[-1] for command in programs.changes()])


@pytest.mark.parametrize("arguments, missing", [
    (("secrets", "seller"), "storefront.secrets.toml"),
    (("install", "seller", "--seller", "vm"), "storefront-values.yaml"),
])
def test_a_missing_file_stops_a_step_before_it_starts(
    seller: Path, arguments: tuple[str, ...], missing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (seller / missing).unlink()
    programs = Programs()

    assert run(programs, *arguments, "--dir", str(seller), "--namespace", "example") == 1

    assert f"holds no {missing}; nothing was changed" in capsys.readouterr().err
    assert programs.commands == []


@pytest.mark.parametrize("kind, releases", [
    ("vm", [("vm-provisioning", "provisioning", "provisioning-values.yaml"),
            ("vm-storefront", "storefront", "storefront-values.yaml")]),
    ("bare-metal", [("site-provisioning", "provisioning", "site-values.yaml"),
                    ("seller", "bare-metal-storefront", "storefront-values.yaml")]),
])
def test_a_seller_s_releases_are_applied_in_order_each_awaited(
    seller: Path, kind: str, releases: list[tuple[str, str, str]]
) -> None:
    programs = Programs()

    assert run(programs, "install", "seller", "--seller", kind, "--dir", str(seller),
               "--namespace", "example", "--context", "other-context") == 0

    expected = []
    for name, chart, values in releases:
        expected += [
            ["helm", "--kube-context", "other-context", "--namespace", "example",
             "upgrade", "--install", name, str(REPO_ROOT / "helm/charts" / chart),
             "--values", str(seller / values)],
            ["kubectl", "--context", "other-context", "--namespace", "example",
             "rollout", "status", "deployment",
             "--selector", f"app.kubernetes.io/instance={name}"],
        ]
    assert programs.commands == expected


def test_a_release_that_does_not_start_stops_the_install(
    seller: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    programs = Programs(failing="rollout")

    assert run(programs, "install", "seller", "--seller", "vm", "--dir", str(seller),
               "--namespace", "example") == 1

    assert len(programs.changes()) == 2
    assert "vm-provisioning did not start" in capsys.readouterr().err


def test_every_release_s_chart_is_in_the_checkout() -> None:
    charts = {release.chart for releases in operator_release.RELEASES.values()
              for release in releases}

    assert all((operator_release.CHARTS / chart / "Chart.yaml").is_file() for chart in charts)


@pytest.mark.parametrize("stated, port, endpoint", [
    ((), "22", "192.0.2.5"),
    (("--host-port", "22"), "22", "192.0.2.5"),
    (("--host-port", "2222"), "2222", "[192.0.2.5]:2222"),
])
def test_a_host_is_checked_from_the_provisioning_service_s_container(
    stated: tuple[str, ...], port: str, endpoint: str
) -> None:
    programs = Programs()

    assert run(programs, "check-host", "--seller", "bare-metal", "--namespace", "example",
               "--host", "192.0.2.5", *stated, "--host-user", "ubuntu",
               "--host-key", "ssh-ed25519 AAAA") == 0

    command = programs.commands[-1]
    assert command[:8] == ["kubectl", "--context", CONTEXT, "--namespace", "example",
                           "exec", "deployment/site-provisioning", "--"]
    # The values are the script's own arguments, never part of its text.
    assert command[-5:] == ["sh", "192.0.2.5", port, "ubuntu", f"{endpoint} ssh-ed25519 AAAA"]


@pytest.mark.parametrize("port", ["0", "65536", "-1", "ssh", "22 "])
def test_a_port_that_is_not_one_is_refused(
    port: str, capsys: pytest.CaptureFixture[str]
) -> None:
    programs = Programs()

    assert run(programs, "check-host", "--seller", "vm", "--namespace", "example",
               "--host", "192.0.2.5", f"--host-port={port}", "--host-user", "ubuntu",
               "--host-key", "ssh-ed25519 AAAA") == 1

    assert "HOST_PORT is a port from 1 to 65535" in capsys.readouterr().err
    assert programs.commands == []


def test_the_check_compares_the_given_host_key_on_a_connection_of_its_own(tmp_path: Path) -> None:
    """The container's script, run here with a stand-in `ansible` that reports its
    arguments and the pins it was given."""
    ansible = tmp_path / "ansible"
    ansible.write_text(
        "#!/bin/sh\n"
        'for argument; do printf "%s\\n" "$argument"; done\n'
        'for argument; do case "$argument" in --ssh-common-args=*)\n'
        "  file=${argument#*UserKnownHostsFile=}; echo \"pins: $(cat \"${file%% *}\")\";; esac; done\n"
        "exit 4\n",
        encoding="utf-8",
    )
    ansible.chmod(0o755)

    result = subprocess.run(
        ["sh", "-c", operator_release.CHECK_HOST, "sh", "192.0.2.5", "2222", "a user",
         "[192.0.2.5]:2222 ssh-ed25519 $(id)"],
        capture_output=True, text=True, env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
    )

    assert result.returncode == 4
    lines = result.stdout.splitlines()
    assert lines[lines.index("-i") + 1] == "192.0.2.5,"
    assert lines[lines.index("-e") + 1] == "ansible_port=2222"
    assert lines[lines.index("-u") + 1] == "a user"
    assert "pins: [192.0.2.5]:2222 ssh-ed25519 $(id)" in lines
    # Without it a check reuses the connection an earlier one left open.
    assert any("-o ControlPath=none" in line for line in lines)


def test_a_host_that_cannot_be_reached_fails_the_check() -> None:
    assert run(Programs(failing="exec"), "check-host", "--seller", "vm", "--namespace", "example",
               "--host", "192.0.2.5", "--host-user", "ubuntu", "--host-key", "k") == 1


class Registry(http.server.BaseHTTPRequestHandler):
    """Answers a mint as the registry does, and redirects one under `/moved`."""

    requests: list[tuple[str, str, dict]]

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append((self.path, self.headers["Authorization"], body))
        if self.path.startswith("/dropped"):
            # The connection closes with no answer.
            return
        if self.path.startswith("/moved"):
            self.send_response(302)
            self.send_header("Location", "/admin/api-keys")
            self.end_headers()
            return
        admitted = self.headers["Authorization"] == "Bearer example-admin-key"
        self.send_response(201 if admitted else 401)
        self.end_headers()
        self.wfile.write(b'{"key": "example-minted-key"}' if admitted else b'{"detail": "no"}')

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def registry() -> Iterator[tuple[str, list[tuple[str, str, dict]]]]:
    handler = type("Handler", (Registry,), {"requests": []})
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", handler.requests
    server.shutdown()
    thread.join()
    server.server_close()


def _mint(directory: Path, url: str, scope: str = "read") -> int:
    return run(Programs(), "mint-key", "--dir", str(directory), "--url", url,
               "--name", "example buyer", "--scope", scope)


@pytest.mark.parametrize("stated", ["'example-admin-key'", '"example-admin-key"',
                                    "example-admin-key"])
def test_a_key_is_minted_with_the_file_s_administrator_key(
    tmp_path: Path, registry, stated: str, capsys: pytest.CaptureFixture[str]
) -> None:
    url, requests = registry
    (tmp_path / "config-secret.env").write_text(
        f"REGISTRY_BOOTSTRAP_API_KEY='other'\nREGISTRY_ADMIN_API_KEY={stated}\n", encoding="utf-8"
    )

    assert _mint(tmp_path, url + "/") == 0

    assert requests == [("/admin/api-keys", "Bearer example-admin-key",
                         {"name": "example buyer", "scope": "read"})]
    output = capsys.readouterr().out
    assert "example-minted-key" in output
    assert "example-admin-key" not in output


def test_a_refused_mint_names_the_answer_and_not_the_key(
    tmp_path: Path, registry, capsys: pytest.CaptureFixture[str]
) -> None:
    url, _ = registry
    (tmp_path / "config-secret.env").write_text(
        "REGISTRY_ADMIN_API_KEY='example-wrong-key'\n", encoding="utf-8"
    )

    assert _mint(tmp_path, url) == 1

    error = capsys.readouterr().err
    assert "answered 401" in error
    assert "example-wrong-key" not in error


def test_a_redirect_is_not_followed_with_the_administrator_key(tmp_path: Path, registry) -> None:
    url, requests = registry
    (tmp_path / "config-secret.env").write_text(
        "REGISTRY_ADMIN_API_KEY='example-admin-key'\n", encoding="utf-8"
    )

    assert _mint(tmp_path, f"{url}/moved") == 1

    assert [path for path, _, _ in requests] == ["/moved/admin/api-keys"]


def test_a_lost_answer_says_a_key_may_have_been_minted(
    tmp_path: Path, registry, capsys: pytest.CaptureFixture[str]
) -> None:
    url, requests = registry
    (tmp_path / "config-secret.env").write_text(
        "REGISTRY_ADMIN_API_KEY='example-admin-key'\n", encoding="utf-8"
    )

    assert _mint(tmp_path, f"{url}/dropped") == 1

    assert len(requests) == 1
    error = capsys.readouterr().err
    assert "may have minted a key named 'example buyer'" in error
    assert "example-admin-key" not in error


@pytest.mark.parametrize("url", ["registry.example.com", "ftp://registry.example.com",
                                 "http://127.0.0.1:80a", "https://"])
def test_a_url_that_is_not_one_is_refused(
    tmp_path: Path, url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "config-secret.env").write_text(
        "REGISTRY_ADMIN_API_KEY='example-admin-key'\n", encoding="utf-8"
    )

    assert _mint(tmp_path, url) == 1

    assert "URL is an http or https URL" in capsys.readouterr().err


@pytest.mark.parametrize("scope, settings, refusal", [
    ("admin", "REGISTRY_ADMIN_API_KEY='k'\n", "SCOPE is read or write"),
    ("read", "REGISTRY_ADMIN_API_KEY=''\n", "states no REGISTRY_ADMIN_API_KEY"),
])
def test_a_mint_that_cannot_be_made_is_refused_before_it_is_sent(
    tmp_path: Path, registry, scope: str, settings: str, refusal: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url, requests = registry
    (tmp_path / "config-secret.env").write_text(settings, encoding="utf-8")

    assert _mint(tmp_path, url, scope) == 1

    assert refusal in capsys.readouterr().err
    assert requests == []
