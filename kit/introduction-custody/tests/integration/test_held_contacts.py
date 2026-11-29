"""Holding a contact before its introduction exists, discarding it, and promoting it.

Requirement "A contact can be held before its introduction exists", every
scenario.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import pytest
from injected_time import InjectedTime
from keyset_aead import Keyset, Primitive
from keysets import TestKeysets
from market_introduction_custody import (
    ContactNotHeldError,
    ContactVerificationError,
    HeldContact,
    HeldContactConflictError,
    IntroductionConflictError,
    IntroductionCustody,
    IntroductionRedactedError,
    Party,
    RevealedIntroduction,
    discard,
    redact,
)
from sqlalchemy import Connection, Engine, text

from .refusals import refused
from .values import BUYER, CONTEXT, RESPONDENT, SELLER, START

HELD_AT = datetime.fromtimestamp(START, timezone.utc)
RESPONDENT_PARTY = Party(role="respondent", contact=RESPONDENT)


def holding(custody: IntroductionCustody, held_id: str = "held-1", role: str = "respondent", contact: dict[str, str] = RESPONDENT) -> Callable[[Connection], HeldContact]:
    return lambda conn: custody.hold(conn, held_id, role, contact)


def hold(engine: Engine, custody: IntroductionCustody, *args: Any, **kwargs: Any) -> HeldContact:
    with engine.begin() as conn:
        return holding(custody, *args, **kwargs)(conn)


def promotion(custody: IntroductionCustody, held_id: str = "held-1", introduction_id: str = "intro-1", **changes: object) -> Callable[[Connection], RevealedIntroduction]:
    arguments = {
        "held_slot": "b",
        "other_role": BUYER.role,
        "other_contact": BUYER.contact,
        "context": CONTEXT,
        **changes,
    }
    return lambda conn: custody.promote(conn, held_id=held_id, introduction_id=introduction_id, **arguments)  # type: ignore[arg-type]


def promote(engine: Engine, custody: IntroductionCustody, *args: Any, **changes: object) -> RevealedIntroduction:
    with engine.begin() as conn:
        return promotion(custody, *args, **changes)(conn)


def stored(engine: Engine) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    with engine.connect() as conn:
        return (
            [tuple(found) for found in conn.execute(text("SELECT * FROM custody_introductions ORDER BY introduction_id"))],
            [tuple(found) for found in conn.execute(text("SELECT * FROM custody_held_contacts ORDER BY held_id"))],
        )


class TestHold:
    def test_a_held_contact_is_stored_encrypted_and_read_back(self, engine: Engine, custody: IntroductionCustody) -> None:
        held = hold(engine, custody)
        assert held == HeldContact(held_id="held-1", role="respondent", contact=RESPONDENT, held_at=HELD_AT)
        with engine.connect() as conn:
            assert custody.read_held(conn, "held-1") == held
            assert custody.read_held(conn, "never") is None

    def test_a_repeated_hold_returns_the_held_contact_and_writes_nothing(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        held = hold(engine, custody)
        before = stored(engine)
        clock.set(START + 60)
        assert hold(engine, custody) == held
        assert stored(engine) == before

    @pytest.mark.parametrize(
        "changes", [{"contact": {"email": "other@example.test"}}, {"role": "bidder"}]
    )
    def test_a_conflicting_hold_is_refused_and_the_held_contact_is_unchanged(
        self, engine: Engine, custody: IntroductionCustody, changes: dict[str, object]
    ) -> None:
        held = hold(engine, custody)
        before = stored(engine)
        refused(engine, HeldContactConflictError, holding(custody, **changes))  # type: ignore[arg-type]
        assert stored(engine) == before
        with engine.connect() as conn:
            assert custody.read_held(conn, "held-1") == held

    def test_an_oversized_contact_is_refused_and_nothing_is_stored(self, engine: Engine, custody: IntroductionCustody) -> None:
        refused(engine, ValueError, holding(custody, contact={f"k{index}": "v" for index in range(17)})).match("at most 16 entries")
        assert stored(engine) == ([], [])


class TestDiscard:
    def test_a_discarded_contact_no_longer_exists_and_a_repeated_discard_converges(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        hold(engine, custody)
        with engine.begin() as conn:
            assert discard(conn, "held-1") is True
        with engine.begin() as conn:
            assert discard(conn, "held-1") is False
        assert stored(engine) == ([], [])


class TestPromote:
    def test_a_promotion_reveals_both_contacts_and_removes_the_held_contact(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        hold(engine, custody)
        clock.set(START + 60)
        promoted = promote(engine, custody)
        assert promoted == RevealedIntroduction(
            introduction_id="intro-1",
            a=BUYER,
            b=RESPONDENT_PARTY,
            context=CONTEXT,
            revealed_at=datetime.fromtimestamp(START + 60, timezone.utc),
            promoted_from="held-1",
        )
        with engine.connect() as conn:
            assert custody.read(conn, "intro-1") == promoted
            assert custody.read_held(conn, "held-1") is None

    def test_the_held_contact_may_fill_either_slot(self, engine: Engine, custody: IntroductionCustody) -> None:
        hold(engine, custody)
        promoted = promote(engine, custody, held_slot="a", other_role="buyer")
        assert (promoted.a, promoted.b) == (RESPONDENT_PARTY, BUYER)

    def test_a_promotion_is_one_transaction_with_the_hosts(self, engine: Engine, custody: IntroductionCustody) -> None:
        hold(engine, custody)
        before = stored(engine)
        with engine.connect() as conn:
            transaction = conn.begin()
            custody.promote(
                conn, held_id="held-1", introduction_id="intro-1", held_slot="b",
                other_role="buyer", other_contact=BUYER.contact,
            )
            transaction.rollback()
        assert stored(engine) == before

    @pytest.mark.parametrize(
        "slots",
        [{}, {"held_slot": "a", "other_role": "seller", "other_contact": SELLER.contact}],
    )
    def test_a_repeated_promotion_returns_the_introduction_and_writes_nothing(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime, slots: dict[str, object]
    ) -> None:
        hold(engine, custody)
        promoted = promote(engine, custody, **slots)
        before = stored(engine)
        clock.set(START + 60)
        assert promote(engine, custody, **slots) == promoted
        assert stored(engine) == before

    def test_a_promotion_repeated_after_its_introduction_was_redacted_answers_the_deleted_outcome(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        hold(engine, custody)
        promote(engine, custody)
        with engine.begin() as conn:
            redact(conn, "intro-1")
        before = stored(engine)
        refused(engine, IntroductionRedactedError, promotion(custody))
        # Its contacts are gone, so a repeat naming the other slot answers the
        # deleted outcome too: there is nothing left for it to conflict with.
        refused(
            engine,
            IntroductionRedactedError,
            promotion(custody, held_slot="a", other_role=RESPONDENT_PARTY.role, other_contact=RESPONDENT_PARTY.contact),
        )
        assert stored(engine) == before

    @pytest.mark.parametrize(
        "changes",
        [
            {"other_contact": {"email": "other@example.test"}},
            {"other_role": "purchaser"},
            {"context": {"listing": "listing-2"}},
        ],
    )
    def test_a_repeated_promotion_with_another_party_or_context_is_refused(
        self, engine: Engine, custody: IntroductionCustody, changes: dict[str, object]
    ) -> None:
        hold(engine, custody)
        promote(engine, custody)
        before = stored(engine)
        refused(engine, IntroductionConflictError, promotion(custody, **changes)).match("promoted with another party's contact")
        assert stored(engine) == before

    def test_a_repeated_promotion_naming_the_other_slot_is_refused(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        # The first promotion put the held respondent in slot b beside the buyer
        # in slot a. A repeat naming slot a for the held contact, with the
        # respondent as the other party, finds that party in slot b, so only the
        # recorded slot tells it from the original.
        hold(engine, custody)
        promote(engine, custody)
        before = stored(engine)
        refused(
            engine,
            IntroductionConflictError,
            promotion(custody, held_slot="a", other_role=RESPONDENT_PARTY.role, other_contact=RESPONDENT_PARTY.contact),
        ).match("promoted with the held contact in slot 'b'")
        assert stored(engine) == before

    @pytest.mark.parametrize("target_redacted", [False, True])
    def test_a_discarded_contact_promoted_into_a_target_another_held_contact_filled_is_refused(
        self, engine: Engine, custody: IntroductionCustody, target_redacted: bool
    ) -> None:
        hold(engine, custody, "held-1")
        hold(engine, custody, "held-2", contact={"email": "second@example.test"})
        promote(engine, custody, "held-2")
        with engine.begin() as conn:
            discard(conn, "held-1")
            if target_redacted:
                redact(conn, "intro-1")
        before = stored(engine)
        refused(engine, IntroductionConflictError, promotion(custody, "held-1")).match("was not promoted from 'held-1'")
        assert stored(engine) == before

    def test_a_discarded_contact_promoted_into_a_directly_revealed_introduction_is_refused(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        hold(engine, custody)
        with engine.begin() as conn:
            custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
            discard(conn, "held-1")
        before = stored(engine)
        refused(engine, IntroductionConflictError, promotion(custody)).match("was not promoted from 'held-1'")
        assert stored(engine) == before

    def test_a_discarded_contact_with_no_introduction_is_refused_as_not_held(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        hold(engine, custody)
        with engine.begin() as conn:
            discard(conn, "held-1")
        refused(engine, ContactNotHeldError, promotion(custody)).match("no contact is held under 'held-1'")
        assert stored(engine) == ([], [])

    def test_a_promotion_into_an_existing_introduction_is_refused_and_changes_nothing(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        hold(engine, custody)
        with engine.begin() as conn:
            custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
        before = stored(engine)
        refused(engine, IntroductionConflictError, promotion(custody)).match("already exists")
        assert stored(engine) == before

    @pytest.mark.parametrize(
        "changes",
        [
            {"other_contact": {f"k{index}": "v" for index in range(17)}},
            {"context": {"pad": "x" * 70000}},
            {"held_slot": "c"},
        ],
    )
    def test_out_of_bounds_values_are_refused_before_anything_is_written(
        self, engine: Engine, custody: IntroductionCustody, changes: dict[str, object]
    ) -> None:
        hold(engine, custody)
        before = stored(engine)
        refused(engine, ValueError, promotion(custody, **changes))
        assert stored(engine) == before

    @pytest.mark.parametrize("writes", ["another value", "no ciphertext"])
    def test_a_promoted_contact_that_would_not_decrypt_to_the_held_value_is_never_written(
        self, engine: Engine, keysets: TestKeysets, writes: str
    ) -> None:
        real = keysets.keyset()
        hold(engine, IntroductionCustody(real))
        before = stored(engine)
        altering = IntroductionCustody(
            Keyset(AlteringPrimitive(keysets.primitive(), writes), real.primary_key_id, real.key_ids)
        )
        refused(engine, ContactVerificationError, promotion(altering)).match("does not decrypt to the held value")
        assert stored(engine) == before


class AlteringPrimitive:
    """Tink's AEAD, except that what it writes into any introduction slot is
    another value, or bytes no key decrypts."""

    def __init__(self, real: Primitive, writes: str) -> None:
        self._real = real
        self._writes = writes

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes:
        if b'"slot"' not in associated_data:
            return self._real.encrypt(plaintext, associated_data)
        if self._writes == "no ciphertext":
            return self._real.encrypt(plaintext, associated_data)[:5] + b"not a ciphertext"
        return self._real.encrypt(b'{"email":"forged@example.test"}', associated_data)

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes:
        return self._real.decrypt(ciphertext, associated_data)
