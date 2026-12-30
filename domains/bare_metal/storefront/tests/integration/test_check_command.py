"""`bare-metal-storefront check` reports every readiness check and writes nothing.

Application integration: the command runs in process over the configuration and
secret overlay `--config` and `--secrets-file` name, the registry key, the
payments key, the dispute credential and the installed marker in the overlay,
and over a database `bare-metal-storefront`'s own migration chain built, whose
path the configuration names. The files in the fixed configuration directory do
not parse, so a command reading one fails. Only the command module's transport factories are
replaced, the network under the real clients: ``payments_transport`` for the
payments service, ``mediation_transport`` for the dispute authority,
``registry_transport`` for a registry that signs its answer to the write-key
check as the registry the configuration pins, and ``storefront_transport`` for
the running storefront's health route, recorded by the URL it was reached at.
The settlement preflight runs the shipped composition and reads the database.
This storefront's ``check`` supplies no payout check, so it is reported
``not_run``; a composition supplying no Mediation check is shown through the
command's own ``check_operations`` under the core runner. After every case run
through the command, the temporary directory holding the configuration files,
the credential file, the database and its directory, and the home and XDG data,
state and cache directories the case points there, is exactly as it was, entry
by entry: names, modes, bytes and modification times, so no file was written,
created or removed, a journal included. Every request each service received is
asserted, so nothing was sent but the checks' own reads.

Every key, principal and URL here is a development fixture, never used on a
public network.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from core_storefront.connection.checks import run_checks
from market_config.explicit_layers import StorefrontLayers
from market_contact_exchange_storefront import IntroductionRecord
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_identity import Ed25519Signer, sign_market_response, stated_request_binding, verify_market_request
from typer.testing import CliRunner

import arkhai_bare_metal_storefront.cli as cli
from arkhai_bare_metal_storefront.config import load_storefront_settings, settings_source
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from custody_keysets import HARNESS_KEYSET, custody_store, keyset_text
from floor_database import create_floor_database
from storefront_configuration import (
    REGISTRY,
    REGISTRY_URL,
    SELLER_CREDENTIAL,
    publishable_configuration,
    write_configuration,
)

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


class _Operator:
    """The operator's own files: the public configuration, the secret overlay,
    the credential beside the database, and the database."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.database = root / "database" / "storefront.db"
        self.credential = root / "database" / "storefront.credential"
        self.config = root / "xdg" / "arkhai" / "storefront.json"
        self.secrets = self.config.with_name("storefront.secrets.toml")

    @property
    def arguments(self) -> list[str]:
        return ["--config", str(self.config), "--secrets-file", str(self.secrets)]


@pytest.fixture
def configured(monkeypatch, tmp_path):
    """Write the storefront's files and its migrated database, and point the
    fixed configuration directory at a decoy."""

    _home_in(monkeypatch, tmp_path)

    def configure(
        *, payments: bool, secrets: str, settlement: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None, custody_keyset: str = HARNESS_KEYSET,
    ) -> _Operator:
        operator = _Operator(tmp_path)
        operator.database.parent.mkdir()
        migrate_storefront_database(operator.database)
        document = publishable_configuration(operator.database)
        if payments:
            document["Settlement"]["arkhai_payments"] = _payments()
            document["Settlement"]["priority"].append("arkhai.payments.v1")
        if settlement is not None:
            document["Settlement"] = settlement
        document.update(extra or {})
        write_configuration(
            monkeypatch, tmp_path, document, secrets=secrets, custody_keyset=custody_keyset
        )
        decoy = tmp_path / "decoy" / "arkhai"
        decoy.mkdir(parents=True)
        # Unparsable, so reading either file fails the command.
        for name in ("storefront.toml", "storefront.secrets.toml"):
            (decoy / name).write_text("not = = toml\n", encoding="utf-8")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(decoy.parent))
        return operator

    return configure


def _install(monkeypatch, world: _World, *, registry=None, payments=None, storefront=None) -> None:
    monkeypatch.setattr(cli, "payments_transport", lambda: httpx.MockTransport(payments or world.payments()))
    monkeypatch.setattr(cli, "mediation_transport", lambda: httpx.MockTransport(world.mediation))
    monkeypatch.setattr(cli, "registry_transport", lambda: httpx.MockTransport(registry or world.registry()))
    monkeypatch.setattr(
        cli, "storefront_transport", lambda: httpx.MockTransport(storefront or world.storefront())
    )


def _invoke(
    monkeypatch, world: _World, operator: _Operator, *, registry=None, payments=None,
    storefront=None, arguments=(),
):
    _install(monkeypatch, world, registry=registry, payments=payments, storefront=storefront)
    return runner.invoke(cli.app, ["check", *operator.arguments, *arguments])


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
    operator = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("introductions"))
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    for name in ("payments", "mediation", "payout"):
        assert _outcome(checks[name]) == ("not_run", "not_applicable"), name
    assert _outcome(checks["settlement"]) == ("ok", "ok")
    assert checks["registry_write"]["registries"] == [
        {"registry": REGISTRY_URL, "status": "ok", "code": "ok", "action": None, "write_key_required": True}
    ]
    assert _outcome(checks["endpoint"]) == ("ok", "ok")
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_paid_storefront_runs_every_check_it_supplies(monkeypatch, configured):
    operator = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    for name in ("payments", "mediation", "settlement", "registry_write", "endpoint"):
        assert _outcome(checks[name]) == ("ok", "ok"), name
    # The payout check is the connection service's, which this composition
    # does not supply.
    assert _outcome(checks["payout"]) == ("not_run", "not_supplied")
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_storefront_configured_by_hand_runs_the_paid_checks_and_no_payout(monkeypatch, configured):
    """Arkhai payments configured, and no connection: Payments and Mediation
    apply, judged by the configuration alone, and the payout check, which only a
    paid connection has, does not."""
    operator = configured(payments=True, secrets=SECRETS + _dispute_credential())
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 0, result.output
    checks = _checks(result)
    assert _outcome(checks["payments"]) == ("ok", "ok")
    assert _outcome(checks["mediation"]) == ("ok", "ok")
    assert _outcome(checks["payout"]) == ("not_run", "not_applicable")
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_composition_supplying_no_mediation_check_reports_it_not_run(monkeypatch, configured):
    operator = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    world = _World()
    _install(monkeypatch, world)
    settings = load_storefront_settings(
        settings_source(StorefrontLayers(public=(operator.config,), overlay=operator.secrets))
    )
    operations = cli.check_operations(settings, account=ACCOUNT, storefront_url_option=None)
    del operations["mediation"]

    run = run_checks(operations)

    assert (run.result("mediation").status, run.result("mediation").code) == ("not_run", "not_supplied")
    assert run.result("payments").status == "ok" and not run.failed
    assert world.sent == _sent(payments=[BALANCE])


def test_paid_checks_with_no_dispute_credential_fail_mediation_as_configuration(monkeypatch, configured):
    operator = configured(payments=True, secrets=SECRETS + _marker("paid"))
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["mediation"]) == ("failed", "configuration")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["mediation"]
    assert world.sent == _sent(payments=[BALANCE])
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_refused_payments_check_exits_one_printing_every_check_and_no_credential(
    monkeypatch, configured
):
    operator = configured(payments=True, secrets=SECRETS + _dispute_credential() + _marker("paid"))
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, payments=world.payments(403), arguments=["--account", ACCOUNT])

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["payments"]) == ("failed", "refused")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["payments"]
    _secrets_absent(result.output)
    assert world.sent == _sent(payments=[BALANCE], mediation=[RESPONDENT])
    assert _tree(operator.root) == before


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
    operator = configured(payments=False, secrets=SECRETS)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, registry=world.registry(status, body))

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["registry_write"]) == ("failed", code)
    assert REGISTRY_URL in checks["registry_write"]["action"]
    assert _outcome(checks["payments"]) == ("not_run", "not_applicable")
    _secrets_absent(result.output)
    assert world.sent == _sent()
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
    operator = configured(payments=False, secrets=SECRETS)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, storefront=world.storefront(status, content))

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["endpoint"]) == ("failed", code)
    assert "base_url" in checks["endpoint"]["action"]
    assert BASE_URL not in result.output
    assert world.sent == _sent()
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_the_storefront_url_flag_names_the_endpoint_checked(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--storefront-url", "http://seller.test:9000/"])

    assert result.exit_code == 0, result.output
    assert world.sent == _sent(storefront=[("GET", "http://seller.test:9000/health")])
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
    operator = configured(payments=False, secrets=SECRETS)
    world = _World()
    url = "http://placeholder-user:placeholder-password@seller.test:9000/?token=placeholder-token"

    result = _invoke(
        monkeypatch, world, operator, storefront=world.storefront(status, content),
        arguments=["--storefront-url", url],
    )

    assert result.exit_code == 1, result.output
    endpoint = _checks(result)["endpoint"]
    assert endpoint["status"] == "failed"
    assert "--storefront-url" in endpoint["action"]
    assert "placeholder" not in result.output


def test_a_malformed_account_is_refused_before_anything_is_sent(monkeypatch, configured):
    operator = configured(payments=True, secrets=SECRETS + _marker("paid"))
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", "not-an-account"])

    assert result.exit_code == 2, result.output
    assert "--account" in result.output
    assert world.sent == _sent(registry=(), storefront=())
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_a_configuration_that_does_not_validate_exits_two_before_anything_is_sent(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS + _marker("not-a-case"))
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "storefrontconnection" in result.output.lower()
    _secrets_absent(result.output)
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


def test_a_paid_schedule_that_can_renew_nothing_exits_two_naming_both_settings(monkeypatch, configured):
    schedule = (
        "[StorefrontConnection]\n"
        "payout_probe_interval_seconds = 49.25\n"
        "payout_probe_timeout_seconds = 11.5\n"
    )
    operator = configured(payments=True, secrets=SECRETS + _marker("paid") + schedule)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    # The usage error wraps its message in a box; compare without its framing.
    text = "".join(result.output.replace("│", "").split())
    assert "StorefrontConnection.payout_probe_interval_seconds" in text
    assert "StorefrontConnection.payout_probe_timeout_seconds" in text
    assert "49.25" not in text and "11.5" not in text
    _secrets_absent(result.output)
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


def test_a_paid_connection_taking_no_arkhai_payments_fails_payments_and_mediation(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS + _dispute_credential() + _marker("paid"))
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


def test_a_credential_that_is_not_the_configured_principal_s_fails_what_signs_with_it(
    monkeypatch, configured
):
    operator = configured(payments=False, secrets=SECRETS)
    operator.credential.write_text("0x" + "22" * 32 + "\n", encoding="utf-8")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    for name in ("settlement", "registry_write"):
        assert _outcome(checks[name]) == ("failed", "configuration"), name
    assert world.sent == _sent(registry=())
    _secrets_absent(result.output)
    assert _tree(operator.root) == before


def test_the_credential_file_flag_names_the_credential_signed_with(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS)
    operator.credential.write_text("0x" + "22" * 32 + "\n", encoding="utf-8")
    exported = operator.root / "exported.credential"
    exported.write_text(SELLER_CREDENTIAL + "\n", encoding="utf-8")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--credential-file", str(exported)])

    assert result.exit_code == 0, result.output
    for name in ("settlement", "registry_write"):
        assert _outcome(_checks(result)[name]) == ("ok", "ok"), name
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
    operator = configured(payments=False, secrets=SECRETS)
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
    operator = configured(payments=True, secrets=SECRETS + _marker("paid"))
    document = json.loads(operator.config.read_text(encoding="utf-8"))
    document["Settlement"]["arkhai_payments"]["ca_bundle_path"] = "/nonexistent/ca.pem"
    operator.config.write_text(json.dumps(document), encoding="utf-8")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator, arguments=["--account", ACCOUNT])

    _refused_before_anything(result, world, "Settlement.arkhai_payments.ca_bundle_path")
    assert _tree(operator.root) == before


def test_the_inputs_must_be_named(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS)
    before = _tree(operator.root)
    world = _World()
    _install(monkeypatch, world)

    result = runner.invoke(cli.app, ["check"])

    assert result.exit_code == 2, result.output
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


# The settlement preflight's reading of the database.


def test_an_enabled_mechanism_that_is_not_ready_fails_settlement_by_its_blocker(
    monkeypatch, configured
):
    secrets = f'[registry.auth]\n"{REGISTRY_URL}" = "{REGISTRY_KEY}"\n'
    operator = configured(payments=True, secrets=secrets)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["settlement"]) == ("failed", "not_ready")
    assert "arkhai.payments.v1 (arkhai_payments.api_key_missing)" in checks["settlement"]["action"]
    assert world.sent == _sent(mediation=[])
    assert _tree(operator.root) == before


def test_no_enabled_mechanism_leaves_settlement_not_applicable(monkeypatch, configured):
    operator = configured(
        payments=False, secrets=SECRETS, settlement={"schema_version": 1, "priority": []},
    )
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 0, result.output
    assert _outcome(_checks(result)["settlement"]) == ("not_run", "not_applicable")
    assert world.sent == _sent()
    assert _tree(operator.root) == before


@pytest.mark.parametrize("state", ["absent", "behind"])
def test_a_database_not_at_the_chain_fails_settlement_and_is_left_as_it_is(
    monkeypatch, configured, state
):
    operator = configured(payments=False, secrets=SECRETS)
    operator.database.unlink()
    if state == "behind":
        create_floor_database(operator.database)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    checks = _checks(result)
    assert _outcome(checks["settlement"]) == ("failed", "configuration")
    assert "bare-metal-storefront-migrate" in checks["settlement"]["action"]
    assert (str(operator.database) in checks["settlement"]["action"]) == (state == "absent")
    assert [name for name, entry in checks.items() if entry["status"] == "failed"] == ["settlement"]
    assert operator.database.exists() == (state == "behind")
    assert world.sent == _sent()
    assert _tree(operator.root) == before


@pytest.mark.parametrize("keyset", ["holding", "lacking"])
def test_the_custody_keyset_must_hold_every_key_a_stored_contact_names(
    monkeypatch, configured, keyset
):
    overlay_keyset = HARNESS_KEYSET if keyset == "holding" else keyset_text()
    operator = configured(payments=False, secrets=SECRETS, custody_keyset=overlay_keyset)
    store = custody_store(operator.database)
    asyncio.run(
        store.reveal(
            IntroductionRecord(
                obligation_ref="aa" * 32,
                agreement_ref="neg-check",
                buyer_contact={"email": "buyer@bare-metal-test.invalid"},
                seller_contact={"email": "seller@bare-metal-test.invalid"},
                introduction_package={"channel": "email"},
            )
        )
    )
    store.dispose()
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    entry = _checks(result)["settlement"]
    if keyset == "holding":
        assert (result.exit_code, _outcome(entry)) == (0, ("ok", "ok")), result.output
    else:
        assert (result.exit_code, _outcome(entry)) == (1, ("failed", "configuration")), result.output
    assert "buyer@bare-metal-test.invalid" not in result.output
    assert overlay_keyset not in result.output
    assert world.sent == _sent()
    assert _tree(operator.root) == before


def test_alkahest_inputs_with_no_section_fail_settlement_as_configuration(monkeypatch, configured):
    operator = configured(
        payments=False, secrets=SECRETS, extra={"Chains": {"anvil": {"rpc_url": "http://chain.test"}}},
    )
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    assert _outcome(_checks(result)["settlement"]) == ("failed", "configuration")
    assert world.sent == _sent()
    assert _tree(operator.root) == before


def test_a_database_a_writer_holds_is_read_and_left_unchanged(monkeypatch, configured):
    """Another connection holds the write lock, as a running storefront may,
    while ``check`` reads the database."""
    operator = configured(payments=False, secrets=SECRETS)
    writer = sqlite3.connect(operator.database, isolation_level=None)
    try:
        writer.execute("BEGIN IMMEDIATE")
        before = _tree(operator.root)
        world = _World()

        result = _invoke(monkeypatch, world, operator)

        assert result.exit_code == 0, result.output
        assert _outcome(_checks(result)["settlement"]) == ("ok", "ok")
        assert world.sent == _sent()
        assert _tree(operator.root) == before
    finally:
        writer.close()


def test_an_environment_value_that_cannot_be_read_is_refused_without_its_text(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS)
    monkeypatch.setenv("STOREFRONT_PORT", "@int environment-canary")
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "environment-canary" not in result.output
    assert world.sent == _sent(registry=(), storefront=())
    assert _tree(operator.root) == before


@pytest.mark.parametrize(
    "extra",
    [
        {"Identity": "CANARY"},
        {"base_url": {"api_key": "CANARY"}},
        {"chains": {"anvil": {"rpc_url": "http://127.0.0.1:1", "chain_id": ["CANARY"]}}},
    ],
    ids=["identity", "base-url", "chain-id"],
)
def test_a_value_of_the_wrong_type_exits_two_printing_no_value(monkeypatch, configured, extra):
    operator = configured(payments=False, secrets=SECRETS, extra=extra)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "CANARY" not in result.output and "Traceback" not in result.output
    assert world.sent == _sent(registry=(), storefront=())


def test_a_refusal_locating_a_registry_table_prints_no_credential_from_its_url(
    monkeypatch, configured
):
    url = "http://placeholder-user:placeholder-password@registry.test/?token=placeholder-token"
    operator = configured(payments=False, secrets=f'[registry.auth]\n"{url}" = 7\n')
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "placeholder" not in result.output
    assert world.sent == _sent(registry=(), storefront=())


def test_a_path_setting_stated_as_a_table_is_refused_without_its_value(monkeypatch, configured):
    operator = configured(
        payments=True,
        secrets=SECRETS + '[Settlement.arkhai_payments.ca_bundle_path]\nkey = "CANARY"\n',
    )
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "ca_bundle_path" in result.output and "CANARY" not in result.output
    assert world.sent == _sent(registry=(), storefront=())


def test_a_loader_control_variable_is_refused_naming_it(monkeypatch, configured, tmp_path):
    operator = configured(payments=False, secrets=SECRETS)
    third = tmp_path / "third.toml"
    third.write_text("not = = toml\n", encoding="utf-8")
    monkeypatch.setenv("SECRETS_FOR_DYNACONF", str(third))
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 2, result.output
    assert "SECRETS_FOR_DYNACONF" in result.output
    assert str(third) not in result.output
    assert world.sent == _sent(registry=(), storefront=())


def test_a_wal_database_is_not_opened(monkeypatch, configured):
    operator = configured(payments=False, secrets=SECRETS)
    connection = sqlite3.connect(operator.database)
    connection.execute("PRAGMA journal_mode=wal")
    connection.close()
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    assert _outcome(_checks(result)["settlement"]) == ("failed", "configuration")
    assert world.sent == _sent()
    assert _tree(operator.root) == before


@pytest.mark.parametrize(
    "content", [b"", b"not a database", b"SQLite format 3\x00"],
    ids=["empty", "other", "truncated"],
)
def test_a_database_without_a_readable_header_is_not_opened(monkeypatch, configured, content):
    operator = configured(payments=False, secrets=SECRETS)
    operator.database.write_bytes(content)
    before = _tree(operator.root)
    world = _World()

    result = _invoke(monkeypatch, world, operator)

    assert result.exit_code == 1, result.output
    settlement = _checks(result)["settlement"]
    assert _outcome(settlement) == ("failed", "configuration")
    # The preflight's own refusal from the header, not SQLite's of an opened file.
    assert "is not a database file" in settlement["action"]
    assert _tree(operator.root) == before
