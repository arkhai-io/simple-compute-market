"""Contact exchange's introductions held in custody, through the asynchronous adapter.

Library integration: the adapter over a real SQLite database built as a
storefront chain builds it, with the process time source injected. Each
operation answers contact exchange's own record of the introduction, so the
reveal and its wire form read as they do for any introduction.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from injected_time import InjectedTime
from market_contact_exchange_storefront import (
    CustodyIntroductionStore,
    IntroductionNotRevealedError,
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
    RestoreRedaction,
    SQLiteSellerDispatchClaims,
    introduction_projection,
    redact_restored_introductions,
)
from market_introduction_custody import IntroductionCustody, RevealedIntroduction
from sqlalchemy import Engine

_REF = "ab" * 32


def _record(**overrides: object) -> IntroductionRecord:
    values: dict[str, object] = {
        "obligation_ref": _REF,
        "agreement_ref": "neg-1",
        "buyer_contact": {"email": "buyer@example.com"},
        "seller_contact": {"telegram": "@capacity_broker"},
        "introduction_package": {"channel": "telegram", "terms": "Net-30 prose."},
    }
    values.update(overrides)
    return IntroductionRecord.model_validate(values)


async def test_a_reveal_and_its_read_answer_the_introduction_s_record(
    custody_store: CustodyIntroductionStore,
) -> None:
    revealed = await custody_store.reveal(_record())
    read = await custody_store.read(_REF, agreement_ref="neg-1")
    assert revealed == read == _record()
    for role in ("buyer", "seller"):
        assert introduction_projection(read, for_role=role) == introduction_projection(  # type: ignore[arg-type]
            _record(), for_role=role
        )


async def test_the_buyer_and_seller_fill_slots_a_and_b_under_their_roles(
    custody_store: CustodyIntroductionStore, custody: IntroductionCustody, engine: Engine
) -> None:
    await custody_store.reveal(_record())
    with engine.connect() as conn:
        stored = custody.read(conn, _REF)
    assert isinstance(stored, RevealedIntroduction)
    assert (stored.a.role, stored.a.contact) == ("buyer", {"email": "buyer@example.com"})
    assert (stored.b.role, stored.b.contact) == ("seller", {"telegram": "@capacity_broker"})
    assert stored.context == {"channel": "telegram", "terms": "Net-30 prose."}


async def test_no_contact_is_stored_in_plaintext(
    custody_store: CustodyIntroductionStore, database: Path
) -> None:
    await custody_store.reveal(_record())
    raw = database.read_bytes()
    assert b"buyer@example.com" not in raw
    assert b"@capacity_broker" not in raw


async def test_an_introduction_never_revealed_reads_as_absent(
    custody_store: CustodyIntroductionStore,
) -> None:
    assert await custody_store.read(_REF, agreement_ref="neg-1") is None


async def test_an_identical_repeat_returns_the_reveal_and_a_different_one_is_refused(
    custody_store: CustodyIntroductionStore,
) -> None:
    first = await custody_store.reveal(_record())
    assert await custody_store.reveal(_record()) == first
    with pytest.raises(ValueError, match="different contact payloads"):
        await custody_store.reveal(_record(buyer_contact={"email": "other@example.com"}))
    assert await custody_store.read(_REF, agreement_ref="neg-1") == first


async def test_a_redaction_leaves_a_tombstone_keeping_the_agreed_context(
    custody_store: CustodyIntroductionStore,
    clock: InjectedTime,
) -> None:
    await custody_store.reveal(_record())
    clock.set(clock.now() + 3600)

    redacted = await custody_store.redact(_REF)

    tombstone = await custody_store.read(_REF, agreement_ref="neg-1")
    assert redacted == (True, "2026-11-16T13:30:00Z")
    assert tombstone == _record(
        buyer_contact={}, seller_contact={}, payloads_deleted_at="2026-11-16T13:30:00Z"
    )
    assert tombstone is not None
    assert tombstone.payloads_deleted_at == "2026-11-16T13:30:00Z"
    assert tombstone.buyer_contact == tombstone.seller_contact == {}


async def test_a_repeated_redaction_converges_on_the_first_time(
    custody_store: CustodyIntroductionStore, clock: InjectedTime
) -> None:
    await custody_store.reveal(_record())
    first = await custody_store.redact(_REF)
    clock.set(clock.now() + 60)
    assert await custody_store.redact(_REF) == (False, first[1])
    assert await custody_store.redact("cd" * 32) == (False, None)


async def test_a_reveal_of_a_redacted_introduction_answers_the_deleted_outcome(
    custody_store: CustodyIntroductionStore,
) -> None:
    await custody_store.reveal(_record())
    _, deleted_at = await custody_store.redact(_REF)
    with pytest.raises(IntroductionPayloadsDeletedError) as caught:
        await custody_store.reveal(_record())
    assert caught.value.payloads_deleted_at == deleted_at


async def test_an_end_redacts_and_converges(
    custody_store: CustodyIntroductionStore, clock: InjectedTime
) -> None:
    await custody_store.reveal(_record())
    ended = await custody_store.end(_REF)
    clock.set(clock.now() + 60)
    assert await custody_store.end(_REF) == ended == "2026-11-16T12:30:00Z"
    tombstone = await custody_store.read(_REF, agreement_ref="neg-1")
    assert tombstone is not None and tombstone.payloads_deleted_at == ended


async def test_an_end_of_an_introduction_never_revealed_is_refused_and_writes_nothing(
    custody_store: CustodyIntroductionStore, engine: Engine
) -> None:
    with pytest.raises(IntroductionNotRevealedError):
        await custody_store.end(_REF)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM custody_introductions").scalar() == 0
    # A later reveal is not prevented.
    assert (await custody_store.reveal(_record())).payloads_deleted_at is None


async def test_a_seller_dispatch_is_claimed_once_beside_custody(
    claims: SQLiteSellerDispatchClaims,
) -> None:
    assert await claims.claim(_REF) is True
    assert await claims.claim(_REF) is False
    assert await claims.claim("cd" * 32) is True


async def test_a_restored_database_s_contacts_are_redacted_and_its_preview_writes_nothing(
    custody_store: CustodyIntroductionStore, database: Path
) -> None:
    await custody_store.reveal(_record())
    await custody_store.reveal(_record(obligation_ref="cd" * 32))
    await custody_store.redact("cd" * 32)

    assert redact_restored_introductions(database, preview=True) == RestoreRedaction(
        introductions=1, held_contacts=0
    )
    assert (await custody_store.read(_REF, agreement_ref="neg-1")) == _record()
    assert redact_restored_introductions(database) == RestoreRedaction(
        introductions=1, held_contacts=0
    )
    tombstone = await custody_store.read(_REF, agreement_ref="neg-1")
    assert tombstone is not None and tombstone.payloads_deleted_at is not None
    assert redact_restored_introductions(database) == RestoreRedaction(
        introductions=0, held_contacts=0
    )
