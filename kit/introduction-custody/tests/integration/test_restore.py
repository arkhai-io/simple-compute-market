"""Restore redaction: every contact a restored database holds, redacted before the host serves.

Requirement "A restored backup can be redacted before the host starts". It
needs no key, so these tests run it on connections alone.
"""

from __future__ import annotations

from injected_time import InjectedTime
from market_introduction_custody import (
    IntroductionCustody,
    RedactedIntroduction,
    RestoreRedaction,
    preview_restored,
    redact,
    redact_restored,
)
from sqlalchemy import Engine, text

from .values import BUYER, CONTEXT, RESPONDENT, SELLER, START


def restored(engine: Engine, custody: IntroductionCustody) -> None:
    """A database as a backup left it: two introductions held, one redacted, two held contacts."""
    with engine.begin() as conn:
        for introduction_id in ["intro-1", "intro-2", "intro-3"]:
            custody.reveal(conn, introduction_id, BUYER, SELLER, CONTEXT)
        redact(conn, "intro-3")
        custody.hold(conn, "held-1", "respondent", RESPONDENT)
        custody.hold(conn, "held-2", "respondent", RESPONDENT)


def stored(engine: Engine) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    with engine.connect() as conn:
        return (
            [tuple(found) for found in conn.execute(text("SELECT * FROM custody_introductions ORDER BY introduction_id"))],
            [tuple(found) for found in conn.execute(text("SELECT * FROM custody_held_contacts ORDER BY held_id"))],
        )


def test_the_preview_reports_the_counts_and_changes_nothing(engine: Engine, custody: IntroductionCustody) -> None:
    restored(engine, custody)
    before = stored(engine)
    with engine.connect() as conn:
        assert preview_restored(conn) == RestoreRedaction(introductions=2, held_contacts=2)
    assert stored(engine) == before


def test_no_introduction_holds_a_contact_and_no_held_contact_remains(
    engine: Engine, custody: IntroductionCustody, clock: InjectedTime
) -> None:
    restored(engine, custody)
    clock.set(START + 60)
    with engine.begin() as conn:
        assert redact_restored(conn) == RestoreRedaction(introductions=2, held_contacts=2)
    with engine.connect() as conn:
        for introduction_id in ["intro-1", "intro-2", "intro-3"]:
            assert isinstance(custody.read(conn, introduction_id), RedactedIntroduction)
        assert conn.execute(text("SELECT count(*) FROM custody_held_contacts")).scalar_one() == 0
        assert (
            conn.execute(text("SELECT count(*) FROM custody_introductions WHERE contact_a IS NOT NULL")).scalar_one()
            == 0
        )
        assert preview_restored(conn) == RestoreRedaction(introductions=0, held_contacts=0)


def test_it_joins_the_hosts_transaction(engine: Engine, custody: IntroductionCustody) -> None:
    restored(engine, custody)
    before = stored(engine)
    with engine.connect() as conn:
        transaction = conn.begin()
        redact_restored(conn)
        transaction.rollback()
    assert stored(engine) == before
