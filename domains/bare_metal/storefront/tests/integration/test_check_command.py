"""`bare-metal-storefront check` reports every readiness check and writes nothing.

Application integration: the command runs in process over its real
configuration read, the configuration files the server reads written under a
temporary ``XDG_CONFIG_HOME``, the registry key, the payments key, the dispute
credential and the installed marker in the secret overlay. Only the command
module's transport factories are replaced, the network under the real clients:
``payments_transport`` for the payments service, ``mediation_transport`` for the
dispute authority, ``registry_transport`` for a registry that signs its answer
to the write-key check as the registry the configuration pins, and
``storefront_transport`` for the running storefront's health route, recorded by
the URL it was reached at. This storefront's ``check`` supplies no settlement
preflight, which reads the runtime's settlement composition over its database,
and no payout check, so each is reported ``not_run``; a composition supplying
no Mediation check is shown through the command's own ``check_operations``
under the core runner. After every case run through the command, the temporary
directory holding the configuration files, the credential file, the
database path the configuration names, and the home and XDG data, state and
cache directories the case points there, is exactly as it was, file by file and
mode by mode, and every request each service received is asserted, so nothing
was sent but the checks' own reads.

Every key, principal and URL here is a development fixture, never used on a
public network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from core_storefront.connection.checks import run_checks
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_identity import Ed25519Signer, sign_market_response, stated_request_binding, verify_market_request
from typer.testing import CliRunner

import arkhai_bare_metal_storefront.cli as cli
from arkhai_bare_metal_storefront.config import load_storefront_settings
from storefront_configuration import REGISTRY, REGISTRY_URL, publishable_configuration, write_configuration

SERVICE = Ed25519Signer(b"\x07" * 32)
PAYMENTS_KEY = "sk_test_bare_metal_check_canary"
REGISTRY_KEY = "rk_test_bare_metal_check_canary"
MEDIATION_KEY = "bare-metal-check-mediation-canary"
ACCOUNT = "00000000-0000-4000-8000-0000000000b2"
PAYMENTS_URL = "https://127.0.0.1:8443"
MEDIATION_ORIGIN = "https://127.0.0.1:8444"
#: The ``base_url`` ``publishable_configuration`` states.
BASE_URL = "http://seller:8000"
CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
SECRETS = (
    f'[registry.auth]\n"{REGISTRY_URL}" = "{REGISTRY_KEY}"\n'
    f'[Settlement.arkhai_payments]\napi_key = "{PAYMENTS_KEY}"\n'
)
CHECK = ("POST", "/api/v1/write-access/check")
HEALTH = ("GET", f"{BASE_URL}/health")
BALANCE = ("GET", f"/balances/{ACCOUNT}")
#: The Mediation access check's one read: the respondent listing.
RESPONDENT = ("GET", "/respondent")

runner = CliRunner()


def _payments() -> dict[str, Any]:
    return {
        "enabled": True, "service_url": PAYMENTS_URL,
        "service_identity": SERVICE.identity.model_dump(mode="json"),
        "fee_bps": 250, "livemode": False,
    }


def _dispute_credential() -> str:
    """The storefront's ``[[DisputeCredential]]`` for the dispute authority, as
    its secret overlay states it whole."""
    authority = MediationContractFake().authority
    return (
        "[[DisputeCredential]]\n"
        f'interface = "{authority["interface"]}"\n'
        f'origin = "{MEDIATION_ORIGIN}"\n'
        f'account = "{authority["account"]}"\n'
        f'record_key = "{authority["record_key"]}"\n'
        f'api_key = "{MEDIATION_KEY}"\n'
    )


def _marker(case: str) -> str:
    return f'[StorefrontConnection.installed]\nconnection = "{CONNECTION}"\ncase = "{case}"\n'


def _tree(root: Path) -> dict[str, tuple[int, bytes | None]]:
    """Every path under ``root`` with its mode and, for a file, its bytes."""
    return {
        str(path.relative_to(root)): (path.stat().st_mode, path.read_bytes() if path.is_file() else None)
        for path in sorted(root.rglob("*"))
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
        body = body or {"granted": True, "scope": "write", "key_id": 7, "write_key_required": True}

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


@pytest.fixture
def configured(monkeypatch, tmp_path):
    """Write the storefront's configuration and answer the directory holding it,
    its credential file and the database path it names."""

    _home_in(monkeypatch, tmp_path)

    def configure(*, payments: bool, secrets: str) -> Path:
        document = publishable_configuration(tmp_path / "never.db")
        if payments:
            document["Settlement"]["arkhai_payments"] = _payments()
        write_configuration(monkeypatch, tmp_path, document, secrets=secrets)
        return tmp_path

    return configure


def _install(monkeypatch, world: _World, *, registry=None, payments=None, storefront=None) -> None:
    monkeypatch.setattr(cli, "payments_transport", lambda: httpx.MockTransport(payments or world.payments()))
    monkeypatch.setattr(cli, "mediation_transport", lambda: httpx.MockTransport(world.mediation))
    monkeypatch.setattr(cli, "registry_transport", lambda: httpx.MockTransport(registry or world.registry()))
    monkeypatch.setattr(
        cli, "storefront_transport", lambda: httpx.MockTransport(storefront or world.storefront())
    )


def _invoke(monkeypatch, world: _World, *, registry=None, payments=None, storefront=None, arguments=()):
    _install(monkeypatch, world, registry=registry, payments=payments, storefront=storefront)
    return runner.invoke(cli.app, ["check", *arguments])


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


def _sent(*, payments=(), mediation=(), registry=(CHECK,), storefront=(HEALTH,)) -> dict[str, list]:
    return {
        "payments": list(payments), "mediation": list(mediation),
        "registry": list(registry), "storefront": list(storefront),
    }


def test_an_introductions_storefront_runs_no_paid_check_and_writes_nothing(monkeypatch, configured):
    root = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("introductions"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    for name in ("payments", "mediation", "payout"):
        assert _outcome(checks[name]) == ("not_run", "not_applicable"), name
    assert _outcome(checks["settlement"]) == ("not_run", "not_supplied")
    assert checks["registry_write"]["registries"] == [
        {"registry": REGISTRY_URL, "status": "ok", "code": "ok", "action": None, "write_key_required": True}
    ]
    assert _outcome(checks["endpoint"]) == ("ok", "ok")
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_paid_storefront_runs_every_check_it_supplies(monkeypatch, configured):
    root = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    for name in ("payments", "mediation", "registry_write", "endpoint"):
        assert _outcome(checks[name]) == ("ok", "ok"), name
    # The payout check is the connection service's, which this composition
    # does not supply.
    for name in ("settlement", "payout"):
        assert _outcome(checks[name]) == ("not_run", "not_supplied"), name
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_storefront_configured_by_hand_runs_the_paid_checks_and_no_payout(monkeypatch, configured):
    """Arkhai payments configured, and no connection: Payments and Mediation
    apply, judged by the configuration alone, and the payout check, which only a
    paid connection has, does not."""
    root = configured(payments=True, secrets=SECRETS + _dispute_credential())
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    assert _outcome(checks["payments"]) == ("ok", "ok")
    assert _outcome(checks["mediation"]) == ("ok", "ok")
    assert _outcome(checks["payout"]) == ("not_run", "not_applicable")
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_composition_supplying_no_mediation_check_reports_it_not_run(monkeypatch, configured):
    configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    world = _World()
    _install(monkeypatch, world)
    operations = cli.check_operations(load_storefront_settings(), account=ACCOUNT, storefront_url_option=None)
    del operations["mediation"]

    run = run_checks(operations)

    assert (run.result("mediation").status, run.result("mediation").code) == ("not_run", "not_supplied")
    assert run.result("payments").status == "ok" and not run.failed
    assert world.sent == _sent(payments=[BALANCE])


def test_paid_checks_with_no_dispute_credential_fail_mediation_as_configuration(monkeypatch, configured):
    root = configured(payments=True, secrets=SECRETS + _marker("paid"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["mediation"]) == ("failed", "configuration")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["mediation"]
    assert world.sent == _sent(payments=[BALANCE])
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_refused_payments_check_exits_one_printing_every_check_and_no_credential(
    monkeypatch, configured
):
    root = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, payments=world.payments(403), arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["payments"]) == ("failed", "refused")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["payments"]
    _secrets_absent(result.output)
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    assert _tree(root) == before


@pytest.mark.parametrize(
    "status, body, code",
    [
        (401, {"code": "key_refused", "detail": "Invalid or revoked API key"}, "key_refused"),
        (403, {"code": "key_not_write_scoped", "detail": "Write access requires a write-scoped API key"},
         "key_not_write_scoped"),
        (401, {"detail": "Invalid request proof"}, "refused"),
    ],
    ids=["key-refused", "key-not-write-scoped", "admission-refused"],
)
def test_a_registry_refusing_the_check_fails_it_naming_the_registry(monkeypatch, configured, status, body, code):
    root = configured(payments=False, secrets=SECRETS)
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, registry=world.registry(status, body))

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["registry_write"]) == ("failed", code)
    assert REGISTRY_URL in checks["registry_write"]["action"]
    assert _outcome(checks["payments"]) == ("not_run", "not_applicable")
    _secrets_absent(result.output)
    assert world.sent == _sent()
    assert _tree(root) == before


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
def test_an_endpoint_that_does_not_answer_healthy_fails_naming_its_url(
    monkeypatch, configured, status, content, code
):
    root = configured(payments=False, secrets=SECRETS)
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, storefront=world.storefront(status, content))

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["endpoint"]) == ("failed", code)
    assert BASE_URL in checks["endpoint"]["action"]
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_the_storefront_url_flag_names_the_endpoint_checked(monkeypatch, configured):
    root = configured(payments=False, secrets=SECRETS)
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--storefront-url", "http://seller.test:9000/"])

    assert result.exit_code == 0, result.output
    assert world.sent == _sent(storefront=[("GET", "http://seller.test:9000/health")])
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_malformed_account_is_refused_before_anything_is_sent(monkeypatch, configured):
    root = configured(payments=True, secrets=SECRETS + _marker("paid"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--account", "not-an-account"])

    assert result.exit_code == 2, result.output
    assert "--account" in result.output
    assert world.sent == _sent(registry=(), storefront=())
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_configuration_that_does_not_validate_exits_two_before_anything_is_sent(monkeypatch, configured):
    root = configured(payments=False, secrets=SECRETS + _marker("not-a-case"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world)

    assert result.exit_code == 2, result.output
    assert "storefrontconnection" in result.output.lower()
    _secrets_absent(result.output)
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(root) == before


def test_a_paid_connection_taking_no_arkhai_payments_fails_payments_and_mediation(monkeypatch, configured):
    root = configured(payments=False, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world, arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    for name in ("payments", "mediation"):
        assert _outcome(checks[name]) == ("failed", "configuration"), name
        assert "Arkhai payments" in checks[name]["action"]
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["payments", "mediation"]
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(root) == before


def test_a_credential_file_that_cannot_be_read_fails_the_registry_check_as_configuration(
    monkeypatch, configured
):
    root = configured(payments=False, secrets=SECRETS)
    (root / "storefront.credential").unlink()
    before = _tree(root)
    world = _World()

    result = _invoke(monkeypatch, world)

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["registry_write"]) == ("failed", "configuration")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["registry_write"]
    assert world.sent == _sent(registry=())
    _secrets_absent(result.output)
    assert _tree(root) == before
