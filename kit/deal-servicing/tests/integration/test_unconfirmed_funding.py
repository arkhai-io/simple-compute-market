"""A funded instant no verified read confirms ends delivery at its pool's bound.

Library integration: real SQLite under the storefront chain's tables, the end
journal over it, and, for the rule, the servicing cycle driven on an injected
clock against the payments contract's fake.
"""

import pytest
from market_identity import Ed25519Signer

from market_deal_servicing import (
    DeliveryRecord, EndSession, UnresolvedFundingBound, create_page_position, create_payment_observations,
    create_schema,
)
from market_deal_servicing.evidence import transaction

# Public deterministic development seed; never use on a public network.
SELLER = Ed25519Signer(bytes([2]) * 32)
POOL = UnresolvedFundingBound(site_id="site-a", pool_id="pool-a")


def record(**changes) -> DeliveryRecord:
    values = dict(
        negotiation_id="deal", commitment_ref="commitment", seller=SELLER.identity,
        start_at=100, term_end=100_000, committed_at=100,
    )
    values.update(changes)
    return DeliveryRecord(**values)


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "storefront.sqlite"
    with transaction(path) as conn:
        # The storefront chain's migrations, which a session does not run.
        create_schema(conn)
        create_payment_observations(conn)
        create_page_position(conn)
    return path


def register(path, delivery: DeliveryRecord) -> None:
    with transaction(path) as conn:
        EndSession(conn).register(delivery)


def read(path) -> DeliveryRecord:
    with transaction(path) as conn:
        return EndSession(conn).read("deal")


def freeze(path, bound, *, expected_revision=None):
    with transaction(path) as conn:
        end = EndSession(conn)
        revision = end.read("deal").revision if expected_revision is None else expected_revision
        return end.freeze_unconfirmed_funding("deal", bound, expected_revision=revision)


# ---------------------------------------------------------------------------
# The delivery record's bound
# ---------------------------------------------------------------------------


def test_a_record_written_before_the_bound_existed_reads_as_none(path):
    """A deal registered before the bound existed carries none."""
    written = record()
    with transaction(path) as conn:
        # The record exactly as a storefront without the field wrote it.
        conn.execute(
            "INSERT INTO servicing_delivery VALUES (?,?,?)",
            ("deal", 0, written.model_dump_json(exclude={"unconfirmed_funding_seconds"})),
        )

    assert read(path).unconfirmed_funding_seconds is None


@pytest.mark.parametrize("first", [900, None, POOL], ids=["number", "none", "unresolved"])
@pytest.mark.parametrize("later", [
    3600, None, UnresolvedFundingBound(site_id="site-b", pool_id="pool-b"),
], ids=["another-number", "none", "another-pool"])
def test_a_later_registration_neither_changes_the_bound_nor_is_refused_for_it(path, first, later):
    """The pool's bound changing after registration leaves the record's."""
    register(path, record(unconfirmed_funding_seconds=first))
    register(path, record(unconfirmed_funding_seconds=later))

    assert read(path).unconfirmed_funding_seconds == first


def test_a_later_registration_changing_accepted_timing_is_still_refused(path):
    register(path, record(unconfirmed_funding_seconds=900))

    with pytest.raises(ValueError, match="accepted timing or identity"):
        register(path, record(unconfirmed_funding_seconds=900, term_end=200_000))


@pytest.mark.parametrize("bound", [900, None], ids=["number", "none"])
def test_a_freeze_resolves_an_unresolved_bound_once(path, bound):
    register(path, record(unconfirmed_funding_seconds=POOL))

    assert freeze(path, bound).status == "admitted"
    assert read(path).unconfirmed_funding_seconds == bound

    # A second answer, whatever it says, changes nothing.
    revision = read(path).revision
    assert freeze(path, 3600).status == "admitted"
    assert read(path).unconfirmed_funding_seconds == bound
    assert read(path).revision == revision


def test_a_freeze_under_a_stale_revision_changes_nothing(path):
    register(path, record(unconfirmed_funding_seconds=POOL))
    stale = read(path).revision
    freeze(path, 900)

    answer = freeze(path, 3600, expected_revision=stale)

    assert answer.status == "retry"
    assert read(path).unconfirmed_funding_seconds == 900


def test_two_answers_read_under_one_revision_keep_the_first(path):
    register(path, record(unconfirmed_funding_seconds=POOL))
    revision = read(path).revision

    assert freeze(path, 900, expected_revision=revision).status == "admitted"
    assert freeze(path, None, expected_revision=revision).status == "retry"
    assert read(path).unconfirmed_funding_seconds == 900


@pytest.mark.parametrize("bound", [900, None], ids=["number", "none"])
def test_a_resolved_bound_is_never_replaced(path, bound):
    register(path, record(unconfirmed_funding_seconds=bound))
    revision = read(path).revision

    assert freeze(path, 3600).status == "admitted"
    assert read(path).unconfirmed_funding_seconds == bound
    assert read(path).revision == revision
