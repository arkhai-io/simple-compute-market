"""The storefront-connection wire's forms, digests and consent record.

Every key and identifier here is a well-known development value derived from a fixed
label, never for a public network.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import typing

import pytest
from pydantic import ValidationError

from market_identity import Ed25519Signer, Eip191Signer, ExactRetry, Identity
from market_identity import storefront_connection_consent as wire
from market_identity.fixtures.storefront_connection_consent import build_consent_record


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def signer(label: str) -> Ed25519Signer:
    return Ed25519Signer(hashlib.sha256(f"development {label}".encode()).digest())


def principal(signing: Ed25519Signer) -> str:
    return f"ed25519:{signing.identity.identifier}"


#: The client key whose digest and fingerprint the account service's page shows.
CLIENT_KEY = Identity(
    scheme="ed25519", identifier=b64(hashlib.sha256(b"synthetic client key").digest())
)
CLIENT_KEY_DIGEST = "iD2nlmYt9ULEK0Z02QxDpcjNZ0cNYayzxkIdFfp3uG0"
CONSENT_SIGNER = signer("consent signer")
SERVICE = signer("connection service")

DETAILS = {
    "type": "arkhai.storefront-connection.v1",
    "connection": "sc_example",
    "storefront": {
        "name": "Example GPU rack",
        "base_url": "https://storefront.example.test",
        "principal": principal(signer("storefront")),
        "client_key_digest": CLIENT_KEY_DIGEST,
    },
    "case": "paid",
    "registries": ["example-registry"],
    "credentials": [
        {"credential": "registry-write", "dedication": "dedicated", "registry": "example-registry"},
        {"credential": "payments", "permissions": list(wire.PAID_PERMISSIONS)},
    ],
    "retained": ["example-readiness:read"],
    "replaces": None,
}

BINDING = {
    "attempt": "ga_example",
    "connection": "sc_example",
    "approval": "ap_example",
    "payee": "00000000-0000-4000-8000-000000000001",
    "permissions_digest": wire.permissions_digest(),
    "recipient": {
        "principal": DETAILS["storefront"]["principal"],
        "client_key_digest": CLIENT_KEY_DIGEST,
    },
    "window": {"starts_at": "2030-01-01T10:00:00Z", "ends_at": "2030-01-01T10:10:00Z"},
}
DIGEST = CLIENT_KEY_DIGEST


def parse(model, value):
    return model.model_validate_json(json.dumps(value))


def changed(value: dict, path: tuple, replacement: object) -> dict:
    result = copy.deepcopy(value)
    target = result
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = replacement
    return result


def details(**overrides) -> wire.ConsentDetails:
    return parse(wire.ConsentDetails, {**DETAILS, **overrides})


def two_registries(order: list[str]) -> dict:
    return {
        **DETAILS,
        "registries": order,
        "credentials": [
            *(
                {"credential": "registry-write", "dedication": "dedicated", "registry": name}
                for name in order
            ),
            DETAILS["credentials"][-1],
        ],
    }


def test_the_published_client_key_digest_and_fingerprint_are_reproduced() -> None:
    assert wire.client_key_digest(CLIENT_KEY) == CLIENT_KEY_DIGEST
    assert wire.key_fingerprint(CLIENT_KEY, wire.KeyKind.CLIENT_KEY) == "H0YT-F5K6-5QTM-5H1B"
    # The label separates the two kinds: one key has two digests.
    assert wire.key_digest(CLIENT_KEY, wire.KeyKind.STOREFRONT_PRINCIPAL) != CLIENT_KEY_DIGEST


def test_details_of_either_case_hold_their_one_spelling() -> None:
    assert details().wire() == DETAILS
    assert parse(wire.ConsentDetails, two_registries(["a", "b"])).registries == ("a", "b")
    introductions = details(case="introductions", credentials=DETAILS["credentials"][:1], retained=[])
    assert introductions.retained == ()


@pytest.mark.parametrize(
    "value",
    [
        two_registries(["b", "a"]),
        two_registries(["a", "a"]),
        {**DETAILS, "extra": 1},
        {name: member for name, member in DETAILS.items() if name != "replaces"},
        changed(DETAILS, ("credentials", 1, "permissions"), []),
        changed(DETAILS, ("credentials", 1, "permissions"), list(reversed(wire.PAID_PERMISSIONS))),
        changed(DETAILS, ("credentials",), list(reversed(DETAILS["credentials"]))),
        changed(DETAILS, ("retained",), []),
        changed(DETAILS, ("case",), "introductions"),
        # A fingerprint is never an identity on the wire.
        changed(DETAILS, ("storefront", "principal"), "H0YT-F5K6-5QTM-5H1B"),
        changed(DETAILS, ("storefront", "client_key_digest"), "H0YT-F5K6-5QTM-5H1B"),
    ],
    ids=[
        "unsorted_registry", "repeated_registry", "undefined_member", "missing_member",
        "empty_permissions", "reordered_permissions", "reordered_credentials",
        "paid_retaining_nothing", "introductions_with_payments", "fingerprint_principal",
        "fingerprint_digest",
    ],
)
def test_details_outside_the_one_spelling_are_refused(value: dict) -> None:
    with pytest.raises(ValidationError):
        parse(wire.ConsentDetails, value)


@pytest.mark.parametrize("permission", wire.PAID_PERMISSIONS)
def test_a_delivered_permission_is_never_also_retained(permission: str) -> None:
    with pytest.raises(ValidationError):
        details(retained=[permission])


@pytest.mark.parametrize("identifier", ["a", "7", "a" * 128, "a_.:-"])
def test_an_identifier_of_one_to_128_characters_is_taken(identifier: str) -> None:
    assert parse(wire.ConnectionRequest, {"connection": identifier}).connection == identifier


@pytest.mark.parametrize(
    "identifier", ["", "a" * 129, "_a", ".a", ":a", "-a", "a b", "a/b", "a\n", "\u00e9a"]
)
def test_another_spelling_of_an_identifier_is_refused(identifier: str) -> None:
    with pytest.raises(ValidationError):
        parse(wire.ConnectionRequest, {"connection": identifier})


def test_a_set_cannot_choose_the_order_of_a_form() -> None:
    value = details().wire()
    with pytest.raises(ValidationError):
        wire.ConsentDetails.model_validate({**value, "registries": {"example-registry"}})


def test_the_digest_covers_what_is_retained() -> None:
    assert wire.details_digest(details()) != wire.details_digest(
        details(retained=["another-readiness:read"])
    )


FORMS = {
    wire.ConnectionRequest: {"connection": "sc_example"},
    wire.GrantRequest: {**BINDING, "details_digest": DIGEST},
    wire.GrantStateRequest: {"connection": "sc_example", "attempt": "ga_example"},
    wire.AcknowledgeRequest: {
        "connection": "sc_example", "standing_record": "sr_example", "details_digest": DIGEST,
        "kind": "installed", "recorded_at": "2030-01-01T10:04:00Z",
    },
    wire.WithdrawRequest: {
        "connection": "sc_example", "standing_record": "sr_example", "details_digest": DIGEST,
        "cause": "failed",
    },
    wire.Delivery: {**BINDING, "key_id": "key_example", "secret": "not-a-real-key"},
    wire.Fence: {**BINDING, "key_id": "key_example"},
    wire.ConsentAnswer: {
        "user_code": "EXAMPLE-CODE", "verification_uri": "https://accounts.example.test/connect",
        "expires_at": "2030-01-01T10:08:00Z", "interval": 5,
    },
    wire.StateRead: {
        "connection": "sc_example",
        "approval": {
            "state": "expired", "expires_at": "2030-01-01T10:08:00Z",
            "valid_until": "2030-01-01T10:09:30Z",
        },
        "standing": {"id": "sr_example", "state": "ended", "cause": "failed"},
        "record": "header.claims.signature",
        "read_at": "2030-01-01T10:12:00Z", "valid_until": "2030-01-01T10:13:00Z",
    },
    wire.GrantAnswer: {"attempt": "ga_example", "state": "minted", "key_id": "key_example"},
    wire.KeyStateAnswer: {"attempt": "ga_example", "state": "not_minted", "key_id": None},
    wire.AcknowledgeAnswer: {"recorded": None, "standing": {"id": "sr_example", "state": "active"}},
    wire.WithdrawAnswer: {"standing": {"id": "sr_example", "state": "revoking", "cause": "failed"}},
    wire.ReadinessAnswer: {"connection": "sc_example", "readiness": b64(b"opaque answer")},
    wire.CustodyStatus: {
        "format": "arkhai.storefront-connection-delivery-status.v1", **BINDING,
        "key_id": "key_example", "state": "acknowledged",
        "first_acknowledgement": {"kind": "installed", "at": "2030-01-01T10:04:00Z"},
    },
    wire.RefusalBody: {"code": "issuance_unresolved"},
}


@pytest.mark.parametrize("model", FORMS, ids=lambda model: model.__name__)
def test_each_form_takes_exactly_its_members(model) -> None:
    value = FORMS[model]
    assert parse(model, value).wire() == value
    with pytest.raises(ValidationError):
        parse(model, {**value, "undefined": 1})
    for name in value:
        if name in ("first_acknowledgement",):
            continue
        with pytest.raises(ValidationError):
            parse(model, {key: member for key, member in value.items() if key != name})


NESTED = [
    (wire.ConsentDetails, DETAILS, ("storefront",)),
    (wire.ConsentDetails, DETAILS, ("credentials", 0)),
    (wire.ConsentDetails, DETAILS, ("credentials", 1)),
    (wire.GrantRequest, FORMS[wire.GrantRequest], ("recipient",)),
    (wire.GrantRequest, FORMS[wire.GrantRequest], ("window",)),
    (wire.StateRead, FORMS[wire.StateRead], ("approval",)),
    (wire.StateRead, FORMS[wire.StateRead], ("standing",)),
    (wire.CustodyStatus, FORMS[wire.CustodyStatus], ("first_acknowledgement",)),
]


@pytest.mark.parametrize(
    ("model", "value", "path"), NESTED,
    ids=[f"{model.__name__}-{'-'.join(map(str, path))}" for model, _, path in NESTED],
)
def test_each_nested_form_takes_exactly_its_members(model, value: dict, path: tuple) -> None:
    def nested(result: dict) -> dict:
        for step in path:
            result = result[step]
        return result

    parse(model, value)
    extra = copy.deepcopy(value)
    nested(extra)["undefined"] = 1
    with pytest.raises(ValidationError):
        parse(model, extra)
    for name in nested(value):
        lacking = copy.deepcopy(value)
        del nested(lacking)[name]
        with pytest.raises(ValidationError):
            parse(model, lacking)


def test_every_operation_form_is_covered() -> None:
    operations = [*wire.ACCOUNT_OPERATIONS.values(), *wire.DELIVERY_OPERATIONS.values()]
    used = {model for operation in operations for model in operation.answers}
    used |= {operation.request for operation in operations if operation.request is not None}
    assert used - set(FORMS) == {wire.ConsentDetails}


def status(state: str, **overrides) -> dict:
    value = {**FORMS[wire.CustodyStatus], "state": state, **overrides}
    if state != "acknowledged" and "first_acknowledgement" not in overrides:
        del value["first_acknowledgement"]
    return value


@pytest.mark.parametrize("state", ["awaiting", "fenced"])
def test_a_status_may_not_yet_know_the_key(state: str) -> None:
    assert parse(wire.CustodyStatus, status(state, key_id=None)).key_id is None


@pytest.mark.parametrize(
    ("model", "value"),
    [
        (wire.CustodyStatus, status("sealed", key_id=None)),
        (wire.CustodyStatus, status("withdrawn", key_id=None)),
        (wire.CustodyStatus, status("sealed", first_acknowledgement={
            "kind": "installed", "at": "2030-01-01T10:04:00Z"})),
        (wire.CustodyStatus, status("sealed", first_acknowledgement=None)),
        (wire.CustodyStatus, {
            key: member for key, member in status("acknowledged").items()
            if key != "first_acknowledgement"
        }),
        (wire.KeyStateAnswer, {"attempt": "ga_example", "state": "revoked", "key_id": None}),
        (wire.KeyStateAnswer, {"attempt": "ga_example", "state": "not_minted", "key_id": "key"}),
        (wire.Standing, {"id": "sr_example", "state": "active", "cause": "failed"}),
        (wire.Standing, {"id": "sr_example", "state": "active", "cause": None}),
        (wire.Standing, {"id": "sr_example", "state": "revoking"}),
        (wire.WithdrawRequest, {**FORMS[wire.WithdrawRequest], "cause": "withdrawn"}),
        (wire.WithdrawRequest, {**FORMS[wire.WithdrawRequest], "cause": "replaced"}),
        (wire.StateRead, {**FORMS[wire.StateRead], "record": None}),
        (wire.StateRead, changed(FORMS[wire.StateRead], ("approval", "state"), "pending")),
        (wire.GrantRequest, changed(
            FORMS[wire.GrantRequest], ("window", "ends_at"), "2030-01-01T10:11:00Z")),
        (wire.GrantRequest, changed(
            FORMS[wire.GrantRequest], ("window", "starts_at"), "2030-01-01T10:00:00+00:00")),
        (wire.GrantRequest, {**FORMS[wire.GrantRequest], "key_id": "key_example"}),
    ],
)
def test_a_member_is_present_exactly_when_its_state_says(model, value: dict) -> None:
    with pytest.raises(ValidationError):
        parse(model, value)


def _models_within(annotation):
    if isinstance(annotation, type) and issubclass(annotation, wire.WireModel):
        yield annotation
        for field in annotation.model_fields.values():
            yield from _models_within(field.annotation)
    for argument in typing.get_args(annotation):
        yield from _models_within(argument)


def test_no_answer_has_a_member_for_a_secret() -> None:
    operations = [*wire.ACCOUNT_OPERATIONS.values(), *wire.DELIVERY_OPERATIONS.values()]
    for operation in operations:
        for answer in operation.answers:
            for model in _models_within(answer):
                assert "secret" not in model.model_fields, (operation.name, model.__name__)


def test_a_delivery_never_shows_its_secret_in_a_repr_or_a_refusal() -> None:
    value = {**FORMS[wire.Delivery], "secret": "canary-not-a-real-key"}
    assert "canary" not in repr(parse(wire.Delivery, value))
    with pytest.raises(ValidationError) as refused:
        parse(wire.Delivery, {**value, "undefined": 1})
    assert "canary" not in str(refused.value)


def test_each_operation_retries_and_refuses_as_stated() -> None:
    account = wire.ACCOUNT_OPERATIONS
    assert list(account) == [
        "consent_request", "consent_state", "grant", "grant_state", "acknowledge",
        "withdraw", "payout_readiness",
    ]
    assert [name for name, op in account.items() if op.exact_retry is ExactRetry.RECORDED] == [
        "withdraw"
    ]
    assert {op.role for op in account.values()} == {"connection-service"}
    assert {op.role for op in wire.DELIVERY_OPERATIONS.values()} == {"connection-delivery"}
    assert account["grant_state"].resource == "attempt"
    non_final = {code for code, refusal in wire.REFUSALS.items() if not refusal.final}
    assert non_final == {
        "attempt_pending", "delivery_unresolved", "storefront_connections_off",
        "paid_connections_unavailable",
    }
    for name, operation in account.items():
        if non_final & set(operation.refusals):
            assert operation.exact_retry is ExactRetry.RERUN, name
        assert set(operation.refusals) <= set(wire.REFUSALS)
    for code in ("storefront_connections_off", "paid_connections_unavailable"):
        assert [name for name, op in account.items() if code in op.refusals] == [
            "consent_request", "grant",
        ], code
    assert list(wire.RefusalBody.model_fields) == ["code"]


def test_each_operation_has_its_method_path_resource_and_retry() -> None:
    operations = {**wire.ACCOUNT_OPERATIONS, **wire.DELIVERY_OPERATIONS}
    deliveries = "/v1/storefront-connection-deliveries/{attempt}"
    run, keep = ExactRetry.RERUN, ExactRetry.RECORDED
    assert {
        name: (op.method, op.path, op.resource, op.exact_retry) for name, op in operations.items()
    } == {
        "consent_request": ("POST", "/connections/consents", "connection", run),
        "consent_state": ("POST", "/connections/{connection}/state", "connection", run),
        "grant": ("POST", "/connections/{connection}/grant", "connection", run),
        "grant_state": ("POST", "/connections/{connection}/grant/{attempt}", "attempt", run),
        "acknowledge": ("POST", "/connections/{connection}/acknowledge", "connection", run),
        "withdraw": ("POST", "/connections/{connection}/withdraw", "connection", keep),
        "payout_readiness": (
            "POST", "/connections/{connection}/payout-readiness", "connection", run,
        ),
        "storefront-connection.deliver": ("PUT", deliveries, "attempt", keep),
        "storefront-connection.delivery-status": ("GET", deliveries, "attempt", run),
        "storefront-connection.fence-delivery": ("POST", f"{deliveries}/fence", "attempt", run),
    }


def test_each_operation_lists_its_refusals() -> None:
    operations = {**wire.ACCOUNT_OPERATIONS, **wire.DELIVERY_OPERATIONS}
    assert {name: set(op.refusals) for name, op in operations.items()} == {
        "consent_request": {
            "malformed_request", "consent_mismatch", "paid_connections_not_offered",
            "storefront_connections_off", "paid_connections_unavailable",
            "consent_requests_limited", "consent_code_unavailable", "consent_request_lapsed",
        },
        "consent_state": {"malformed_request", "connection_not_found", "slow_down"},
        "grant": {
            "malformed_request", "connection_not_found", "consent_mismatch",
            "consent_not_approved", "storefront_connections_off",
            "paid_connections_unavailable", "paid_connections_not_offered",
            "grant_in_progress", "issuance_unresolved",
            "grant_exists", "grant_refused", "consent_lapsed", "grant_window_lapsed",
            "connection_withdrawn", "grant_closed", "attempt_pending",
        },
        "grant_state": {"malformed_request", "connection_not_found", "attempt_pending"},
        "acknowledge": {
            "malformed_request", "connection_not_found", "consent_mismatch", "grant_missing",
            "delivery_unresolved",
        },
        "withdraw": {"malformed_request", "connection_not_found", "consent_mismatch"},
        "payout_readiness": {
            "malformed_request", "connection_not_found", "payout_readiness_unavailable",
        },
        "storefront-connection.deliver": {
            "malformed_request", "delivery_mismatch", "delivery_fenced", "delivery_concluded",
            "attempt_not_found",
        },
        "storefront-connection.delivery-status": {"attempt_not_found"},
        "storefront-connection.fence-delivery": {
            "malformed_request", "delivery_mismatch", "attempt_not_found",
        },
    }


def test_each_refusal_has_its_status() -> None:
    assert {code: refusal.status for code, refusal in wire.REFUSALS.items()} == {
        "malformed_request": 422, "consent_mismatch": 409, "paid_connections_not_offered": 409,
        "storefront_connections_off": 503, "consent_requests_limited": 429,
        "consent_code_unavailable": 503, "slow_down": 400, "grant_in_progress": 409,
        "issuance_unresolved": 503, "grant_exists": 409, "grant_refused": 502,
        "consent_lapsed": 410, "grant_window_lapsed": 410, "connection_withdrawn": 410,
        "grant_closed": 409, "consent_not_approved": 409, "consent_request_lapsed": 410,
        "connection_not_found": 404, "attempt_pending": 503, "delivery_unresolved": 503,
        "grant_missing": 409, "payout_readiness_unavailable": 503, "delivery_fenced": 409,
        "delivery_concluded": 409, "delivery_mismatch": 409, "attempt_not_found": 404,
        "paid_connections_unavailable": 503,
    }


#: The refusals of each operation that show nothing about what was or was not issued
#: or recorded; every other refusal it lists does.
INCONCLUSIVE = {
    "consent_request": {"storefront_connections_off", "paid_connections_unavailable"},
    "consent_state": {"connection_not_found", "slow_down"},
    "grant": {
        "storefront_connections_off", "paid_connections_unavailable", "consent_not_approved",
        "issuance_unresolved", "grant_in_progress", "grant_exists", "grant_closed",
        "attempt_pending", "connection_not_found", "consent_mismatch",
    },
    "grant_state": {"connection_not_found", "attempt_pending"},
    "acknowledge": {"connection_not_found", "delivery_unresolved"},
    "withdraw": {"connection_not_found"},
    "payout_readiness": {"connection_not_found"},
    **{name: set(op.refusals) for name, op in wire.DELIVERY_OPERATIONS.items()},
}
OPERATIONS = {**wire.ACCOUNT_OPERATIONS, **wire.DELIVERY_OPERATIONS}


@pytest.mark.parametrize(
    ("operation", "code"),
    [(name, code) for name, op in OPERATIONS.items() for code in op.refusals],
)
def test_each_operation_states_what_each_of_its_refusals_proves(operation: str, code: str) -> None:
    refusal = wire.REFUSALS[code]
    assert refusal.final is (code not in {
        "attempt_pending", "delivery_unresolved", "storefront_connections_off",
        "paid_connections_unavailable",
    })
    assert OPERATIONS[operation].proves_nothing(code) is (code in INCONCLUSIVE[operation])


def test_one_code_proves_nothing_of_a_delivery_and_something_of_a_consent_request() -> None:
    assert OPERATIONS["storefront-connection.deliver"].proves_nothing("malformed_request")
    assert OPERATIONS["storefront-connection.fence-delivery"].proves_nothing("malformed_request")
    assert not OPERATIONS["consent_request"].proves_nothing("malformed_request")


@pytest.mark.parametrize(
    ("operation", "code"),
    [("withdraw", "grant_refused"), ("consent_state", "malformed"), ("grant", "slow_down")],
)
def test_a_refusal_an_operation_does_not_list_proves_nothing(operation: str, code: str) -> None:
    assert OPERATIONS[operation].proves_nothing(code)


def state_read(state: str, read_at: str) -> dict:
    value = changed(FORMS[wire.StateRead], ("approval", "state"), state)
    return {**value, "read_at": read_at}


@pytest.mark.parametrize(
    ("state", "read_at"),
    [("approved", "2030-01-01T10:09:29Z"), ("expired", "2030-01-01T10:09:30Z")],
)
def test_a_given_approval_reads_approved_before_its_end_and_expired_from_it(
    state: str, read_at: str
) -> None:
    assert parse(wire.StateRead, state_read(state, read_at)).approval.state == state


@pytest.mark.parametrize(
    ("state", "read_at"),
    [("approved", "2030-01-01T10:09:30Z"), ("expired", "2030-01-01T10:09:29Z")],
)
def test_an_approval_state_contradicting_its_own_instants_is_refused(
    state: str, read_at: str
) -> None:
    with pytest.raises(ValidationError):
        parse(wire.StateRead, state_read(state, read_at))


def test_the_readiness_relay_keeps_the_answer_byte_for_byte() -> None:
    answer = bytes(range(256))
    relayed = wire.ReadinessAnswer.relay("sc_example", answer)
    assert parse(wire.ReadinessAnswer, relayed.wire()).answer_bytes() == answer


def test_a_record_is_signed_and_verified_under_an_ed25519_signer_alone() -> None:
    wallet = Eip191Signer(hashlib.sha256(b"development wallet signer").digest())
    record = parse(wire.ConsentRecord, record_value())
    with pytest.raises(ValueError):
        wire.sign_consent_record(wallet, record)
    with pytest.raises(wire.ConsentRecordRefused):
        verify(wire.sign_consent_record(CONSENT_SIGNER, record), consent_signer=wallet.identity)


def record_value(**overrides) -> dict:
    return {
        "format": "arkhai.storefront-connection-consent.v1",
        "audience": principal(SERVICE),
        "account": "00000000-0000-4000-8000-000000000001",
        "approval": "ap_example",
        "standing_record": "sr_example",
        "details": DETAILS,
        "approved_at": "2030-01-01T09:59:30Z",
        "valid_until": "2030-01-01T10:09:30Z",
        **overrides,
    }


def verify(compact: str, **overrides) -> wire.ConsentRecord:
    arguments = {
        "consent_signer": CONSENT_SIGNER.identity,
        "audience": SERVICE.identity,
        "details": details(),
        **overrides,
    }
    return wire.verify_consent_record(compact, **arguments)


def record_jws(signing: Ed25519Signer, claims: dict, **header: str) -> str:
    """A record from the kit's fixture, under the consent signer's header unless a
    member of it is given another value."""

    return build_consent_record(
        signing, claims, consent_signer=CONSENT_SIGNER.identity, header=header
    )


APPROVED_AT = wire.parse_instant("2030-01-01T09:59:30Z")
APPROVAL_END = wire.parse_instant("2030-01-01T10:09:30Z")


@pytest.mark.parametrize(
    ("instant", "holds"),
    [
        (APPROVED_AT - 1, False), (APPROVED_AT, True), (APPROVED_AT + 1, True),
        (APPROVAL_END - 1, True), (APPROVAL_END, False), (APPROVAL_END + 1, False),
    ],
)
def test_the_account_service_judges_both_bounds(instant: int, holds: bool) -> None:
    record = parse(wire.ConsentRecord, record_value())
    assert record.holds_for_account_service(instant) is holds


@pytest.mark.parametrize(
    ("instant", "tolerance", "holds"),
    [
        # The approval instant is the account service's to judge alone.
        (APPROVED_AT - 1, 0, True),
        (APPROVAL_END - 1, 0, True), (APPROVAL_END, 0, False), (APPROVAL_END + 1, 0, False),
        (APPROVAL_END - 31, 30, True), (APPROVAL_END - 30, 30, False),
        (APPROVAL_END - 29, 30, False),
    ],
)
def test_the_connection_service_judges_the_end_alone_and_earlier(
    instant: int, tolerance: int, holds: bool
) -> None:
    record = parse(wire.ConsentRecord, record_value())
    assert record.holds_for_connection_service(instant, clock_tolerance=tolerance) is holds


def test_a_tolerance_never_moves_the_end_later() -> None:
    record = parse(wire.ConsentRecord, record_value())
    with pytest.raises(ValueError):
        record.holds_for_connection_service(APPROVAL_END, clock_tolerance=-1)


@pytest.mark.parametrize(
    "compact",
    [
        record_jws(signer("login issuer"), record_value()),
        record_jws(signer("transfer signer"), record_value()),
        record_jws(CONSENT_SIGNER, record_value(), typ="at+jwt"),
        record_jws(CONSENT_SIGNER, record_value(), kid="another"),
        record_jws(CONSENT_SIGNER, record_value(), extra="member"),
        record_jws(CONSENT_SIGNER, record_value(valid_until="2030-01-01T10:09:31Z")),
        record_jws(CONSENT_SIGNER, record_value(audience=principal(signer("other")))),
        record_jws(CONSENT_SIGNER, {**record_value(), "extra": 1}),
        "not-a-jws",
    ],
    ids=[
        "login_issuer", "transfer_signer", "another_typ", "another_kid", "another_header",
        "longer_approval", "another_audience", "undefined_claim", "not_compact",
    ],
)
def test_a_record_that_does_not_hold_is_refused(compact: str) -> None:
    with pytest.raises(wire.ConsentRecordRefused):
        verify(compact)


@pytest.mark.parametrize(
    "path",
    [
        ("connection",),
        ("storefront", "name"),
        ("storefront", "base_url"),
        ("storefront", "principal"),
        ("storefront", "client_key_digest"),
        ("retained",),
        ("replaces",),
    ],
)
def test_a_record_differing_in_any_detail_is_refused(path: tuple) -> None:
    other = {
        "principal": principal(signer("other")),
        "client_key_digest": wire.permissions_digest(),
        "retained": ["another-readiness:read"],
    }.get(path[-1], "sc_other")
    differing = changed(DETAILS, path, other)
    with pytest.raises(wire.ConsentRecordRefused):
        verify(record_jws(CONSENT_SIGNER, record_value(details=differing)))


def test_a_record_naming_another_case_or_registry_is_refused() -> None:
    for differing in (
        {**DETAILS, "case": "introductions", "credentials": DETAILS["credentials"][:1], "retained": []},
        two_registries(["example-registry", "second-registry"]),
    ):
        with pytest.raises(wire.ConsentRecordRefused):
            verify(record_jws(CONSENT_SIGNER, record_value(details=differing)))


def messages_of_one_attempt() -> list[wire.AttemptBinding]:
    return [
        parse(wire.GrantRequest, FORMS[wire.GrantRequest]),
        parse(wire.Delivery, FORMS[wire.Delivery]),
        parse(wire.Fence, FORMS[wire.Fence]),
        parse(wire.CustodyStatus, FORMS[wire.CustodyStatus]),
        parse(wire.CustodyStatus, status("awaiting", key_id=None)),
        parse(wire.CustodyStatus, status("fenced", key_id=None)),
    ]


def test_every_message_about_one_attempt_binds_it_alike() -> None:
    for first in messages_of_one_attempt():
        for second in messages_of_one_attempt():
            assert wire.same_attempt_binding(first, second), (first, second)


#: One difference in each member of a binding, a nested member at a time.
DIFFERENCES = [
    {("attempt",): "ga_other"},
    {("connection",): "sc_other"},
    {("approval",): "ap_other"},
    {("payee",): "another-payee"},
    {("permissions_digest",): b64(hashlib.sha256(b"other").digest())},
    {("recipient", "principal"): principal(signer("other"))},
    {("recipient", "client_key_digest"): b64(hashlib.sha256(b"other").digest())},
    # A window's two instants move together, its length being fixed.
    {
        ("window", "starts_at"): "2030-01-01T10:00:01Z",
        ("window", "ends_at"): "2030-01-01T10:10:01Z",
    },
    {("key_id",): "key_other"},
]


@pytest.mark.parametrize(
    "changes", DIFFERENCES, ids=lambda changes: "-".join(next(iter(changes)))
)
def test_a_difference_in_any_member_is_another_binding(changes: dict) -> None:
    value = FORMS[wire.Fence]
    for path, replacement in changes.items():
        value = changed(value, path, replacement)
    other = parse(wire.Fence, value)
    for message in (wire.Delivery, wire.CustodyStatus):
        assert not wire.same_attempt_binding(parse(message, FORMS[message]), other)
        assert not wire.same_attempt_binding(other, parse(message, FORMS[message]))


def test_every_member_of_a_binding_has_a_difference_shown() -> None:
    shown = {path[0] for changes in DIFFERENCES for path in changes}
    assert shown == set(wire.KeyBinding.model_fields)
