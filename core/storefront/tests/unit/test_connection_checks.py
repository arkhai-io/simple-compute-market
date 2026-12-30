"""The checks port: the document every run prints, the check vocabulary, and
``not_run`` for a check not supplied or not applicable; and the endpoint check
over a health reading the test supplies.

Unit: each operation is a function the test supplies, as a composition supplies
its adapters; the registry write-key check's own aggregation and its answers
other than the composed registry's are its unit cases here, over the typed
registry client's own errors and an injected transport.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet
from registry_client import RegistryClientError, WriteAccessCheckResponse

from core_storefront.connection.checks import (
    CHECK_ERROR,
    CHECK_NAMES,
    CONFIGURATION,
    CREDENTIAL,
    KEY_REFUSED,
    NOT_APPLICABLE,
    NOT_SUPPLIED,
    OK,
    PAID_CHECKS,
    REFUSED,
    REGISTRY_CHECK_UNAVAILABLE,
    SERVICE_ERROR,
    UNREACHABLE,
    CheckResult,
    access_result,
    combined_result,
    not_applicable_checks,
    run_checks,
    run_storefront_checks,
    settlement_result,
)
from core_storefront.connection.endpoint import endpoint_check
from core_storefront.connection.registry_write import (
    check_registry_write,
    classify_write_access,
    seller_registry_clients,
)
from core_storefront.connection_config import InstalledConnection
from core_storefront.multi_registry_client import RegistryAuthorityTrust

SENTINEL = "rk_sentinel_never_printed"
REGISTRY = "https://registry.example.test"
OTHER_REGISTRY = "https://other-registry.example.test"
# Development fixtures; never used on a public network.
STOREFRONT = Ed25519Signer(bytes(range(32)))
REGISTRY_SIGNER = Ed25519Signer(bytes(range(1, 33)))
TRUST = RegistryAuthorityTrust(
    authority="test-registry",
    principals=TrustedIdentitySet(identities=(REGISTRY_SIGNER.identity,)),
)


def test_every_check_is_reported_in_order_with_a_not_requested_report():
    run = run_checks({"endpoint": lambda: CheckResult.ok("endpoint")})

    document = run.document()

    assert [entry["name"] for entry in document["checks"]] == list(CHECK_NAMES)
    assert CHECK_NAMES == ("payments", "mediation", "settlement", "registry_write", "endpoint", "payout")
    assert document["report"] == {"status": "not_requested"}
    assert run.result("endpoint").status == "ok"
    assert json.loads(json.dumps(document)) == document


def test_a_check_not_supplied_is_not_run_never_ok():
    run = run_checks({})

    assert all(
        (result.status, result.code) == ("not_run", NOT_SUPPLIED) for result in run.results
    )
    assert not run.failed


def test_a_check_that_does_not_apply_is_not_run_without_being_called():
    called = []

    def payments():
        called.append("payments")
        return CheckResult.ok("payments")

    run = run_checks({"payments": payments}, not_applicable=PAID_CHECKS)

    assert called == []
    assert [(run.result(name).status, run.result(name).code) for name in PAID_CHECKS] == [
        ("not_run", NOT_APPLICABLE)
    ] * 2


def test_a_document_entry_carries_its_name_status_code_and_action():
    run = run_checks(
        {"payments": lambda: CheckResult.failed("payments", REFUSED, "check the credential")}
    )

    assert run.document()["checks"][0] == {
        "name": "payments", "status": "failed", "code": REFUSED, "action": "check the credential",
    }
    assert run.document()["checks"][3] == {
        "name": "registry_write", "status": "not_run", "code": NOT_SUPPLIED, "action": None,
        "registries": [],
    }


def test_any_failed_check_fails_the_run_and_every_check_is_still_reported():
    ran = []

    def failing():
        ran.append("settlement")
        return CheckResult.failed("settlement", CONFIGURATION, "correct it")

    def endpoint():
        ran.append("endpoint")
        return CheckResult.ok("endpoint")

    run = run_checks({"settlement": failing, "endpoint": endpoint})

    assert run.failed
    assert ran == ["settlement", "endpoint"]
    assert len(run.document()["checks"]) == len(CHECK_NAMES)


def test_a_check_that_raises_fails_with_a_code_and_none_of_its_text():
    def raising():
        raise RuntimeError(f"Bearer {SENTINEL}")

    run = run_checks({"mediation": raising})

    result = run.result("mediation")
    assert (result.status, result.code, result.definitive) == ("failed", CHECK_ERROR, False)
    assert run.failed
    assert SENTINEL not in json.dumps(run.document())


def test_a_name_that_is_no_checks_and_an_answer_for_another_check_are_refused():
    with pytest.raises(ValueError, match="not a check: wallet"):
        run_checks({"wallet": lambda: CheckResult.ok("endpoint")})  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="the payments check answered as endpoint"):
        run_checks({"payments": lambda: CheckResult.ok("endpoint")})


def test_only_a_failed_check_is_definitive():
    with pytest.raises(ValueError, match="only a failed check is definitive"):
        CheckResult(name="payments", status="ok", code=OK, definitive=True)


@pytest.mark.parametrize(
    "installed, takes_payments, excluded",
    [
        (None, True, ("payout",)),
        (None, False, ("payments", "mediation", "payout")),
        (InstalledConnection(connection="sc_1", case="paid"), True, ()),
        # Misconfigured, which the run reports: the paid checks apply.
        (InstalledConnection(connection="sc_1", case="paid"), False, ()),
        (
            InstalledConnection(connection="sc_1", case="introductions"),
            True,
            ("payments", "mediation", "payout"),
        ),
    ],
    ids=["manual-payments", "no-payments", "paid", "paid-without-payments", "introductions"],
)
def test_payments_and_mediation_apply_to_a_paying_storefront_and_payout_only_to_a_paid_connection(
    installed, takes_payments, excluded
):
    assert not_applicable_checks(installed, takes_payments=takes_payments) == excluded


def test_a_paid_connection_taking_no_arkhai_payments_fails_the_paid_checks_as_configuration():
    called = []

    def supplied(name):
        def run():
            called.append(name)
            return CheckResult.ok(name)

        return run

    run = run_storefront_checks(
        {name: supplied(name) for name in ("payments", "mediation", "endpoint")},
        installed=InstalledConnection(connection="sc_1", case="paid"),
        takes_payments=False,
    )

    for name in ("payments", "mediation"):
        result = run.result(name)
        assert (result.status, result.code, result.definitive) == ("failed", CONFIGURATION, False)
        assert "Arkhai payments" in result.action
    assert called == ["endpoint"]
    assert (run.result("payout").status, run.result("payout").code) == ("not_run", NOT_SUPPLIED)
    assert run.failed


@pytest.mark.parametrize(
    "installed, takes_payments, expected",
    [
        (InstalledConnection(connection="sc_1", case="paid"), True, ("ok", OK)),
        (InstalledConnection(connection="sc_1", case="introductions"), False, ("not_run", NOT_APPLICABLE)),
        (None, False, ("not_run", NOT_APPLICABLE)),
    ],
    ids=["paid-with-payments", "introductions", "no-marker-no-payments"],
)
def test_a_storefront_run_otherwise_applies_the_paid_checks_as_not_applicable_checks_says(
    installed, takes_payments, expected
):
    run = run_storefront_checks(
        {"payments": lambda: CheckResult.ok("payments")},
        installed=installed,
        takes_payments=takes_payments,
    )

    assert (run.result("payments").status, run.result("payments").code) == expected


class _Outcome:
    def __init__(self, ok: bool, step: str | None = None, detail: str | None = None) -> None:
        self.ok, self.step, self.detail = ok, step, detail


@pytest.mark.parametrize(
    "step, code",
    [("configuration", CONFIGURATION), ("credential", CREDENTIAL),
     ("transport", UNREACHABLE), ("refused", REFUSED)],
)
def test_an_access_checks_failed_step_is_its_code_and_never_definitive(step, code):
    result = access_result("payments", _Outcome(False, step, "the service refused"))

    assert (result.status, result.code, result.definitive) == ("failed", code, False)
    assert result.action.startswith("the service refused: ")


def test_an_access_check_that_passed_is_ok():
    assert access_result("mediation", _Outcome(True)) == CheckResult.ok("mediation")


def test_several_targets_are_reported_by_their_first_failure_else_ok():
    refused = CheckResult.failed("mediation", REFUSED, "the second refused")

    assert combined_result("mediation", [CheckResult.ok("mediation"), refused]) == refused
    assert combined_result("mediation", [CheckResult.ok("mediation")]) == CheckResult.ok("mediation")
    assert combined_result("mediation", []).code == NOT_APPLICABLE


# -- The registry write-key check's answers and aggregation ----------------------


def _refusal(status: int, body: dict | None = None):
    def check() -> WriteAccessCheckResponse:
        raise RegistryClientError(
            "POST", f"{REGISTRY}/api/v1/write-access/check", status, json.dumps(body or {})
        )

    return check


def _granted(required: bool = True):
    return lambda: WriteAccessCheckResponse(
        granted=True, scope="write", key_id=7, write_key_required=required
    )


@pytest.mark.parametrize(
    "status, body, outcome, code, definitive",
    [
        (401, {"code": "key_refused"}, "failed", KEY_REFUSED, True),
        (403, {"code": "key_not_write_scoped"}, "failed", "key_not_write_scoped", True),
        # The admission's refusals of the request, which state no key code.
        (401, {"detail": "Invalid request proof"}, "failed", REFUSED, False),
        (403, {"detail": "Marketplace role is not authorized"}, "failed", REFUSED, False),
        # A key code under a status the key's judgement never answers with.
        (403, {"code": "key_refused"}, "failed", REFUSED, False),
        (401, {"code": "key_required"}, "failed", REFUSED, False),
        (404, {"code": "operation_not_served"}, "not_run", REGISTRY_CHECK_UNAVAILABLE, False),
        (405, None, "not_run", REGISTRY_CHECK_UNAVAILABLE, False),
        (429, None, "failed", SERVICE_ERROR, False),
        (500, None, "failed", SERVICE_ERROR, False),
        # An answer that fails its signature, as the client reports it.
        (502, None, "failed", SERVICE_ERROR, False),
    ],
    ids=[
        "key-refused", "key-not-write-scoped", "admission-401", "admission-403",
        "mismatched-code", "key-required", "404", "405", "429", "500", "502",
    ],
)
def test_a_registry_refusal_is_definitive_only_when_it_states_it_judged_the_key(
    status, body, outcome, code, definitive
):
    entry = classify_write_access(REGISTRY, _refusal(status, body))

    assert (entry.status, entry.code, entry.definitive) == (outcome, code, definitive)
    assert REGISTRY in entry.action


def test_a_registry_that_does_not_answer_is_unknown():
    def check() -> WriteAccessCheckResponse:
        raise httpx.ConnectError("connection refused")

    entry = classify_write_access(REGISTRY, check)

    assert (entry.status, entry.code, entry.definitive) == ("failed", UNREACHABLE, False)


def test_a_granted_key_is_ok_with_the_registrys_mode():
    entry = classify_write_access(REGISTRY, _granted(required=False))

    assert (entry.status, entry.code, entry.write_key_required) == ("ok", OK, False)


class _Client:
    """A registry client answering the check as a test programs it."""

    def __init__(self, check) -> None:
        self.check_write_access = check

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None


def _clients(answers: dict):
    seen = []

    def build(url, key, trust):
        seen.append((url, key, trust))
        return _Client(answers[url])

    return build, seen


def test_no_registry_key_means_the_check_does_not_apply():
    build, seen = _clients({})

    result = check_registry_write({REGISTRY: ""}, {REGISTRY: TRUST}, client=build)

    assert (result.status, result.code) == ("not_run", NOT_APPLICABLE)
    assert seen == []


def test_a_key_for_a_registry_no_pin_names_fails_as_configuration_unsent():
    build, seen = _clients({})

    result = check_registry_write({REGISTRY: SENTINEL}, {}, client=build)

    assert (result.status, result.code, result.definitive) == ("failed", CONFIGURATION, False)
    assert seen == []


@pytest.mark.parametrize(
    "configured, shown",
    [
        (
            "https://placeholder-user:placeholder-password@registry.example.test:8443/api",
            "https://registry.example.test:8443/api",
        ),
        (
            "https://registry.example.test?token=placeholder-token#placeholder-fragment",
            "https://registry.example.test",
        ),
        # Separators left unencoded in a password move it out of the authority.
        ("https://placeholder-user:placeholder/password@registry.example.test", None),
        ("https://placeholder-user:1234?placeholder@registry.example.test", None),
        ("placeholder-user:placeholder-password@registry.example.test", None),
    ],
    ids=["userinfo", "query-and-fragment", "slash-in-password", "question-in-password", "no-scheme"],
)
def test_a_registry_is_named_without_any_credential_its_url_carries(configured, shown):
    build, _ = _clients({})

    result = check_registry_write({configured: SENTINEL}, {}, client=build)

    (entry,) = result.registries
    assert entry.registry == (shown or "(a registry URL that cannot be shown)")
    assert entry.registry in entry.action
    assert "placeholder" not in json.dumps(result.to_json()) + repr(result)


def test_a_key_is_still_presented_to_the_url_as_configured():
    configured = "https://placeholder-user:placeholder-password@registry.example.test"
    build, seen = _clients({configured: _granted()})

    result = check_registry_write({configured: SENTINEL}, {configured: TRUST}, client=build)

    assert [url for url, _, _ in seen] == [configured]
    (entry,) = result.registries
    assert (entry.status, entry.registry) == ("ok", "https://registry.example.test")


def test_each_key_is_presented_to_its_own_pinned_registry():
    build, seen = _clients({REGISTRY: _granted(), OTHER_REGISTRY: _granted()})

    result = check_registry_write(
        {REGISTRY: "rk_first", f"{OTHER_REGISTRY}/": "rk_second"},
        {REGISTRY: TRUST, OTHER_REGISTRY: TRUST},
        client=lambda url, key, trust: build(url.rstrip("/"), key, trust),
    )

    assert result.status == "ok"
    assert [(url, key) for url, key, _ in seen] == [
        (REGISTRY, "rk_first"), (OTHER_REGISTRY, "rk_second"),
    ]


def test_one_registrys_definitive_refusal_fails_the_check_and_names_each_registry():
    build, _ = _clients(
        {REGISTRY: _refusal(401, {"code": "key_refused"}), OTHER_REGISTRY: _refusal(404)}
    )

    result = check_registry_write(
        {REGISTRY: SENTINEL, OTHER_REGISTRY: SENTINEL},
        {REGISTRY: TRUST, OTHER_REGISTRY: TRUST},
        client=build,
    )

    assert (result.status, result.code, result.definitive) == ("failed", KEY_REFUSED, True)
    assert [(entry.registry, entry.code) for entry in result.registries] == [
        (REGISTRY, KEY_REFUSED), (OTHER_REGISTRY, REGISTRY_CHECK_UNAVAILABLE),
    ]
    printed = json.dumps(result.to_json())
    assert REGISTRY in printed and OTHER_REGISTRY in printed
    assert SENTINEL not in printed and SENTINEL not in repr(result)


def test_a_definitive_refusal_gives_the_checks_code_after_an_earlier_unknown():
    def unreachable() -> WriteAccessCheckResponse:
        raise httpx.ConnectError("connection refused")

    build, _ = _clients(
        {REGISTRY: unreachable, OTHER_REGISTRY: _refusal(403, {"code": "key_not_write_scoped"})}
    )

    result = check_registry_write(
        {REGISTRY: SENTINEL, OTHER_REGISTRY: SENTINEL},
        {REGISTRY: TRUST, OTHER_REGISTRY: TRUST},
        client=build,
    )

    assert (result.status, result.code, result.definitive) == ("failed", "key_not_write_scoped", True)
    assert result.action.startswith(f"the registry at {OTHER_REGISTRY}")
    assert REGISTRY in result.action
    assert [entry.code for entry in result.registries] == [UNREACHABLE, "key_not_write_scoped"]


def test_without_a_definitive_refusal_the_first_failure_gives_the_code():
    def unreachable() -> WriteAccessCheckResponse:
        raise httpx.ConnectError("connection refused")

    build, _ = _clients({REGISTRY: _refusal(500), OTHER_REGISTRY: unreachable})

    result = check_registry_write(
        {REGISTRY: SENTINEL, OTHER_REGISTRY: SENTINEL},
        {REGISTRY: TRUST, OTHER_REGISTRY: TRUST},
        client=build,
    )

    assert (result.status, result.code, result.definitive) == ("failed", SERVICE_ERROR, False)
    assert result.action.startswith(f"the registry at {REGISTRY}")


def test_a_registry_that_cannot_check_leaves_the_check_not_run_naming_it():
    build, _ = _clients({REGISTRY: _granted(), OTHER_REGISTRY: _refusal(404)})

    result = check_registry_write(
        {REGISTRY: SENTINEL, OTHER_REGISTRY: SENTINEL},
        {REGISTRY: TRUST, OTHER_REGISTRY: TRUST},
        client=build,
    )

    assert (result.status, result.code) == ("not_run", REGISTRY_CHECK_UNAVAILABLE)
    assert OTHER_REGISTRY in result.action


def test_an_unsigned_answer_from_a_registry_is_unknown_and_unprinted():
    """The production client over a transport answering unsigned, as no registry
    does: the client refuses the answer, and the check reports it unknown."""

    def unsigned(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {SENTINEL}"
        return httpx.Response(401, json={"detail": SENTINEL})

    result = check_registry_write(
        {REGISTRY: SENTINEL},
        {REGISTRY: TRUST},
        client=seller_registry_clients(STOREFRONT, transport=httpx.MockTransport(unsigned)),
    )

    assert (result.status, result.code, result.definitive) == ("failed", SERVICE_ERROR, False)
    assert SENTINEL not in json.dumps(result.to_json())


# -- The endpoint check --------------------------------------------------------


class _Refused(Exception):
    """An answer the storefront client refuses as an error."""


def _reading(error: Exception | None = None, health: object = None):
    def read() -> object:
        if error is not None:
            raise error
        return {"status": "ok", "checks": {}} if health is None else health

    return read


@pytest.mark.parametrize(
    "error, status, code",
    [
        (None, "ok", OK),
        (httpx.ConnectError("connection refused"), "failed", UNREACHABLE),
        (httpx.ReadTimeout("timed out"), "failed", UNREACHABLE),
        (_Refused(SENTINEL), "failed", SERVICE_ERROR),
    ],
    ids=["answered", "refused-connection", "timed-out", "error-answer"],
)
def test_the_endpoint_check_reports_how_the_health_reading_ended(error, status, code):
    result = endpoint_check(_reading(error), named_by="base_url", errors=(_Refused,))()

    assert (result.name, result.status, result.code, result.definitive) == (
        "endpoint", status, code, False,
    )
    if status == "failed":
        assert "base_url" in result.action
    assert SENTINEL not in json.dumps(result.to_json())


@pytest.mark.parametrize(
    "reading",
    [
        _reading(ValueError("Expecting value: line 1 column 1")),
        _reading(health=["ok"]),
        _reading(health={"status": 7, "checks": {}}),
        _reading(health={"status": "ok", "checks": ["db"]}),
        _reading(health={}),
        _reading(health={"status": "ok"}),
    ],
    ids=["not-json", "not-an-object", "status-not-text", "checks-not-a-mapping", "no-fields",
         "no-checks"],
)
def test_an_answer_that_is_not_the_health_response_is_a_service_error(reading):
    result = endpoint_check(reading, named_by="base_url", errors=(_Refused,))()

    assert (result.status, result.code) == ("failed", SERVICE_ERROR)
    assert "base_url" in result.action


def test_an_endpoint_reading_raising_outside_its_errors_is_the_runs_check_error():
    run = run_checks(
        {"endpoint": endpoint_check(_reading(RuntimeError(SENTINEL)), named_by="base_url", errors=(_Refused,))}
    )

    assert (run.result("endpoint").status, run.result("endpoint").code) == ("failed", CHECK_ERROR)
    assert SENTINEL not in json.dumps(run.document())


_GRANT = {"granted": True, "scope": "write", "key_id": 7, "write_key_required": True}


@pytest.mark.parametrize(
    "body",
    [
        {**_GRANT, "granted": False},
        {**_GRANT, "granted": "false"},
        {**_GRANT, "scope": "read"},
        {**_GRANT, "write_key_required": "false"},
        {name: value for name, value in _GRANT.items() if name != "granted"},
        {},
    ],
    ids=[
        "not-granted",
        "granted-as-text",
        "read-scope",
        "requirement-as-text",
        "granted-missing",
        "empty",
    ],
)
def test_an_answer_stating_no_granted_write_key_does_not_pass(body):
    entry = classify_write_access(REGISTRY, lambda: WriteAccessCheckResponse.from_dict(body))

    assert (entry.status, entry.code, entry.definitive) == ("failed", SERVICE_ERROR, False)
    assert REGISTRY in entry.action


@pytest.mark.parametrize(
    "statuses, outcome",
    [
        ([], ("not_run", "not_applicable")),
        ([("contact", False, False, ())], ("not_run", "not_applicable")),
        ([("contact", True, True, ()), ("alkahest", False, False, ())], ("ok", "ok")),
        ([("contact", True, True, ()), ("alkahest", True, False, ("alkahest.chain_missing",))],
         ("failed", "not_ready")),
    ],
    ids=["none", "none-enabled", "every-enabled-ready", "one-unready"],
)
def test_the_settlement_preflight_judges_the_enabled_mechanisms(statuses, outcome) -> None:
    result = settlement_result(
        [
            SimpleNamespace(
                mechanism=mechanism, enabled=enabled, ready=ready,
                blockers=[SimpleNamespace(code=code) for code in codes],
            )
            for mechanism, enabled, ready, codes in statuses
        ],
        inspect="storefront status",
    )

    assert (result.status, result.code) == outcome
    if result.status == "failed":
        assert "alkahest (alkahest.chain_missing)" in result.action
        assert "storefront status" in result.action
