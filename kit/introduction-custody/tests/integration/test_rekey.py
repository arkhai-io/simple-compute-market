"""Rotation: the re-encryption worker, driven through its controls over a rotated keyset.

Requirement "Rotation re-encrypts retained contacts". Keysets are rotated with
Tink's keyset builder, as an operator rotates with Tinkey's add-key and
promote-key.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest
from injected_time import InjectedTime
from keyset_aead import Keyset, Primitive
from keysets import TestKeysets
from market_introduction_custody import (
    ContactUnreadableError,
    ContactVerificationError,
    IntroductionCustody,
    IntroductionRekey,
    Party,
    RedactedIntroduction,
    check_stored_keys,
    redact,
)
from market_introduction_custody.schema import introductions
from sqlalchemy import Engine, select, text

from .database import drop_the_one_way_trigger
from .values import BUYER, CONTEXT, RESPONDENT, SELLER, START


def stored(engine: Engine) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    with engine.connect() as conn:
        return (
            [tuple(found) for found in conn.execute(text("SELECT * FROM custody_introductions ORDER BY introduction_id"))],
            [tuple(found) for found in conn.execute(text("SELECT * FROM custody_held_contacts ORDER BY held_id"))],
        )


def populate(engine: Engine, custody: IntroductionCustody, clock: InjectedTime) -> None:
    """Three introductions revealed a second apart, one later redacted, and one held contact."""
    for offset, introduction_id in enumerate(["first", "second", "third"]):
        clock.set(START + offset)
        with engine.begin() as conn:
            custody.reveal(
                conn, introduction_id, Party(role="buyer", contact={"email": f"{introduction_id}@example.test"}), SELLER, CONTEXT
            )
    with engine.begin() as conn:
        custody.reveal(conn, "redacted", BUYER, SELLER, CONTEXT)
        redact(conn, "redacted")
        custody.hold(conn, "held-1", "respondent", RESPONDENT)


async def test_after_a_rotation_every_contact_ends_under_the_new_key_decrypting_to_its_value(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    with engine.connect() as conn:
        before = {i: custody.read(conn, i) for i in ["first", "second", "third", "redacted"]}
        held_before = custody.read_held(conn, "held-1")
    old = keysets.first_key_id
    new = keysets.rotate()
    rotated = IntroductionCustody(keysets.keyset())
    worker = IntroductionRekey(engine, rotated)
    assert (await worker.status())["keys"] == [
        {"key_id": old, "introduction_contacts": 6, "held_contacts": 1}
    ]
    assert await worker.run_cycle() == {"reencrypted": 3, "held_reencrypted": 1}
    assert await worker.run_cycle() == {"reencrypted": 0, "held_reencrypted": 0}
    status = await worker.status()
    assert status["primary_key_id"] == new
    assert status["keys"] == [{"key_id": new, "introduction_contacts": 6, "held_contacts": 1}]
    with engine.connect() as conn:
        assert {i: rotated.read(conn, i) for i in before} == before
        assert rotated.read_held(conn, "held-1") == held_before
    # The old key holds nothing, so the operator removes it and the host still starts.
    keysets.remove(old)
    pruned = keysets.keyset()
    with engine.connect() as conn:
        check_stored_keys(conn, pruned)
        assert IntroductionCustody(pruned).read(conn, "first") == before["first"]


async def test_a_cycle_reencrypts_oldest_first_in_one_bounded_batch(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    keysets.rotate()
    worker = IntroductionRekey(engine, IntroductionCustody(keysets.keyset()), batch_limit=2)
    assert await worker.preview() == {"dry_run": True, "introductions": ["first", "second"], "held_contacts": []}
    assert await worker.run_cycle() == {"reencrypted": 2, "held_reencrypted": 0}
    assert await worker.preview() == {"dry_run": True, "introductions": ["third"], "held_contacts": ["held-1"]}
    assert await worker.run_cycle() == {"reencrypted": 1, "held_reencrypted": 1}


async def test_a_held_contact_older_than_the_introductions_is_reencrypted_first(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    with engine.begin() as conn:
        custody.hold(conn, "held-early", "respondent", RESPONDENT)
    for offset, introduction_id in enumerate(["first", "second"], start=1):
        clock.set(START + offset)
        with engine.begin() as conn:
            custody.reveal(conn, introduction_id, BUYER, SELLER, CONTEXT)
    keysets.rotate()
    worker = IntroductionRekey(engine, IntroductionCustody(keysets.keyset()), batch_limit=1)
    assert await worker.preview() == {"dry_run": True, "introductions": [], "held_contacts": ["held-early"]}
    assert await worker.run_cycle() == {"reencrypted": 0, "held_reencrypted": 1}
    assert await worker.preview() == {"dry_run": True, "introductions": ["first"], "held_contacts": []}


async def test_a_preview_writes_nothing(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    keysets.rotate()
    worker = IntroductionRekey(engine, IntroductionCustody(keysets.keyset()))
    before = stored(engine)
    assert await worker.preview() == {
        "dry_run": True,
        "introductions": ["first", "second", "third"],
        "held_contacts": ["held-1"],
    }
    assert stored(engine) == before


async def test_a_paused_worker_holds_at_a_cycle_boundary_while_an_operators_step_still_runs(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    keysets.rotate()
    worker = IntroductionRekey(engine, IntroductionCustody(keysets.keyset()))
    worker.pause()
    timer = asyncio.create_task(worker.timer_cycle())
    # One turn of the loop runs the timer's cycle up to the gate, where it waits.
    await asyncio.sleep(0)
    assert not timer.done() and worker.is_at_gate
    assert (await worker.status())["at_gate"] is True
    assert await worker.run_cycle() == {"reencrypted": 3, "held_reencrypted": 1}
    worker.resume()
    assert await asyncio.wait_for(timer, timeout=5) == {"reencrypted": 0, "held_reencrypted": 0}
    assert not worker.is_paused


async def test_contacts_already_under_the_primary_and_redacted_introductions_are_left_alone(
    engine: Engine, custody: IntroductionCustody, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    before = stored(engine)
    worker = IntroductionRekey(engine, custody)
    assert await worker.run_cycle() == {"reencrypted": 0, "held_reencrypted": 0}
    assert stored(engine) == before
    with engine.begin() as conn:
        assert custody.reencrypt(conn, "redacted") is False
        assert custody.reencrypt(conn, "never") is False
        assert custody.reencrypt_held(conn, "never") is False


async def test_a_contact_that_does_not_decrypt_fails_the_cycle_leaving_earlier_rows_reencrypted(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    with engine.begin() as conn:
        # The trigger already refuses a ciphertext rewritten under its own key;
        # dropping it stands for a database edited directly.
        drop_the_one_way_trigger(conn)
        conn.execute(
            text(
                "UPDATE custody_introductions SET contact_a ="
                " (SELECT contact_a FROM custody_introductions WHERE introduction_id = 'third')"
                " WHERE introduction_id = 'second'"
            )
        )
    new = keysets.rotate()
    rotated = IntroductionCustody(keysets.keyset())
    worker = IntroductionRekey(engine, rotated)
    with pytest.raises(ContactUnreadableError, match="slot a of introduction 'second'"):
        await worker.run_cycle()
    with engine.connect() as conn:
        keys = dict(conn.execute(select(introductions.c.introduction_id, introductions.c.contact_a)).all())
    assert {i: rotated.keyset.key_id_of(keys[i]) for i in ["first", "second", "third"]} == {
        "first": new,
        "second": keysets.first_key_id,
        "third": keysets.first_key_id,
    }


async def test_a_replacement_that_does_not_decrypt_to_the_stored_value_is_never_written(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    keysets.rotate()
    rotated = keysets.keyset()
    forging = IntroductionCustody(Keyset(ForgingPrimitive(keysets.primitive()), rotated.primary_key_id, rotated.key_ids))
    before = stored(engine)
    with engine.begin() as conn, pytest.raises(ContactVerificationError, match="did not re-encrypt to the same value"):
        forging.reencrypt(conn, "first")
    assert stored(engine) == before


def test_a_redaction_committed_during_a_reencryption_wins(
    engine: Engine, custody: IntroductionCustody, keysets: TestKeysets, clock: InjectedTime
) -> None:
    populate(engine, custody, clock)
    keysets.rotate()
    rotated = keysets.keyset()

    def redact_elsewhere() -> None:
        with engine.begin() as other:
            redact(other, "first")

    # The redaction commits on an independent connection after the
    # re-encryption has read the row and before it writes.
    redacting = IntroductionCustody(
        Keyset(OnFirstEncrypt(keysets.primitive(), redact_elsewhere), rotated.primary_key_id, rotated.key_ids)
    )
    with engine.begin() as conn:
        assert redacting.reencrypt(conn, "first") is False
    with engine.connect() as conn:
        assert isinstance(custody.read(conn, "first"), RedactedIntroduction)


class ForgingPrimitive:
    """Tink's AEAD, except that it encrypts another value than the one it is given."""

    def __init__(self, real: Primitive) -> None:
        self._real = real

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes:
        return self._real.encrypt(b'{"email":"forged@example.test"}', associated_data)

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes:
        return self._real.decrypt(ciphertext, associated_data)


class OnFirstEncrypt:
    """Tink's AEAD, running ``hook`` once, before its first encryption."""

    def __init__(self, real: Primitive, hook: Callable[[], None]) -> None:
        self._real = real
        self._hook: Callable[[], None] | None = hook

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes:
        hook, self._hook = self._hook, None
        if hook is not None:
            hook()
        return self._real.encrypt(plaintext, associated_data)

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes:
        return self._real.decrypt(ciphertext, associated_data)
