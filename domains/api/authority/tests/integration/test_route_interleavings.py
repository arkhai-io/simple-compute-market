"""A registration against a second registration, an issuance, and the site's capacity declaration.

Library integration over a file-backed database, each actor in its own thread
and session. A registration is paused after its declaration is written and
before its endpoint record and commit, while a second actor starts. Before the
registration is resumed, the test shows that the second actor has asked for a
lock, that neither lock the registration holds can be taken, and that the
second has no outcome. Every wait is bounded.

A registration holds the key service's lock and, inside it, the ledger's
serialization, through its commit. A second registration and the site's
capacity declaration take both in that order, and the ledger's serialization
alone would order them against a registration. A repeated issuance reads the
route's endpoint record under the key service's lock and performs no ledger
operation before it, so the key service's lock alone orders that read.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from arkhai_api_contracts import refusals
from market_site.ledger import CapacityConflictError

from arkhai_api_authority import RouteLedger, RouteRegistrationError
from arkhai_api_authority.keys_service import MUTATION_LOCK

from tests.integration.profiles import LABEL
from tests.integration.route_authority import Authority, compose, route

WAIT = 10
ADDRESS = "https://api.provider.example"


class PausingLedger(RouteLedger):
    """The composed ledger, pausing the thread named ``registrar`` once it has written a declaration."""

    written = threading.Event()
    resume = threading.Event()

    def register_declaration_in_session(self, db, declaration):
        payload = super().register_declaration_in_session(db, declaration)
        if threading.current_thread().name == "registrar":
            self.written.set()
            assert self.resume.wait(timeout=WAIT), "the test never resumed the registration"
        return payload


class ReportingLock:
    """A lock reporting through ``reached`` when the thread named ``second`` asks for it."""

    def __init__(self, lock, reached: threading.Event) -> None:
        self._inner, self._reached = lock, reached

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if threading.current_thread().name == "second":
            self._reached.set()
        return self._inner.acquire(blocking, timeout)

    def release(self) -> None:
        self._inner.release()

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, *_exc) -> None:
        self.release()


@pytest.fixture
def authority(tmp_path: Path) -> Authority:
    PausingLedger.written, PausingLedger.resume = threading.Event(), threading.Event()
    return compose(tmp_path, ledger_class=PausingLedger)


def interleave(authority: Authority, second, holder: object, monkeypatch) -> dict[str, object]:
    """Register ``weather`` paused mid-transaction, run ``second`` to the lock ``holder`` waits on, then resume."""
    reached = threading.Event()
    asked = getattr(holder, holder_lock(holder))
    assert asked is MUTATION_LOCK, "the second actor does not ask for the lock a registration holds"
    monkeypatch.setattr(holder, holder_lock(holder), ReportingLock(asked, reached))
    outcomes: dict[str, object] = {}

    def run(name, call):
        try:
            outcomes[name] = call()
        except Exception as error:  # a refusal is an outcome the test asserts
            outcomes[name] = error
        finally:
            if name == "second":
                reached.set()

    registrar = threading.Thread(
        target=run,
        args=("registrar", lambda: authority.routes.register(route(base_url=ADDRESS, units=100))),
        name="registrar",
    )
    other = threading.Thread(target=run, args=("second", second), name="second")
    registrar.start()
    assert PausingLedger.written.wait(timeout=WAIT), "the registration never wrote its declaration"
    other.start()
    assert reached.wait(timeout=WAIT), "the second actor never ran"
    # The registration holds both locks, so the second actor, having asked for one, cannot have finished.
    for name, lock in (("the key service's lock", MUTATION_LOCK), ("the ledger's serialization", authority.ledger._lock)):
        acquired = lock.acquire(blocking=False)
        if acquired:
            lock.release()
        assert not acquired, f"{name} could be taken inside the registration"
    assert "second" not in outcomes, f"the second actor ran inside the registration: {outcomes['second']!r}"
    PausingLedger.resume.set()
    registrar.join(timeout=WAIT)
    other.join(timeout=WAIT)
    assert not registrar.is_alive() and not other.is_alive()
    return outcomes


def holder_lock(holder: object) -> str:
    return "_route_lock" if isinstance(holder, RouteLedger) else "_lock"


def test_a_second_registration_of_the_identity_waits_and_is_refused(authority: Authority, monkeypatch):
    outcomes = interleave(
        authority, lambda: authority.routes.register(route("weather-2")), authority.routes, monkeypatch
    )

    assert outcomes["registrar"][0] == "created"
    assert isinstance(outcomes["second"], RouteRegistrationError)
    assert outcomes["second"].reason == refusals.ROUTE_SERVICE_TAKEN
    assert authority.addresses() == {"weather": ADDRESS}
    assert authority.declaration("weather-2") is None


def test_a_repeated_issuance_waits_for_the_registration_and_returns_the_routes_address(
    authority: Authority, monkeypatch
):
    authority.ledger.register_resource(
        resource_id="weather", pool_id="default", total_units=100, resource_type="example.units"
    )

    def purchase() -> dict:
        return authority.issue("neg-1", service="weather", resource_id="weather", result_versions=[2])

    first = authority.issue("neg-1", service="weather", resource_id="weather", result_versions=None)
    assert first["schema"] == LABEL.issuance_result_schema

    outcomes = interleave(authority, purchase, authority.keys, monkeypatch)

    assert outcomes["registrar"][0] == "created"
    repeated = outcomes["second"]
    assert (repeated["already_issued"], repeated["schema"], repeated["base_url"]) == (
        True, LABEL.addressed_issuance_result_schema, ADDRESS,
    )
    assert authority.rows("SELECT base_url FROM grant_addresses") == [(ADDRESS,)]


def test_the_sites_declaration_waits_for_the_registration_and_is_refused(authority: Authority, monkeypatch):
    outcomes = interleave(
        authority,
        lambda: authority.ledger.register_resource(
            resource_id="weather", pool_id="default", total_units=1, resource_type="example.units"
        ),
        authority.ledger,
        monkeypatch,
    )

    assert outcomes["registrar"][0] == "created"
    assert isinstance(outcomes["second"], CapacityConflictError)
    assert authority.routes.list_routes() == [route(base_url=ADDRESS)]
