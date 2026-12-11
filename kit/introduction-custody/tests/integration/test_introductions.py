"""Revealing, reading, redacting and ending introductions.

Requirements "One custody layer holds every host's introduction contacts",
"Every deletion uses one operation", "Either participant may end an
introduction", and the read half of "A revealed introduction's contacts change
at most once, by redaction".
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

import pytest
from injected_time import InjectedTime
from market_introduction_custody import (
    IntroductionConflictError,
    IntroductionCustody,
    IntroductionNotRevealedError,
    IntroductionRedactedError,
    IntroductionRetentionSweep,
    Party,
    RedactedIntroduction,
    RetentionPolicy,
    RevealedIntroduction,
    end,
    is_unredacted,
    redact,
)
from sqlalchemy import Connection, Engine, literal, select, text

from .refusals import refused
from .values import BUYER, CONTEXT, SELLER, START

REVEALED_AT = datetime.fromtimestamp(START, timezone.utc)


def revealing(custody: IntroductionCustody, introduction_id: str = "intro-1", **changes: object) -> Callable[[Connection], RevealedIntroduction]:
    arguments = {"a": BUYER, "b": SELLER, "context": CONTEXT, **changes}
    return lambda conn: custody.reveal(conn, introduction_id, **arguments)  # type: ignore[arg-type]


def reveal(engine: Engine, custody: IntroductionCustody, introduction_id: str = "intro-1", **changes: object) -> RevealedIntroduction:
    with engine.begin() as conn:
        return revealing(custody, introduction_id, **changes)(conn)


def read(engine: Engine, custody: IntroductionCustody, introduction_id: str = "intro-1") -> RevealedIntroduction | RedactedIntroduction | None:
    with engine.connect() as conn:
        return custody.read(conn, introduction_id)


def stored(engine: Engine) -> list[tuple[object, ...]]:
    with engine.connect() as conn:
        return [tuple(found) for found in conn.execute(text("SELECT * FROM custody_introductions ORDER BY introduction_id"))]


class TestReveal:
    def test_a_reveal_persists_both_contacts_at_the_time_sources_instant(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        expected = RevealedIntroduction(
            introduction_id="intro-1",
            a=BUYER,
            b=SELLER,
            context=CONTEXT,
            revealed_at=REVEALED_AT,
            promoted_from=None,
        )
        assert reveal(engine, custody) == expected
        assert read(engine, custody) == expected

    def test_a_repeated_reveal_returns_the_stored_introduction_and_persists_nothing(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        first = reveal(engine, custody)
        before = stored(engine)
        clock.set(START + 60)
        assert reveal(engine, custody) == first
        assert stored(engine) == before

    @pytest.mark.parametrize(
        "changes",
        [
            {"a": Party(role="buyer", contact={"email": "other@example.test"})},
            {"b": Party(role="seller", contact={})},
            {"a": Party(role="purchaser", contact=BUYER.contact)},
            {"context": {"listing": "listing-2"}},
        ],
    )
    def test_a_reveal_that_differs_is_refused_and_the_stored_contacts_are_unchanged(
        self, engine: Engine, custody: IntroductionCustody, changes: dict[str, object]
    ) -> None:
        first = reveal(engine, custody)
        before = stored(engine)
        refused(engine, IntroductionConflictError, revealing(custody, **changes)).match(
            "already revealed with other contacts"
        )
        assert stored(engine) == before
        assert read(engine, custody) == first

    def test_a_reveal_of_a_redacted_introduction_answers_the_deleted_outcome(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal(engine, custody)
        clock.set(START + 60)
        with engine.begin() as conn:
            redact(conn, "intro-1")
        before = stored(engine)
        caught = refused(engine, IntroductionRedactedError, revealing(custody))
        assert caught.value.introduction.redacted_at == datetime.fromtimestamp(START + 60, timezone.utc)
        assert stored(engine) == before

    def test_two_parties_may_share_one_role_label(self, engine: Engine, custody: IntroductionCustody) -> None:
        peer_a = Party(role="peer", contact={"email": "a@example.test"})
        peer_b = Party(role="peer", contact={"email": "b@example.test"})
        revealed = reveal(engine, custody, a=peer_a, b=peer_b, context=None)
        assert (revealed.a, revealed.b, revealed.context) == (peer_a, peer_b, {})
        assert read(engine, custody) == revealed

    @pytest.mark.parametrize(
        "changes",
        [
            {"a": Party(role="buyer", contact={f"k{index}": "v" for index in range(17)})},
            {"b": Party(role="", contact={})},
            {"context": {"pad": "x" * 70000}},
        ],
    )
    def test_out_of_bounds_values_are_refused_before_anything_is_written(
        self, engine: Engine, custody: IntroductionCustody, changes: dict[str, object]
    ) -> None:
        refused(engine, ValueError, revealing(custody, **changes))
        assert stored(engine) == []


class TestRead:
    def test_an_identifier_never_revealed_is_absent(self, engine: Engine, custody: IntroductionCustody) -> None:
        assert read(engine, custody, "never") is None

    def test_an_empty_contact_is_present_not_absent(self, engine: Engine, custody: IntroductionCustody) -> None:
        reveal(engine, custody, b=Party(role="seller", contact={}))
        found = read(engine, custody)
        assert isinstance(found, RevealedIntroduction)
        assert found.b == Party(role="seller", contact={})

    def test_a_redacted_introduction_answers_the_deleted_outcome_with_its_time_and_no_contact(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal(engine, custody)
        clock.set(START + 3600)
        with engine.begin() as conn:
            assert redact(conn, "intro-1") is True
        assert read(engine, custody) == RedactedIntroduction(
            introduction_id="intro-1",
            role_a="buyer",
            role_b="seller",
            context=CONTEXT,
            revealed_at=REVEALED_AT,
            redacted_at=datetime.fromtimestamp(START + 3600, timezone.utc),
            promoted_from=None,
        )

    def test_a_read_concurrent_with_a_redaction_sees_the_whole_introduction_or_the_tombstone(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        revealed = reveal(engine, custody)
        # The redaction is written on one connection and held uncommitted while
        # an independent connection reads; then it commits and the reader reads
        # again.
        with engine.connect() as writer:
            transaction = writer.begin()
            assert redact(writer, "intro-1") is True
            assert read(engine, custody) == revealed
            transaction.commit()
        after = read(engine, custody)
        assert isinstance(after, RedactedIntroduction)


class TestRedaction:
    def test_redaction_repeated_converges(self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime) -> None:
        reveal(engine, custody)
        with engine.begin() as conn:
            assert redact(conn, "intro-1") is True
        tombstone = read(engine, custody)
        clock.set(START + 60)
        with engine.begin() as conn:
            assert redact(conn, "intro-1") is False
        assert read(engine, custody) == tombstone

    def test_redacting_an_identifier_never_revealed_converges_and_writes_nothing(self, engine: Engine) -> None:
        with engine.begin() as conn:
            assert redact(conn, "never") is False
        assert stored(engine) == []

    async def test_an_operators_deletion_and_the_sweep_redact_alike(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal(engine, custody, "by-operator")
        reveal(engine, custody, "by-sweep")
        clock.set(START + 120)
        with engine.begin() as conn:
            redact(conn, "by-operator")
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=60))
        assert await sweep.run_cycle() == {"redacted": 1}
        by_operator, by_sweep = read(engine, custody, "by-operator"), read(engine, custody, "by-sweep")
        assert isinstance(by_operator, RedactedIntroduction) and isinstance(by_sweep, RedactedIntroduction)
        assert by_operator.redacted_at == by_sweep.redacted_at == datetime.fromtimestamp(START + 120, timezone.utc)


    def test_only_an_introduction_holding_its_contacts_is_unredacted(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        reveal(engine, custody, "live")
        reveal(engine, custody, "redacted")
        with engine.begin() as conn:
            redact(conn, "redacted")

        with engine.connect() as conn:
            found = {
                name: conn.execute(select(is_unredacted(literal(name)))).scalar_one()
                for name in ("live", "redacted", "never")
            }

        assert found == {"live": True, "redacted": False, "never": False}


class TestEnd:
    def test_a_participants_end_redacts_both_contacts_and_every_later_read_is_the_deleted_outcome(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal(engine, custody)
        clock.set(START + 30)
        with engine.begin() as conn:
            ended = end(conn, "intro-1")
        assert ended.redacted_at == datetime.fromtimestamp(START + 30, timezone.utc)
        assert read(engine, custody) == ended

    def test_ending_again_converges(self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime) -> None:
        reveal(engine, custody)
        with engine.begin() as conn:
            ended = end(conn, "intro-1")
        clock.set(START + 30)
        with engine.begin() as conn:
            assert end(conn, "intro-1") == ended

    def test_ending_an_identifier_never_revealed_is_refused_and_persists_nothing(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        with engine.begin() as conn, pytest.raises(IntroductionNotRevealedError, match="never revealed"):
            end(conn, "intro-1")
        assert stored(engine) == []
        # A later reveal is not prevented.
        assert isinstance(reveal(engine, custody), RevealedIntroduction)

    def test_an_end_joins_the_hosts_transaction(self, engine: Engine, custody: IntroductionCustody) -> None:
        revealed = reveal(engine, custody)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE host_state (note TEXT)"))
        with engine.connect() as conn:
            transaction = conn.begin()
            end(conn, "intro-1")
            conn.execute(text("INSERT INTO host_state (note) VALUES ('ended')"))
            transaction.rollback()
        assert read(engine, custody) == revealed
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM host_state")).scalar_one() == 0
