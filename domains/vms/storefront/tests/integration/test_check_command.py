"""`market-storefront check` reports every readiness check and writes nothing.

Application integration: the command runs in process over the configuration and
secret overlay `--config` and `--secrets-file` name, a rendered
``storefront.json`` and an overlay holding the registry key, the payments key
and the dispute credential, its credential a file as a deployment mounts it.
The fixed configuration directory holds a decoy with other values, which no case
run in process reports; that those files are not read at all is shown by the
case run in a process of its own. Only the command module's factories are replaced: ``payments_transport`` and
``mediation_transport``, the network under the real payments and mediation
clients; ``registry_transport``, a registry that signs its answer to the
write-key check as the registry the configuration pins; and
``storefront_transport``, the running storefront's health route, recorded by the
URL it was reached at. The settlement preflight runs as ``settlement status``
runs it, over contact exchange and Arkhai payments, which need no chain. The
watched tree is the temporary directory holding those files, the decoy, and the
home and XDG data, state and cache directories the case points there. After
every case that tree is exactly as it was, entry by entry, names, modes, bytes
and modification times. Every case run in process asserts each request the
doubled services received, so nothing was sent but the checks' own reads.

Every key, principal and URL here is a development fixture, never used on a
public network.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
import tomlkit
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_config.config_loader import set_user_config_path
from market_identity import Ed25519Signer, sign_market_response, stated_request_binding, verify_market_request
from typer.testing import CliRunner

import market_storefront.cli as cli
from tests.credential_files import credential_file

_SEED = b"\x81" * 32
SELLER = Ed25519Signer(_SEED)
REGISTRY = Ed25519Signer(b"\x82" * 32)
SERVICE = Ed25519Signer(b"\x83" * 32)
REGISTRY_URL = "http://registry.test:8080"
STOREFRONT_URL = "http://seller.test:8001"
#: The ``base_url`` the configuration file states.
BASE_URL = "http://seller-configured.test:8001"
PAYMENTS_URL = "https://127.0.0.1:8443"
MEDIATION_ORIGIN = "https://127.0.0.1:8444"
PAYMENTS_KEY = "sk_test_vm_check_canary"
MEDIATION_KEY = "vm-check-mediation-canary"
REGISTRY_KEY = "rk_test_vm_check_canary"
ACCOUNT = "00000000-0000-4000-8000-0000000000b2"
CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
CONTACT = {
    "enabled": True,
    "contact_payload": {"email": "seller@vm-check-test.invalid"},
    "profiles": {"default": {"channel": "email", "terms": "Test introduction."}},
    "retention_seconds": 60,
    "retention_sweep_interval_seconds": 3600,
}

runner = CliRunner()


def _principal(signer: Ed25519Signer) -> dict[str, str]:
    return signer.identity.model_dump(mode="json")


def _payments() -> dict[str, Any]:
    return {
        "enabled": True, "service_url": PAYMENTS_URL,
        "service_identity": _principal(SERVICE),
        "fee_bps": 250, "livemode": False, "api_key": PAYMENTS_KEY,
    }


def _dispute_credential() -> dict[str, Any]:
    authority = MediationContractFake().authority
    return {
        "interface": authority["interface"], "origin": MEDIATION_ORIGIN,
        "account": authority["account"], "record_key": authority["record_key"],
        "api_key": MEDIATION_KEY,
    }


def _tree(root: Path) -> dict[str, tuple[int, int, bytes | None]]:
    """``root`` and every path under it, with its mode, modification time and,
    for a file, its bytes."""
    return {
        str(path.relative_to(root)): (
            path.stat().st_mode,
            path.stat().st_mtime_ns,
            path.read_bytes() if path.is_file() else None,
        )
        for path in [root, *sorted(root.rglob("*"))]
    }


class _World:
    """What the command reached: each service's requests, by service."""

    def __init__(self) -> None:
        self.sent: dict[str, list[tuple[str, str]]] = {
            "payments": [], "mediation": [], "registry": [], "storefront": [],
        }

    def registry(self, status: int = 200, body: dict[str, Any] | None = None):
        """The pinned registry, answering the write-key check as a test programs
        it, signed over the request as the registry signs every answer."""
        body = body or {"granted": True, "scope": "write", "key_id": 7, "write_key_required": False}

        def answer(request: httpx.Request) -> httpx.Response:
            self.sent["registry"].append((request.method, request.url.path))
            assert verify_market_request(
                method=request.method, headers=request.headers, body=request.content
            ).request is not None
            assert request.headers["Authorization"] == f"Bearer {REGISTRY_KEY}"
            content = json.dumps(body).encode()
            signature = sign_market_response(
                signer=REGISTRY, status=status, body=content,
                request=stated_request_binding(method=request.method, headers=request.headers),
                created=injected_time.now(),
            )
            return httpx.Response(
                status, content=content,
                headers={"content-type": "application/json", **signature.headers},
            )

        return answer

    def payments(self, status: int = 200):
        def answer(request: httpx.Request) -> httpx.Response:
            self.sent["payments"].append((request.method, request.url.path))
            if status == 200:
                return httpx.Response(200, json={"available": {"USD/6": "0"}, "held": []})
            # The refusal's text carries the key, to show it never reaches the output.
            return httpx.Response(status, json={"code": "caller_not_authorized", "message": PAYMENTS_KEY})

        return answer

    def mediation(self, request: httpx.Request) -> httpx.Response:
        self.sent["mediation"].append((request.method, request.url.path))
        return httpx.Response(200, json={"cases": [], "next_after": "", "has_more": False})

    def storefront(self, status: int | None = 200, content: bytes | None = None):
        """The storefront's health route, answering ``status`` with ``content``,
        or its health response where none is given, or no answer at all where
        ``status`` is ``None``."""

        def answer(request: httpx.Request) -> httpx.Response:
            url = request.url
            self.sent["storefront"].append((request.method, f"{url.scheme}://{url.netloc.decode()}{url.path}"))
            if status is None:
                raise httpx.ConnectError("connection refused", request=request)
            if content is not None:
                return httpx.Response(status, content=content, headers={"content-type": "application/json"})
            if status == 200:
                return httpx.Response(200, json={"status": "ok", "checks": {}})
            return httpx.Response(status, json={"detail": "starting"})

        return answer


def _home_in(monkeypatch, root: Path) -> None:
    """Point the home directory and the XDG data, state and cache directories
    under ``root``, so anything written to them is in the watched tree."""
    for variable, name in (
        ("HOME", "home"), ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"), ("XDG_CACHE_HOME", "cache"),
    ):
        (root / name).mkdir()
        monkeypatch.setenv(variable, str(root / name))


class _Operator:
    """The operator's own files: the rendered public configuration, the secret
    overlay and the credential."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.config = root / "operator" / "storefront.json"
        self.secrets = root / "operator" / "storefront.secrets.toml"
        self.credential = root / "storefront.credential"

    @property
    def arguments(self) -> list[str]:
        return ["--config", str(self.config), "--secrets-file", str(self.secrets)]

    def edit_config(self, **sections: Any) -> None:
        document = json.loads(self.config.read_text(encoding="utf-8"))
        document.update(sections)
        self.config.write_text(json.dumps(document), encoding="utf-8")


@pytest.fixture
def configured(tmp_path, monkeypatch):
    """Write the storefront's files and point the fixed configuration directory
    at a decoy."""

    _home_in(monkeypatch, tmp_path)

    def configure(*, payments: bool, case: str | None) -> _Operator:
        operator = _Operator(tmp_path)
        operator.config.parent.mkdir()
        settlement: dict[str, Any] = {
            "schema_version": 1, "priority": ["contact-exchange.v1"], "contact": CONTACT,
        }
        overlay: dict[str, Any] = {"registry": {"auth": {REGISTRY_URL: REGISTRY_KEY}}}
        if payments:
            settlement["priority"].append("arkhai.payments.v1")
            public_payments = _payments()
            api_key = public_payments.pop("api_key")
            settlement["arkhai_payments"] = public_payments
            overlay["Settlement"] = {"arkhai_payments": {"api_key": api_key}}
            overlay["DisputeCredential"] = [_dispute_credential()]
        operator.config.write_text(
            json.dumps({
                "base_url": BASE_URL,
                "Settlement": settlement,
                "registry": {
                    "urls": [REGISTRY_URL],
                    "authorities": {
                        REGISTRY_URL: {"authority": "registry", "principals": [_principal(REGISTRY)]}
                    },
                },
                "Identity": {
                    "principal": _principal(SELLER),
                    "credential_file": credential_file(tmp_path, _SEED),
                },
                "StorefrontConnection": (
                    {"installed": {"connection": CONNECTION, "case": case}} if case else {}
                ),
            }),
            encoding="utf-8",
        )
        operator.secrets.write_text(tomlkit.dumps(overlay), encoding="utf-8")
        decoy = tmp_path / "decoy" / "arkhai"
        decoy.mkdir(parents=True)
        (decoy / "storefront.toml").write_text('base_url = "http://decoy.test:1"\n', encoding="utf-8")
        (decoy / "storefront.secrets.toml").write_text(
            f'[registry.auth]\n"{REGISTRY_URL}" = "rk_decoy"\n', encoding="utf-8"
        )
        monkeypatch.setenv("XDG_CONFIG_HOME", str(decoy.parent))
        return operator

    return configure


def _invoke(
    monkeypatch, world: _World, operator: _Operator, *, registry=None, payments=None,
    storefront=None, arguments=(), storefront_url: str | None = STOREFRONT_URL,
):
    monkeypatch.setattr(cli, "payments_transport", lambda: httpx.MockTransport(payments or world.payments()))
    monkeypatch.setattr(cli, "mediation_transport", lambda: httpx.MockTransport(world.mediation))
    monkeypatch.setattr(cli, "registry_transport", lambda: httpx.MockTransport(registry or world.registry()))
    monkeypatch.setattr(
        cli, "storefront_transport", lambda: httpx.MockTransport(storefront or world.storefront())
    )
    url = ["--storefront-url", storefront_url] if storefront_url else []
    return runner.invoke(cli.app, ["check", *operator.arguments, *url, *arguments])


def _checks(result) -> dict[str, dict[str, Any]]:
    document = json.loads(result.stdout)
    assert [entry["name"] for entry in document["checks"]] == [
        "payments", "mediation", "settlement", "registry_write", "endpoint", "payout",
    ]
    assert document["report"] == {"status": "not_requested"}
    return {entry["name"]: entry for entry in document["checks"]}


def _outcome(entry: dict[str, Any]) -> tuple[str, str]:
    return entry["status"], entry["code"]


def _secrets_absent(output: str) -> None:
    for secret in (PAYMENTS_KEY, MEDIATION_KEY, REGISTRY_KEY):
        assert secret not in output


CHECK = ("POST", "/api/v1/write-access/check")
HEALTH = ("GET", f"{STOREFRONT_URL}/health")
BALANCE = ("GET", f"/balances/{ACCOUNT}")
#: The Mediation access check's one read: the respondent listing.
RESPONDENT = ("GET", "/respondent")


def _sent(*, payments=(), mediation=(), registry=(CHECK,), storefront=(HEALTH,)) -> dict[str, list]:
    return {
        "payments": list(payments), "mediation": list(mediation),
        "registry": list(registry), "storefront": list(storefront),
    }


def test_an_introductions_storefront_runs_no_paid_check_and_writes_nothing(monkeypatch, configured):
    operator = configured(payments=True, case="introductions")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    for name in ("payments", "mediation", "payout"):
        assert (checks[name]["status"], checks[name]["code"]) == ("not_run", "not_applicable")
    assert checks["settlement"]["status"] == "ok"
    assert checks["registry_write"]["status"] == "ok"
    assert checks["registry_write"]["registries"] == [
        {"registry": REGISTRY_URL, "status": "ok", "code": "ok", "action": None, "write_key_required": False}
    ]
    assert checks["endpoint"]["status"] == "ok"
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_paid_storefront_runs_every_check_it_supplies(monkeypatch, configured):
    operator = configured(payments=True, case="paid")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    for name in ("payments", "mediation", "settlement", "registry_write", "endpoint"):
        assert (checks[name]["status"], checks[name]["code"]) == ("ok", "ok"), name
    # The payout check is the connection service's, which this composition
    # does not supply.
    assert (checks["payout"]["status"], checks["payout"]["code"]) == ("not_run", "not_supplied")
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_refused_payments_check_exits_one_printing_every_check_and_no_credential(
    monkeypatch, configured
):
    operator = configured(payments=True, case="paid")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, payments=world.payments(403), arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert (checks["payments"]["status"], checks["payments"]["code"]) == ("failed", "refused")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["payments"]
    _secrets_absent(result.output)
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    assert _tree(operator.root) == before


def test_a_settlement_section_that_does_not_resolve_fails_as_configuration(monkeypatch, configured):
    """Arkhai payments configured but absent from the priority, and no
    connection: the settlement preflight cannot resolve the section, and is the
    only check that fails, the Payments check waiting on its account."""
    operator = configured(payments=True, case=None)
    world = _World()

    operator.edit_config(Settlement={
        "schema_version": 1, "priority": ["contact-exchange.v1"], "contact": CONTACT,
        "arkhai_payments": {key: value for key, value in _payments().items() if key != "api_key"},
    })
    before = _tree(operator.root)

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["settlement"]) == ("failed", "configuration")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["settlement"]
    assert _outcome(checks["mediation"]) == ("ok", "ok")
    assert _outcome(checks["payments"]) == ("not_run", "input_not_given")
    _secrets_absent(result.output)
    assert world.sent == _sent(mediation=[RESPONDENT])
    assert _tree(operator.root) == before


def test_a_payments_check_without_its_account_is_not_run(monkeypatch, configured):
    operator = configured(payments=True, case="paid")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    assert _outcome(checks["payments"]) == ("not_run", "input_not_given")
    assert world.sent == _sent(mediation=[RESPONDENT])
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


@pytest.mark.parametrize(
    "status, content, code",
    [
        (None, None, "unreachable"),
        (503, None, "service_error"),
        (200, b"<html>not the storefront</html>", "service_error"),
        (200, b'["ok"]', "service_error"),
        (200, b'{"status": 7, "checks": {}}', "service_error"),
    ],
    ids=["no-answer", "error-answer", "not-json", "not-an-object", "not-the-shape"],
)
def test_an_endpoint_that_does_not_answer_healthy_fails_naming_the_input(
    monkeypatch, configured, status, content, code
):
    operator = configured(payments=False, case=None)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, storefront=world.storefront(status, content))

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["endpoint"]) == ("failed", code)
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["endpoint"]
    assert "--storefront-url" in checks["endpoint"]["action"]
    assert STOREFRONT_URL not in checks["endpoint"]["action"]
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_without_the_storefront_url_flag_the_configured_base_url_is_checked(monkeypatch, configured):
    operator = configured(payments=False, case=None)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, storefront_url=None)

    assert result.exit_code == 0, result.output
    assert world.sent == _sent(storefront=[("GET", f"{BASE_URL}/health")])
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


@pytest.mark.parametrize(
    "status, content",
    [(None, None), (503, None), (200, b"<html>not the storefront</html>")],
    ids=["no-answer", "error-answer", "not-json"],
)
def test_a_failed_endpoint_check_prints_no_credential_from_its_url(
    monkeypatch, configured, status, content
):
    operator = configured(payments=False, case=None)
    world = _World()
    url = "http://placeholder-user:placeholder-password@seller.test:9000/?token=placeholder-token"

    result = _invoke(
        monkeypatch, world, operator, storefront=world.storefront(status, content),
        storefront_url=url,
    )

    assert result.exit_code == 1, result.output
    endpoint = _checks(result)["endpoint"]
    assert endpoint["status"] == "failed"
    assert "--storefront-url" in endpoint["action"]
    assert "placeholder" not in result.output


def test_a_malformed_account_is_refused_before_anything_is_sent(monkeypatch, configured):
    operator = configured(payments=True, case="paid")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", "not-an-account"])

    assert result.exit_code == 2, result.output
    assert "--account" in result.output
    assert world.sent == _sent(registry=(), storefront=())
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_connection_section_that_does_not_validate_exits_two_before_anything_is_sent(
    monkeypatch, configured
):
    operator = configured(payments=False, case=None)
    world = _World()

    operator.edit_config(
        StorefrontConnection={"installed": {"connection": CONNECTION, "case": "not-a-case"}}
    )
    before = _tree(operator.root)

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    _secrets_absent(result.output)
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


def test_a_paid_schedule_that_can_renew_nothing_exits_two_naming_both_settings(monkeypatch, configured):
    operator = configured(payments=True, case="paid")
    operator.edit_config(StorefrontConnection={
        "payout_probe_interval_seconds": 49.25,
        "payout_probe_timeout_seconds": 11.5,
        "installed": {"connection": CONNECTION, "case": "paid"},
    })
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    _refused_before_anything(
        result,
        world,
        "StorefrontConnection.payout_probe_interval_seconds",
        "StorefrontConnection.payout_probe_timeout_seconds",
    )
    assert "49.25" not in result.output and "11.5" not in result.output
    assert _tree(operator.root) == before


def test_a_paid_connection_taking_no_arkhai_payments_fails_payments_and_mediation(monkeypatch, configured):
    operator = configured(payments=False, case="paid")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    for name in ("payments", "mediation"):
        assert _outcome(checks[name]) == ("failed", "configuration"), name
        assert "Arkhai payments" in checks[name]["action"]
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["payments", "mediation"]
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_credential_that_is_not_the_configured_principal_s_fails_the_registry_check(
    monkeypatch, configured
):
    operator = configured(payments=False, case=None)
    credential_file(operator.root, b"\x99" * 32)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["registry_write"]) == ("failed", "configuration")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["registry_write"]
    assert world.sent == _sent(registry=())
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_the_credential_file_flag_names_the_credential_signed_with(monkeypatch, configured):
    operator = configured(payments=False, case=None)
    credential_file(operator.root, b"\x99" * 32)
    exported = operator.root / "exported"
    exported.mkdir()
    credential = credential_file(exported, _SEED)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--credential-file", credential])

    assert result.exit_code == 0, result.output
    assert _outcome(_checks(result)["registry_write"]) == ("ok", "ok")
    assert world.sent == _sent()
    assert _tree(operator.root) == before


def _refused_before_anything(result, world: _World, *named: str) -> None:
    assert result.exit_code == 2, result.output
    # The usage error wraps its message in a box; compare without its framing.
    text = "".join(result.output.replace("│", "").split())
    for name in named:
        assert "".join(name.split()) in text, result.output
    assert world.sent == _sent(registry=(), storefront=())
    _secrets_absent(result.output)


@pytest.mark.parametrize("problem", ["missing overlay", "unparsable overlay", "missing credential"])
def test_an_input_the_command_cannot_read_is_refused_before_any_check(
    monkeypatch, configured, problem
):
    operator = configured(payments=False, case=None)
    if problem == "missing overlay":
        operator.secrets.unlink()
        named = str(operator.secrets)
    elif problem == "unparsable overlay":
        operator.secrets.write_text(f'[registry.auth]\nkey = "{REGISTRY_KEY}\n', encoding="utf-8")
        named = "cannot be parsed as TOML"
    else:
        operator.credential.unlink()
        named = "is not a readable file"
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    _refused_before_anything(result, world, named)
    assert _tree(operator.root) == before


def test_a_path_setting_that_names_no_file_here_is_refused_naming_it(monkeypatch, configured):
    operator = configured(payments=True, case="paid")
    settlement = json.loads(operator.config.read_text(encoding="utf-8"))["Settlement"]
    settlement["arkhai_payments"]["ca_bundle_path"] = "/nonexistent/ca.pem"
    operator.edit_config(Settlement=settlement)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    _refused_before_anything(result, world, "Settlement.arkhai_payments.ca_bundle_path")
    assert _tree(operator.root) == before


@pytest.mark.parametrize("arguments", [["check"], ["--config", "CONFIG", "check"]], ids=["none", "root"])
def test_the_inputs_must_be_named_on_the_command(monkeypatch, configured, arguments):
    operator = configured(payments=False, case=None)
    world = _World()
    arguments = [str(operator.config) if item == "CONFIG" else item for item in arguments]
    if len(arguments) > 1:
        arguments += operator.arguments
    monkeypatch.setattr(cli, "storefront_transport", lambda: httpx.MockTransport(world.storefront()))
    before = _tree(operator.root)

    try:
        result = runner.invoke(cli.app, arguments)
    finally:
        # The root option names the loader's user file for the whole process.
        set_user_config_path(None)

    assert result.exit_code == 2, result.output
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


def test_a_fresh_process_never_reads_the_fixed_configuration_files(configured, tmp_path):
    """The settings the command's imports load are the named files' too: a
    fixed file that does not parse changes nothing. Run in a process of its own,
    since the settings module loads once; nothing answers at the endpoint."""
    operator = configured(payments=False, case=None)
    document = json.loads(operator.config.read_text(encoding="utf-8"))
    del document["registry"]
    operator.config.write_text(json.dumps(document), encoding="utf-8")
    operator.secrets.write_text("", encoding="utf-8")
    for name in ("storefront.toml", "storefront.secrets.toml"):
        (tmp_path / "decoy" / "arkhai" / name).write_text("not = = toml\n", encoding="utf-8")
    before = _tree(operator.root)

    completed = subprocess.run(
        [
            sys.executable, "-B", "-c", "from market_storefront.cli import app; app()",
            "check", *operator.arguments, "--storefront-url", "http://127.0.0.1:1",
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )

    assert completed.returncode == 1, completed.stderr
    checks = {entry["name"]: entry for entry in json.loads(completed.stdout)["checks"]}
    assert _outcome(checks["settlement"]) == ("ok", "ok")
    assert _outcome(checks["endpoint"]) == ("failed", "unreachable")
    assert _tree(operator.root) == before


def test_an_environment_value_that_cannot_be_read_is_refused_without_its_text(monkeypatch, configured):
    operator = configured(payments=False, case=None)
    monkeypatch.setenv("STOREFRONT_PORT", "@int environment-canary")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "environment-canary" not in result.output
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


def _set(document: dict[str, Any], path: str, value: Any) -> None:
    *parents, last = path.split(".")
    for name in parents:
        document = document.setdefault(name, {})
    document[last] = value


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("Settlement.arkhai_payments.ca_bundle_path", {"api_key": "CANARY"}),
        ("base_url", {"api_key": "CANARY"}),
        ("Identity.credential_file", {"key": "CANARY"}),
        ("Identity", "CANARY"),
    ],
    ids=["ca-bundle", "base-url", "credential-file", "identity"],
)
def test_a_value_of_the_wrong_type_exits_two_printing_no_value(
    monkeypatch, configured, setting, value
):
    operator = configured(payments=True, case=None)
    document = json.loads(operator.config.read_text(encoding="utf-8"))
    _set(document, setting, value)
    operator.config.write_text(json.dumps(document), encoding="utf-8")
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "CANARY" not in result.output and "Traceback" not in result.output
    # A scalar ``Identity`` states no setting to name.
    if setting != "Identity":
        assert setting.rsplit(".", 1)[-1] in result.output
    assert world.sent == _sent(registry=(), storefront=())


def test_a_loader_control_variable_is_refused_naming_it(monkeypatch, configured, tmp_path):
    operator = configured(payments=False, case=None)
    third = tmp_path / "third.toml"
    third.write_text("not = = toml\n", encoding="utf-8")
    monkeypatch.setenv("SECRETS_FOR_DYNACONF", str(third))
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "SECRETS_FOR_DYNACONF" in result.output
    assert str(third) not in result.output
    assert world.sent == _sent(registry=(), storefront=())


def _fresh_check(operator: _Operator, *arguments: str, path: str | None = None):
    """``check`` in a process of its own, where the settings module is imported
    for the first time."""
    environment = dict(os.environ)
    if path is not None:
        environment["PATH"] = f"{path}{os.pathsep}{environment['PATH']}"
    return subprocess.run(
        [
            sys.executable, "-B", "-c", "from market_storefront.cli import app; app()",
            "check", *operator.arguments, *arguments,
        ],
        capture_output=True, text=True, timeout=60, check=False, env=environment,
    )


def test_a_value_the_settings_module_cannot_load_exits_two_printing_no_value(configured):
    operator = configured(payments=False, case=None)
    operator.edit_config(
        chains={"anvil": {"rpc_url": "http://127.0.0.1:1", "chain_id": ["CANARY"]}}
    )

    completed = _fresh_check(operator)

    assert completed.returncode == 2, completed.stderr
    output = completed.stdout + completed.stderr
    assert "CANARY" not in output and "Traceback" not in output


@pytest.mark.parametrize(
    "invalid", [False, True], ids=["valid-inputs", "invalid-inputs"]
)
@pytest.mark.parametrize("storefront_url", [None, "http://127.0.0.1:1"], ids=["configured", "flag"])
def test_a_templated_base_url_starts_no_program(
    configured, tmp_path_factory, storefront_url, invalid
):
    operator = configured(payments=False, case=None)
    document = json.loads(operator.config.read_text(encoding="utf-8"))
    del document["registry"]
    document.update(base_url="http://{ZEROTIER_IP}:8000", zerotier_network="0000000000000000")
    if invalid:
        document["Identity"]["credential_file"] = str(operator.root / "absent.credential")
    operator.config.write_text(json.dumps(document), encoding="utf-8")
    operator.secrets.write_text("", encoding="utf-8")
    # A stand-in for the program the running storefront asks for its address,
    # first on the path, which records that it was started.
    stubs = tmp_path_factory.mktemp("stubs")
    started = stubs / "started"
    for name in ("sudo", "zerotier-cli"):
        stub = stubs / name
        stub.write_text(f'#!/bin/sh\ntouch "{started}"\nexit 1\n', encoding="utf-8")
        stub.chmod(0o700)
    url = ["--storefront-url", storefront_url] if storefront_url else []

    completed = _fresh_check(operator, *url, path=str(stubs))

    assert not started.exists()
    if invalid:
        assert completed.returncode == 2, completed.stderr
        return
    checks = {entry["name"]: entry for entry in json.loads(completed.stdout)["checks"]}
    if storefront_url is None:
        assert completed.returncode == 0, completed.stderr
        assert _outcome(checks["endpoint"]) == ("not_run", "input_not_given")
        assert "--storefront-url" in checks["endpoint"]["action"]
    else:
        assert _outcome(checks["endpoint"]) == ("failed", "unreachable")
