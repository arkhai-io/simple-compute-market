"""The kit's publication cycle driver, report, and registry convergence step."""

from __future__ import annotations

import asyncio
import logging
import threading
from unittest.mock import AsyncMock, MagicMock

import pytest
from approval_doubles import MemoryStore
from core_storefront.publication_runner import NoSettlementOption, PublicationPayload
from core_storefront.publication_sources import PublicationSource

from market_capacity_publication import (
    APPROVAL_UNREADABLE,
    AWAITING_APPROVAL,
    DISPUTE_AUTHORITIES_UNREAD,
    PAYLOAD_UNBUILDABLE,
    SETTLEMENT_MECHANISM_UNKNOWN,
    ApprovedTerms,
    PublicationApprovalMode,
    PublicationCycleDriver,
    PublicationCycleStopped,
    PublicationCycleReport,
    PublicationGate,
    RefusedCandidates,
    SettlementChoices,
    WithdrawalState,
    TermsDocument,
    RegistryDivergence,
    SiteDerivationLog,
    converge_registries,
    record_payload_refusal,
    site_derivations,
)


def test_the_report_counts_each_action_in_the_order_taken():
    report = PublicationCycleReport(dry_run=True)
    report.record("publish", listing_id="a")
    report.record("close", listing_id="b", reason="source_gone")
    report.record("publish", listing_id="c")

    assert report.of("publish") == [
        {"action": "publish", "listing_id": "a"},
        {"action": "publish", "listing_id": "c"},
    ]
    assert report.as_dict() == {
        "dry_run": True,
        "actions": [
            {"action": "publish", "listing_id": "a"},
            {"action": "close", "listing_id": "b", "reason": "source_gone"},
            {"action": "publish", "listing_id": "c"},
        ],
        "counts": {"close": 1, "publish": 2},
    }


def _cycle_report(*actions, dry_run=False):
    report = PublicationCycleReport(dry_run=dry_run)
    for action, details in actions:
        report.record(action, **details)
    return report


REGIONLESS = ("hold", {"site_id": "site-a", "pool_id": "p1", "reason": "pool_region_missing"})
REFUSED = ("refuse", {"site_id": "site-a", "pool_id": "p2", "reason": "no_settlement_option"})
REPORTED = ("report", {"site_id": "site-b", "pool_id": "p3", "reason": "listing_shapes_not_applicable"})


class TestSiteDerivations:
    def test_each_site_lists_its_holds_refusals_and_reports_without_action_or_site(self):
        report = _cycle_report(
            REGIONLESS, REFUSED, REPORTED, ("publish", {"listing_id": "x"}),
            ("hold", {"site_id": "unconfigured", "reason": "anything"}),
        )

        summary = site_derivations(report, ["site-a", "site-b", "site-c"])

        assert summary == {
            "site-a": {
                "holds": [{"pool_id": "p1", "reason": "pool_region_missing"}],
                "refusals": [{"pool_id": "p2", "reason": "no_settlement_option"}],
                "reports": [],
                "awaiting_approval": [],
            },
            "site-b": {
                "holds": [],
                "refusals": [],
                "reports": [{"pool_id": "p3", "reason": "listing_shapes_not_applicable"}],
                "awaiting_approval": [],
            },
            "site-c": {"holds": [], "refusals": [], "reports": [], "awaiting_approval": []},
        }


class TestSiteDerivationLog:
    LOGGER = "market_capacity_publication.cycle"

    def _records(self, caplog):
        return [
            (record.levelname, record.getMessage())
            for record in caplog.records
            if record.name == self.LOGGER
        ]

    def test_a_site_is_absent_until_a_cycle_records_it(self):
        log = SiteDerivationLog()

        assert log.latest() == {}
        log.record("vm", _cycle_report(), ["site-a"])
        assert log.latest() == {
            "site-a": {"holds": [], "refusals": [], "reports": [], "awaiting_approval": []}
        }

    def test_a_preview_records_and_logs_nothing(self, caplog):
        caplog.set_level(logging.INFO, logger=self.LOGGER)
        log = SiteDerivationLog()
        log.record("vm", _cycle_report(REGIONLESS), ["site-a"])
        caplog.clear()

        log.record("vm", _cycle_report(dry_run=True), ["site-a"])
        log.record("vm", _cycle_report(REFUSED, dry_run=True), ["site-a", "site-b"])

        assert self._records(caplog) == []
        assert log.latest() == {
            "site-a": {
                "holds": [{"pool_id": "p1", "reason": "pool_region_missing"}],
                "refusals": [],
                "reports": [],
                "awaiting_approval": [],
            }
        }

    def test_an_entry_is_logged_once_when_it_appears_and_once_when_it_clears(self, caplog):
        caplog.set_level(logging.INFO, logger=self.LOGGER)
        log = SiteDerivationLog()

        for _ in range(3):
            log.record("vm", _cycle_report(REGIONLESS), ["site-a"])
        appeared = self._records(caplog)
        caplog.clear()
        log.record("vm", _cycle_report(), ["site-a"])
        cleared = self._records(caplog)

        assert len(appeared) == 1
        (level, message), = appeared
        assert level == "WARNING"
        assert "site-a" in message and "pool_region_missing" in message and "p1" in message
        (level, message), = cleared
        assert level == "INFO" and "cleared" in message and "pool_region_missing" in message
        assert log.latest()["site-a"]["holds"] == []

    def test_a_standing_entry_stays_reported_every_cycle(self):
        log = SiteDerivationLog()

        for _ in range(2):
            log.record("vm", _cycle_report(REGIONLESS), ["site-a"])

        assert log.latest()["site-a"]["holds"] == [
            {"pool_id": "p1", "reason": "pool_region_missing"}
        ]

    def test_two_sources_keep_their_derivations_apart(self, caplog):
        caplog.set_level(logging.INFO, logger=self.LOGGER)
        log = SiteDerivationLog()
        log.record("vm", _cycle_report(REGIONLESS), ["site-a"])
        log.record("bare_metal", _cycle_report(REFUSED), ["site-a"])
        caplog.clear()

        # Each source records its own clean or standing derivation; neither
        # clears nor raises the other's entry.
        log.record("vm", _cycle_report(REGIONLESS), ["site-a"])
        log.record("bare_metal", _cycle_report(REFUSED), ["site-a"])

        assert self._records(caplog) == []
        assert log.latest()["site-a"] == {
            "holds": [{"pool_id": "p1", "reason": "pool_region_missing"}],
            "refusals": [{"pool_id": "p2", "reason": "no_settlement_option"}],
            "reports": [],
            "awaiting_approval": [],
        }

    def test_a_site_held_whole_keeps_its_pool_entries_and_logs_no_clearing(self, caplog):
        caplog.set_level(logging.INFO, logger=self.LOGGER)
        log = SiteDerivationLog()
        legacy = ("report", {"site_id": "site-a", "reason": "legacy_producer_backing"})
        log.record("vm", _cycle_report(REGIONLESS, legacy), ["site-a"])
        caplog.clear()
        unknown = ("hold", {"site_id": "site-a", "reason": "site_projection_unknown",
                            "error": "connection refused"})

        log.record("vm", _cycle_report(unknown), ["site-a"])
        log.record("vm", _cycle_report(unknown), ["site-a"])
        while_held = log.latest()["site-a"]
        held = self._records(caplog)
        caplog.clear()
        log.record("vm", _cycle_report(REGIONLESS, legacy), ["site-a"])
        read_again = self._records(caplog)

        assert while_held == {
            "holds": [
                {"reason": "site_projection_unknown", "error": "connection refused"},
                {"pool_id": "p1", "reason": "pool_region_missing"},
            ],
            "refusals": [],
            "reports": [{"reason": "legacy_producer_backing"}],
            "awaiting_approval": [],
        }
        ((level, message),) = held
        assert level == "WARNING" and "site_projection_unknown" in message
        ((level, message),) = read_again
        assert level == "INFO" and "cleared" in message and "site_projection_unknown" in message
        assert log.latest()["site-a"] == {
            "holds": [{"pool_id": "p1", "reason": "pool_region_missing"}],
            "refusals": [],
            "reports": [{"reason": "legacy_producer_backing"}],
            "awaiting_approval": [],
        }

    def test_a_standing_entry_whose_error_text_changes_is_not_logged_again(self, caplog):
        caplog.set_level(logging.INFO, logger=self.LOGGER)
        log = SiteDerivationLog()

        for error in ("connection refused", "timed out", "connection reset"):
            log.record(
                "vm",
                _cycle_report(("hold", {"site_id": "site-a", "reason": "site_projection_unknown",
                                        "error": error})),
                ["site-a"],
            )

        assert len(self._records(caplog)) == 1
        (hold,) = log.latest()["site-a"]["holds"]
        assert hold["error"] == "connection reset"

    def test_a_logged_entry_summarizes_structured_detail(self, caplog):
        caplog.set_level(logging.INFO, logger=self.LOGGER)
        log = SiteDerivationLog()
        findings = [{"tier": "pool_hint", "problems": [{"message": "x"}]}] * 2
        reported = ("report", {"site_id": "site-a", "pool_id": "p1",
                               "reason": "listing_shape_inadmissible", "findings": findings,
                               "keys": ["min_price", "token"]})

        log.record("vm", _cycle_report(reported), ["site-a"])

        ((_, message),) = self._records(caplog)
        assert "findings=2 item(s)" in message and "keys=min_price; token" in message
        assert "pool_hint" not in message

    def test_what_latest_returns_cannot_change_what_was_recorded(self):
        log = SiteDerivationLog()
        log.record("vm", _cycle_report(REGIONLESS), ["site-a"])

        log.latest()["site-a"]["holds"].clear()

        assert log.latest()["site-a"]["holds"]


def test_a_callback_cannot_call_back_before_a_cycle_runs():
    driver = PublicationCycleDriver()

    async def never() -> None:  # pragma: no cover - never awaited
        return None

    coroutine = never()
    with pytest.raises(RuntimeError, match="not running"):
        driver.call(coroutine)
    coroutine.close()


async def test_callbacks_run_off_the_loop_and_call_back_onto_it():
    """The runner runs on a worker thread; each coroutine a callback hands to
    the driver runs on the cycle's own loop, and its result returns to the
    callback."""
    driver = PublicationCycleDriver()
    loop_thread = threading.get_ident()
    seen: dict[str, int] = {}

    async def on_loop(value: str) -> str:
        seen["coroutine"] = threading.get_ident()
        await asyncio.sleep(0)
        return value.upper()

    def candidates(_db_path: str) -> list[dict]:
        seen["callback"] = threading.get_ident()
        return [{"key": driver.call(on_loop("k1"))}]

    published: list[dict] = []
    source = PublicationSource(
        name="test",
        open_keys=lambda _db_path: set(),
        close_stale=lambda _db_path, _base_url: [],
        available_candidates=candidates,
        skip_keys=lambda candidate: {candidate["key"]},
        listing_resource=lambda candidate: dict(candidate),
        record_published=lambda *_args: None,
        reopen_existing=lambda *_args, **_kwargs: None,
        reopen_error_label="reopen",
    )

    result = await driver.run(
        [source],
        db_path="unused.db",
        base_url="https://seller.example",
        build_payload=lambda *_args: PublicationPayload(),
        publish_listing=lambda listing_resource, *_args, **_kwargs: (
            published.append(listing_resource) or {"listing_id": "listing-1"}
        ),
    )

    assert published == [{"key": "K1"}]
    assert [item["response"]["listing_id"] for item in result.published] == [
        "listing-1"
    ]
    assert seen["callback"] != loop_thread
    assert seen["coroutine"] == loop_thread


def _source(candidates) -> PublicationSource:
    return PublicationSource(
        name="test",
        open_keys=lambda _db_path: set(),
        close_stale=lambda _db_path, _base_url: [],
        available_candidates=candidates,
        skip_keys=lambda candidate: {candidate["key"]},
        listing_resource=lambda candidate: dict(candidate),
        record_published=lambda *_args: None,
        reopen_existing=lambda *_args, **_kwargs: None,
        reopen_error_label="reopen",
    )


async def test_cancelling_a_cycle_mid_callback_lets_its_worker_thread_finish():
    """A callback waiting on a coroutine the loop never completes fails as soon
    as the cycle is cancelled, and so does any later call, so the runner's
    thread unwinds instead of waiting forever."""
    driver = PublicationCycleDriver()
    waiting = asyncio.Event()
    unwound = threading.Event()
    refused: list[type[BaseException]] = []

    async def never_completes() -> None:
        waiting.set()
        await asyncio.Event().wait()

    def candidates(_db_path: str) -> list[dict]:
        try:
            driver.call(never_completes())
        except PublicationCycleStopped:
            try:
                driver.call(never_completes())
            except PublicationCycleStopped as again:
                refused.append(type(again))
            unwound.set()
            raise
        return []

    cycle = asyncio.create_task(
        driver.run(
            [_source(candidates)],
            db_path="unused.db",
            base_url="https://seller.example",
            build_payload=lambda *_args: PublicationPayload(),
            publish_listing=lambda *_args, **_kwargs: {"listing_id": "never"},
        )
    )
    await asyncio.wait_for(waiting.wait(), timeout=5)
    cycle.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cycle

    assert await asyncio.to_thread(unwound.wait, 5), "the worker thread is still waiting"
    assert refused == [PublicationCycleStopped]


def _runtime(divergences, unrepaired=()):
    runtime = MagicMock()
    runtime.publication_divergence = AsyncMock(return_value=tuple(divergences))
    runtime.converge = AsyncMock(
        return_value={"repaired": (), "unrepaired": tuple(unrepaired)}
    )
    return runtime


async def test_convergence_reports_each_divergence_and_what_stays_unrepaired():
    divergences = [
        RegistryDivergence("listing-1", "closed", ("https://r1",)),
        RegistryDivergence("listing-2", "open", ("https://r1", "https://r2")),
    ]
    runtime = _runtime(divergences, unrepaired=("listing-2",))
    report = PublicationCycleReport()

    await converge_registries(runtime, report)

    runtime.converge.assert_awaited_once_with(tuple(divergences))
    assert report.actions == [
        {
            "action": "converge",
            "listing_id": "listing-1",
            "status": "closed",
            "registries": ["https://r1"],
        },
        {
            "action": "converge",
            "listing_id": "listing-2",
            "status": "open",
            "registries": ["https://r1", "https://r2"],
        },
        {"action": "fail", "listing_id": "listing-2", "reason": "registry_not_converged"},
    ]


async def test_a_dry_run_reports_divergence_and_sends_nothing():
    runtime = _runtime([RegistryDivergence("listing-1", "open", ("https://r1",))])
    report = PublicationCycleReport(dry_run=True)

    await converge_registries(runtime, report)

    runtime.converge.assert_not_awaited()
    assert [item["action"] for item in report.actions] == ["converge"]


async def test_nothing_diverged_means_nothing_is_sent():
    runtime = _runtime([])
    report = PublicationCycleReport()

    await converge_registries(runtime, report)

    runtime.converge.assert_not_awaited()
    assert report.actions == []


# -- payload refusals ---------------------------------------------------------

_SOURCE = {"site_id": "site-a", "pool_id": "pool-1", "physical_resource_id": "r1"}


def _recorded(refusal, *, listing_open):
    report = PublicationCycleReport()
    record_payload_refusal(report, _SOURCE, refusal, listing_open=listing_open)
    (action,) = report.actions
    return action


@pytest.mark.parametrize("listing_open", [True, False])
def test_a_refusal_configuration_rules_out_is_refused_whether_or_not_a_listing_is_open(
    listing_open,
):
    action = _recorded(
        NoSettlementOption("ruled out", mechanisms=("contact.v1",)),
        listing_open=listing_open,
    )

    assert action == {
        "action": "refuse",
        **_SOURCE,
        "reason": "no_settlement_option",
        "mechanisms": ["contact.v1"],
        "error": "ruled out",
    }


def test_an_unknown_mechanism_holds_an_open_listing():
    action = _recorded(
        NoSettlementOption(
            "unreached", mechanisms=("alkahest.v1", "contact.v1"), unknown=("alkahest.v1",)
        ),
        listing_open=True,
    )

    assert (action["action"], action["reason"], action["mechanisms"]) == (
        "hold",
        SETTLEMENT_MECHANISM_UNKNOWN,
        ["alkahest.v1"],
    )


def test_an_unknown_mechanism_with_no_open_listing_is_refused():
    action = _recorded(
        NoSettlementOption("unreached", mechanisms=("alkahest.v1",), unknown=("alkahest.v1",)),
        listing_open=False,
    )

    assert (action["action"], action["reason"]) == ("refuse", SETTLEMENT_MECHANISM_UNKNOWN)


def test_another_payload_failure_is_refused_with_its_text_as_detail():
    action = _recorded(ValueError("clause unreadable"), listing_open=True)

    assert action == {
        "action": "refuse",
        **_SOURCE,
        "reason": PAYLOAD_UNBUILDABLE,
        "error": "clause unreadable",
    }


def test_a_refusal_reaches_its_sites_derivation_and_its_error_text_is_not_its_identity(
    caplog,
):
    """The entry is recorded under its site, and a standing refusal whose text
    changes is not logged as a new entry."""
    log = SiteDerivationLog()
    for detail in ("first answer", "second answer"):
        report = PublicationCycleReport()
        record_payload_refusal(
            report,
            _SOURCE,
            NoSettlementOption(detail, mechanisms=("contact.v1",)),
            listing_open=False,
        )
        with caplog.at_level(logging.WARNING):
            log.record("bare_metal", report, ["site-a"])

    (refusal,) = log.latest()["site-a"]["refusals"]
    assert refusal["reason"] == "no_settlement_option"
    assert len([r for r in caplog.records if "refusals" in r.getMessage()]) == 1


# -- refused candidates ---------------------------------------------------------


class _Binding:
    def __init__(self, listing_id):
        self.listing_id = listing_id
        self.capacity_backing = "backed"


class _Listings:
    """The storefront persistence a refused candidate's listing is found in."""

    def __init__(self, listings=None, keys=None):
        self.listings = listings or {}
        self.keys = keys or {}

    async def load_listing_binding_by_derivation(self, *, derivation_key):
        listing_id = self.keys.get(derivation_key)
        return None if listing_id is None else _Binding(listing_id)

    async def load_listing(self, *, listing_id):
        return self.listings.get(listing_id)


_CANDIDATE = {"key": "key-1", **_SOURCE}


def _refusals(report, listings, close=None):
    closed: list[list[str]] = []

    async def reconciliation_close(listing_ids):
        closed.append(listing_ids)
        if close is not None:
            return close(listing_ids)
        return {"closed": tuple(listing_ids), "failed_closes": ()}

    refusals = RefusedCandidates(
        report,
        # Each coroutine runs to completion here, as the driver runs it on the
        # cycle's event loop for a callback on the runner's thread.
        call=asyncio.run,
        listings=listings,
        derivation_key=lambda candidate: candidate["key"],
        derivation_source=lambda candidate: {
            key: candidate[key] for key in ("site_id", "pool_id", "physical_resource_id")
        },
        reconciliation_close=reconciliation_close,
    )
    return refusals, closed


_OPEN = _Listings(listings={"L1": {"status": "open"}}, keys={"key-1": "L1"})


def test_a_refusal_is_recorded_under_its_site_and_returned_to_the_runner():
    report = PublicationCycleReport()
    refusals, _ = _refusals(report, _OPEN)
    refusal = NoSettlementOption("ruled out", mechanisms=("contact.v1",))
    # A cycle's candidates live for the whole cycle, as the runner holds every
    # one it fails, so the refusals are tracked by identity; these are held too.
    unreadable = dict(_CANDIDATE)
    published = dict(_CANDIDATE)

    assert refusals.refuse(_CANDIDATE, refusal) is refusal
    assert refusals.refuse(unreadable, ValueError("unreadable")) == "unreadable"
    assert [(item["action"], item["reason"], item["site_id"]) for item in report.actions] == [
        ("refuse", "no_settlement_option", "site-a"),
        ("refuse", PAYLOAD_UNBUILDABLE, "site-a"),
    ]
    assert refusals.refused(_CANDIDATE) and refusals.refused(unreadable)
    assert refusals.refused(published) is False


@pytest.mark.parametrize(
    ("listings", "action"),
    [(_OPEN, "hold"), (_Listings(), "refuse"), (
        _Listings(listings={"L1": {"status": "closed"}}, keys={"key-1": "L1"}), "refuse"
    )],
    ids=["open-listing-held", "no-listing", "closed-listing"],
)
def test_an_unknown_mechanism_holds_only_an_open_listing(listings, action):
    report = PublicationCycleReport()
    refusals, _ = _refusals(report, listings)

    refusals.refuse(
        _CANDIDATE,
        NoSettlementOption("unreached", mechanisms=("alkahest.v1",), unknown=("alkahest.v1",)),
    )

    ((recorded, reason),) = [(item["action"], item["reason"]) for item in report.actions]
    assert (recorded, reason) == (action, SETTLEMENT_MECHANISM_UNKNOWN)


class _UnreadableListings(_Listings):
    async def load_listing_binding_by_derivation(self, *, derivation_key):
        raise RuntimeError("database is locked")


def test_an_open_listing_lookup_that_fails_is_reported_and_the_cycle_goes_on():
    """An unknown mechanism closes nothing whatever the lookup finds, so a
    failed lookup is reported beside a hold rather than raised into the
    runner, which would end the whole cycle."""
    report = PublicationCycleReport()
    refusals, closed = _refusals(report, _UnreadableListings())
    refusal = NoSettlementOption(
        "unreached", mechanisms=("alkahest.v1",), unknown=("alkahest.v1",)
    )

    assert refusals.refuse(_CANDIDATE, refusal) is refusal

    assert [(item["action"], item["reason"]) for item in report.actions] == [
        ("fail", "open listing lookup failed: database is locked"),
        ("hold", SETTLEMENT_MECHANISM_UNKNOWN),
    ]
    assert closed == []


def test_the_close_hook_closes_the_open_listing_through_reconciliation():
    report = PublicationCycleReport()
    refusals, closed = _refusals(report, _OPEN)

    refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert closed == [["L1"]]
    assert report.actions == [
        {"action": "close", "listing_id": "L1", "reason": "no_settlement_option"}
    ]


def test_a_preview_records_the_close_and_applies_none():
    report = PublicationCycleReport(dry_run=True)
    refusals, closed = _refusals(report, _OPEN)

    refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert closed == []
    assert report.of("close") == [
        {"action": "close", "listing_id": "L1", "reason": "no_settlement_option"}
    ]


@pytest.mark.parametrize(
    "listings",
    [
        _Listings(),
        _Listings(listings={"L1": {"status": "closed", "closed_by": "seller"}}, keys={"key-1": "L1"}),
    ],
    ids=["no-listing", "seller-closed"],
)
def test_the_close_hook_leaves_a_candidate_with_no_open_listing(listings):
    report = PublicationCycleReport()
    refusals, closed = _refusals(report, listings)

    refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert closed == [] and report.actions == []


def test_a_close_the_runtime_cannot_apply_is_a_failure():
    report = PublicationCycleReport()
    refusals, _ = _refusals(
        report, _OPEN, close=lambda ids: {"closed": (), "failed_closes": tuple(ids)}
    )

    refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert report.actions == [
        {"action": "fail", "listing_id": "L1", "reason": "local_close_failed"}
    ]


def test_a_close_that_raises_is_reported_and_raised():
    def broken(_ids):
        raise RuntimeError("database locked")

    report = PublicationCycleReport()
    refusals, _ = _refusals(report, _OPEN, close=broken)

    with pytest.raises(RuntimeError, match="database locked"):
        refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert report.actions == [
        {"action": "fail", "source": _SOURCE, "reason": "close failed: database locked"}
    ]


# -- refused candidates under the publication gate ------------------------------


class _ApprovalHook:
    """A domain's approval hook: the stored listing's approved terms, classified
    as ``keep`` says, and its narrowed write."""

    def __init__(self, keep, *, hold=None):
        self.keep = keep
        self.hold = hold
        self.written: list[tuple[str, object]] = []

    async def approved_terms(self, listing):
        options = ["escrow", "payments"]
        kept = [option for option in options if option in self.keep]
        approved = TermsDocument.of({"settlement_options": options})
        narrowed = approved if kept == options else TermsDocument.of({"settlement_options": kept})
        return ApprovedTerms(
            approved=approved, narrowed=narrowed, remaining_options=len(kept),
            ruled_out=tuple(option for option in options if option not in kept),
            hold=self.hold, detail={"mechanisms": ["payments"]} if self.hold else {},
        )

    async def write_narrowed(self, listing_id, terms):
        self.written.append((listing_id, terms.narrowed.document["settlement_options"]))


def _gated(report, hook, store, mode=PublicationApprovalMode.OPERATOR, listings=_OPEN):
    closed: list[list[str]] = []

    async def reconciliation_close(listing_ids):
        closed.append(listing_ids)
        return {"closed": tuple(listing_ids), "failed_closes": ()}

    refusals = RefusedCandidates(
        report,
        call=asyncio.run,
        listings=listings,
        derivation_key=lambda candidate: candidate["key"],
        derivation_source=lambda candidate: {
            key: candidate[key] for key in ("site_id", "pool_id", "physical_resource_id")
        },
        reconciliation_close=reconciliation_close,
        gate=PublicationGate(mode=mode, store=store, report=report),
        approval=hook,
        source_backing=lambda candidate: candidate.get("backing", "backed"),
    )
    return refusals, closed


_RULED_OUT = NoSettlementOption("ruled out", mechanisms=("payments.v1",))
_UNKNOWN = NoSettlementOption("unreached", mechanisms=("payments.v1",), unknown=("payments.v1",))


def test_a_gating_refusal_path_needs_the_domains_hook():
    report = PublicationCycleReport()
    with pytest.raises(ValueError):
        RefusedCandidates(
            report, call=asyncio.run, listings=_OPEN, derivation_key=str,
            derivation_source=dict, reconciliation_close=AsyncMock(),
            gate=PublicationGate(
                mode=PublicationApprovalMode.OPERATOR, store=MemoryStore(), report=report
            ),
        )


@pytest.mark.parametrize("refusal", [_RULED_OUT, _UNKNOWN], ids=["ruled-out", "unknown"])
def test_operator_mode_narrows_a_listing_whose_approved_terms_keep_an_option(refusal):
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(keep=("escrow",))
    refusals, closed = _gated(report, hook, store)

    returned = refusals.refuse(_CANDIDATE, refusal)

    # A string is a failed candidate to the runner, which leaves its listing.
    assert isinstance(returned, str)
    assert hook.written == [("L1", ["escrow"])]
    assert store.raises == [("key-1", False)]
    assert report.of("refresh") == [{
        "action": "refresh", "listing_id": "L1", "reason": "settlement_option_withdrawn",
        "options": ["payments"],
    }]
    assert closed == []


def test_operator_mode_closes_a_listing_with_no_option_left_and_marks_its_key():
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(keep=())
    refusals, closed = _gated(report, hook, store)

    returned = refusals.refuse(_CANDIDATE, _UNKNOWN)
    # The runner closes a refusal configuration rules out through the hook.
    assert isinstance(returned, NoSettlementOption) and returned.ruled_out_by_configuration
    refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert store.raises == [("key-1", True)] and store.states["key-1"].closed
    assert closed == [["L1"]]
    assert hook.written == []
    assert [item["action"] for item in report.actions] == ["refuse", "close"]


@pytest.mark.parametrize(
    "hold", [SETTLEMENT_MECHANISM_UNKNOWN, DISPUTE_AUTHORITIES_UNREAD], ids=["unknown", "unread"]
)
def test_operator_mode_holds_a_listing_whose_approved_options_are_unknown_or_unread(hold):
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(keep=("escrow", "payments"), hold=hold)
    refusals, closed = _gated(report, hook, store)

    returned = refusals.refuse(_CANDIDATE, _UNKNOWN)

    assert isinstance(returned, str)
    assert [(item["action"], item["reason"]) for item in report.actions] == [("hold", hold)]
    assert report.actions[0]["site_id"] == "site-a"
    assert hook.written == [] and store.raises == [] and closed == []


def test_a_previewed_refusal_records_the_narrowing_and_writes_no_listing_and_no_epoch():
    report = PublicationCycleReport(dry_run=True)
    store, hook = MemoryStore(), _ApprovalHook(keep=("escrow",))
    refusals, _ = _gated(report, hook, store)

    refusals.refuse(_CANDIDATE, _RULED_OUT)

    assert report.of("refresh")[0]["options"] == ["payments"]
    assert hook.written == [] and store.raises == []


def test_automatic_mode_refuses_as_without_the_gate():
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(keep=("escrow",))
    refusals, _ = _gated(report, hook, store, mode=PublicationApprovalMode.AUTOMATIC)

    assert refusals.refuse(_CANDIDATE, _RULED_OUT) is _RULED_OUT
    assert refusals.refuse(dict(_CANDIDATE), _UNKNOWN) is _UNKNOWN
    assert [(item["action"], item["reason"]) for item in report.actions] == [
        ("refuse", "no_settlement_option"), ("hold", SETTLEMENT_MECHANISM_UNKNOWN),
    ]
    assert hook.written == [] and store.raises == []


def test_a_backing_change_closes_without_the_gates_decision():
    """A source re-created with the opposite backing admits none of the listing's
    options; the backing change closes it, never held for approval."""
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(keep=("escrow",))
    refusals, _ = _gated(report, hook, store)

    returned = refusals.refuse({**_CANDIDATE, "backing": "unbacked"}, _RULED_OUT)

    assert returned is _RULED_OUT
    assert [(item["action"], item["reason"]) for item in report.actions] == [
        ("refuse", "no_settlement_option")
    ]
    assert hook.written == [] and store.raises == []


def test_a_refused_candidate_with_no_open_listing_is_refused_as_without_the_gate():
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(keep=())
    refusals, _ = _gated(report, hook, store, listings=_Listings())

    assert refusals.refuse(_CANDIDATE, _RULED_OUT) is _RULED_OUT
    assert store.raises == []


def test_an_awaiting_entry_appears_in_and_clears_from_a_sites_derivation(caplog):
    caplog.set_level(logging.INFO, logger="market_capacity_publication.cycle")
    log = SiteDerivationLog()
    awaiting = (AWAITING_APPROVAL, {
        "site_id": "site-a", "pool_id": "p1", "derivation_key": "key-1",
        "terms_digest": "sha256:" + "a" * 64, "reason": AWAITING_APPROVAL,
    })

    log.record("vm", _cycle_report(awaiting), ["site-a"])
    (entry,) = log.latest()["site-a"]["awaiting_approval"]
    assert entry == {key: value for key, value in awaiting[1].items() if key != "site_id"}
    log.record("vm", _cycle_report(awaiting, dry_run=True), ["site-a"])
    log.record("vm", _cycle_report(), ["site-a"])

    assert log.latest()["site-a"]["awaiting_approval"] == []
    messages = [record.getMessage() for record in caplog.records]
    assert any("awaiting_approval:" in message for message in messages)
    assert any("awaiting_approval cleared" in message for message in messages)


def test_a_previewed_close_records_it_and_raises_no_epoch_and_closes_nothing():
    report = PublicationCycleReport(dry_run=True)
    store, hook = MemoryStore(), _ApprovalHook(keep=())
    refusals, closed = _gated(report, hook, store)

    returned = refusals.refuse(_CANDIDATE, _RULED_OUT)
    refusals.close_candidate_listing("db", "url", _CANDIDATE, "no_settlement_option")

    assert isinstance(returned, NoSettlementOption)
    assert report.of("close") == [
        {"action": "close", "listing_id": "L1", "reason": "no_settlement_option"}
    ]
    assert store.raises == [] and closed == []


class _BrokenHook(_ApprovalHook):
    async def approved_terms(self, listing):
        raise RuntimeError("stored terms unreadable")


def test_approved_terms_that_cannot_be_read_hold_the_listing_as_it_is():
    report = PublicationCycleReport()
    store = MemoryStore()
    refusals, closed = _gated(report, _BrokenHook(keep=()), store)

    returned = refusals.refuse(_CANDIDATE, _RULED_OUT)

    # Not a refusal configuration rules out, so the runner closes nothing.
    assert isinstance(returned, str)
    ((action, reason, error),) = [
        (item["action"], item["reason"], item["error"]) for item in report.actions
    ]
    assert (action, reason) == ("hold", APPROVAL_UNREADABLE)
    assert "stored terms unreadable" in error
    assert store.raises == [] and closed == []


class _FailingWrite(_ApprovalHook):
    async def write_narrowed(self, listing_id, terms):
        raise RuntimeError("database is locked")


def test_a_narrowed_write_that_fails_is_reported_after_the_raise():
    report = PublicationCycleReport()
    store = MemoryStore()
    refusals, _ = _gated(report, _FailingWrite(keep=("escrow",)), store)

    assert isinstance(refusals.refuse(_CANDIDATE, _RULED_OUT), str)

    # The raise committed first, so no earlier approval re-adds the option the
    # next cycle withdraws again.
    assert store.raises == [("key-1", False)]
    assert report.of("fail") == [{
        "action": "fail", "listing_id": "L1",
        "reason": "narrowed write failed: database is locked",
    }]


# -- a seller's settlement choices, each row of the decision ------------------


class _AnsweringHook(_ApprovalHook):
    """A domain that answers what it read of the candidate's choices."""

    def __init__(self, choices, keep=("escrow", "payments"), *, hold=None):
        super().__init__(keep, hold=hold)
        self.choices = choices
        self.asked = []

    async def candidate_choices(self, candidate, refusal):
        self.asked.append(candidate["key"])
        return self.choices


def _entries(report):
    return [(item["action"], item["reason"]) for item in report.actions]


@pytest.mark.parametrize("hold", [None, "settlement_mechanism_unknown", "dispute_authorities_unread"])
@pytest.mark.parametrize("refusal", [_RULED_OUT, _UNKNOWN], ids=["ruled-out", "unknown"])
def test_a_proven_removal_closes_whatever_the_stored_options_report(refusal, hold):
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _AnsweringHook(SettlementChoices.REMOVED, hold=hold)
    refusals, _ = _gated(report, hook, store)

    returned = refusals.refuse(_CANDIDATE, refusal)

    assert isinstance(returned, NoSettlementOption) and returned.ruled_out_by_configuration
    assert store.states["key-1"] == WithdrawalState(1, True, "now")
    assert _entries(report) == [("refuse", "no_settlement_option")]
    assert hook.written == []


def test_unreadable_clauses_hold_the_listing_at_its_approved_terms():
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _AnsweringHook(SettlementChoices.UNREADABLE)
    refusals, _ = _gated(report, hook, store)

    assert refusals.refuse(_CANDIDATE, _RULED_OUT) == str(_RULED_OUT)

    assert _entries(report) == [("hold", "settlement_clauses_unreadable")]
    assert store.raises == [] and hook.written == []


@pytest.mark.parametrize(
    "choices", [SettlementChoices.STATED, None], ids=["stated", "unanswered"]
)
def test_clauses_that_publish_nothing_hold_while_an_option_is_admitted(choices):
    report = PublicationCycleReport()
    store = MemoryStore()
    hook = (
        _ApprovalHook(("escrow", "payments"))
        if choices is None
        else _AnsweringHook(choices)
    )
    refusals, _ = _gated(report, hook, store)

    refusals.refuse(_CANDIDATE, _RULED_OUT)

    assert _entries(report) == [("hold", "no_settlement_option")]
    assert store.raises == [] and hook.written == []


def test_clauses_that_publish_nothing_still_withdraw_a_ruled_out_option():
    report = PublicationCycleReport()
    store = MemoryStore()
    hook = _AnsweringHook(SettlementChoices.STATED, keep=("escrow",))
    refusals, _ = _gated(report, hook, store)

    refusals.refuse(_CANDIDATE, _RULED_OUT)

    assert hook.written == [("L1", ["escrow"])]
    assert store.states["key-1"] == WithdrawalState(1, False, "now")


def test_a_payload_that_cannot_be_built_is_no_removal():
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _AnsweringHook(SettlementChoices.REMOVED)
    refusals, _ = _gated(report, hook, store)
    error = ValueError("a clause that cannot be compiled")

    assert refusals.refuse(_CANDIDATE, error) == str(error)

    assert _entries(report) == [("refuse", "payload_unbuildable")]
    assert hook.asked == [] and store.raises == []


@pytest.mark.parametrize(
    "refusal",
    [_UNKNOWN, ValueError("a clause that cannot be compiled")],
    ids=["unknown", "unbuildable"],
)
def test_a_marked_open_listing_closes_whatever_refused_its_candidate(refusal):
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _ApprovalHook(("escrow", "payments"))
    store.states["key-1"] = WithdrawalState(1, True, "then")
    refusals, _ = _gated(report, hook, store)

    returned = refusals.refuse(_CANDIDATE, refusal)

    assert isinstance(returned, NoSettlementOption) and returned.ruled_out_by_configuration
    assert _entries(report) == [("refuse", "no_settlement_option")]
    assert store.raises == []


def test_a_previewed_removal_raises_no_epoch():
    report = PublicationCycleReport(dry_run=True)
    store, hook = MemoryStore(), _AnsweringHook(SettlementChoices.REMOVED)
    refusals, _ = _gated(report, hook, store)

    refusals.refuse(_CANDIDATE, _RULED_OUT)

    assert store.raises == [] and store.states == {}


def test_a_backing_change_closes_before_any_removal_is_asked():
    report = PublicationCycleReport()
    store, hook = MemoryStore(), _AnsweringHook(SettlementChoices.REMOVED)
    refusals, _ = _gated(report, hook, store)

    refusals.refuse({**_CANDIDATE, "backing": "unbacked"}, _RULED_OUT)

    assert hook.asked == [] and store.raises == []


def test_a_failed_lookup_leaves_an_unbuildable_payload_reported_as_that() -> None:
    class _Unreadable(MemoryStore):
        async def withdrawal(self, derivation_key):
            raise OSError("disk")

    report = PublicationCycleReport()
    refusals, _ = _gated(report, _ApprovalHook(("escrow", "payments")), _Unreadable())
    error = ValueError("a clause that cannot be compiled")

    assert refusals.refuse(_CANDIDATE, error) == str(error)

    assert _entries(report) == [
        ("fail", "open listing lookup failed: disk"),
        ("refuse", "payload_unbuildable"),
    ]
