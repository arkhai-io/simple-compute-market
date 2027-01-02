"""Writes the storefront-connection wire's vectors, the whole of ``vectors.json``.

The output is a function of this module and the kit's forms alone: every key is derived
from a fixed label, every instant is an offset from one fixed instant, and nothing reads
a clock, randomness, the environment or a network. Ed25519 signatures are deterministic,
so two runs write the same bytes.

What a vector states, its answers and its after-states, is written out here by hand. The
replay's models derive the same from the steps and compare.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
from pathlib import Path

from market_identity import (
    Ed25519Signer,
    Identity,
    MarketRequest,
    TrustedIdentitySet,
    canonical_json,
    sign_market_request,
    sign_market_response,
)
from market_identity import storefront_connection_consent as wire
from market_identity.fixtures.storefront_connection_consent import build_consent_record

TARGET = (
    Path(__file__).resolve().parents[2]
    / "src/market_identity/fixtures/storefront_connection_consent/vectors.json"
)
SEED_LABEL = "arkhai.market development storefront-connection key "
KEY_NAMES = (
    "consent_signer", "transfer_signer", "connection_service", "storefront",
    "login_issuer", "custody_signer",
)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _seed(name: str) -> bytes:
    return hashlib.sha256((SEED_LABEL + name).encode()).digest()


SIGNERS = {name: Ed25519Signer(_seed(name)) for name in KEY_NAMES}


def principal(name: str) -> str:
    return f"ed25519:{SIGNERS[name].identity.identifier}"


CLIENT = Identity(
    scheme="ed25519", identifier=_b64(hashlib.sha256(b"synthetic client key").digest())
)
T0 = wire.parse_instant("2030-01-01T10:00:00Z")


def at(offset: int) -> str:
    moment = datetime.datetime.fromtimestamp(T0 + offset, datetime.timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


#: The approval's two instants, as offsets.
APPROVED, APPROVAL_END = -30, 570
ACCOUNT = "00000000-0000-4000-8000-000000000001"
OTHER_ACCOUNT = "00000000-0000-4000-8000-000000000002"
SECRET = "development-paid-key-never-a-real-credential"


# --- Bodies ---------------------------------------------------------------------


def details(connection="sc_example", case="paid", replaces=None, **over) -> dict:
    credentials = [
        {"credential": "registry-write", "dedication": "dedicated", "registry": "example-registry"}
    ]
    if case == "paid":
        credentials.append(
            {"credential": "payments", "permissions": list(wire.PAID_PERMISSIONS)}
        )
    value = {
        "type": wire.CONSENT_DETAIL_TYPE,
        "connection": connection,
        "storefront": {
            "name": "Example GPU rack",
            "base_url": "https://storefront.example.test",
            "principal": principal("storefront"),
            "client_key_digest": wire.client_key_digest(CLIENT),
        },
        "case": case,
        "registries": ["example-registry"],
        "credentials": credentials,
        "retained": ["example-readiness:read"] if case == "paid" else [],
        "replaces": replaces,
    }
    value.update(over)
    return value


def digest_of(value: dict) -> str:
    return wire.details_digest(wire.ConsentDetails.model_validate_json(json.dumps(value)))


DETAILS = details()
INTRODUCTIONS = details("sc_introductions", "introductions")
REPLACEMENT = details("sc_replacement", replaces="sc_example")
#: Another connection of the same account, under its own consent and approval.
OTHER = details("sc_other")


def record_claims(consented: dict = DETAILS, standing_record="sr_example", **over) -> dict:
    claims = {
        "format": wire.CONSENT_RECORD_FORMAT,
        "audience": principal("connection_service"),
        "account": ACCOUNT,
        "approval": "ap_example",
        "standing_record": standing_record,
        "details": consented,
        "approved_at": at(APPROVED),
        "valid_until": at(APPROVAL_END),
    }
    claims.update(over)
    return claims


def record_of(claims: dict) -> str:
    return build_consent_record(SIGNERS["consent_signer"], claims)


RECORD = record_of(record_claims())
INTRODUCTIONS_RECORD = record_of(record_claims(INTRODUCTIONS))
REPLACEMENT_RECORD = record_of(record_claims(REPLACEMENT, "sr_replacement"))


def binding(attempt="ga_example", connection="sc_example", key=None, start=0,
            approval="ap_example") -> dict:
    value = {
        "attempt": attempt,
        "connection": connection,
        "approval": approval,
        "payee": ACCOUNT,
        "permissions_digest": wire.permissions_digest(),
        "recipient": {
            "principal": principal("storefront"),
            "client_key_digest": wire.client_key_digest(CLIENT),
        },
        "window": {"starts_at": at(start), "ends_at": at(start + wire.WINDOW_SECONDS)},
    }
    if key:
        value["key_id"] = key
    return value


def status(state: str, key="key_example", ack=None) -> dict:
    value = {"format": wire.DELIVERY_STATUS_FORMAT, **binding(), "key_id": key, "state": state}
    if ack:
        value["first_acknowledgement"] = {"kind": ack[0], "at": at(ack[1])}
    return value


def standing(state: str, cause=None, record_id="sr_example") -> dict:
    value = {"id": record_id, "state": state}
    if cause:
        value["cause"] = cause
    return value


def state_read(approval="approved", held=None, connection="sc_example", t=0, record=RECORD) -> dict:
    """A state read at ``t``; ``held`` is the standing record of a given approval."""

    return {
        "connection": connection,
        "approval": {
            "state": approval,
            "expires_at": at(480),
            "valid_until": at(APPROVAL_END) if held else None,
        },
        "standing": held,
        "record": record if held else None,
        "read_at": at(t),
        "valid_until": at(t + 60),
    }


CONSENT_ANSWER = {
    "user_code": "EXAMPLE-CODE",
    "verification_uri": "https://accounts.example.test/connect",
    "expires_at": at(480),
    "interval": 5,
}
STATE = {"connection": "sc_example"}
UNKNOWN_CONNECTION = {"connection": "sc_unknown"}
READINESS = wire.ReadinessAnswer.relay(
    "sc_example", b"opaque payments-service answer; this wire never reads it"
).wire()
DELIVERY = {**binding(key="key_example"), "secret": SECRET}
FENCE = binding(key="key_example")
ACKNOWLEDGED = status("acknowledged", ack=("installed", 200))


def withdraw_body(cause: str, connection="sc_example", record_id="sr_example",
                  consented: dict = DETAILS) -> dict:
    return {
        "connection": connection,
        "standing_record": record_id,
        "details_digest": digest_of(consented),
        "cause": cause,
    }


def report_body(kind: str, t: int, connection="sc_example", record_id="sr_example",
                consented: dict = DETAILS) -> dict:
    return {
        "connection": connection,
        "standing_record": record_id,
        "details_digest": digest_of(consented),
        "kind": kind,
        "recorded_at": at(t),
    }


def grant_body(attempt="ga_example", connection="sc_example", start=0) -> dict:
    approval, consented = (
        ("ap_other", OTHER) if connection == "sc_other" else ("ap_example", DETAILS))
    return {
        **binding(attempt, connection, start=start, approval=approval),
        "details_digest": digest_of(consented),
    }


def key_state_body(attempt="ga_example", connection="sc_example") -> dict:
    return {"connection": connection, "attempt": attempt}


def key_state(state: str, attempt="ga_example", key="key_example") -> dict:
    return {"attempt": attempt, "state": state, "key_id": None if state == "not_minted" else key}


def minted(attempt="ga_example", key="key_example") -> dict:
    return {"attempt": attempt, "state": "minted", "key_id": key}


def without(value: dict, member: str) -> dict:
    return {name: item for name, item in value.items() if name != member}


# --- Signed messages --------------------------------------------------------------


class Exchange:
    """Signs the messages of one build, numbering the request ids as it goes."""

    def __init__(self) -> None:
        self.requests = 0

    def message(self, operation, body, answer, code=200, *, t=0, request_id=None, origin=None,
                signer=None, role=None, audience=None, answer_signer=None, unanswered=False,
                resource=None, extra=None) -> dict:
        delivery = operation in wire.DELIVERY_OPERATIONS
        table = wire.DELIVERY_OPERATIONS if delivery else wire.ACCOUNT_OPERATIONS
        stated = table[operation]
        if resource is None:
            resource = (body or {}).get(stated.resource)
        path = stated.path.replace("{attempt}", resource).replace(
            "{connection}", (body or {}).get("connection", resource)
        )
        self.requests += 1
        request = MarketRequest(
            method=stated.method,
            operation=operation,
            resource=resource,
            request_id=request_id or f"req-{self.requests:04d}",
            role=role or stated.role,
            origin=T0 + t if origin is None else origin,
        )
        raw = b"" if body is None else canonical_json(body)
        sender = signer or ("transfer_signer" if delivery else "connection_service")
        receiver = audience or ("connection_service" if delivery else "consent_signer")
        signed = sign_market_request(
            signer=SIGNERS[sender], request=request, body=raw, created=T0 + t,
            audience=TrustedIdentitySet(identities=(SIGNERS[receiver].identity,)),
        )
        value = {
            "operation": operation,
            "request": {
                "method": stated.method, "path": path, "headers": signed.headers,
                "body": raw.decode(),
            },
        }
        if unanswered:
            value["response"] = None
        else:
            answered = canonical_json(answer)
            answerer = answer_signer or ("connection_service" if delivery else "consent_signer")
            response = sign_market_response(
                signer=SIGNERS[answerer], status=code, body=answered, request=request.binding,
                created=T0 + t,
            )
            value["response"] = {
                "status": code, "headers": response.headers, "body": answered.decode(),
            }
        value.update(extra or {})
        return value

    def refused(self, operation, body, code, **options) -> dict:
        return self.message(operation, body, {"code": code}, wire.REFUSALS[code].status, **options)


# --- Single messages --------------------------------------------------------------


def _messages(x: Exchange) -> dict:
    return {
        "consent_request": x.message(
            "consent_request", DETAILS, CONSENT_ANSWER, resource="sc_example"),
        "consent_request_introductions": x.message(
            "consent_request", INTRODUCTIONS, CONSENT_ANSWER, resource="sc_introductions"),
        "consent_request_replacement": x.message(
            "consent_request", REPLACEMENT, CONSENT_ANSWER, resource="sc_replacement"),
        "consent_state": x.message(
            "consent_state", STATE, state_read(held=standing("active")), t=30),
        "grant": x.message("grant", grant_body(), minted(), t=40),
        "grant_state": x.message("grant_state", key_state_body(), key_state("minted"), t=50),
        "acknowledge": x.message(
            "acknowledge", report_body("installed", 200),
            {"recorded": "installed", "standing": standing("active")}, t=210),
        "withdraw": x.message(
            "withdraw", withdraw_body("disconnected"),
            {"standing": standing("revoking", "disconnected")}, t=300),
        "payout_readiness": x.message("payout_readiness", STATE, READINESS, t=250),
        "delivery": x.message("storefront-connection.deliver", DELIVERY, status("sealed"), t=45),
        "delivery_status": x.message(
            "storefront-connection.delivery-status", None, status("sealed"), t=60,
            resource="ga_example"),
        "fence": x.message(
            "storefront-connection.fence-delivery", FENCE, status("sealed"), t=60),
        "delivery_status_acknowledged": x.message(
            "storefront-connection.delivery-status", None, ACKNOWLEDGED, t=260,
            resource="ga_example"),
    }


def _refused_messages(x: Exchange, messages: dict) -> list:
    cases: list = []

    def bad_form(name, operation, body, **options):
        cases.append({
            "name": name, "refused": "form",
            **x.refused(operation, body, "malformed_request", **options),
        })

    def consent(name, value):
        bad_form(name, "consent_request", value, resource="sc_example")

    consent("unsorted_registries", details(registries=["b", "a"]))
    consent("repeated_registry", details(registries=["a", "a"]))
    consent("undefined_detail_member", {**DETAILS, "account": "x"})
    consent("fingerprint_for_principal", details(storefront={
        **DETAILS["storefront"], "principal": "H0YT-F5K6-5QTM-5H1B"}))
    consent("empty_permissions", details(credentials=[
        DETAILS["credentials"][0], {"credential": "payments", "permissions": []}]))
    consent("permission_delivered_and_retained", details(retained=["transactions:read"]))
    bad_form("undefined_state_member", "consent_state", {**STATE, "extra": 1})
    bad_form("missing_details_digest", "grant", without(grant_body(), "details_digest"))
    bad_form("grant_names_a_key", "grant", {**grant_body(), "key_id": "key_example"})
    bad_form("identifier_outside_its_alphabet", "grant", {**grant_body(), "approval": "_ap"})
    bad_form("identifier_too_long", "grant", {**grant_body(), "approval": "a" * 129})
    bad_form("missing_attempt", "grant_state", STATE, resource="ga_example")
    bad_form("unknown_kind", "acknowledge",
             {**report_body("installed", 200), "kind": "running"})
    bad_form("sellers_cause", "withdraw", withdraw_body("withdrawn"))
    bad_form("replacement_cause", "withdraw", withdraw_body("replaced"))
    bad_form("undefined_readiness_member", "payout_readiness", {**STATE, "account": "x"})
    bad_form("delivery_without_secret", "storefront-connection.deliver",
             binding(key="key_example"))
    bad_form("fence_without_key", "storefront-connection.fence-delivery", binding())

    # Answers that verify and are outside their form, so they are evidence of nothing.
    def bad_answer(name, operation, body, answer, **options):
        cases.append({
            "name": name, "refused": "answer_form",
            **x.message(operation, body, answer, **options),
        })

    bad_answer("withdrawn_status_without_a_key", "storefront-connection.delivery-status", None,
               status("withdrawn", key=None), t=700, resource="ga_example")
    bad_answer("approved_past_its_end", "consent_state", STATE,
               state_read(held=standing("active"), t=APPROVAL_END), t=APPROVAL_END)
    bad_answer("expired_before_its_end", "consent_state", STATE,
               state_read("expired", standing("active"), t=APPROVAL_END - 1), t=APPROVAL_END - 1)

    accepted = {
        "consent_request": (DETAILS, "sc_example", "consent_request"),
        "consent_state": (STATE, None, "consent_state"),
        "grant": (grant_body(), None, "grant"),
        "grant_state": (key_state_body(), None, "grant_state"),
        "acknowledge": (report_body("installed", 200), None, "acknowledge"),
        "withdraw": (withdraw_body("failed"), None, "withdraw"),
        "payout_readiness": (STATE, None, "payout_readiness"),
        "storefront-connection.deliver": (DELIVERY, None, "delivery"),
        "storefront-connection.delivery-status": (None, "ga_example", "delivery_status"),
        "storefront-connection.fence-delivery": (FENCE, None, "fence"),
    }
    for operation, (body, resource, _) in accepted.items():
        delivery = operation in wire.DELIVERY_OPERATIONS
        wrong = (
            ("signer", {"signer": "consent_signer" if delivery else "storefront"}),
            ("role", {"role": "seller"}),
            ("audience", {"audience": "custody_signer"}),
        )
        for reason, options in wrong:
            cases.append({
                "name": f"{operation}_wrong_{reason}", "refused": reason,
                **x.message(operation, body, None, unanswered=True, resource=resource, **options),
            })
    for operation, (body, resource, answered) in accepted.items():
        delivery = operation in wire.DELIVERY_OPERATIONS
        cases.append({
            "name": f"{operation}_answer_wrong_signer", "refused": "answer_signer",
            **x.message(
                operation, body, json.loads(messages[answered]["response"]["body"]),
                answer_signer="consent_signer" if delivery else "transfer_signer",
                resource=resource),
        })
    return cases


def _consent_records() -> list:
    def signed_by(name):
        return build_consent_record(
            SIGNERS[name], record_claims(),
            consent_signer=SIGNERS["consent_signer"].identity)

    registries = ["example-registry", "second-registry"]
    wider = details(registries=registries, credentials=[
        *({"credential": "registry-write", "dedication": "dedicated", "registry": name}
          for name in registries),
        DETAILS["credentials"][1],
    ])
    cases = [
        ("accepted", None, RECORD),
        ("signed_by_login_issuer", "signer", signed_by("login_issuer")),
        ("signed_by_transfer_signer", "signer", signed_by("transfer_signer")),
        ("another_type", "header", build_consent_record(
            SIGNERS["consent_signer"], record_claims(), header={"typ": "at+jwt"})),
        ("another_audience", "audience",
         record_of(record_claims(audience=principal("storefront")))),
        ("wider_details", "details", record_of(record_claims(wider))),
        ("another_retained_permission", "details",
         record_of(record_claims(details(retained=["other-readiness:read"])))),
        ("longer_approval", "claims",
         record_of(record_claims(valid_until=at(APPROVAL_END + 1)))),
    ]
    records = [{"name": n, "refused": r, "compact": c} for n, r, c in cases]
    # A record of another request states the details it is verified against.
    records += [
        {"name": "accepted_introductions", "refused": None, "compact": INTRODUCTIONS_RECORD,
         "details": INTRODUCTIONS},
        {"name": "accepted_replacement", "refused": None, "compact": REPLACEMENT_RECORD,
         "details": REPLACEMENT},
    ]
    return records


# --- Sequences ----------------------------------------------------------------------

R_REQ = "The account service commits a consent request only within its bound"
R_PEND = "A pending consent answers its first user code again and issues no device code"
R_OPS = "The account service serves seven named operations with defined retries and refusals"
R_READ = "The account service answers one signed consent-state read"
R_END = "The connection service ends a connection by one withdrawal with its cause"
R_CAUSE = "A standing record keeps the first cause recorded for its end"
R_DEL = "The account service delivers the paid key in a request to one fixed peer"
R_REV = "A possibly delivered key is revoked only on authoritative evidence"
R_REP = "The account service orders acknowledgement reports against a withdrawal"
R_RELAY = "The account service relays Arkhai payments' signed readiness verbatim"
R_OFF = "A switched-off account service still ends the connections it holds"
R_KEY = "The account service states an attempt's key state only from authority"


def step(t: int, message: dict, **after) -> dict:
    return {"at": at(t), "message": message, "after": after}


def event(t: int, name: str, **after) -> dict:
    return {"at": at(t), "event": name, "after": after}


def sent(**over) -> dict:
    """An attempt whose key was minted and marked for sending, not yet settled."""

    return {
        "attempt": "awaiting", "send_mark": True, "standing": "active", "key": "minted",
        "key_ids": ["key_example"], "account_held": True, **over,
    }


def _sequences(x: Exchange) -> list:
    sequences: list = []

    def sequence(name, requirement, prior, steps, **extra):
        sequences.append(
            {"name": name, "requirement": requirement, "prior": prior, "steps": steps, **extra})

    def consent_request(answer, t=0, **options):
        return x.message(
            "consent_request", DETAILS, answer, t=t, resource="sc_example",
            request_id="req-consent", origin=T0, **options)

    def refused_request(code, t=0, body=DETAILS, **options):
        return x.refused("consent_request", body, code, t=t, resource="sc_example", **options)

    def read(t, answer, body=STATE):
        return x.message("consent_state", body, answer, t=t)

    def refused_read(t, code, body=STATE):
        return x.refused("consent_state", body, code, t=t)

    sequence("pending_consent_repeated", R_PEND, {"consent": "none"}, [
        step(0, consent_request(CONSENT_ANSWER), consent="pending"),
        step(20, consent_request(CONSENT_ANSWER, t=20), consent="pending"),
    ])
    sequence("pending_consent_named_with_another_body", R_PEND, {"consent": "pending"}, [
        step(30, refused_request("consent_mismatch", t=30, body=details(storefront={
            **DETAILS["storefront"], "name": "Another rack"})), consent="pending"),
    ])
    for state, held in (("approved", standing("active")), ("denied", None), ("expired", None)):
        sequence(f"{state}_consent_repeated", R_PEND, {"consent": state}, [
            step(500, consent_request(state_read(state, held, t=500), t=500), consent=state),
        ])
    sequence("consent_request_past_its_commit_bound", R_REQ, {"consent": "none"}, [
        step(601, refused_request("consent_request_lapsed", t=601, origin=T0), consent="none"),
        step(640, refused_read(640, "connection_not_found"), consent="none"),
    ])
    sequence("pending_consent_read_too_soon", R_READ, {"consent": "pending"}, [
        step(10, read(10, state_read("pending", t=10)), consent="pending"),
        step(11, refused_read(11, "slow_down"), consent="pending"),
    ])
    for name, code in (
        ("paid_connections_not_offered_at_a_consent_request", "paid_connections_not_offered"),
        ("paid_dependency_failing_at_a_consent_request", "paid_connections_unavailable"),
    ):
        sequence(name, R_OPS, {"consent": "none"}, [
            step(0, refused_request(code), consent="none"),
        ])
    sequence("given_approval_read_after_its_end", R_READ,
             {"consent": "approved", "standing": "active", "attempt": "acknowledged",
              "key": "minted", "key_ids": ["key_example"]}, [
        step(600, read(600, state_read("expired", standing("active"), t=600)),
             consent="expired", standing="active"),
    ])

    def deliver(t, answer=None, body=DELIVERY, **options):
        return x.message("storefront-connection.deliver", body, answer, t=t, **options)

    def refused_delivery(t, code, body=DELIVERY):
        return x.refused("storefront-connection.deliver", body, code, t=t)

    def status_read(t, answer, **options):
        return x.message(
            "storefront-connection.delivery-status", None, answer, t=t,
            resource="ga_example", **options)

    def fence(t, answer, body=FENCE, **options):
        return x.message("storefront-connection.fence-delivery", body, answer, t=t, **options)

    def refused_fence(t, code, body):
        return x.refused("storefront-connection.fence-delivery", body, code, t=t)

    def key_read(t, state):
        return x.message("grant_state", key_state_body(), key_state(state), t=t)

    first = deliver(45, status("sealed"), request_id="req-deliver")
    sequence("delivery_repeated_exactly", R_DEL, {"attempt": "awaiting"}, [
        step(45, first, attempt="sealed", send_mark=True),
        step(46, first, attempt="sealed", keys=1, sends=1),
    ])
    unknown_outcome = {
        "code": "exact_retry_outcome_unknown",
        "detail": "The request's attempt ended without a recorded outcome; read current state "
                  "before sending a new request",
    }

    def outcome_unknown():
        return deliver(50, unknown_outcome, request_id="req-deliver", origin=T0 + 45, code=409,
                       extra={"profile_refusal": True})

    sequence("delivery_resent_only_on_awaiting", R_DEL, {"attempt": "awaiting"}, [
        step(45, deliver(45, request_id="req-deliver", unanswered=True), send_mark=True),
        step(50, outcome_unknown(), revoked=False),
        step(51, status_read(51, status("awaiting")), attempt="awaiting"),
        step(52, deliver(52, status("sealed"), request_id="req-deliver-again"),
             attempt="sealed", keys=1, sends=2),
    ])
    sequence("delivery_not_resent_once_sealed", R_DEL,
             {"attempt": "sealed", "send_mark": True, "delivery_requests": ["req-deliver"]}, [
        step(50, outcome_unknown(), revoked=False),
        step(51, status_read(51, status("sealed")), attempt="sealed", sends=0, revoked=False),
    ])

    def unanswered_grant():
        return x.message("grant", grant_body(), None, t=40, request_id="req-grant",
                         unanswered=True)

    def grant_answer():
        return x.message("grant", grant_body(), minted(), t=45, request_id="req-grant",
                         origin=T0 + 40)

    sequence("delivery_overtakes_the_mint_answer", R_DEL, {"attempt": "none"}, [
        step(40, unanswered_grant(), attempt="awaiting"),
        step(41, deliver(41, status("sealed")), attempt="sealed"),
        step(45, grant_answer(), attempt="sealed", keys=1, account_held=True),
    ])

    fenced = fence(60, status("fenced"), request_id="req-fence")
    sequence("fence_wins_over_a_late_delivery", R_REV, sent(), [
        step(60, fenced, attempt="fenced"),
        step(61, refused_delivery(61, "delivery_fenced"), attempt="fenced"),
        step(62, fenced, attempt="fenced"),
        step(63, key_read(63, "revoking"), key="revoking"),
        event(70, "revocation_confirmed", key="revoked"),
        step(71, key_read(71, "revoked"), key="revoked"),
    ])
    sequence("fence_loses_to_a_sealed_delivery", R_REV, sent(), [
        step(45, first, attempt="sealed"),
        step(60, fence(60, status("sealed")), attempt="sealed", revoked=False),
        step(61, key_read(61, "minted"), key="minted"),
    ])
    sequence("fence_of_another_binding_or_attempt", R_REV, sent(), [
        step(60, refused_fence(60, "delivery_mismatch", binding(key="key_other")),
             attempt="awaiting"),
        step(61, refused_fence(
            61, "attempt_not_found", binding("ga_unknown", key="key_example")),
             attempt="awaiting"),
    ])
    sequence("status_of_an_unknown_attempt", R_REV, {"attempt": "none"}, [
        step(60, x.refused("storefront-connection.delivery-status", None, "attempt_not_found",
                           t=60, resource="ga_unknown"), attempt="none"),
    ])

    other_digest = wire.client_key_digest(SIGNERS["custody_signer"].identity)
    mismatches = {
        "connection": {**DELIVERY, "connection": "sc_other"},
        "approval": {**DELIVERY, "approval": "ap_other"},
        "key_id": {**DELIVERY, "key_id": "key_other"},
        "payee": {**DELIVERY, "payee": OTHER_ACCOUNT},
        "permissions_digest": {**DELIVERY, "permissions_digest": other_digest},
        "storefront_principal": {**DELIVERY, "recipient": {
            **DELIVERY["recipient"], "principal": principal("custody_signer")}},
        "client_key_digest": {**DELIVERY, "recipient": {
            **DELIVERY["recipient"], "client_key_digest": other_digest}},
        "window": {**DELIVERY, "window": {"starts_at": at(1), "ends_at": at(601)}},
    }
    for member, body in mismatches.items():
        sequence(f"delivery_naming_another_{member}", R_DEL, sent(), [
            step(45, refused_delivery(45, "delivery_mismatch", body), attempt="awaiting"),
        ])
    sequence("delivery_of_an_unknown_attempt", R_DEL, {"attempt": "none"}, [
        step(45, refused_delivery(
            45, "attempt_not_found",
            {**binding("ga_unknown", key="key_example"), "secret": SECRET}), attempt="none"),
    ])
    sequence("delivery_of_a_concluded_attempt", R_DEL, sent(attempt="sealed"), [
        step(50, refused_delivery(50, "delivery_concluded"), attempt="sealed", revoked=False),
    ])
    # No key id is known until the fence that overtakes the mint answer names it.
    sequence("fence_overtakes_the_mint_answer", R_REV, sent(key_ids=[]), [
        step(40, unanswered_grant(), attempt="awaiting", keys=0),
        step(41, fence(41, status("fenced")), attempt="fenced", keys=1),
        step(45, grant_answer(), attempt="fenced", keys=1),
    ])
    sequence("fence_of_an_acknowledged_attempt", R_REV,
             sent(attempt="acknowledged", account_held=False, recorded="installed"), [
        step(260, fence(260, ACKNOWLEDGED), attempt="acknowledged", revoked=False),
        step(261, key_read(261, "minted"), key="minted"),
    ])
    sequence("consent_requests_at_their_cap", R_REQ,
             {"consent": "none", "pending_requests": "at_cap"}, [
        step(0, refused_request("consent_requests_limited"), consent="none"),
    ])
    sequence("pending_code_that_cannot_be_opened", R_PEND,
             {"consent": "pending", "code": "cannot_be_opened"}, [
        step(30, refused_request("consent_code_unavailable", t=30), consent="pending"),
    ])

    sequence("revocation_on_a_withdrawn_status", R_REV, sent(attempt="sealed"), [
        step(700, status_read(700, status("withdrawn")),
             attempt="withdrawn", standing="revoking", cause="failed"),
        step(701, key_read(701, "revoking"), key="revoking", account_held=True),
    ])
    sequence("silence_revokes_and_clears_nothing", R_REV, sent(), [
        step(700, status_read(700, None, unanswered=True), revoked=False),
        step(701, fence(701, None, unanswered=True), revoked=False),
        step(900, key_read(900, "minted"), key="minted", account_held=True),
    ])

    def report(t, kind, recorded, held, recorded_at=None, body=None):
        body = body or report_body(kind, t if recorded_at is None else recorded_at)
        return x.message("acknowledge", body, {"recorded": recorded, "standing": held}, t=t)

    def refused_report(t, code, body=None):
        return x.refused("acknowledge", body or report_body("installed", 200), code, t=t)

    sequence("lost_receipt_reconciled_by_a_status_read", R_REV,
             sent(attempt="sealed", receipt="lost"), [
        step(200, refused_report(200, "delivery_unresolved"), recorded=None),
        step(201, status_read(201, status("sealed")), revoked=False, account_held=True),
        step(210, report(210, "installed", "installed", standing("active"), recorded_at=200),
             recorded="installed"),
    ])
    sequence("sealed_status_read_on_to_acknowledged", R_REV, sent(attempt="sealed"), [
        step(100, status_read(100, status("sealed")), attempt="sealed", account_held=True),
        step(260, status_read(260, ACKNOWLEDGED),
             attempt="acknowledged", account_held=False, revoked=False),
    ])
    sequence("sealed_status_read_on_to_withdrawn", R_REV, sent(attempt="sealed"), [
        step(100, status_read(100, status("sealed")), attempt="sealed", account_held=True),
        step(700, status_read(700, status("withdrawn")), attempt="withdrawn",
             standing="revoking", cause="failed", key="revoking", account_held=True),
        event(720, "revocation_confirmed",
              standing="ended", cause="failed", key="revoked", account_held=False),
    ])

    def withdraw(t, cause, held, **options):
        return x.message("withdraw", withdraw_body(cause), {"standing": held}, t=t, **options)

    def refused_withdraw(t, code, body):
        return x.refused("withdraw", body, code, t=t)

    sequence("confirmed_revocation_ends_the_reads_for_that_key_alone", R_REV,
             sent(other_obligations="stand"), [
        step(100, withdraw(100, "disconnected", standing("revoking", "disconnected")),
             reads_owed=["key_example"]),
        event(120, "revocation_confirmed",
              key="revoked", reads_owed=[], other_obligations="stand"),
    ], note="Only the named key's read and fence duties end; no other issuance, cleanup, "
            "standing or reporting obligation is discharged.")

    # An end by custody status, against the connection service's withdrawal: the first
    # recorded gives the cause, and the key holds the account until it is revoked.
    for state, prior_state, ends_at in (("fenced", "awaiting", 60), ("withdrawn", "sealed", 700)):
        def ending(t, state=state):
            if state == "fenced":
                return fence(t, status(state))
            return status_read(t, status(state))

        for order in ("before_the_withdrawal", "after_the_withdrawal",
                      "with_the_withdrawal_repeated"):
            after_withdrawal = order == "after_the_withdrawal"
            cause = "disconnected" if after_withdrawal else "failed"
            held = {"standing": "revoking", "cause": cause, "key": "revoking",
                    "account_held": True}
            repeated = withdraw(
                ends_at + 10, "disconnected", standing("revoking", cause),
                request_id="req-withdraw")
            if after_withdrawal:
                steps = [
                    step(ends_at - 10, withdraw(
                        ends_at - 10, "disconnected", standing("revoking", cause)), **held),
                    step(ends_at, ending(ends_at), attempt=state, **held),
                ]
            else:
                steps = [
                    step(ends_at, ending(ends_at), attempt=state, **held),
                    step(ends_at + 10, repeated, **held),
                ]
            if order == "with_the_withdrawal_repeated":
                steps.append(step(ends_at + 15, repeated, **held))
            ended = {"standing": "ended", "cause": cause, "key": "revoked",
                     "account_held": False}
            steps.append(event(ends_at + 20, "revocation_confirmed", **ended))
            read_at = ends_at + 30
            approval = "approved" if read_at < APPROVAL_END else "expired"
            steps.append(step(read_at, read(read_at, state_read(
                approval, standing("ended", cause), t=read_at)), **ended))
            sequence(f"end_by_{state}_status_{order}", R_CAUSE,
                     sent(attempt=prior_state), steps)

    sequence("status_contradicting_a_recorded_acknowledgement", R_CAUSE,
             sent(attempt="acknowledged", account_held=False, recorded="installed"), [
        step(700, status_read(700, status("withdrawn")), attempt="acknowledged",
             standing="active", cause=None, key="minted", account_held=False, revoked=False),
    ])

    sequence("status_contradicting_a_verified_status", R_CAUSE, sent(attempt="sealed"), [
        step(260, status_read(260, ACKNOWLEDGED), attempt="acknowledged", account_held=False),
        step(700, status_read(700, status("withdrawn")), attempt="acknowledged",
             standing="active", cause=None, key="minted", account_held=False, revoked=False),
    ])

    sequence("report_for_a_connection_issued_no_key", R_REP,
             {"attempts": "none with a key or an unknown outcome"}, [
        step(200, refused_report(200, "grant_missing"), closed_to_grants=True),
        step(201, x.refused("grant", grant_body("ga_later"), "grant_closed", t=201),
             paid_calls=0),
    ])
    sequence("report_while_the_mint_outcome_is_unknown", R_REP, {"paid_call": "unknown"}, [
        step(200, refused_report(200, "delivery_unresolved"), recorded=None),
    ])
    sequence("report_after_an_end_with_delivery_unproven", R_REP,
             {"attempt": "awaiting", "standing": "revoking", "cause": "failed"}, [
        step(200, report(200, "installed", None, standing("revoking", "failed")),
             recorded=None, standing="revoking"),
    ])
    sequence("reports_record_forward_only", R_REP,
             {"attempt": "acknowledged", "standing": "active"}, [
        step(210, report(210, "verified", "verified", standing("active")), recorded="verified"),
        step(220, report(220, "installed", "verified", standing("active"), recorded_at=200),
             recorded="verified"),
    ])
    new = ("sc_replacement", "sr_replacement", REPLACEMENT)

    def new_standing(state, cause=None):
        return standing(state, cause, "sr_replacement")

    replacing = {"replaced": "active", "replacement": "active"}
    sequence("verified_report_retires_the_replaced_connection", R_REP, replacing, [
        step(210, report(210, "verified", "verified", new_standing("active"),
                         body=report_body("verified", 210, *new)),
             recorded="verified", replaced="revoking"),
        step(220, read(220, state_read(held=standing("revoking", "replaced"), t=220)),
             replaced="revoking"),
    ])
    sequence("withdrawal_before_the_verified_report", R_REP, replacing, [
        step(200, x.message(
            "withdraw", withdraw_body("failed", *new),
            {"standing": new_standing("revoking", "failed")}, t=200),
             replacement="revoking", replaced="active"),
        step(210, report(210, "verified", None, new_standing("revoking", "failed"),
                         body=report_body("verified", 210, *new)),
             recorded=None, replaced="active"),
    ])

    retired = {"recorded": "verified", "replaced": "ended", "replacement": "active"}
    sequence("report_repeated_after_an_end", R_REP, retired, [
        step(300, x.message(
            "withdraw", withdraw_body("disconnected", *new),
            {"standing": new_standing("revoking", "disconnected")}, t=300),
             recorded="verified", replacement="revoking", replaced="ended"),
        step(310, report(310, "verified", "verified", new_standing("revoking", "disconnected"),
                         body=report_body("verified", 210, *new)),
             recorded="verified", replacement="revoking", replaced="ended"),
    ])

    holding = {"standing": "active", "key": "minted", "key_ids": ["key_example"]}
    for cause in ("disconnected", "lapsed", "failed"):
        sequence(f"withdrawal_{cause}", R_END, holding, [
            step(300, withdraw(300, cause, standing("revoking", cause)),
                 standing="revoking", cause=cause),
            event(320, "revocation_confirmed", standing="ended", cause=cause),
            step(321, read(321, state_read(held=standing("ended", cause), t=321)),
                 standing="ended", cause=cause),
        ])
    sequence("seller_withdrawal_is_read", R_READ, holding, [
        event(300, "seller_withdraws", standing="revoking"),
        step(301, read(301, state_read(held=standing("revoking", "withdrawn"), t=301)),
             standing="revoking", cause="withdrawn"),
        event(320, "revocation_confirmed", standing="ended"),
        step(321, read(321, state_read(held=standing("ended", "withdrawn"), t=321)),
             standing="ended", cause="withdrawn"),
    ])

    def readiness(t, answer=READINESS):
        return x.message("payout_readiness", STATE, answer, t=t)

    def refused_readiness(t, code, body=STATE):
        return x.refused("payout_readiness", body, code, t=t)

    active = {"standing": "active"}
    sequence("readiness_relayed_verbatim", R_RELAY, active, [
        step(250, readiness(250), standing="active"),
    ])
    sequence("readiness_without_a_payments_answer", R_RELAY, active, [
        step(250, refused_readiness(250, "payout_readiness_unavailable"), standing="active"),
    ])
    sequence("provider_refuses_the_paid_key", R_OPS, {"attempt": "none"}, [
        step(40, x.refused("grant", grant_body(), "grant_refused", t=40), key="not_minted",
             paid_calls=1),
        step(41, key_read(41, "not_minted"), key="not_minted", paid_calls=1),
    ])
    sequence("key_state_of_an_unrecorded_attempt", R_KEY, {"attempt": "none"}, [
        step(40, key_read(40, "not_minted"), key="not_minted"),
        step(41, x.refused("grant", grant_body(), "grant_closed", t=41), paid_calls=0),
    ])

    # What an account service holding nothing for a connection answers, and what one
    # refuses that names other details than the consent's.
    unknown = {"consent": "none"}
    sequence("grant_for_an_unknown_connection", R_OPS, unknown, [
        step(40, x.refused("grant", grant_body(connection="sc_unknown"),
                           "connection_not_found", t=40), paid_calls=0),
        step(41, x.refused("grant_state", key_state_body(connection="sc_unknown"),
                           "connection_not_found", t=41), consent="none"),
    ])
    sequence("report_and_withdrawal_of_an_unknown_connection", R_OPS, unknown, [
        step(200, refused_report(200, "connection_not_found",
                                 report_body("installed", 200, "sc_unknown")), recorded=None),
        step(201, refused_withdraw(
            201, "connection_not_found", withdraw_body("failed", "sc_unknown")), consent="none"),
        step(202, refused_readiness(202, "connection_not_found", UNKNOWN_CONNECTION),
             consent="none"),
    ])
    other = details(storefront={**DETAILS["storefront"], "name": "Another rack"})
    sequence("report_and_withdrawal_naming_other_details", R_OPS,
             {"standing": "active"}, [
        step(200, refused_report(200, "consent_mismatch",
                                 report_body("installed", 200, consented=other)),
             recorded=None),
        step(201, refused_withdraw(201, "consent_mismatch",
                                   withdraw_body("failed", consented=other)),
             standing="active"),
    ])

    off = {"switch": "off", "consent": "none"}
    sequence("switched_off_refuses_a_consent_request", R_OFF, off, [
        step(0, refused_request("storefront_connections_off"), consent="none"),
        step(640, refused_read(640, "connection_not_found"), consent="none"),
    ])
    sequence("switched_off_still_ends_what_it_holds", R_OFF, {
        "switch": "off", "standing": "active", "attempt": "acknowledged", "key": "minted",
        "key_ids": ["key_example"],
    }, [
        step(200, read(200, state_read(held=standing("active"), t=200)), standing="active"),
        step(201, key_read(201, "minted"), key="minted"),
        step(202, report(202, "installed", "installed", standing("active")),
             recorded="installed"),
        step(203, refused_readiness(203, "payout_readiness_unavailable"), standing="active"),
        step(204, withdraw(204, "disconnected", standing("revoking", "disconnected")),
             standing="revoking"),
        event(210, "revocation_confirmed", standing="ended"),
    ])
    sequence("no_report_ends_nothing", R_REP,
             {"case": "introductions", "standing": "active"}, [
        step(86400, read(86400, state_read(
            "expired", standing("active"), "sc_introductions", 86400, INTRODUCTIONS_RECORD),
            {"connection": "sc_introductions"}), consent="expired", standing="active"),
    ])
    sequence("seller_withdraws_while_switched_off", R_OFF,
             {"switch": "off", "standing": "active"}, [
        event(300, "seller_withdraws", standing="revoking"),
        step(301, read(301, state_read(held=standing("revoking", "withdrawn"), t=301)),
             standing="revoking", cause="withdrawn"),
    ])
    return sequences


# --- The order a first grant is judged in -----------------------------------------

ACTIVE = {"state": "active"}
OTHER_HOLD = {"issuance": "iss_other", "of": "another_connection", "kind": "paid",
              "state": "unknown"}
OWN_HOLD = {"issuance": "iss_first", "of": "this_connection", "kind": "paid"}


def ended(cause: str) -> dict:
    return {"state": "ended", "cause": cause}


def revoking(cause: str) -> dict:
    return {"state": "revoking", "cause": cause}


def prior(**over) -> dict:
    """The whole prior state of the connection ``sc_example`` and its account."""

    value = {
        "consent": "approved", "switch": "on", "paid_gate": "open", "dependency": "up",
        "approval_approved_at": at(APPROVED), "approval_valid_until": at(APPROVAL_END),
        "window_ends_at": at(600), "standing": ACTIVE, "connection_closed_to_grants": False,
        "explicit_end": None, "paid_key_minted_under_approval": False,
        "issuance_outstanding_at_valid_until": False, "other_attempt": None,
        "account_holds": [], "prerequisite": "none", "prerequisite_issuing": "held",
        "paid_call": "minted", "service_stops_before_the_mark": False,
    }
    value.update(over)
    return value


def explicit_end(t: int, cause="disconnected") -> dict:
    return {"accepted_at": at(t), "cause": cause}


def after(record, key, held_standing, holds=(), calls=0) -> dict:
    return {"record": record, "key_state": key, "standing": held_standing,
            "account_holds": list(holds), "paid_calls": calls}


def closed(held_standing=ACTIVE, holds=(), calls=0) -> dict:
    return after("closed", "not_minted", held_standing, holds, calls)


def unrecorded(held_standing=ACTIVE, holds=(), calls=0) -> dict:
    return after("not_recorded", None, held_standing, holds, calls)


def flying(holds, calls=0, held_standing=ACTIVE) -> dict:
    return after("in_flight", None, held_standing, holds, calls)


def issued(holds=("this_attempt",), calls=1, held_standing=ACTIVE) -> dict:
    return after("minted", "minted", held_standing, holds, calls)


def change(t: int, name: str, then: dict, updates=None, **members) -> dict:
    value = {"at": at(t), "event": name, **members}
    if updates is not None:
        value["set"] = updates
    value["after"] = then
    return value


def _grant_cases(x: Exchange) -> list:
    cases: list = []

    def case(name, state, steps):
        cases.append({"name": name, "prior": state, "steps": steps})

    def grant(t, expect, then, attempt="ga_example", connection="sc_example", start=0):
        body = grant_body(attempt, connection, start)
        if expect == "minted":
            key = "key_example" if connection == "sc_example" else "key_other"
            message = x.message("grant", body, minted(attempt, key), t=t)
        else:
            message = x.refused("grant", body, expect, t=t)
        return {"at": at(t), "message": message, "after": then}

    def elsewhere(t, expect, then, start=0):
        """A first grant for another connection of the same account."""

        return grant(t, expect, then, attempt="ga_other", connection="sc_other", start=start)

    def read(t, expect, then, attempt="ga_example"):
        body = key_state_body(attempt)
        if expect == "attempt_pending":
            message = x.refused("grant_state", body, expect, t=t)
        else:
            message = x.message("grant_state", body, key_state(expect, attempt), t=t)
        return {"at": at(t), "message": message, "after": then}

    other = ["iss_other"]
    pre = ["prerequisite"]
    mine = ["this_attempt"]
    both = ["prerequisite", "this_attempt"]

    case("consent_not_approved_gate_shut",
         prior(consent="pending", paid_gate="shut", standing=None,
               approval_approved_at=None, approval_valid_until=None),
         [grant(40, "consent_not_approved", unrecorded(None))])
    case("grant_before_the_approval_instant",
         prior(standing=None, window_ends_at=at(540)), [
             grant(-60, "consent_not_approved", unrecorded(None), start=-60),
             grant(40, "minted", issued(), start=-60),
         ])
    case("explicit_end_before_any_lapse",
         prior(explicit_end=explicit_end(100), standing=ended("disconnected"), paid_gate="shut"),
         [grant(t, "connection_withdrawn", closed(ended("disconnected"))) for t in (610, 700)])
    case("approval_and_window_ended_account_held",
         prior(paid_gate="shut", account_holds=[OTHER_HOLD], standing=ended("lapsed")),
         [grant(t, "consent_lapsed", closed(ended("lapsed"), other)) for t in (610, 700)])
    case("window_ended_connection_closed",
         prior(window_ends_at=at(500), connection_closed_to_grants=True),
         [grant(t, "grant_window_lapsed", closed(), start=-100) for t in (510, 520)])
    case("connection_closed_account_held_gate_shut",
         prior(connection_closed_to_grants=True, account_holds=[OTHER_HOLD], paid_gate="shut"),
         [grant(40, "grant_closed", unrecorded(holds=other))])
    case("another_attempt_outstanding",
         prior(other_attempt="outstanding", paid_gate="shut",
               account_holds=[{**OWN_HOLD, "state": "in_flight"}]),
         [grant(40, "grant_in_progress", unrecorded(holds=["iss_first"]))])
    case("another_attempt_unknown",
         prior(other_attempt="unknown", paid_gate="shut",
               account_holds=[{**OWN_HOLD, "state": "unknown"}]),
         [grant(40, "issuance_unresolved", unrecorded(holds=["iss_first"]))])
    case("another_attempt_issued",
         prior(other_attempt="issued", paid_key_minted_under_approval=True,
               account_holds=[OTHER_HOLD], paid_gate="shut"),
         [grant(40, "grant_exists", unrecorded(holds=other))])
    case("held_through_another_connection_gate_shut",
         prior(account_holds=[OTHER_HOLD], paid_gate="shut"),
         [grant(40, "issuance_unresolved", unrecorded(holds=other))])
    case("held_then_cleared_then_minted", prior(account_holds=[OTHER_HOLD]), [
        grant(40, "issuance_unresolved", unrecorded(holds=other)),
        change(50, "hold_cleared", unrecorded(), issuance="iss_other",
               evidence="confirmed_revocation"),
        grant(60, "minted", issued()),
    ])
    case("held_then_read_closes_the_attempt", prior(account_holds=[OTHER_HOLD]), [
        grant(40, "issuance_unresolved", unrecorded(holds=other)),
        read(41, "not_minted", closed(holds=other)),
        grant(42, "grant_closed", closed(holds=other)),
    ])
    case("gate_shut_then_opened", prior(paid_gate="shut"), [
        grant(40, "paid_connections_not_offered", closed()),
        change(50, "paid_gate_opened", closed(), {"paid_gate": "open"}),
        grant(60, "paid_connections_not_offered", closed()),
    ])
    case("switched_off_then_on",
         prior(switch="off", paid_gate="shut", consent="pending", standing=None,
               approval_approved_at=None, approval_valid_until=None), [
             grant(40, "storefront_connections_off", unrecorded(None)),
             change(50, "switched_on_and_consent_approved", unrecorded(), {
                 "switch": "on", "paid_gate": "open", "consent": "approved",
                 "approval_approved_at": at(50), "approval_valid_until": at(650),
                 "standing": ACTIVE}),
             grant(60, "minted", issued()),
         ])
    case("switched_off_between_recording_and_the_paid_call",
         prior(prerequisite_issuing="in_flight"), [
             grant(40, "attempt_pending", flying(both)),
             change(45, "switched_off", flying(both), {"switch": "off", "paid_gate": "shut"}),
             change(50, "prerequisite_held", closed(), {"prerequisite": "held"},
                    evidence="issued_and_held"),
             grant(60, "paid_connections_not_offered", closed()),
         ])

    lapsed = dict(account_holds=[OTHER_HOLD], window_ends_at=at(580), standing=ended("lapsed"))

    def lapsed_grant():
        return grant(610, "consent_lapsed", closed(ended("lapsed"), other), start=-20)

    case("eligible_lapse_recorded_window_ended_account_held", prior(**lapsed), [
        change(575, "lapse_recorded", unrecorded(ended("lapsed"), other)),
        lapsed_grant(),
    ])
    case("explicit_lapsed_end_before_the_approval_ends",
         prior(explicit_end=explicit_end(500, "lapsed"), **lapsed),
         [grant(610, "connection_withdrawn", closed(ended("lapsed"), other), start=-20)])

    case("eligible_lapse_with_the_retained_key_still_to_revoke",
         prior(paid_gate="shut", prerequisite="held"), [
             grant(40, "paid_connections_not_offered", closed()),
             grant(610, "consent_lapsed", closed(revoking("lapsed")), attempt="ga_late"),
             change(615, "paid_gate_opened", closed(revoking("lapsed")), {"paid_gate": "open"}),
             elsewhere(620, "minted", issued(["other_attempt"], 1, revoking("lapsed")),
                       start=100),
             change(700, "retained_key_revocation_confirmed",
                    issued(["other_attempt"], 1, ended("lapsed")),
                    evidence="confirmed_revocation"),
         ])

    def end_accepted(t, then, cause="failed"):
        return change(t, "explicit_end_accepted", then,
                      {"explicit_end": explicit_end(t, cause)})

    case("explicit_end_after_the_approval_before_the_lapse_is_recorded", prior(**lapsed), [
        end_accepted(575, unrecorded(ended("lapsed"), other)),
        lapsed_grant(),
    ])
    case("explicit_end_after_the_lapse_is_recorded", prior(**lapsed), [
        change(572, "lapse_recorded", unrecorded(ended("lapsed"), other)),
        end_accepted(575, unrecorded(ended("lapsed"), other)),
        lapsed_grant(),
    ])
    case("approval_not_eligible_then_explicitly_ended",
         prior(issuance_outstanding_at_valid_until=True,
               account_holds=[{**OWN_HOLD, "kind": "prerequisite", "state": "unknown"}]), [
             end_accepted(580, unrecorded(revoking("failed"), ["iss_first"])),
             grant(610, "connection_withdrawn", closed(revoking("failed"), ["iss_first"]),
                   attempt="ga_new"),
         ])
    for where, member, holds, calls in (
        ("prerequisite", "prerequisite_issuing", both, 0),
        ("paid_call", "paid_call", mine, 1),
    ):
        flight = flying(holds, calls)
        case(f"repeat_and_read_while_the_{where}_is_in_flight",
             prior(**{member: "in_flight"}), [
                 grant(40, "attempt_pending", flight),
                 grant(41, "attempt_pending", flight),
                 read(42, "attempt_pending", flight),
                 elsewhere(43, "issuance_unresolved", unrecorded(holds=holds, calls=calls)),
             ])
    for name, updates, code, held_standing in (
        ("gate_shut", {"paid_gate": "shut"}, "paid_connections_not_offered", ACTIVE),
        ("standing_ending", {"explicit_end": explicit_end(45)}, "connection_withdrawn",
         revoking("disconnected")),
    ):
        # The prerequisite is held and the attempt not yet marked. A standing record
        # that begins to end closes it then; a shut gate is found at the mark. The
        # retained key's revocation, still owed, holds no account by itself.
        during = (
            flying(mine) if name == "gate_shut" else closed(held_standing))
        case(f"{name}_after_the_prerequisite_is_held",
             prior(service_stops_before_the_mark=True), [
                 grant(40, "attempt_pending", flying(mine)),
                 change(45, name, during, updates),
                 change(50, "mark_attempted", closed(held_standing)),
                 grant(60, code, closed(held_standing)),
             ])
    case("prerequisite_fails", prior(prerequisite_issuing="fails"),
         [grant(t, "grant_refused", closed()) for t in (40, 41)])
    case("prerequisite_unknown", prior(prerequisite_issuing="unknown"),
         [grant(t, "issuance_unresolved", closed(holds=pre)) for t in (40, 500)])

    def unknown_prerequisite():
        return grant(40, "issuance_unresolved", closed(holds=pre))

    for way in ("found_issued", "found_not_issued"):
        case(f"prerequisite_settled_{way}", prior(prerequisite_issuing="unknown"), [
            unknown_prerequisite(),
            change(100, "prerequisite_reconciled", closed(),
                   issuance="prerequisite", evidence=way),
            grant(110, "issuance_unresolved", closed()),
        ])
    case("unknown_prerequisite_holds_another_connection",
         prior(prerequisite_issuing="unknown"), [
             unknown_prerequisite(),
             read(41, "not_minted", closed(holds=pre)),
             elsewhere(42, "issuance_unresolved", unrecorded(holds=pre)),
         ])
    disconnected = revoking("disconnected")
    case("withdrawn_while_the_prerequisite_is_unknown", prior(prerequisite_issuing="unknown"), [
        unknown_prerequisite(),
        end_accepted(50, closed(disconnected, pre), "disconnected"),
        elsewhere(60, "issuance_unresolved", unrecorded(disconnected, pre)),
    ])
    case("withdrawn_prerequisite_found_issued", prior(prerequisite_issuing="unknown"), [
        unknown_prerequisite(),
        end_accepted(50, closed(disconnected, pre), "disconnected"),
        change(100, "prerequisite_reconciled", closed(disconnected, pre),
               issuance="prerequisite", evidence="found_issued"),
        elsewhere(110, "issuance_unresolved", unrecorded(disconnected, pre)),
        change(120, "hold_cleared", unrecorded(ended("disconnected")),
               issuance="prerequisite", evidence="confirmed_revocation"),
    ])

    # A prerequisite key whose secret the account service does not hold.
    case("prerequisite_secret_not_held", prior(prerequisite_issuing="no_secret"), [
        unknown_prerequisite(),
        grant(41, "issuance_unresolved", closed(holds=pre)),
        elsewhere(42, "issuance_unresolved", unrecorded(holds=pre)),
        change(100, "hold_cleared", unrecorded(), issuance="prerequisite",
               evidence="confirmed_revocation"),
        elsewhere(110, "minted", issued(["other_attempt"])),
    ])
    case("unknown_prerequisite_found_with_no_secret", prior(prerequisite_issuing="unknown"), [
        unknown_prerequisite(),
        change(100, "prerequisite_reconciled", closed(holds=pre),
               issuance="prerequisite", evidence="found_without_secret"),
        grant(110, "issuance_unresolved", closed(holds=pre)),
        change(200, "hold_cleared", closed(), issuance="prerequisite",
               evidence="confirmed_revocation"),
    ])

    case("recorded_attempt_under_another_binding", prior(), [
        grant(40, "minted", issued()),
        {"at": at(41), "message": x.refused(
            "grant", {**grant_body(), "payee": OTHER_ACCOUNT}, "consent_mismatch", t=41),
         "after": issued()},
    ])
    case("mint_repeated", prior(), [grant(t, "minted", issued()) for t in (40, 41)])
    case("key_state_of_an_unrecorded_attempt", prior(), [
        read(40, "not_minted", closed()),
        grant(41, "grant_closed", closed()),
    ])
    case("paid_call_of_unknown_outcome", prior(paid_call="unknown"), [
        grant(40, "attempt_pending", flying(mine, 1)),
        read(500, "attempt_pending", flying(mine, 1)),
    ])

    # The account stays held from the attempt's recording until the key is settled.
    def held_elsewhere(t):
        return elsewhere(t, "issuance_unresolved", unrecorded(holds=mine, calls=1))

    case("another_connection_held_until_the_key_is_acknowledged", prior(), [
        grant(40, "minted", issued()),
        held_elsewhere(41),
        change(42, "send_marked", unrecorded(holds=mine, calls=1)),
        held_elsewhere(43),
        change(45, "sealed_status_verified", unrecorded(holds=mine, calls=1)),
        held_elsewhere(46),
        change(60, "acknowledged_status_verified", unrecorded(calls=1),
               evidence="verified_acknowledged"),
        elsewhere(61, "minted", issued(["other_attempt"], 2)),
    ])
    case("another_connection_held_until_the_key_is_confirmed_revoked", prior(), [
        grant(40, "minted", issued()),
        change(42, "send_marked", issued()),
        held_elsewhere(43),
        end_accepted(50, unrecorded(disconnected, mine, 1), "disconnected"),
        elsewhere(55, "issuance_unresolved", unrecorded(disconnected, mine, 1)),
        change(60, "exact_key_revocation_confirmed", unrecorded(disconnected, calls=1),
               evidence="confirmed_revocation"),
        elsewhere(61, "minted", issued(["other_attempt"], 2, disconnected)),
        read(65, "revoked", after("minted", "revoked", disconnected, ["other_attempt"], 2)),
    ])
    case("minted_key_never_sent_and_closed_to_sending", prior(), [
        grant(40, "minted", issued()),
        end_accepted(50, after("minted", "revoking", disconnected, mine, 1), "disconnected"),
        change(51, "closed_to_sending", after("minted", "revoking", disconnected, calls=1),
               evidence="no_send_mark"),
        read(55, "revoking", after("minted", "revoking", disconnected, calls=1)),
        elsewhere(60, "minted", issued(["other_attempt"], 2, disconnected)),
    ])
    case("ordinary_end_with_a_retained_key_still_to_revoke",
         prior(prerequisite="held", explicit_end=explicit_end(30), standing=disconnected),
         [elsewhere(40, "minted", issued(["other_attempt"], 1, disconnected))])

    # The paid call's hold, cleared only by its own proof: the provider's refusal of
    # the call, or an unknown outcome proven either way.
    case("paid_call_refused_by_the_provider", prior(paid_call="in_flight"), [
        grant(40, "attempt_pending", flying(mine, 1)),
        held_elsewhere(41),
        # Read again so that the event's after-state is this attempt's.
        read(49, "attempt_pending", flying(mine, 1)),
        change(50, "paid_call_refused", closed(calls=1), evidence="provider_refusal"),
        grant(60, "grant_refused", closed(calls=1)),
        elsewhere(61, "minted", issued(["other_attempt"], 2)),
    ])
    case("unknown_paid_call_proven_to_have_issued_nothing", prior(paid_call="unknown"), [
        grant(40, "attempt_pending", flying(mine, 1)),
        held_elsewhere(41),
        read(99, "attempt_pending", flying(mine, 1)),
        change(100, "paid_call_reconciled", closed(calls=1), evidence="found_not_issued"),
        read(101, "not_minted", closed(calls=1)),
        elsewhere(110, "minted", issued(["other_attempt"], 2)),
    ])

    def found(key):
        return after("minted", key, ACTIVE, mine if key == "revoking" else (), 1)

    case("unknown_paid_call_key_found_and_revoked", prior(paid_call="unknown"), [
        grant(40, "attempt_pending", flying(mine, 1)),
        held_elsewhere(41),
        read(99, "attempt_pending", flying(mine, 1)),
        change(100, "paid_call_reconciled", found("revoking"), evidence="found_issued"),
        read(101, "revoking", found("revoking")),
        elsewhere(110, "issuance_unresolved", unrecorded(holds=mine, calls=1)),
        read(119, "revoking", found("revoking")),
        change(120, "exact_key_revocation_confirmed", found("revoked"),
               evidence="confirmed_revocation"),
        read(121, "revoked", found("revoked")),
        elsewhere(130, "minted", issued(["other_attempt"], 2)),
    ])

    # A passing outage decides nothing and closes nothing.
    unavailable = "paid_connections_unavailable"
    case("outage_then_the_dependency_returns", prior(dependency="failing"), [
        grant(40, unavailable, unrecorded()),
        change(50, "dependency_returns", unrecorded(), {"dependency": "up"}),
        grant(60, "minted", issued()),
    ])
    case("outage_with_the_account_held",
         prior(dependency="failing", account_holds=[OTHER_HOLD]),
         [grant(40, "issuance_unresolved", unrecorded(holds=other))])
    case("outage_with_the_gate_shut", prior(dependency="failing", paid_gate="shut"),
         [grant(40, "paid_connections_not_offered", closed())])
    case("outage_then_a_read_closes_the_attempt", prior(dependency="failing"), [
        grant(40, unavailable, unrecorded()),
        read(41, "not_minted", closed()),
        grant(42, "grant_closed", closed()),
    ])
    case("outage_after_recording_then_the_dependency_returns",
         prior(prerequisite_issuing="in_flight"), [
             grant(40, "attempt_pending", flying(both)),
             change(45, "dependency_fails", flying(both), {"dependency": "failing"}),
             change(50, "prerequisite_held", flying(mine), {"prerequisite": "held"},
                    evidence="issued_and_held"),
             grant(55, "attempt_pending", flying(mine)),
             read(56, "attempt_pending", flying(mine)),
             change(60, "dependency_returns", issued(), {"dependency": "up"}),
             grant(70, "minted", issued()),
         ])
    case("outage_after_recording_then_closed_at_the_bound",
         prior(prerequisite_issuing="in_flight", window_ends_at=at(500)), [
             grant(40, "attempt_pending", flying(both), start=-100),
             change(45, "dependency_fails", flying(both), {"dependency": "failing"}),
             change(50, "prerequisite_held", flying(mine), {"prerequisite": "held"},
                    evidence="issued_and_held"),
             change(500, "bound_reached", closed()),
             grant(510, "grant_window_lapsed", closed(), start=-100),
         ])

    # Recovery, and the mark against the closure.
    stopped = dict(service_stops_before_the_mark=True, window_ends_at=at(500))

    def recorded_unmarked():
        return grant(40, "attempt_pending", flying(mine), start=-100)

    case("recovery_of_an_unmarked_attempt_after_a_bound", prior(**stopped), [
        recorded_unmarked(),
        change(560, "service_recovers", closed()),
        grant(565, "grant_window_lapsed", closed(), start=-100),
    ])
    case("recovery_of_an_unmarked_attempt_with_its_prerequisite_unknown",
         prior(prerequisite_issuing="in_flight"), [
             grant(40, "attempt_pending", flying(both)),
             change(100, "service_recovers", closed(holds=pre),
                    {"prerequisite_issuing": "unknown"}),
             grant(110, "issuance_unresolved", closed(holds=pre)),
         ])
    case("recovery_of_a_marked_attempt", prior(paid_call="unknown"), [
        grant(40, "attempt_pending", flying(mine, 1)),
        change(100, "service_recovers", flying(mine, 1)),
        grant(110, "attempt_pending", flying(mine, 1)),
    ])
    case("closure_wins_the_race_with_the_mark", prior(**stopped), [
        recorded_unmarked(),
        change(500, "closure_committed", closed()),
        change(500, "mark_attempted", closed()),
        grant(510, "grant_window_lapsed", closed(), start=-100),
    ])
    case("mark_wins_the_race_with_a_closure", prior(paid_call="unknown", **stopped), [
        recorded_unmarked(),
        change(499, "mark_committed", flying(mine, 1)),
        change(500, "closure_attempted", flying(mine, 1)),
        grant(510, "attempt_pending", flying(mine, 1), start=-100),
    ])
    return cases


# --- The file -------------------------------------------------------------------------

DESCRIPTION = (
    "Storefront-connection consent and paid-grant wire vectors, synthetic throughout. Every key "
    "is a well-known development value derived from a fixed label, never for a public network, "
    "and the paid key in a delivery is a placeholder, never a credential. A vector shows what an "
    "account service owes; it claims no implementation. Signatures are made at the instant each "
    "message states. No vector signs or verifies a payments-service message."
)
GRANT_READING = (
    "Each case states the whole prior state of the connection sc_example and its account; an "
    "event's set replaces the members it names. A step's after gives the addressed attempt's "
    "record and key state, the standing record of sc_example, the account's holds by issuance "
    "and the calls made for the paid key so far. A grant for sc_other is judged with that "
    "connection's own consent, approval and active standing record and no attempt, under the "
    "same account."
)


def build() -> str:
    """The text of ``vectors.json``."""

    exchange = Exchange()
    messages = _messages(exchange)
    storefront = SIGNERS["storefront"].identity
    vectors = {
        "description": DESCRIPTION,
        "keys": {
            name: {"seed": _b64(_seed(name)), "principal": principal(name)} for name in KEY_NAMES
        },
        "client_key": {"scheme": "ed25519", "identifier": CLIENT.identifier},
        "digests": {
            "client_key_digest": wire.client_key_digest(CLIENT),
            "client_key_fingerprint": wire.key_fingerprint(CLIENT, wire.KeyKind.CLIENT_KEY),
            "storefront_principal_digest": wire.key_digest(
                storefront, wire.KeyKind.STOREFRONT_PRINCIPAL),
            "storefront_principal_fingerprint": wire.key_fingerprint(
                storefront, wire.KeyKind.STOREFRONT_PRINCIPAL),
            "permissions_digest": wire.permissions_digest(),
            "details_digest": digest_of(DETAILS),
        },
        "details": DETAILS,
        "consent_records": _consent_records(),
        "messages": messages,
        "refused_messages": _refused_messages(exchange, messages),
        "sequences": _sequences(exchange),
        "grant_sequence_reading": GRANT_READING,
        "grant_sequences": _grant_cases(exchange),
    }
    return json.dumps(vectors, indent=1) + "\n"


if __name__ == "__main__":
    TARGET.write_text(build(), encoding="utf-8")
