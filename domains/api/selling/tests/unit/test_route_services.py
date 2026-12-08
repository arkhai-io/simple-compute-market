"""The route services validate and perform each route over injected collaborators and refuse with the status and detail the storefront serves."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from core_storefront.models.negotiation_models import (
    AdvanceRequest,
    NegotiateContinueRequest,
    NegotiateNewRequest,
)
from core_storefront.services.negotiation_service import NegotiationServiceError
from market_core.schemas import ProvisionTerms
from market_identity import Ed25519Signer
from market_negotiation_runtime import (
    NegotiationUnavailableError,
    OfferUnfulfillableError,
    StorefrontPausedError,
)
from market_storefront_kit import TradingPause
from pydantic import ValidationError

from arkhai_api_selling.issuance import SettlementRefusal, SettleResult
from arkhai_api_selling.publish_route import PublishFromQuotaRequest
from arkhai_api_selling.route_services import (
    ListingRoutes,
    NegotiateRoutes,
    NegotiationRoutes,
    QuotaSettleRequest,
    RouteRefusal,
    SettleRoutes,
    SystemRoutes,
)
from arkhai_api_selling.publication import ResumeRefused
from tests.bundles import BUYER, CLAIMANT, EXAMPLE, STRANGER, accepted_agreement

CLAIMANT_SIGNER = Ed25519Signer(bytes(range(2, 34)))


async def _refused(coro) -> RouteRefusal:
    with pytest.raises(RouteRefusal) as refused:
        await coro
    return refused.value


# --- listings ---------------------------------------------------------------


class _Listings:
    def __init__(self, rows: dict[str, dict] | None = None) -> None:
        self.rows = rows or {}
        self.paused: dict[str, bool] = {}

    async def list_listings(self, **query):
        self.query = query
        return list(self.rows.values())

    async def load_listing(self, *, listing_id):
        return self.rows.get(listing_id)

    async def set_listing_paused(self, *, listing_id, paused):
        self.paused[listing_id] = paused


class _Publication:
    def __init__(self, refusal: str | None = None) -> None:
        self._refusal = refusal
        self.published: list[dict] = []
        self.resumed: list[dict] = []
        self.outcome = "published"
        self.refused: ResumeRefused | None = None

    def refusal(self, listing):
        return self._refusal

    async def publish(self, db, listing):
        self.published.append(listing)
        return {"status": "published"}

    async def bound_before_routes(self, db, listing_id):
        return False

    async def resume(self, db, listing):
        if self.refused is not None:
            raise self.refused
        self.resumed.append(listing)
        return {"status": self.outcome}


class _ListingService:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self.error = error

    async def publish_from_quota(self, **request):
        if self.error is not None:
            raise self.error
        self.calls.append(request)
        return {"status": "created", "listing_id": "L-1", "registry_status": "published"}

    async def close_listing(self, listing_id):
        if self.error is not None:
            raise self.error
        return {"status": "closed", "listing_id": listing_id}


def _listing_row(listing_id="L-1") -> dict:
    return {
        "listing_id": listing_id,
        "status": "open",
        "listing_resource": {"product": "alpha", "quota": "quota-a"},
        "storefront_url": "https://seller.example",
        "seller_principal": CLAIMANT.model_dump(mode="json"),
    }


def _listing_routes(db, publication=None, service=None) -> ListingRoutes:
    return ListingRoutes(
        repository=lambda: db,
        listing_service=lambda: service,
        publication=publication or _Publication(),
    )


async def test_listing_reads_and_a_missing_listing():
    db = _Listings({"L-1": _listing_row()})
    routes = _listing_routes(db)

    page = await routes.list(limit=5, offset=10, status="open", paused=None)
    assert (page.count, page.limit, page.offset) == (1, 5, 10)
    assert db.query == {"status": "open", "paused": None, "limit": 5, "offset": 10}
    assert (await routes.get("L-1")).paused is False

    refused = await _refused(routes.get("L-9"))
    assert (refused.status_code, refused.detail) == (404, "Listing L-9 not found")


async def test_a_pause_is_recorded_and_a_resume_answers_publications_outcome():
    db = _Listings({"L-1": _listing_row()})
    publication = _Publication()
    routes = _listing_routes(db, publication)

    paused = await routes.pause("L-1")
    assert (paused.paused, db.paused["L-1"]) == (True, True)
    assert paused.message == "Listing paused. New negotiations will receive 503."

    resumed = await routes.resume("L-1")
    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert resumed.message == "Listing resumed and published to registry."
    assert publication.resumed == [_listing_row()]


async def test_a_resume_the_guards_refuse_leaves_the_listing_paused():
    db = _Listings({"L-1": _listing_row()})
    db.paused["L-1"] = True
    publication = _Publication(refusal="blocked")
    routes = _listing_routes(db, publication)

    refused = await _refused(routes.resume("L-1"))

    assert (refused.status_code, refused.detail) == (409, "blocked")
    assert db.paused["L-1"] is True
    assert publication.resumed == []


async def test_a_resume_of_a_listing_its_seller_closed_is_handed_to_publication():
    row = {**_listing_row(), "status": "closed", "closed_by": "seller"}
    db = _Listings({"L-1": row})
    publication = _Publication()

    resumed = await _listing_routes(db, publication).resume("L-1")

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert publication.resumed == [row]


async def test_a_resume_withheld_says_so():
    db = _Listings({"L-1": _listing_row()})
    publication = _Publication()
    publication.outcome = "withheld"

    resumed = await _listing_routes(db, publication).resume("L-1")

    assert (resumed.paused, resumed.registry_status) == (False, "withheld")
    assert "withheld from registries" in resumed.message


@pytest.mark.parametrize(
    ("confirmed", "status", "error"),
    [(True, 409, "listing_source_unsupported"), (False, 503, "listing_source_unavailable")],
)
async def test_a_resume_its_source_refuses_maps_to_a_conflict_or_an_unavailable(confirmed, status, error):
    db = _Listings({"L-1": _listing_row()})
    publication = _Publication()
    publication.refused = ResumeRefused(confirmed=confirmed, reason="route 'r' is not enabled")

    refused = await _refused(_listing_routes(db, publication).resume("L-1"))

    assert (refused.status_code, refused.detail["error"]) == (status, error)
    assert ("reason" in refused.detail, "hint" in refused.detail) == (confirmed, not confirmed)


async def test_a_resume_of_a_listing_reconciliation_closed_is_refused_and_changes_nothing():
    db = _Listings({"L-1": {**_listing_row(), "status": "closed", "closed_by": "reconciliation"}})
    db.paused["L-1"] = True
    publication = _Publication()

    refused = await _refused(_listing_routes(db, publication).resume("L-1"))

    assert refused.status_code == 409
    assert refused.detail["error"] == "listing_closed_by_reconciliation"
    assert db.paused["L-1"] is True
    assert publication.resumed == []


async def test_publish_passes_the_request_to_the_listing_service_and_maps_its_refusals():
    service = _ListingService()
    routes = _listing_routes(_Listings(), service=service)
    clauses = [{"mechanism": "opaque.future.v1", "asset": "usd"}]

    class Request(PublishFromQuotaRequest):
        product: str

    created = await routes.publish_from_quota(
        Request(resource_id="quota-a", product="alpha", settlement_clauses=clauses, paused=True)
    )
    assert (created.status, created.listing_id) == ("created", "L-1")
    assert service.calls == [
        {
            "resource_id": "quota-a",
            "accepted_escrows": [],
            "settlement_clauses": clauses,
            "paused": True,
            "product": "alpha",
        }
    ]

    invalid = _listing_routes(_Listings(), service=_ListingService(ValueError("no quota")))
    refused = await _refused(invalid.publish_from_quota(Request(resource_id="quota-a", product="alpha")))
    assert (refused.status_code, refused.detail) == (400, "no quota")
    broken = _listing_routes(_Listings(), service=_ListingService(RuntimeError("boom")))
    assert (await _refused(broken.close("L-1"))).status_code == 500
    assert (await _refused(_listing_routes(_Listings()).close("L-1"))).status_code == 503


# --- negotiate --------------------------------------------------------------


def _terms(quantity=3) -> ProvisionTerms:
    return ProvisionTerms(kind=EXAMPLE.kind, version=1, payload={"quantity": quantity, "key": {"mode": "new"}})


def _new_request(**overrides) -> NegotiateNewRequest:
    values = {
        "listing_id": "L-1",
        "buyer_principal": BUYER,
        "provision_terms": _terms(),
        "proposal": {"fields": {"amount": 300}},
    }
    values.update(overrides)
    return NegotiateNewRequest(**values)


class _Runtime:
    def __init__(self, error: Exception | None = None, result: dict | None = None) -> None:
        self.error = error
        self.result = result
        self.calls: list[dict] = []

    async def start(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result

    async def continue_negotiation(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def _negotiate(runtime, db=None) -> NegotiateRoutes:
    return NegotiateRoutes(
        repository=lambda: db if db is not None else object(),
        runtime=lambda: runtime,
        signer=lambda: CLAIMANT_SIGNER,
        storefront_url=lambda: "https://seller.example",
    )


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (
            StorefrontPausedError("listing_paused"),
            503,
            {"error": "paused", "reason": "listing_paused", "hint": "Storefront or listing is paused."},
        ),
        (
            OfferUnfulfillableError("quota_exhausted: no", listing_id="L-1"),
            409,
            {
                "error": "offer_unfulfillable",
                "reason": "quota_exhausted: no",
                "listing_id": "L-1",
                "hint": (
                    "Seller refused: listing is closed, the quota cannot cover the requested "
                    "quantity, or the key claim was rejected. See `reason`."
                ),
            },
        ),
        (
            NegotiationUnavailableError("source unreachable", listing_id="L-1"),
            503,
            {
                "error": "listing_source_unavailable",
                "reason": "source unreachable",
                "listing_id": "L-1",
                "hint": "The seller could not confirm the listing; retry later.",
            },
        ),
        (ValueError("Order L-1 not found locally"), 404, "Order L-1 not found locally"),
        (RuntimeError("boom"), 500, "boom"),
    ],
)
async def test_an_opening_refusal_is_served_as_the_storefront_served_it(error, status, detail):
    routes = _negotiate(_Runtime(error=error))

    refused = await _refused(routes.new(_new_request(), BUYER))

    assert (refused.status_code, refused.detail) == (status, detail)


async def test_incompatible_terms_are_a_400_naming_the_buyers_terms():
    try:
        ProvisionTerms(kind=EXAMPLE.kind, version="x")
    except ValidationError as exc:
        error = exc
    routes = _negotiate(_Runtime(error=error))

    refused = await _refused(routes.new(_new_request(), BUYER))

    assert refused.status_code == 400
    assert refused.detail["error"] == "incompatible_provision_terms"


async def test_an_opening_runs_the_runtime_with_the_actor_and_the_storefronts_url():
    runtime = _Runtime(
        result={
            "negotiation_id": "neg-1",
            "action": "counter",
            "buyer_principal": BUYER.model_dump(mode="json"),
            "seller_principal": CLAIMANT.model_dump(mode="json"),
            "proposal": {"fields": {"amount": 300}},
        }
    )
    db = object()
    routes = _negotiate(runtime, db)

    response = await routes.new(_new_request(), BUYER)

    assert (response.negotiation_id, response.action) == ("neg-1", "counter")
    (call,) = runtime.calls
    assert call["repository"] is db
    assert call["actor_principal"] == BUYER
    assert call["seller_principal"] == CLAIMANT
    assert call["seller_agent_url"] == "https://seller.example"
    assert call["proposal"] == {"fields": {"amount": 300}}


async def test_a_signer_other_than_the_buyer_is_refused_and_runs_nothing():
    runtime = _Runtime()
    routes = _negotiate(runtime, _Threads(None))
    detail = "Request principal is not the negotiation's buyer"

    opening = await _refused(routes.new(_new_request(), STRANGER))
    continuation = await _refused(
        routes.continue_negotiation(
            "neg-1", NegotiateContinueRequest(action="accept", buyer_principal=BUYER), STRANGER
        )
    )

    assert (opening.status_code, opening.detail) == (403, detail)
    assert (continuation.status_code, continuation.detail) == (403, detail)
    assert runtime.calls == []


async def test_an_uncomposed_storefront_refuses_an_opening():
    routes = NegotiateRoutes(
        repository=lambda: None, runtime=lambda: None, signer=lambda: None, storefront_url=lambda: ""
    )
    assert (await _refused(routes.new(_new_request(), BUYER))).status_code == 503


class _Threads:
    def __init__(self, thread: dict | None) -> None:
        self.thread = thread

    async def load_negotiation_thread_row(self, *, negotiation_id):
        return self.thread


async def test_a_counter_needs_a_proposal_and_an_accept_keeps_its_opening_selection():
    runtime = _Runtime(result={})
    pinned = {
        "option_id": "a" * 64,
        "settlement": {"schema": "opaque.future.v1"},
        "expiration_unix": 2_000_000_000,
    }
    db = _Threads({"buyer_escrow_proposal": {"settlement_selection": pinned}})
    routes = _negotiate(runtime, db)

    counter = await _refused(
        routes.continue_negotiation("neg-1", NegotiateContinueRequest(action="counter", buyer_principal=BUYER), BUYER)
    )
    assert (counter.status_code, counter.detail) == (400, "'proposal' required for counter")

    switched = await _refused(
        routes.continue_negotiation(
            "neg-1",
            NegotiateContinueRequest(
                action="accept",
                buyer_principal=BUYER,
                settlement_selection={**pinned, "option_id": "b" * 64},
            ),
            BUYER,
        )
    )
    assert (switched.status_code, switched.detail) == (
        409, "opening settlement selection cannot change during negotiation"
    )
    assert runtime.calls == []


async def test_a_continuation_refusal_carries_no_hint():
    routes = _negotiate(_Runtime(error=OfferUnfulfillableError("capacity_taken", listing_id="L-1")), _Threads(None))

    refused = await _refused(
        routes.continue_negotiation("neg-1", NegotiateContinueRequest(action="accept", buyer_principal=BUYER), BUYER)
    )

    assert refused.status_code == 409
    assert refused.detail == {"error": "offer_unfulfillable", "reason": "capacity_taken", "listing_id": "L-1"}


# --- negotiations -----------------------------------------------------------


class _NegotiationService:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.queries: list[dict] = []
        self.advances: list[dict] = []

    async def list_for_order(self, *, listing_id, terminal_state, buyer_principal, limit, offset):
        if self.error:
            raise self.error
        self.queries.append({"buyer_principal": buyer_principal})
        return [{"negotiation_id": "neg-1"}]

    async def advance(self, *, listing_id, neg_id, action, proposal, reason, actor_principal):
        if self.error:
            raise self.error
        self.advances.append({"actor_principal": actor_principal})
        return {"negotiation_id": neg_id, "action": action}


async def test_negotiation_reads_and_advance_carry_the_filter_the_actor_and_refusals():
    error = NegotiationServiceError("listing gone")
    error.status_code = 404
    routes = NegotiationRoutes(
        repository=lambda: object(),
        negotiation_service=lambda: _NegotiationService(error),
        runtime=lambda: None,
        signer=lambda: CLAIMANT_SIGNER,
    )
    refused = await _refused(routes.list("L-1", terminal_state="", limit=50, offset=0))
    assert (refused.status_code, refused.detail) == (404, "listing gone")
    refused = await _refused(
        routes.advance("L-1", "neg-1", AdvanceRequest(action="exit"), actor_principal=BUYER)
    )
    assert refused.status_code == 404

    service = _NegotiationService()
    listed = NegotiationRoutes(
        repository=lambda: object(),
        negotiation_service=lambda: service,
        runtime=lambda: None,
        signer=lambda: CLAIMANT_SIGNER,
    )
    page = await listed.list("L-1", terminal_state=None, limit=50, offset=0)
    assert (page.count, page.listing_id) == (1, "L-1")
    await listed.list(
        "L-1",
        terminal_state=None,
        buyer_scheme=BUYER.scheme.value,
        buyer_identifier=BUYER.identifier,
        limit=50,
        offset=0,
    )
    assert [query["buyer_principal"] for query in service.queries] == [None, BUYER]
    half = await _refused(
        listed.list("L-1", terminal_state=None, buyer_scheme="ed25519", limit=50, offset=0)
    )
    malformed = await _refused(
        listed.list(
            "L-1", terminal_state=None, buyer_scheme="nope", buyer_identifier="x", limit=50, offset=0
        )
    )
    assert (half.status_code, malformed.status_code) == (422, 422)
    await listed.advance("L-1", "neg-1", AdvanceRequest(action="exit"), actor_principal=BUYER)
    assert service.advances == [{"actor_principal": BUYER}]
    unavailable = await _refused(listed.force_accept("L-1", "neg-1", SimpleNamespace(amount=1), actor_principal=BUYER))
    assert (unavailable.status_code, unavailable.detail) == (503, "storefront negotiation is unavailable")


# --- settle -----------------------------------------------------------------


class _Stage:
    def __init__(self, *, settle=None, status=None, refund=None) -> None:
        self._settle = settle
        self._status = status
        self._refund = refund
        self.contexts: list[dict] = []

    async def settle(self, **context):
        self.contexts.append(context)
        if isinstance(self._settle, Exception):
            raise self._settle
        return self._settle

    async def status(self, **context):
        self.contexts.append(context)
        if isinstance(self._status, Exception):
            raise self._status
        return self._status

    async def refund(self, **context):
        self.contexts.append(context)
        if isinstance(self._refund, Exception):
            raise self._refund
        return self._refund


def _accepted_thread(listing_id="L-1", buyer=BUYER) -> tuple[dict, bytes]:
    agreement, raw = accepted_agreement(listing_id)
    thread = {
        "negotiation_id": agreement.negotiation_id,
        "our_listing_id": listing_id,
        "terminal_state": "success",
        "agreement_bytes": raw,
        "buyer_principal": buyer.model_dump(mode="json"),
        "seller_principal": CLAIMANT.model_dump(mode="json"),
    }
    return thread, raw


class _SettleDb(_Threads):
    def __init__(self, thread, progress=None) -> None:
        super().__init__(thread)
        self.progress = progress

    async def load_issuance_progress(self, *, reference):
        return self.progress

    async def load_settlement_evidence_by_ref(self, *, settlement_ref):
        return SimpleNamespace(negotiation_id=self.thread["negotiation_id"], status="verified")

    async def load_settlement_evidence(self, *, negotiation_id):
        return None


def _settle_routes(db, stage, *, signer=CLAIMANT_SIGNER, composition=None) -> SettleRoutes:
    composition = composition or SimpleNamespace(stages={"opaque.future.v1": stage})
    return SettleRoutes(
        repository=lambda: db,
        composition=lambda: composition,
        coordinator=lambda: "coordinator",
        signer=lambda: signer,
    )


def _settle(routes: SettleRoutes, request: QuotaSettleRequest):
    """Settle ``request`` as admitted under its own buyer's signature."""
    return routes.settle("0xescrow", request, request.buyer_principal)


def _settle_request(**overrides) -> QuotaSettleRequest:
    values = {"negotiation_id": "neg-accepted", "buyer_principal": BUYER}
    values.update(overrides)
    return QuotaSettleRequest(**values)


async def test_settle_runs_the_accepted_stage_with_the_routes_context():
    thread, _raw = _accepted_thread()
    stage = _Stage(settle=SettleResult(202, {"status": "provisioning"}))
    db = _SettleDb(thread)
    routes = _settle_routes(db, stage)

    outcome = await _settle(routes, _settle_request())

    assert (outcome.status_code, outcome.payload) == (202, {"status": "provisioning"})
    (context,) = stage.contexts
    assert context["db"] is db
    assert (context["reference"], context["coordinator"], context["thread"]) == ("0xescrow", "coordinator", thread)
    assert context["signer"] is CLAIMANT_SIGNER


@pytest.mark.parametrize(
    ("request_overrides", "signer", "status", "detail"),
    [
        ({"buyer_principal": STRANGER}, CLAIMANT_SIGNER, 403, "settlement parties differ from accepted Agreement"),
        ({}, Ed25519Signer(bytes(range(3, 35))), 403, "settlement parties differ from accepted Agreement"),
        ({"settlement_mechanism": "other.v1"}, CLAIMANT_SIGNER, 400, "settlement mechanism conflicts with accepted Agreement"),
    ],
)
async def test_settle_refuses_a_request_that_disagrees_with_the_agreement(request_overrides, signer, status, detail):
    thread, _raw = _accepted_thread()
    stage = _Stage(settle=SettleResult(200, {}))
    routes = _settle_routes(_SettleDb(thread), stage, signer=signer)

    refused = await _refused(_settle(routes, _settle_request(**request_overrides)))

    assert (refused.status_code, refused.detail) == (status, detail)
    assert stage.contexts == []


async def test_settle_refuses_an_unaccepted_or_unsupported_deal():
    thread, _raw = _accepted_thread()
    unaccepted = _settle_routes(_SettleDb({**thread, "terminal_state": None}), _Stage())
    refused = await _refused(_settle(unaccepted, _settle_request()))
    assert (refused.status_code, refused.detail) == (409, "accepted Agreement is unavailable or invalid")

    unsupported = _settle_routes(_SettleDb(thread), _Stage(), composition=SimpleNamespace(stages={}))
    refused = await _refused(_settle(unsupported, _settle_request()))
    assert (refused.status_code, refused.detail) == (400, "unsupported accepted settlement mechanism")

    uncomposed = SettleRoutes(
        repository=lambda: _SettleDb(thread), composition=lambda: None, coordinator=lambda: None, signer=lambda: None
    )
    refused = await _refused(_settle(uncomposed, _settle_request()))
    assert (refused.status_code, refused.detail) == (503, "settlement composition is not initialized")


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (SettlementRefusal(409, "no verified payment"), 409, "no verified payment"),
        (ValueError("amount mismatch"), 400, "amount mismatch"),
        (RuntimeError("authority down"), 502, "settlement authority is unavailable"),
    ],
)
async def test_a_stages_settle_failure_is_served_by_its_kind(error, status, detail):
    thread, _raw = _accepted_thread()
    routes = _settle_routes(_SettleDb(thread), _Stage(settle=error))

    refused = await _refused(_settle(routes, _settle_request()))

    assert (refused.status_code, refused.detail) == (status, detail)


async def test_status_resolves_the_deal_then_reports_to_its_buyer_alone():
    thread, _raw = _accepted_thread()
    payload = {
        "escrow_uid": "0xescrow",
        "buyer_principal": BUYER.model_dump(mode="json"),
        "seller_principal": CLAIMANT.model_dump(mode="json"),
        "status": "ready",
    }
    stage = _Stage(status=SettleResult(200, payload))
    db = _SettleDb(thread, progress={"negotiation_id": "neg-accepted"})
    routes = _settle_routes(db, stage)

    stranger = await _refused(routes.status("0xescrow", STRANGER))
    assert (stranger.status_code, stranger.detail) == (
        403, "Request principal is not the settlement's buyer"
    )
    assert stage.contexts == []

    response = await routes.status("0xescrow", BUYER)

    assert response.status == "ready"
    (context,) = stage.contexts
    assert context["body"].negotiation_id == "neg-accepted"
    assert context["body"].buyer_principal == BUYER


async def test_status_of_an_unknown_reference_is_not_found_whoever_asks():
    routes = _settle_routes(_SettleDb(None), _Stage())

    refused = await _refused(routes.status("0xunknown", STRANGER))
    assert (refused.status_code, refused.detail) == (404, "settlement progress is unavailable")

    thread, _raw = _accepted_thread()
    silent = _settle_routes(_SettleDb(thread), _Stage(status=None))

    refused = await _refused(silent.status("neg-accepted", BUYER))
    assert (refused.status_code, refused.detail) == (404, "settlement progress is unavailable")


async def test_a_wait_must_state_its_timeout():
    routes = _settle_routes(_SettleDb(None), _Stage())

    refused = await _refused(routes.wait("0xescrow", timeout=60.0, stated_timeout=None))
    assert (refused.status_code, refused.detail) == (400, "admin settlement wait requires explicit timeout")


async def test_a_wait_returns_once_the_progress_is_terminal():
    thread, _raw = _accepted_thread()
    routes = _settle_routes(_SettleDb(thread, progress={"status": "ready"}), _Stage())

    waited = await routes.wait("0xescrow", timeout=1.0, stated_timeout="1")

    assert (waited.ready, waited.status) == (True, "ready")


async def test_refund_runs_the_accepted_stage_and_refuses_an_unaccepted_deal():
    thread, _raw = _accepted_thread()
    stage = _Stage(refund=SettleResult(200, {"negotiation_id": "neg-accepted", "settlement_ref": "tx", "status": "refunded"}))
    routes = _settle_routes(_SettleDb(thread), stage)

    outcome = await routes.refund("neg-accepted")
    assert outcome.payload["status"] == "refunded"
    assert stage.contexts[0]["negotiation_id"] == "neg-accepted"

    refused = await _refused(_settle_routes(_SettleDb({**thread, "terminal_state": None}), stage).refund("neg-accepted"))
    assert (refused.status_code, refused.detail) == (404, "accepted negotiation not found")


# --- system -----------------------------------------------------------------


class _System:
    async def get_health(self, *, include_registry=False):
        return {"status": "ok", "checks": {"api": "ok"}}

    async def status(self, *, paused, loops):
        return {"status": "ok", "checks": {"api": "ok"}, "paused": paused, "lifecycle": None}


async def test_system_health_and_the_administrators_status():
    pause = TradingPause()
    pause.pause()
    routes = SystemRoutes(repository=lambda: object(), system_service=lambda: _System(), trading_pause=pause, loops=lambda: None)

    assert (await routes.health()).status == "ok"
    assert (await routes.status()).paused is True
    refused = await _refused(
        routes.events(
            since_id=0, limit=10, stream="true", stage=None, listing_id=None, negotiation_id=None
        )
    )
    assert refused.status_code == 400

    uncomposed = SystemRoutes(repository=lambda: None, system_service=lambda: None, trading_pause=pause, loops=lambda: None)
    assert (await _refused(uncomposed.health())).status_code == 503
