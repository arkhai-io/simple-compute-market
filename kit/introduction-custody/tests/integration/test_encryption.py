"""Contacts are stored encrypted, each bound to the record and slot it was written for.

Requirement "Contacts are encrypted at rest under a key held outside the
database", its storage and binding scenarios; the startup refusals are
``test_keys.py``'s.
"""

from __future__ import annotations

import pytest
from market_introduction_custody import (
    ContactUnreadableError,
    IntroductionCustody,
    Party,
)
from market_introduction_custody.schema import introductions
from sqlalchemy import Engine, select, text

from .database import drop_the_one_way_trigger, stored_bytes
from .values import BUYER, CONTEXT, RESPONDENT, SELLER


def without_the_one_way_trigger(engine: Engine, statement: str) -> None:
    """Run ``statement`` with the one-way trigger dropped.

    The trigger already refuses a ciphertext rewritten under its own key; these
    tests show the associated data refuses a moved ciphertext on its own, as it
    must on a database edited directly.
    """
    with engine.begin() as conn:
        drop_the_one_way_trigger(conn)
        conn.execute(text(statement))


def test_each_contact_is_stored_as_ciphertext_and_the_database_holds_no_contact(
    engine: Engine, custody: IntroductionCustody
) -> None:
    with engine.begin() as conn:
        custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
        custody.hold(conn, "held-1", "respondent", RESPONDENT)
    database = stored_bytes(engine)
    for value in [*BUYER.contact.values(), *SELLER.contact.values(), *RESPONDENT.values()]:
        assert value.encode() not in database
    with engine.connect() as conn:
        contact_a, contact_b = conn.execute(select(introductions.c.contact_a, introductions.c.contact_b)).one()
    keyset = custody.keyset
    assert keyset.key_id_of(contact_a) == keyset.key_id_of(contact_b) == keyset.primary_key_id


def test_a_ciphertext_moved_to_another_introduction_fails_to_decrypt(
    engine: Engine, custody: IntroductionCustody
) -> None:
    with engine.begin() as conn:
        custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
        custody.reveal(conn, "intro-2", Party(role="buyer", contact={"email": "x@example.test"}), SELLER, CONTEXT)
    without_the_one_way_trigger(
        engine,
        "UPDATE custody_introductions SET contact_a ="
        " (SELECT contact_a FROM custody_introductions WHERE introduction_id = 'intro-1')"
        " WHERE introduction_id = 'intro-2'",
    )
    with engine.connect() as conn, pytest.raises(ContactUnreadableError) as refused:
        custody.read(conn, "intro-2")
    assert str(refused.value) == "the contact stored in slot a of introduction 'intro-2' could not be decrypted"


def test_a_ciphertext_moved_to_the_other_slot_of_its_introduction_fails_to_decrypt(
    engine: Engine, custody: IntroductionCustody
) -> None:
    with engine.begin() as conn:
        custody.reveal(conn, "intro-1", BUYER, SELLER, CONTEXT)
    without_the_one_way_trigger(
        engine, "UPDATE custody_introductions SET contact_b = contact_a WHERE introduction_id = 'intro-1'"
    )
    with engine.connect() as conn, pytest.raises(ContactUnreadableError, match="slot b of introduction 'intro-1'"):
        custody.read(conn, "intro-1")


def test_a_ciphertext_moved_between_slots_sharing_one_role_label_fails_to_decrypt(
    engine: Engine, custody: IntroductionCustody
) -> None:
    peer_a = Party(role="peer", contact={"email": "a@example.test"})
    peer_b = Party(role="peer", contact={"email": "b@example.test"})
    with engine.begin() as conn:
        custody.reveal(conn, "intro-1", peer_a, peer_b)
    without_the_one_way_trigger(
        engine, "UPDATE custody_introductions SET contact_a = contact_b WHERE introduction_id = 'intro-1'"
    )
    with engine.connect() as conn, pytest.raises(ContactUnreadableError) as refused:
        custody.read(conn, "intro-1")
    assert "b@example.test" not in str(refused.value)
