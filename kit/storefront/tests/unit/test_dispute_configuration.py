"""The seller's dispute policy: what it reads of each registry, and again.

The registries are a double of the cross-registry client the policy's factory
builds, recording each selection it is asked to read; each registry answers a
descriptor carrying its recommended dispute authorities, or nothing, as a
registry whose read failed does. The policy's clock is injected, so each
failure is recorded at an instant the test chose.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from market_deal_lifecycle.configuration import (
    NO_DISPUTE_AUTHORITIES,
    DisputeEntry,
    RegistriesUnread,
    dispute_config,
)

from market_storefront_kit.dispute_configuration import (
    DISPUTE_AUTHORITIES_UNREAD,
    RegistryDisputePolicy,
    UnreadRegistry,
    offered_entry,
)

_A = "https://registry-a.example"
_B = "https://registry-b.example"
_C = "https://registry-c.example"
_START = datetime(2026, 1, 1, tzinfo=UTC)


def _authority(account: str, **facts: object) -> dict:
    """A recommended authority, in reserved example data, stating the dispute
    ``facts`` given."""
    return {
        **facts,
        "interface": "example.dispute.v1",
        "origin": "https://dispute.example",
        "account": account,
        "record_key": "example-public-record-key",
        "params": {},
        "advertisement": {
            "mechanisms": ["example.payment.v1"],
            "minimum_dispute_window_seconds": 60,
            "minimum_case_hold_seconds": 3600,
        },
    }


class _Registries:
    """The registries behind the client: each URL's account, and which fail.

    ``facts`` maps a URL to the dispute facts its recommended entry states.
    Every client it builds records the selection each read named in
    ``selections``, and ``built`` counts the clients built.
    """

    def __init__(self, accounts: dict[str, str], *, failing: set[str] = frozenset(),
                 facts: dict[str, dict] | None = None):
        self.accounts = accounts
        self.facts = facts or {}
        self.failing = set(failing)
        self.selections: list[list[str]] = []
        self.built = 0

    def factory(self) -> _Client:
        self.built += 1
        return _Client(self)


class _Client:
    def __init__(self, registries: _Registries):
        self._registries = registries
        self.urls = list(registries.accounts)

    async def __aenter__(self) -> _Client:
        return self

    async def __aexit__(self, *_exc) -> None:
        return None

    async def get_descriptors(self, registries=None):
        selected = self.urls if registries is None else [u for u in self.urls if u in registries]
        self._registries.selections.append(selected)
        return {
            url: None if url in self._registries.failing else SimpleNamespace(
                recommended_dispute_authorities=[
                    _authority(self._registries.accounts[url], **self._registries.facts.get(url, {}))
                ]
            )
            for url in selected
        }


class _HeldRegistries(_Registries):
    """Registries whose reads, once ``hold`` is set, each wait for the test.

    Each held read appends its event to ``held``, sets ``requested``, and
    answers, once the test sets its event, as the registries answer then.
    """

    def __init__(self, accounts: dict[str, str], *, failing: set[str] = frozenset()):
        super().__init__(accounts, failing=failing)
        self.hold = False
        self.held: list[asyncio.Event] = []
        self.requested = asyncio.Event()

    def factory(self) -> _Client:
        self.built += 1
        return _HeldClient(self) if self.hold else _Client(self)


class _HeldClient(_Client):
    async def get_descriptors(self, registries=None):
        released = asyncio.Event()
        self._registries.held.append(released)
        self._registries.requested.set()
        await released.wait()
        return await super().get_descriptors(registries)


class _Clock:
    def __init__(self) -> None:
        self.instant = _START

    def __call__(self) -> datetime:
        return self.instant


def _policy(clock: _Clock, document: dict | None = None) -> RegistryDisputePolicy:
    # A seller uses its registries' recommendations unless it opts out.
    return RegistryDisputePolicy(dispute_config(document or {}, role="seller"), clock=clock)


def _accounts(policy: RegistryDisputePolicy, url: str) -> list[str]:
    return [entry.account for entry in policy.authorities[url]]


@pytest.mark.asyncio
async def test_a_reread_reads_only_the_failed_registry_and_keeps_the_other():
    clock = _Clock()
    registries = _Registries({_A: "account-a", _B: "account-b"}, failing={_B})
    policy = _policy(clock)

    await policy.refresh(registries.factory)

    assert _accounts(policy, _A) == ["account-a"]
    assert _accounts(policy, _B) == []
    assert policy.unread_registries() == (UnreadRegistry(_B, _START),)

    registries.failing.clear()
    clock.instant = _START + timedelta(minutes=5)
    await policy.reread()

    assert registries.selections == [[_A, _B], [_B]]
    assert _accounts(policy, _A) == ["account-a"]
    assert _accounts(policy, _B) == ["account-b"]
    assert policy.unread_registries() == ()
    assert policy.readiness_resources() == {}


@pytest.mark.asyncio
async def test_a_reread_after_every_read_succeeded_reads_nothing():
    registries = _Registries({_A: "account-a", _B: "account-b"})
    policy = _policy(_Clock())
    await policy.refresh(registries.factory)

    await policy.reread()

    assert registries.built == 1
    assert registries.selections == [[_A, _B]]
    assert _accounts(policy, _A) == ["account-a"]


@pytest.mark.asyncio
async def test_overlapping_rereads_read_once_and_a_success_stays_read():
    """Two compositions overlap on the event loop, as two API-credit listing
    creations do: the second waits for the first's read and finds the registry
    read. Were their reads not serialized, the second's request, failing after
    the first's success, would mark the registry unread again."""
    registries = _HeldRegistries({_A: "account-a"}, failing={_A})
    policy = _policy(_Clock())
    await policy.refresh(registries.factory)
    registries.hold = True
    registries.failing.clear()

    first = asyncio.create_task(policy.reread())
    second = asyncio.create_task(policy.reread())
    await asyncio.wait_for(registries.requested.wait(), timeout=1)

    registries.held[0].set()
    await asyncio.wait_for(first, timeout=1)
    # Any request answered from here on fails.
    registries.failing.add(_A)
    for released in registries.held[1:]:
        released.set()
    await asyncio.wait_for(second, timeout=1)

    assert registries.selections == [[_A], [_A]]
    assert policy.unread_registries() == ()
    assert _accounts(policy, _A) == ["account-a"]


@pytest.mark.asyncio
async def test_an_unread_registry_is_reported_with_its_last_failure_until_read(caplog):
    clock = _Clock()
    registries = _Registries({_A: "account-a", _B: "account-b"}, failing={_B})
    policy = _policy(clock)
    await policy.refresh(registries.factory)

    later = _START + timedelta(minutes=10)
    clock.instant = later
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await policy.reread()

    assert policy.unread_registries() == (UnreadRegistry(_B, later),)
    assert policy.readiness_resources() == {
        DISPUTE_AUTHORITIES_UNREAD: [
            {"registry": _B, "last_failed_at": "2026-01-01T00:10:00+00:00"}
        ]
    }
    assert _accounts(policy, _A) == ["account-a"]
    # A read that failed again changes nothing, so it repeats no warning that
    # the registry offers no authority.
    assert not [r for r in caplog.records if NO_DISPUTE_AUTHORITIES in r.getMessage()]

    registries.failing.clear()
    await policy.reread()

    assert policy.unread_registries() == ()
    assert policy.readiness_resources() == {}


@pytest.mark.asyncio
async def test_a_client_that_cannot_be_opened_leaves_every_registry_unread():
    class _Unopenable(_Client):
        async def __aenter__(self) -> _Client:
            raise OSError("connection refused")

    registries = _Registries({_A: "account-a", _B: "account-b"})
    policy = _policy(_Clock())

    await policy.refresh(lambda: _Unopenable(registries))

    assert policy.unread_registries() == (UnreadRegistry(_A, _START), UnreadRegistry(_B, _START))
    assert _accounts(policy, _A) == [] and _accounts(policy, _B) == []


@pytest.mark.asyncio
async def test_a_seller_not_using_recommendations_reads_and_reports_nothing():
    registries = _Registries({_A: "account-a"}, failing={_A})
    policy = _policy(_Clock(), {"use_registry_dispute_authorities": False})

    await policy.refresh(registries.factory)
    await policy.reread()

    assert registries.selections == []
    assert policy.unread_registries() == ()
    assert policy.readiness_resources() == {}


def _differences(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "with different entries" in r.getMessage()]


@pytest.mark.asyncio
async def test_registries_whose_entries_for_one_authority_differ_are_named_and_offer_it_through_none(caplog):
    registries = _Registries(
        {_A: "account", _B: "account"}, facts={_A: {"rule_system": "mechanical-only"}},
    )
    policy = _policy(_Clock())

    with caplog.at_level(logging.WARNING):
        await policy.refresh(registries.factory)

    assert policy.for_publication() == ()
    (warning,) = _differences(caplog)
    for named in (_A, _B, "https://dispute.example", "account account", "[[Dispute]]"):
        assert named in warning


@pytest.mark.asyncio
async def test_a_local_entry_settles_what_the_registries_differ_over(caplog):
    registries = _Registries(
        {_A: "account", _B: "account"}, facts={_A: {"rule_system": "mechanical-only"}},
    )
    local = _authority("account", rule_system="another")
    policy = _policy(_Clock(), {"Dispute": [local]})

    with caplog.at_level(logging.WARNING):
        await policy.refresh(registries.factory)

    assert [entry.rule_system for entry in policy.for_publication()] == ["another"]
    assert _differences(caplog) == []


@pytest.mark.parametrize(("accounts", "failing", "offered"), [
    ({_A: "account", _B: "account"}, set(), ["account"]),
    ({_A: "account", _B: "other"}, set(), []),
    ({_A: "account", _B: "account"}, {_B}, []),
], ids=["equal", "one-registry-each", "unread"])
@pytest.mark.asyncio
async def test_recommendations_that_do_not_differ_are_not_reported_as_differing(
    caplog, accounts, failing, offered,
):
    """An authority one registry alone recommends, and one whose other registry
    was not read, is offered through none, as a shared listing requires, but no
    entry for it differs; the registry not read is reported as unread."""
    facts = {url: {"rule_system": "mechanical-only"} for url in accounts}
    policy = _policy(_Clock())

    with caplog.at_level(logging.WARNING):
        await policy.refresh(_Registries(accounts, failing=failing, facts=facts).factory)

    assert [entry.account for entry in policy.for_publication()] == offered
    assert [registry.url for registry in policy.unread_registries()] == sorted(failing)
    assert _differences(caplog) == []


async def _offered(registries: _Registries, document: dict | None = None) -> DisputeEntry | None:
    """The entry offered for ``account`` under ``document``'s preferences."""
    wanted = DisputeEntry.model_validate(_authority("account")).authority
    return await offered_entry(
        dispute_config(document or {}, role="seller"), wanted, registries.factory,
    )


@pytest.mark.parametrize(("document", "rule_system"), [
    ({"Dispute": [_authority("account", rule_system="local")]}, "local"),
    ({"Dispute": [_authority("account")]}, None),
], ids=["naming-one", "naming-none"])
@pytest.mark.asyncio
async def test_a_local_entry_is_the_one_offered_and_no_registry_is_read(document, rule_system):
    registries = _Registries({_A: "account"}, facts={_A: {"rule_system": "recommended"}})

    offered = await _offered(registries, document)

    assert offered is not None and offered.rule_system == rule_system
    assert registries.built == 0


@pytest.mark.parametrize("document", [
    {"Dispute": [_authority("account", not_offered=True)]},
    {"use_registry_dispute_authorities": False},
], ids=["vetoed", "recommendations-unused"])
@pytest.mark.asyncio
async def test_an_authority_configuration_alone_leaves_out_is_not_offered(document):
    registries = _Registries({_A: "account"})

    assert await _offered(registries, document) is None
    assert registries.built == 0


@pytest.mark.asyncio
async def test_the_entry_every_registry_recommends_alike_is_offered():
    facts = {url: {"rule_system": "mechanical-only"} for url in (_A, _B)}

    offered = await _offered(_Registries({_A: "account", _B: "account"}, facts=facts))

    assert offered is not None and offered.rule_system == "mechanical-only"


@pytest.mark.parametrize(("accounts", "facts", "failing"), [
    ({_A: "other"}, {}, set()),
    ({_A: "account", _B: "other"}, {}, set()),
    ({_A: "account", _B: "account"}, {_A: {"rule_system": "mechanical-only"}}, set()),
    ({_A: "other", _B: "account"}, {}, {_B}),
    ({_A: "account", _B: "account", _C: "account"}, {_A: {"rule_system": "mechanical-only"}}, {_C}),
    ({}, {}, set()),
], ids=["recommended-by-none", "by-one-of-two", "differently", "not-by-the-one-read",
        "differently-by-those-read", "no-registry"])
@pytest.mark.asyncio
async def test_an_authority_not_every_registry_recommends_alike_is_not_offered(accounts, facts, failing):
    """What the registries that were read say may settle that alone, so one that
    could not be read is then not needed."""
    assert await _offered(_Registries(accounts, facts=facts, failing=failing)) is None


@pytest.mark.parametrize("failing", [{_B}, {_A, _B}], ids=["the-other-recommends-it", "neither-read"])
@pytest.mark.asyncio
async def test_an_unread_registry_that_decides_the_entry_is_reported(failing):
    registries = _Registries({_A: "account", _B: "account"}, failing=failing)

    with pytest.raises(RegistriesUnread) as unread:
        await _offered(registries)

    assert unread.value.urls == tuple(sorted(failing))


@pytest.mark.parametrize("facts", [
    {"unknown_key": 1}, {"rule_system": "Mechanical Only"},
], ids=["unknown-key", "malformed-name"])
@pytest.mark.asyncio
async def test_a_recommendation_the_storefront_cannot_read_is_its_registrys(facts):
    """A malformed recommendation, here for another authority, names the registry
    stating it, not the storefront's own configuration."""
    registries = _Registries({_A: "account", _B: "other"}, facts={_B: facts})

    with pytest.raises(RegistriesUnread) as unread:
        await _offered(registries)

    assert unread.value.urls == (_B,)


@pytest.mark.asyncio
async def test_a_storefront_publishing_to_no_registry_offers_only_its_own_entries():
    wanted = DisputeEntry.model_validate(_authority("account")).authority

    assert await offered_entry(dispute_config({}, role="seller"), wanted, None) is None
