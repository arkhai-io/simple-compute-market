"""The publication approval routes' outcomes, and the typed client's requests.

Unit level: the route service over an in-memory record and a derivation hook
returning fixed site derivations; the client over a recording transport,
checked against the contract the storefront's binding admits requests with.
"""

from __future__ import annotations

import pytest

from market_capacity_publication import (
    DerivedKey,
    PublicationApproval,
    PublicationApprovalMode,
    PublicationApprovalRouteError,
    PublicationApprovalRouteService,
    RecordedApproval,
    SiteApprovalDerivation,
    TermsDocument,
)
from market_capacity_publication.approval_client import (
    PublicationApprovalClient,
    SyncPublicationApprovalClient,
    approval_refusal_lines,
    approve_command,
    with_approve_commands,
)
from market_capacity_publication.approval_contract import (
    APPROVE_OPERATION,
    LIST_OPERATION,
    PUBLICATION_APPROVALS_PATH,
    PublicationApprovalContractError,
    publication_approval_contract,
)
from market_identity import EMPTY_BODY, ExactRetry

DIGEST = TermsDocument.of({"asking_rate": "2.10"}).digest
STALE = TermsDocument.of({"asking_rate": "2.40"}).digest
WELL_FORMED = "sha256:" + "0" * 64


class _Record:
    def __init__(self) -> None:
        self.rows: list[PublicationApproval] = []

        self.epochs: dict[str, int] = {}

    async def current_epochs(self):
        return dict(self.epochs)

    async def record_approval(self, derivation_key, terms_digest, *, epoch, approved_by):
        if epoch != self.epochs.get(derivation_key, 0):
            return None
        for row in self.rows:
            if (row.derivation_key, row.terms_digest, row.epoch) == (derivation_key, terms_digest, epoch):
                return RecordedApproval(row, recorded=False)
        row = PublicationApproval(derivation_key, terms_digest, epoch, approved_by, "2026-12-01T00:00:00.000Z")
        self.rows.append(row)
        return RecordedApproval(row, recorded=True)

    async def approvals(self):
        return list(self.rows)


def _service(*sites: SiteApprovalDerivation, record: _Record | None = None, derived=None):
    record = record if record is not None else _Record()
    woken: list[bool] = []

    async def derive():
        if derived is not None:
            derived.append(True)
        return sites

    service = PublicationApprovalRouteService(
        record,
        mode=PublicationApprovalMode.OPERATOR,
        derive=derive,
        wake=lambda: woken.append(True),
    )
    return service, record, woken


AWAITING = DerivedKey("key-new", DIGEST, awaiting=True, entry={"pool_id": "gpu"})
HELD = DerivedKey("key-held", None, hold="settlement_mechanism_unknown", entry={"pool_id": "cpu"})
UNBUILDABLE = DerivedKey("key-broken", None, hold="payload_unbuildable")
SITE_A = SiteApprovalDerivation(
    "site-a", candidates=(AWAITING, HELD, UNBUILDABLE), listing_keys=frozenset({"key-listed"})
)
FAILED_B = SiteApprovalDerivation(
    "site-b", failure="site_projection_unknown", listing_keys=frozenset({"key-b-listed"})
)


def _body(key="key-new", digest=DIGEST, epoch=0):
    return {"derivation_key": key, "terms_digest": digest, "epoch": epoch}


async def _refusal(service, key, digest=DIGEST, epoch=0):
    with pytest.raises(PublicationApprovalRouteError) as raised:
        await service.approve(_body(key, digest, epoch), approved_by="admin:alice")
    return raised.value.status_code, raised.value.detail


async def test_the_current_digest_is_recorded_and_wakes_the_loop():
    service, record, woken = _service(SITE_A)

    response = await service.approve(_body(), approved_by="admin:alice")

    assert response.recorded and response.site_id == "site-a"
    assert (response.derivation_key, response.terms_digest, response.epoch) == ("key-new", DIGEST, 0)
    assert response.approved_by == "admin:alice"
    assert len(record.rows) == 1 and woken == [True]


async def test_a_repeated_approval_succeeds_and_changes_nothing():
    service, record, _ = _service(SITE_A)
    body = _body()

    first = await service.approve(body, approved_by="admin:alice")
    second = await service.approve(body, approved_by="admin:bob")

    assert first.recorded and not second.recorded
    assert second.approved_by == "admin:alice"
    assert len(record.rows) == 1


@pytest.mark.parametrize("digest", ["sha256:" + "A" * 64, "deadbeef", "sha256:" + "a" * 63])
async def test_a_malformed_digest_is_refused(digest):
    derived: list[bool] = []
    service, record, woken = _service(SITE_A, derived=derived)

    status, detail = await _refusal(service, "key-new", digest)

    assert (status, detail["code"]) == (422, "terms_digest_malformed")
    # The form is checked before the route derives anything.
    assert derived == []
    assert record.rows == [] and woken == []


async def test_a_stale_digest_is_refused_naming_the_current_one():
    service, record, _ = _service(SITE_A)

    status, detail = await _refusal(service, "key-new", STALE)

    assert (status, detail["code"], detail["current_digest"]) == (409, "terms_digest_stale", DIGEST)
    assert record.rows == []


async def test_a_key_nothing_derives_or_holds_is_unknown_once_every_site_derived():
    service, record, _ = _service(SITE_A)

    status, detail = await _refusal(service, "key-mistyped")

    assert (status, detail["code"]) == (404, "candidate_unknown")
    assert record.rows == []


async def test_an_unmatched_key_while_a_site_fails_is_unavailable_naming_every_failed_site():
    failed_c = SiteApprovalDerivation("site-c", failure="declaration_unreadable")
    service, record, _ = _service(SITE_A, FAILED_B, failed_c)

    status, detail = await _refusal(service, "key-mistyped")

    assert (status, detail["code"], detail["retryable"]) == (503, "candidate_unavailable", True)
    assert detail["failed_sites"] == [
        {"site_id": "site-b", "reason": "site_projection_unknown"},
        {"site_id": "site-c", "reason": "declaration_unreadable"},
    ]
    assert record.rows == []


async def test_a_key_a_listing_holds_is_judged_against_its_own_site():
    service, record, _ = _service(SITE_A, FAILED_B)

    failed_status, failed = await _refusal(service, "key-b-listed")
    derived_status, derived = await _refusal(service, "key-listed")

    assert (failed_status, failed["code"], failed["site_id"], failed["reason"]) == (
        503, "candidate_unavailable", "site-b", "site_projection_unknown",
    )
    # Its own site derived and yields no candidate for it, so the refusal names
    # that, and another site's failure does not enter it.
    assert (derived_status, derived["code"], derived["retryable"], derived["reason"]) == (
        503, "candidate_unavailable", True, "no_candidate_derived",
    )
    assert derived["site_id"] == "site-a" and derived["failed_sites"] == []
    assert record.rows == []


@pytest.mark.parametrize(
    ("key", "reason"),
    [("key-held", "settlement_mechanism_unknown"), ("key-broken", "payload_unbuildable")],
)
async def test_a_held_or_underivable_candidate_is_unavailable_whatever_digest_is_given(key, reason):
    service, record, _ = _service(SITE_A)

    for digest in (DIGEST, WELL_FORMED):
        status, detail = await _refusal(service, key, digest)
        assert (status, detail["code"], detail["reason"]) == (503, "candidate_unavailable", reason)
        assert "current_digest" not in detail
    assert record.rows == []


async def test_a_body_that_is_not_an_approval_is_refused():
    service, record, _ = _service(SITE_A)

    with pytest.raises(PublicationApprovalRouteError) as raised:
        await service.approve({"derivation_key": "key-new"}, approved_by="admin:alice")

    assert raised.value.status_code == 422 and record.rows == []


async def test_no_store_answers_unavailable():
    async def derive():
        return ()

    service = PublicationApprovalRouteService(
        None, mode=PublicationApprovalMode.OPERATOR, derive=derive
    )
    with pytest.raises(PublicationApprovalRouteError) as raised:
        await service.list()
    assert raised.value.status_code == 503


async def test_the_list_reports_each_sites_approvals_awaiting_and_held_and_a_failed_site():
    record = _Record()
    service, _, _ = _service(SITE_A, FAILED_B, record=record)
    record.epochs["key-new"] = 3
    await service.approve(_body(epoch=3), approved_by="admin:alice")
    record.rows.append(PublicationApproval("key-b-listed", DIGEST, 2, "admin:bob", "t"))
    record.rows.append(PublicationApproval("key-gone", DIGEST, 0, "admin:bob", "t"))

    listed = await service.list()

    assert listed.mode == "operator"
    site_a, site_b = listed.sites
    assert (site_a.site_id, site_a.status, site_a.reason) == ("site-a", "derived", None)
    assert [approval.derivation_key for approval in site_a.approvals] == ["key-new"]
    assert site_a.awaiting == [
        {"pool_id": "gpu", "derivation_key": "key-new", "terms_digest": DIGEST, "epoch": 3}
    ]
    assert site_a.held == [
        {"pool_id": "cpu", "derivation_key": "key-held", "reason": "settlement_mechanism_unknown"},
        {"derivation_key": "key-broken", "reason": "payload_unbuildable"},
    ]
    assert (site_b.status, site_b.reason) == ("failed", "site_projection_unknown")
    assert [approval.epoch for approval in site_b.approvals] == [2]
    assert [approval.derivation_key for approval in listed.unmatched_approvals] == ["key-gone"]


# -- the epoch an approval names -------------------------------------------------


@pytest.mark.parametrize(
    "named",
    [{}, {"epoch": -1}, {"epoch": 0.5}, {"epoch": 0.0}, {"epoch": True}, {"epoch": "0"}, {"epoch": None}],
    ids=["absent", "negative", "fractional", "whole-float", "boolean", "string", "null"],
)
async def test_a_request_naming_no_usable_epoch_is_refused_before_anything_is_derived(named):
    """Rejection paths: bodies the typed request model cannot be built from."""
    derived: list[bool] = []
    service, record, woken = _service(SITE_A, derived=derived)

    with pytest.raises(PublicationApprovalRouteError) as raised:
        await service.approve(
            {"derivation_key": "key-new", "terms_digest": DIGEST, **named},
            approved_by="admin:alice",
        )

    assert raised.value.status_code == 422
    assert derived == [] and record.rows == [] and woken == []


@pytest.mark.parametrize("named", [0, 2])
async def test_the_current_digest_in_any_other_epoch_is_refused_naming_none(named):
    record = _Record()
    record.epochs["key-new"] = 1
    service, _, woken = _service(SITE_A, record=record)

    status, detail = await _refusal(service, "key-new", epoch=named)

    assert (status, detail["code"], detail["reason"], detail["retryable"]) == (
        503, "candidate_unavailable", "withdrawn_during_approval", True,
    )
    # The current epoch is named nowhere: approving in it takes a new preview.
    assert "epoch" not in detail and "current_digest" not in detail
    assert record.rows == [] and woken == []


async def test_a_withdrawal_during_the_derivation_records_nothing():
    record = _Record()

    async def derive():
        record.epochs["key-new"] = 1
        return (SITE_A,)

    service = PublicationApprovalRouteService(
        record, mode=PublicationApprovalMode.OPERATOR, derive=derive
    )

    status, detail = await _refusal(service, "key-new")

    assert (status, detail["reason"]) == (503, "withdrawn_during_approval")
    assert record.rows == []


async def test_a_listed_entry_names_the_epoch_read_before_its_terms_were_derived():
    record = _Record()
    record.epochs["key-new"] = 1

    async def derive():
        record.epochs["key-new"] = 2
        return (SITE_A,)

    service = PublicationApprovalRouteService(
        record, mode=PublicationApprovalMode.OPERATOR, derive=derive
    )

    (site,) = (await service.list()).sites

    assert [entry["epoch"] for entry in site.awaiting] == [1]
    assert all("epoch" not in entry for entry in site.held)


# -- the contract and the client ------------------------------------------------


class _Transport:
    def __init__(self, answer):
        self.answer = answer
        self.calls: list[tuple[tuple, dict]] = []

    def authenticated_request(self, method, path, **kwargs):
        self.calls.append(((method, path), kwargs))
        return self.answer


class _AsyncTransport(_Transport):
    async def authenticated_request(self, method, path, **kwargs):  # type: ignore[override]
        return super().authenticated_request(method, path, **kwargs)


_APPROVED = {
    "derivation_key": "vm:key/with?chars", "terms_digest": DIGEST, "epoch": 0,
    "approved_by": "admin:alice", "approved_at": "t", "recorded": True, "site_id": "site-a",
}
_LISTED = {"mode": "operator", "sites": [], "unmatched_approvals": []}


def _admitted(call):
    """The operation and resource the storefront's binding admits the request as."""
    (method, path), kwargs = call
    assert path == PUBLICATION_APPROVALS_PATH
    contract = publication_approval_contract(method, "", kwargs.get("body", EMPTY_BODY))
    return contract.operation, contract.resource, kwargs["operation"], kwargs["resource"]


@pytest.mark.parametrize("client_type", [SyncPublicationApprovalClient, PublicationApprovalClient])
async def test_the_clients_requests_bind_to_the_contracts_operation_and_resource(client_type):
    approve_transport = (
        _Transport(_APPROVED) if client_type is SyncPublicationApprovalClient else _AsyncTransport(_APPROVED)
    )
    list_transport = (
        _Transport(_LISTED) if client_type is SyncPublicationApprovalClient else _AsyncTransport(_LISTED)
    )

    approved = client_type(approve_transport).approve_publication("vm:key/with?chars", DIGEST, epoch=4)
    listed = client_type(list_transport).list_publication_approvals()
    if client_type is PublicationApprovalClient:
        approved, listed = await approved, await listed

    assert approved.recorded and listed.mode == "operator"
    operation, resource, signed_operation, signed_resource = _admitted(approve_transport.calls[0])
    assert (operation, resource) == (signed_operation, signed_resource)
    assert operation == APPROVE_OPERATION and resource == "vm%3Akey%2Fwith%3Fchars"
    assert approve_transport.calls[0][1]["body"] == {
        "derivation_key": "vm:key/with?chars", "terms_digest": DIGEST, "epoch": 4,
    }
    assert approve_transport.calls[0][1]["role"] == "admin"
    operation, resource, signed_operation, signed_resource = _admitted(list_transport.calls[0])
    assert (operation, resource) == (signed_operation, signed_resource) == (LIST_OPERATION, None)


def test_the_contract_declares_each_operations_retry_and_refuses_what_it_cannot_bind():
    approve = publication_approval_contract("POST", "", {"derivation_key": "k", "terms_digest": DIGEST})
    listed = publication_approval_contract("GET", "?", EMPTY_BODY)

    assert approve.route.exact_retry is ExactRetry.RECORDED and approve.route.has_target
    assert listed.route.exact_retry is ExactRetry.RERUN and not listed.route.has_target
    for method, query, body in (
        ("POST", "", {"terms_digest": DIGEST}),
        ("POST", "", ["not", "an", "object"]),
        ("GET", "?site_id=a", EMPTY_BODY),
        ("DELETE", "", EMPTY_BODY),
    ):
        with pytest.raises(PublicationApprovalContractError):
            publication_approval_contract(method, query, body)


def test_a_refused_approval_prints_its_code_and_what_it_names():
    assert approval_refusal_lines({"detail": {
        "code": "terms_digest_stale", "message": "stale", "site_id": "site-a",
        "current_digest": DIGEST,
    }}) == [
        "Refused: terms_digest_stale: stale",
        f"current terms digest: {DIGEST}",
        "site: site-a",
    ]
    assert approval_refusal_lines({"detail": {
        "code": "candidate_unavailable", "message": "held", "retryable": True,
        "failed_sites": [{"site_id": "site-b", "reason": "site_projection_unknown"}],
    }}) == [
        "Refused: candidate_unavailable, retryable: held",
        "failed site site-b: site_projection_unknown",
    ]


@pytest.mark.parametrize("body", [None, "text", {"detail": "not found"}])
def test_any_other_answer_is_not_a_refused_approval(body):
    assert approval_refusal_lines(body) is None


def test_the_approve_command_names_the_digest_to_approve_and_its_epoch():
    candidate = {"derivation_key": "k:1", "terms_digest": DIGEST, "epoch": 0}
    change = {**candidate, "pending_digest": STALE, "epoch": 2}

    assert approve_command("seller", candidate) == (
        f"seller publish approve k:1 --terms {DIGEST} --epoch 0"
    )
    (reported,) = with_approve_commands("seller", [change], "http://host/a b")
    assert reported["approve_command"] == (
        f"seller publish approve k:1 --terms {STALE} --epoch 2 "
        "--storefront-url 'http://host/a b'"
    )
    assert reported["epoch"] == 2 and "approve_command" not in change

