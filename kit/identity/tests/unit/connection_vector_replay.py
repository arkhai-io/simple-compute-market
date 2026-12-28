"""The checks the storefront-connection vectors are replayed with.

It imports the kit and nothing of the test runner, so an environment holding the
kit's installed wheel alone can run it too.
"""

from __future__ import annotations

import base64
import hashlib
import json

from pydantic import ValidationError

from market_identity import (
    Ed25519Signer,
    Identity,
    TrustedIdentitySet,
    VerificationCode,
    verify_market_request,
    verify_market_response,
)
from market_identity import storefront_connection_consent as wire

OPERATIONS = {**wire.ACCOUNT_OPERATIONS, **wire.DELIVERY_OPERATIONS}
#: What each development key's seed is the digest of, before the key's name.
SEED_LABEL = "arkhai.market development storefront-connection key "
RECORD_REASONS = {
    "signer": "signature does not verify",
    "header": "header",
    "claims": "claims",
    "audience": "addressed to another",
    "details": "details differ",
}


def identity(vectors: dict, name: str) -> Identity:
    principal = vectors["keys"][name]["principal"]
    return Identity(scheme="ed25519", identifier=principal.split(":")[1])


def peers(operation: str) -> tuple[str, str, str]:
    """An operation's sender, its receiver and the signer of its answer."""

    if operation in wire.DELIVERY_OPERATIONS:
        return "transfer_signer", "connection_service", "connection_service"
    return "connection_service", "consent_signer", "consent_signer"


def parsed(model, body: str):
    try:
        return model.model_validate_json(body)
    except ValidationError:
        return None


def check_keys(vectors: dict) -> None:
    for name, key in vectors["keys"].items():
        seed = base64.urlsafe_b64decode(key["seed"] + "=")
        assert seed == hashlib.sha256((SEED_LABEL + name).encode()).digest(), name
        assert key["principal"] == f"ed25519:{Ed25519Signer(seed).identity.identifier}"


def check_digests(vectors: dict) -> None:
    client = Identity.model_validate_json(json.dumps(vectors["client_key"]))
    storefront = identity(vectors, "storefront")
    assert vectors["digests"] == {
        "client_key_digest": wire.client_key_digest(client),
        "client_key_fingerprint": wire.key_fingerprint(client, wire.KeyKind.CLIENT_KEY),
        "storefront_principal_digest": wire.key_digest(
            storefront, wire.KeyKind.STOREFRONT_PRINCIPAL
        ),
        "storefront_principal_fingerprint": wire.key_fingerprint(
            storefront, wire.KeyKind.STOREFRONT_PRINCIPAL
        ),
        "permissions_digest": wire.permissions_digest(),
        "details_digest": wire.details_digest(details_of(vectors)),
    }


def details_of(vectors: dict) -> wire.ConsentDetails:
    return wire.ConsentDetails.model_validate_json(json.dumps(vectors["details"]))


def check_answer(message: dict) -> None:
    operation = OPERATIONS[message["operation"]]
    response = message["response"]
    body = json.loads(response["body"])
    if message.get("profile_refusal"):
        assert (response["status"], body["code"]) == (409, "exact_retry_outcome_unknown")
    elif response["status"] == 200:
        assert any(parsed(model, response["body"]) for model in operation.answers), body
    else:
        code = wire.RefusalBody.model_validate_json(response["body"]).code
        assert code in operation.refusals
        assert response["status"] == wire.REFUSALS[code].status


def refusal_reason(vectors: dict, message: dict) -> str | None:
    """The first check a signed message fails, as its receiver and then the reader of
    its answer make them, or ``None``."""

    operation = OPERATIONS[message["operation"]]
    sender, receiver, answerer = peers(operation.name)
    request = message["request"]
    body = request["body"].encode()
    verified = verify_market_request(
        method=request["method"], headers=request["headers"], body=body
    )
    if not verified.verified:
        return "signature"
    stated = verified.request
    if stated.principal != identity(vectors, sender):
        return "signer"
    if stated.role != operation.role:
        return "role"
    if not stated.addressed_to(identity(vectors, receiver)):
        return "audience"
    assert (stated.operation, stated.method) == (operation.name, operation.method)
    response = message["response"]
    if response is not None:
        answered = verify_market_response(
            status=response["status"],
            headers=response["headers"],
            body=response["body"].encode(),
            request=stated.binding,
            expected_principals=TrustedIdentitySet(
                identities=(identity(vectors, answerer),)
            ),
            now=stated.created,
            max_skew=0,
        )
        if answered.code is VerificationCode.WRONG_PRINCIPAL:
            return "answer_signer"
        assert answered.verified, answered.code
    if operation.request is None:
        return answer_reason(operation, response) if body == b"" else "form"
    form = parsed(operation.request, request["body"])
    if form is None:
        return "form"
    value = form.wire()
    if operation.resource in value:
        assert stated.resource == value[operation.resource]
    return answer_reason(operation, response)


def answer_reason(operation, response: dict | None) -> str | None:
    """``answer_form`` where a successful answer is outside every form it may take."""

    if response is None or response["status"] != 200:
        return None
    if any(parsed(model, response["body"]) for model in operation.answers):
        return None
    return "answer_form"


def check_path(message: dict) -> None:
    """The request is made on its operation's path, naming its own resource."""

    operation = OPERATIONS[message["operation"]]
    request = message["request"]
    resource = request["headers"]["Market-Resource"]
    body = json.loads(request["body"]) if request["body"] else {}
    # An operation on an attempt names its connection, where its path has one, in
    # its body.
    connection = body.get("connection", resource) if operation.resource == "attempt" else resource
    expected = operation.path.replace("{attempt}", resource).replace("{connection}", connection)
    assert request["path"] == expected, message["operation"]


def details_by_connection(vectors: dict) -> dict[str, wire.ConsentDetails]:
    """What each connection of the vectors asked consent for."""

    requested = [vectors["details"]] + [
        json.loads(message["request"]["body"])
        for name, message in vectors["messages"].items()
        if name.startswith("consent_request_")
    ]
    return {
        value["connection"]: wire.ConsentDetails.model_validate_json(json.dumps(value))
        for value in requested
    }


def check_embedded_record(vectors: dict, message: dict) -> None:
    """A record inside an answer is the one for that connection, its details and its
    standing record."""

    response = message["response"]
    body = json.loads(response["body"]) if response else {}
    if response is None or response["status"] != 200 or not body.get("record"):
        return
    record = wire.verify_consent_record(
        body["record"],
        consent_signer=identity(vectors, "consent_signer"),
        audience=identity(vectors, "connection_service"),
        details=details_by_connection(vectors)[body["connection"]],
    )
    assert record.standing_record == body["standing"]["id"]
    assert record.valid_until == body["approval"]["valid_until"]


def check_message(vectors: dict, message: dict) -> None:
    assert refusal_reason(vectors, message) is None, message["operation"]
    check_path(message)
    if message["response"] is not None:
        check_answer(message)
        check_embedded_record(vectors, message)


def check_refused_message(vectors: dict, case: dict) -> None:
    assert refusal_reason(vectors, case) == case["refused"], case["name"]
    if case["response"] is not None:
        check_embedded_record(vectors, case)
    if case["refused"] == "form":
        check_answer(case)
        assert json.loads(case["response"]["body"]) == {"code": "malformed_request"}


def check_consent_record(vectors: dict, case: dict) -> None:
    details = details_of(vectors)
    if "details" in case:
        details = wire.ConsentDetails.model_validate_json(json.dumps(case["details"]))
    try:
        wire.verify_consent_record(
            case["compact"],
            consent_signer=identity(vectors, "consent_signer"),
            audience=identity(vectors, "connection_service"),
            details=details,
        )
    except wire.ConsentRecordRefused as error:
        assert case["refused"] is not None, case["name"]
        assert RECORD_REASONS[case["refused"]] in str(error), case["name"]
    else:
        assert case["refused"] is None, case["name"]


def sequence_messages(vectors: dict) -> list[dict]:
    return [
        step["message"]
        for sequence in vectors["sequences"] + vectors["grant_sequences"]
        for step in sequence["steps"]
        if "message" in step
    ]


def replay(vectors: dict) -> int:
    """Check everything the vectors state about the kit, and count the signed vectors."""

    check_keys(vectors)
    check_digests(vectors)
    messages = [*vectors["messages"].values(), *sequence_messages(vectors)]
    for message in messages:
        check_message(vectors, message)
    for case in vectors["refused_messages"]:
        check_refused_message(vectors, case)
    for case in vectors["consent_records"]:
        check_consent_record(vectors, case)
    return len(messages) + len(vectors["refused_messages"]) + len(vectors["consent_records"])
