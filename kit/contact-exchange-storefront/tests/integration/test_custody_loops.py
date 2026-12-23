"""Custody opened from a storefront's keyset setting, and its workers as lifecycle loops.

Library integration over a real SQLite database built as a storefront chain
builds it, with the process time source injected and custody's keysets built
with Tink's own keyset builder, rotated as an operator rotates one with Tinkey.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from injected_time import InjectedTime
from market_contact_exchange_storefront import (
    KEYSET_SETTING,
    ContactExchangeComposition,
    CustodyIntroductionStore,
    IntroductionRecord,
    SQLiteSellerDispatchClaims,
    check_custody_keys,
    open_custody_store,
    rekey_cycle,
    rekey_preview,
    retention_cycle,
    retention_drain,
    retention_preview,
)
from market_introduction_custody import KeysetConfigurationError, MissingKeysError
from sqlalchemy.exc import OperationalError
from tink import aead, json_proto_keyset_format, secret_key_access
from tink.testing import keyset_builder

from .accepted_deal import Runtime, contact_config

_DAY = 86400


class Rotation:
    """One keyset an operator rotates: its text before and after a new primary."""

    def __init__(self) -> None:
        self._builder = keyset_builder.new_keyset_builder()
        self.old_key = self._builder.add_new_key(aead.aead_key_templates.AES256_GCM)
        self._builder.set_primary_key(self.old_key)
        self.before = self._text()
        self.new_key = self._builder.add_new_key(aead.aead_key_templates.AES256_GCM)
        self._builder.set_primary_key(self.new_key)
        self.after = self._text()

    def _text(self) -> str:
        return json_proto_keyset_format.serialize(
            self._builder.keyset_handle(), secret_key_access.TOKEN
        )


def _record(ref: str) -> IntroductionRecord:
    return IntroductionRecord(
        obligation_ref=ref,
        agreement_ref=f"neg-{ref[:4]}",
        buyer_contact={"email": "buyer@example.com"},
        seller_contact={"telegram": "@capacity_broker"},
        introduction_package={"channel": "telegram"},
    )


def _composition(
    store: CustodyIntroductionStore | None, database: Path, **config: Any
) -> ContactExchangeComposition:
    async def unused(*_: Any, **__: Any) -> Mapping[str, Any] | None:
        return None

    section = contact_config(**config)
    return ContactExchangeComposition(
        config=(lambda: section) if store is not None else (lambda: None),
        custody=store,
        claims=SQLiteSellerDispatchClaims(database),
        load_thread=unused,
        load_obligation=unused,
        load_origin=unused,  # type: ignore[arg-type]
        settlement_runtime=Runtime(),
        known_origins=("dc-west", "dc-east"),
    )


@pytest.mark.parametrize("text", [None, "", "{not json"])
def test_an_absent_or_malformed_keyset_is_refused_naming_the_setting(
    database: Path, text: str | None
) -> None:
    with pytest.raises(KeysetConfigurationError) as refused:
        open_custody_store(database, text)
    assert KEYSET_SETTING in str(refused.value)
    if text:
        assert text not in str(refused.value)


async def test_a_keyset_lacking_a_stored_contact_s_key_is_refused_naming_it(
    database: Path,
) -> None:
    rotation = Rotation()
    store = open_custody_store(database, rotation.before)
    await store.reveal(_record("aa" * 32))
    store.dispose()
    with pytest.raises(MissingKeysError) as refused:
        open_custody_store(database, Rotation().before)
    assert str(rotation.old_key) in str(refused.value)


def _state(directory: Path) -> dict[str, tuple[int, int, bytes | None]]:
    return {
        str(path): (
            path.stat().st_mode,
            path.stat().st_mtime_ns,
            path.read_bytes() if path.is_file() else None,
        )
        for path in [directory, *sorted(directory.rglob("*"))]
    }


async def test_the_keys_are_checked_without_changing_the_database(database: Path) -> None:
    rotation = Rotation()
    store = open_custody_store(database, rotation.before)
    await store.reveal(_record("aa" * 32))
    store.dispose()
    before = _state(database.parent)

    check_custody_keys(database, rotation.after)
    with pytest.raises(MissingKeysError) as refused:
        check_custody_keys(database, Rotation().before)
    with pytest.raises(KeysetConfigurationError):
        check_custody_keys(database, None)

    assert str(rotation.old_key) in str(refused.value)
    assert _state(database.parent) == before


def test_checking_the_keys_of_no_database_creates_none(tmp_path: Path) -> None:
    missing = tmp_path / "absent.db"
    with pytest.raises(OperationalError):
        check_custody_keys(missing, Rotation().before)
    assert not missing.exists()


async def test_a_keyset_retaining_the_stored_key_opens_and_reads(database: Path) -> None:
    rotation = Rotation()
    store = open_custody_store(database, rotation.before)
    await store.reveal(_record("aa" * 32))
    store.dispose()
    reopened = open_custody_store(database, rotation.after)
    assert await reopened.read("aa" * 32, agreement_ref="neg-aaaa") == _record("aa" * 32)
    reopened.dispose()


async def test_the_retention_loop_previews_then_deletes_what_fell_due(
    custody_store: CustodyIntroductionStore, database: Path, clock: InjectedTime
) -> None:
    composition = _composition(custody_store, database, retention_seconds=_DAY)
    await custody_store.reveal(_record("aa" * 32))
    clock.set(clock.now() + _DAY)
    await custody_store.reveal(_record("bb" * 32))

    preview = await retention_preview(composition.retention_sweep())
    assert preview == {
        "loop": "introduction_retention",
        "dry_run": True,
        "eligible": ["aa" * 32],
        "eligible_count": 1,
        "window_seconds": _DAY,
        "oldest_overdue_seconds": 0,
    }
    assert await retention_cycle(composition.retention_sweep()) == {
        "loop": "introduction_retention",
        "deleted": 1,
        "window_seconds": _DAY,
        "oldest_overdue_seconds": None,
    }
    assert (await custody_store.read("aa" * 32, agreement_ref="x")).payloads_deleted_at  # type: ignore[union-attr]
    assert (await custody_store.read("bb" * 32, agreement_ref="x")).payloads_deleted_at is None  # type: ignore[union-attr]


async def test_the_startup_drain_deletes_everything_overdue_and_reports_how_late(
    custody_store: CustodyIntroductionStore, database: Path, clock: InjectedTime
) -> None:
    composition = _composition(custody_store, database, retention_seconds=_DAY)
    for ref in ("aa" * 32, "bb" * 32):
        await custody_store.reveal(_record(ref))
    clock.set(clock.now() + 3 * _DAY)
    await custody_store.reveal(_record("cc" * 32))
    sweep = composition.retention_sweep()
    assert sweep is not None

    assert await retention_drain(sweep) == {"redacted": 2, "oldest_overdue_seconds": 2 * _DAY}
    assert (await custody_store.read("cc" * 32, agreement_ref="x")).payloads_deleted_at is None  # type: ignore[union-attr]


async def test_a_rotation_s_rekey_steps_bring_the_old_key_s_count_to_zero(
    database: Path, clock: InjectedTime
) -> None:
    rotation = Rotation()
    before = open_custody_store(database, rotation.before)
    for ref in ("aa" * 32, "bb" * 32):
        await before.reveal(_record(ref))
    before.dispose()
    after = open_custody_store(database, rotation.after)
    composition = _composition(after, database)

    preview = await rekey_preview(composition.rekey())
    assert preview["introductions"] == ["aa" * 32, "bb" * 32]
    assert preview["primary_key_id"] == rotation.new_key
    assert preview["keys"] == [
        {"key_id": rotation.old_key, "introduction_contacts": 4, "held_contacts": 0}
    ]
    stepped = await rekey_cycle(composition.rekey())
    assert stepped == {
        "loop": "introduction_rekey",
        "reencrypted": 2,
        "held_reencrypted": 0,
        "primary_key_id": rotation.new_key,
        "keys": [{"key_id": rotation.new_key, "introduction_contacts": 4, "held_contacts": 0}],
    }
    assert await after.read("aa" * 32, agreement_ref="neg-aaaa") == _record("aa" * 32)
    after.dispose()


async def test_a_loop_with_no_worker_answers_disabled(database: Path) -> None:
    composition = _composition(None, database)
    assert await retention_cycle(composition.retention_sweep()) == {
        "loop": "introduction_retention",
        "enabled": False,
    }
    assert await retention_preview(None) == {"loop": "introduction_retention", "enabled": False}
    assert await rekey_cycle(composition.rekey()) == {"loop": "introduction_rekey", "enabled": False}
    assert await rekey_preview(None) == {"loop": "introduction_rekey", "enabled": False}


async def test_custody_status_reads_the_overdue_age_and_each_key_s_holdings_live(
    database: Path, clock: InjectedTime
) -> None:
    """The status a storefront's administrator status carries is read when
    asked: it moves as an introduction falls overdue and as a rekey step moves
    a key's holdings, with no cycle run in between for the first."""
    rotation = Rotation()
    before = open_custody_store(database, rotation.before)
    await before.reveal(_record("aa" * 32))
    before.dispose()
    after = open_custody_store(database, rotation.after)
    composition = _composition(after, database, retention_seconds=_DAY)

    assert await composition.custody_status() == {
        "retention": {"window_seconds": _DAY, "oldest_overdue_seconds": None},
        "rekey": {
            "primary_key_id": rotation.new_key,
            "keys": [{"key_id": rotation.old_key, "introduction_contacts": 2, "held_contacts": 0}],
        },
    }
    clock.set(clock.now() + _DAY + 60)
    await rekey_cycle(composition.rekey())

    assert await composition.custody_status() == {
        "retention": {"window_seconds": _DAY, "oldest_overdue_seconds": 60},
        "rekey": {
            "primary_key_id": rotation.new_key,
            "keys": [{"key_id": rotation.new_key, "introduction_contacts": 2, "held_contacts": 0}],
        },
    }
    after.dispose()


async def test_custody_status_is_none_while_contact_exchange_is_not_composed(
    database: Path,
) -> None:
    assert await _composition(None, database).custody_status() is None
