"""The database's half of the one-way guarantee: every update and delete it refuses or admits.

Requirement "A revealed introduction's contacts change at most once, by
redaction". Each statement here is one a code path could issue directly; the
schema, not custody's code, decides it.
"""

from __future__ import annotations

from typing import Any

import pytest
from keysets import TestKeysets
from market_introduction_custody import (
    CUSTODY_TABLES,
    IntroductionCustody,
)
from market_introduction_custody.schema import introductions
from market_introduction_custody.store import slot_associated_data
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError

from .values import BUYER, CONTEXT, RESPONDENT, SELLER

ONE_WAY = "changes only by one-way redaction or re-encryption"
KEEP_UNREDACTED = "an unredacted custody introduction cannot be removed"
HELD_REENCRYPTION_ONLY = "a held contact changes only by re-encryption"


def run(engine: Engine, statement: str, **params: Any) -> int:
    with engine.begin() as conn:
        return conn.execute(text(statement), params).rowcount


def row(engine: Engine, introduction_id: str = "intro-1") -> dict[str, Any]:
    with engine.connect() as conn:
        found = conn.execute(
            select(introductions).where(introductions.c.introduction_id == introduction_id)
        ).mappings().one()
    return dict(found)


@pytest.fixture
def revealed(engine: Engine, custody: IntroductionCustody) -> dict[str, Any]:
    with engine.begin() as conn:
        custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
    return row(engine)


@pytest.fixture
def redacted(engine: Engine, revealed: dict[str, Any]) -> dict[str, Any]:
    run(
        engine,
        "UPDATE custody_introductions SET contact_a = NULL, contact_b = NULL,"
        " redacted_at = '2026-11-29T10:00:00Z' WHERE introduction_id = 'intro-1'",
    )
    return row(engine)


def test_the_statements_create_custodys_tables(engine: Engine) -> None:
    assert CUSTODY_TABLES <= set(inspect(engine).get_table_names())


class TestAnUnredactedIntroduction:
    @pytest.mark.parametrize(
        "assignment",
        [
            "introduction_id = 'intro-2'",
            "role_a = 'someone else'",
            "role_b = 'someone else'",
            "context = '{}'",
            "revealed_at = '2020-01-01T00:00:00Z'",
            # A code path tries to change an introduction's promotion source.
            "promoted_from = 'held-1'",
            "promoted_slot = 'a'",
        ],
    )
    def test_a_change_to_what_never_changes_is_refused(
        self, engine: Engine, revealed: dict[str, Any], assignment: str
    ) -> None:
        with pytest.raises(IntegrityError, match=ONE_WAY):
            run(engine, f"UPDATE custody_introductions SET {assignment} WHERE introduction_id = 'intro-1'")
        assert row(engine) == revealed

    def test_a_contact_rewritten_under_the_same_key_is_refused(
        self, engine: Engine, revealed: dict[str, Any]
    ) -> None:
        # The slots swapped: both ciphertexts stay under the key that wrote them.
        with pytest.raises(IntegrityError, match=ONE_WAY):
            run(
                engine,
                "UPDATE custody_introductions SET contact_a = contact_b, contact_b = contact_a"
                " WHERE introduction_id = 'intro-1'",
            )
        assert row(engine) == revealed

    @pytest.mark.parametrize(
        "assignment",
        [
            "contact_a = NULL",
            "contact_a = NULL, contact_b = NULL",
            "contact_a = NULL, redacted_at = '2026-11-29T10:00:00Z'",
            "redacted_at = '2026-11-29T10:00:00Z'",
            "contact_a = NULL, contact_b = NULL, redacted_at = ''",
            "contact_a = NULL, contact_b = NULL, redacted_at = '2026-11-29T10:00:00Z', context = '{}'",
        ],
    )
    def test_anything_but_a_whole_redaction_is_refused(
        self, engine: Engine, revealed: dict[str, Any], assignment: str
    ) -> None:
        with pytest.raises(IntegrityError):
            run(engine, f"UPDATE custody_introductions SET {assignment} WHERE introduction_id = 'intro-1'")
        assert row(engine) == revealed

    def test_redaction_is_admitted_and_leaves_the_tombstone(
        self, engine: Engine, revealed: dict[str, Any]
    ) -> None:
        run(
            engine,
            "UPDATE custody_introductions SET contact_a = NULL, contact_b = NULL,"
            " redacted_at = '2026-11-29T10:00:00Z' WHERE introduction_id = 'intro-1'",
        )
        assert row(engine) == {
            **revealed,
            "contact_a": None,
            "contact_b": None,
            "redacted_at": "2026-11-29T10:00:00Z",
        }

    def test_both_contacts_under_another_key_are_admitted(
        self, engine: Engine, revealed: dict[str, Any], keysets: TestKeysets
    ) -> None:
        keysets.rotate()
        rotated = keysets.keyset()
        contact_a = rotated.encrypt(b"{}", slot_associated_data("intro-1", "a", "buyer"))
        contact_b = rotated.encrypt(b"{}", slot_associated_data("intro-1", "b", "seller"))
        run(
            engine,
            "UPDATE custody_introductions SET contact_a = :a, contact_b = :b WHERE introduction_id = 'intro-1'",
            a=contact_a,
            b=contact_b,
        )
        assert row(engine) == {**revealed, "contact_a": contact_a, "contact_b": contact_b}

    def test_one_contact_under_another_key_is_refused(
        self, engine: Engine, revealed: dict[str, Any], keysets: TestKeysets
    ) -> None:
        keysets.rotate()
        contact_a = keysets.keyset().encrypt(b"{}", slot_associated_data("intro-1", "a", "buyer"))
        with pytest.raises(IntegrityError, match=ONE_WAY):
            run(
                engine,
                "UPDATE custody_introductions SET contact_a = :a WHERE introduction_id = 'intro-1'",
                a=contact_a,
            )
        assert row(engine) == revealed

    def test_a_code_path_cannot_remove_it(self, engine: Engine, revealed: dict[str, Any]) -> None:
        with pytest.raises(IntegrityError, match=KEEP_UNREDACTED):
            run(engine, "DELETE FROM custody_introductions WHERE introduction_id = 'intro-1'")
        assert row(engine) == revealed


class TestARedactedIntroduction:
    def test_a_code_path_cannot_restore_a_redacted_contact(
        self, engine: Engine, revealed: dict[str, Any], redacted: dict[str, Any]
    ) -> None:
        with pytest.raises(IntegrityError, match=ONE_WAY):
            run(
                engine,
                "UPDATE custody_introductions SET contact_a = :a, contact_b = :b, redacted_at = NULL"
                " WHERE introduction_id = 'intro-1'",
                a=revealed["contact_a"],
                b=revealed["contact_b"],
            )
        assert row(engine) == redacted

    @pytest.mark.parametrize(
        "assignment",
        [
            "redacted_at = '2027-01-01T00:00:00Z'",
            "context = '{}'",
            "promoted_from = 'held-1'",
            "promoted_slot = 'a'",
        ],
    )
    def test_it_never_changes_again(
        self, engine: Engine, redacted: dict[str, Any], assignment: str
    ) -> None:
        with pytest.raises(IntegrityError, match=ONE_WAY):
            run(engine, f"UPDATE custody_introductions SET {assignment} WHERE introduction_id = 'intro-1'")
        assert row(engine) == redacted

    def test_its_tombstone_may_be_removed(self, engine: Engine, redacted: dict[str, Any]) -> None:
        assert run(engine, "DELETE FROM custody_introductions WHERE introduction_id = 'intro-1'") == 1


class TestInsertion:
    def test_an_unredacted_introduction_without_a_contact_is_refused(self, engine: Engine) -> None:
        with pytest.raises(IntegrityError):
            run(
                engine,
                "INSERT INTO custody_introductions (introduction_id, role_a, contact_a, role_b, contact_b,"
                " context, revealed_at) VALUES ('intro-2', 'buyer', :contact, 'seller', NULL, '{}',"
                " '2026-11-29T10:00:00Z')",
                contact=b"\x01",
            )

    @pytest.mark.parametrize(
        ("promoted_from", "promoted_slot"),
        [("held-1", None), (None, "a"), ("held-1", "c")],
    )
    def test_a_promotion_source_and_slot_are_written_together_and_the_slot_is_a_or_b(
        self, engine: Engine, promoted_from: str | None, promoted_slot: str | None
    ) -> None:
        with pytest.raises(IntegrityError):
            run(
                engine,
                "INSERT INTO custody_introductions (introduction_id, role_a, role_b, context, revealed_at,"
                " redacted_at, promoted_from, promoted_slot) VALUES ('intro-2', 'buyer', 'seller', '{}',"
                " '2026-11-29T10:00:00Z', '2026-11-29T10:00:00Z', :source, :slot)",
                source=promoted_from,
                slot=promoted_slot,
            )

    def test_a_tombstone_may_be_written_directly(self, engine: Engine) -> None:
        # The form a host's migration writes for an introduction it held before
        # custody, whose contacts it does not carry forward.
        assert run(
            engine,
            "INSERT INTO custody_introductions (introduction_id, role_a, role_b, context, revealed_at,"
            " redacted_at) VALUES ('intro-2', 'buyer', 'seller', '{}', '2026-11-29T10:00:00Z',"
            " '2026-11-29T10:00:00Z')",
        ) == 1


class TestAHeldContact:
    @pytest.fixture
    def held(self, engine: Engine, custody: IntroductionCustody) -> dict[str, Any]:
        with engine.begin() as conn:
            custody.hold(conn, "held-1", "respondent", RESPONDENT)
        with engine.connect() as conn:
            return dict(
                conn.execute(text("SELECT * FROM custody_held_contacts WHERE held_id = 'held-1'")).mappings().one()
            )

    @pytest.mark.parametrize(
        "assignment",
        [
            "held_id = 'held-2'",
            "role = 'someone else'",
            "held_at = '2020-01-01T00:00:00Z'",
            "contact = contact",
        ],
    )
    def test_anything_but_re_encryption_is_refused(
        self, engine: Engine, held: dict[str, Any], assignment: str
    ) -> None:
        with pytest.raises(IntegrityError, match=HELD_REENCRYPTION_ONLY):
            run(engine, f"UPDATE custody_held_contacts SET {assignment} WHERE held_id = 'held-1'")

    def test_its_contact_under_another_key_is_admitted(
        self, engine: Engine, held: dict[str, Any], keysets: TestKeysets
    ) -> None:
        keysets.rotate()
        contact = keysets.keyset().encrypt(b"{}", b"held")
        assert run(engine, "UPDATE custody_held_contacts SET contact = :c WHERE held_id = 'held-1'", c=contact) == 1

    def test_it_may_be_deleted(self, engine: Engine, held: dict[str, Any]) -> None:
        assert run(engine, "DELETE FROM custody_held_contacts WHERE held_id = 'held-1'") == 1
