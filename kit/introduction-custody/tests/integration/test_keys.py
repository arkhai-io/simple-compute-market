"""The stored-key check a host runs at startup, and what each key holds.

Requirement "Contacts are encrypted at rest under a key held outside the
database", its startup scenarios, and the per-key counts of "Rotation
re-encrypts retained contacts".
"""

from __future__ import annotations

import pytest
from keysets import TestKeysets
from market_introduction_custody import (
    IntroductionCustody,
    KeyHoldings,
    MissingKeysError,
    Party,
    check_stored_keys,
    key_holdings,
    redact,
)
from sqlalchemy import Engine

from .values import BUYER, CONTEXT, RESPONDENT, SELLER

class TestStoredKeys:
    def test_a_keyset_lacking_a_key_a_stored_contact_names_is_refused_naming_the_key_ids(
        self, engine: Engine, custody: IntroductionCustody, keysets: TestKeysets
    ) -> None:
        with engine.begin() as conn:
            custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
        other = TestKeysets()
        with engine.connect() as conn, pytest.raises(MissingKeysError) as refused:
            check_stored_keys(conn, other.keyset())
        assert refused.value.key_ids == frozenset({keysets.first_key_id})
        assert str(refused.value).endswith(f"the keyset lacks: {keysets.first_key_id}")

    def test_a_held_contacts_key_is_checked_too(
        self, engine: Engine, custody: IntroductionCustody, keysets: TestKeysets
    ) -> None:
        with engine.begin() as conn:
            custody.hold(conn, "held-1", "respondent", RESPONDENT)
        with engine.connect() as conn, pytest.raises(MissingKeysError):
            check_stored_keys(conn, TestKeysets().keyset())

    def test_a_redacted_introduction_names_no_key(
        self, engine: Engine, custody: IntroductionCustody
    ) -> None:
        with engine.begin() as conn:
            custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
            redact(conn, "intro-1")
        with engine.connect() as conn:
            check_stored_keys(conn, TestKeysets().keyset())

    def test_a_keyset_still_holding_a_former_primary_is_admitted_and_reads_what_it_wrote(
        self, engine: Engine, custody: IntroductionCustody, keysets: TestKeysets
    ) -> None:
        with engine.begin() as conn:
            revealed = custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
        keysets.rotate()
        rotated = IntroductionCustody(keysets.keyset())
        with engine.connect() as conn:
            check_stored_keys(conn, rotated.keyset)
            assert rotated.read(conn, "intro-1") == revealed


class TestHoldings:
    def test_each_key_reports_the_contacts_it_holds_before_and_after_a_rotation(
        self, engine: Engine, custody: IntroductionCustody, keysets: TestKeysets
    ) -> None:
        with engine.begin() as conn:
            custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
            custody.hold(conn, "held-1", "respondent", RESPONDENT)
            assert key_holdings(conn, custody.keyset) == {
                keysets.first_key_id: KeyHoldings(introduction_contacts=2, held_contacts=1)
            }
        second = keysets.rotate()
        rotated = IntroductionCustody(keysets.keyset())
        with engine.begin() as conn:
            rotated.reveal(conn, "intro-2", Party(role="buyer", contact={}), SELLER)
            assert key_holdings(conn, rotated.keyset) == {
                keysets.first_key_id: KeyHoldings(introduction_contacts=2, held_contacts=1),
                second: KeyHoldings(introduction_contacts=2, held_contacts=0),
            }
            assert rotated.reencrypt(conn, "intro-1") is True
            assert rotated.reencrypt_held(conn, "held-1") is True
            assert key_holdings(conn, rotated.keyset) == {
                second: KeyHoldings(introduction_contacts=4, held_contacts=1)
            }

    def test_nothing_stored_holds_nothing(self, engine: Engine, custody: IntroductionCustody) -> None:
        with engine.connect() as conn:
            assert key_holdings(conn, custody.keyset) == {}
            check_stored_keys(conn, custody.keyset)
