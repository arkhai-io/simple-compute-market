"""Explicit, comment-preserving migration of legacy settlement configuration.

Also the guarded file operations configuration writers share: the atomic
replacement of an unchanged file with an exact backup, and the removal of a
file only while it holds the bytes written to it.
"""

from __future__ import annotations

import copy
import hashlib
import os
import re
import stat
import tempfile
from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import tomlkit
import tomllib
from market_settlement_runtime import (
    SETTLEMENT_CONFIG_SCHEMA_VERSION,
    SettlementRole,
)
from tomlkit.items import Table

ConfigValidator = Callable[[Mapping[str, Any], SettlementRole], None]

ALKAHEST_MECHANISM = "alkahest.v1"

#: A role's installed mechanisms, mechanism identifier to `[Settlement]` key,
#: taken from the registrations its runtime composes. The migration has no
#: mechanism list of its own, so it cannot drift from what a role installs.
InstalledMechanisms = Mapping[str, str]

#: Removed mechanisms, refused with a removal diagnostic rather than as unknown.
RETIRED_MECHANISMS: Mapping[str, str] = {"fiat.stripe.v1": "stripe"}
_RETIRED_ALIASES = {"stripe": "fiat.stripe.v1", "fiat": "fiat.stripe.v1"}
STRIPE_REMOVAL_MESSAGE = (
    "Stripe settlement (`fiat.stripe.v1`, `[Settlement.stripe]`) was removed; "
    "remove these settings. They are not mapped to Arkhai payments."
)

BUYER_MIGRATION_COMMAND = "market config migrate --scope settlement --write --backup"
STOREFRONT_MIGRATION_COMMAND = (
    "market-storefront config migrate --scope settlement --write --backup"
)

_LEGACY_HOSTED_TABLES = (
    ("HostedSettlement",),
    ("hosted_settlement",),
    ("settlement", "hosted"),
)
_LEGACY_ALKAHEST_FIELDS: dict[str, tuple[str, Callable[[Any], Any] | None]] = {
    "oracle_gated_listings": ("oracle_gated", None),
    "trusted_oracle_address": (
        "trusted_oracle_addresses",
        lambda value: _address_list(value),
    ),
    "interruptible_listings": ("interruptible", None),
    "interruptible_oracle_address": (
        "interruptible_oracle_addresses",
        lambda value: _address_list(value),
    ),
}
#: The retired address-book keys, and the table that replaced both.
_CHAIN_BOOK_KEY = "alkahest_address_config_path"
_SECTION_BOOK_KEY = "address_config_path"
_ADDRESS_BOOKS = ("Settlement", "alkahest", "address_books")


def _book_text(item: Any) -> str:
    return str(_plain(item) or "").strip()


_ALKAHEST_FIELDS = frozenset(
    {
        "address_books",
        "probe_interval_seconds",
        "rpc_timeout_seconds",
        "enabled",
        "release_models",
        "interruptible_oracle_addresses",
        "trusted_oracle_addresses",
    }
)


class SettlementMigrationError(RuntimeError):
    """A safe-to-display migration failure that never embeds configuration values."""


class SettlementMigrationConflict(SettlementMigrationError):
    """Raised when legacy and canonical configuration disagree."""

    def __init__(self, source: str, destination: str) -> None:
        self.source = source
        self.destination = destination
        super().__init__(f"conflicting settlement paths: {source} and {destination}")


class SettlementMigrationValidationError(SettlementMigrationError):
    """Raised when the complete candidate document is invalid."""


class StaleConfigurationError(SettlementMigrationError):
    """A file changed between its read and its atomic replacement."""


@dataclass(frozen=True, slots=True)
class MigrationAction:
    """One redacted migration operation; values are deliberately not represented."""

    kind: Literal["move", "remove", "set"]
    source: str
    destination: str | None = None


@dataclass(frozen=True, slots=True)
class EnvironmentRename:
    """One public environment-name cutover, without its value."""

    source: str
    destination: str


@dataclass(frozen=True, slots=True)
class SettlementMigrationResult:
    """Sanitized result of checking or writing one configuration file."""

    path: Path
    changed: bool
    written: bool
    actions: tuple[MigrationAction, ...]
    backup_path: Path | None = None
    environment_renames: tuple[EnvironmentRename, ...] = ()
    #: What the migrated file changes beyond its moves, naming paths only.
    notices: tuple[str, ...] = ()


def _address_list(value: Any) -> list[str]:
    raw = _plain(value)
    if not isinstance(raw, str):
        raise SettlementMigrationValidationError(
            "legacy oracle address must be a string (value redacted)"
        )
    return [raw] if raw else []


def _plain(value: Any) -> Any:
    unwrap = getattr(value, "unwrap", None)
    return unwrap() if callable(unwrap) else value


def _copy_trivia(source: Any, destination: Any) -> None:
    source_trivia = getattr(source, "trivia", None)
    destination_trivia = getattr(destination, "trivia", None)
    if source_trivia is None or destination_trivia is None:
        return
    for name in ("indent", "comment_ws", "comment", "trail"):
        setattr(destination_trivia, name, getattr(source_trivia, name))


def _path_text(parts: tuple[str, ...]) -> str:
    return ".".join(parts)


def _lookup(container: Mapping[str, Any], parts: tuple[str, ...]) -> Any | None:
    current: Any = container
    for index, part in enumerate(parts):
        if not isinstance(current, Mapping) or part not in current:
            return None
        item = getattr(current, "item", None)
        if index == len(parts) - 1 and callable(item):
            return item(part)
        current = current[part]
    return current


def _ensure_table(
    document: MutableMapping[str, Any], parts: tuple[str, ...]
) -> MutableMapping[str, Any]:
    current = document
    walked: list[str] = []
    for part in parts:
        walked.append(part)
        existing = current.get(part)
        if existing is None:
            existing = tomlkit.table()
            current[part] = existing
        if not isinstance(existing, MutableMapping):
            raise SettlementMigrationValidationError(
                f"configuration path {_path_text(tuple(walked))} must be a table"
            )
        current = existing
    return current


def _delete_path(document: MutableMapping[str, Any], parts: tuple[str, ...]) -> None:
    parents: list[tuple[MutableMapping[str, Any], str]] = []
    current = document
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, MutableMapping):
            return
        parents.append((current, part))
        current = child
    current.pop(parts[-1], None)
    for parent, key in reversed(parents):
        child = parent.get(key)
        if isinstance(child, Mapping) and not child:
            parent.pop(key, None)
        else:
            break


def _iter_table_leaves(
    table: Mapping[str, Any], prefix: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], Any]]:
    leaves: list[tuple[tuple[str, ...], Any]] = []
    for key, value in table.items():
        path = (*prefix, str(key))
        if isinstance(value, Table):
            leaves.extend(_iter_table_leaves(value, path))
        else:
            leaves.append((path, value))
    return leaves


def _normalized_mechanism(value: Any) -> str:
    if not isinstance(value, str):
        raise SettlementMigrationValidationError(
            "legacy settlement priority entries must be strings (values redacted)"
        )
    aliases = {
        "alkahest": ALKAHEST_MECHANISM,
    }
    return aliases.get(value, value)


def _normalized_priority(value: Any, installed: InstalledMechanisms) -> list[str]:
    raw = _plain(value)
    entries = raw.split(",") if isinstance(raw, str) else raw
    if not isinstance(entries, (list, tuple)):
        raise SettlementMigrationValidationError(
            "legacy settlement priority must be a list (values redacted)"
        )
    priority = [
        _normalized_mechanism(entry.strip() if isinstance(entry, str) else entry)
        for entry in entries
    ]
    if any(
        mechanism in RETIRED_MECHANISMS or mechanism in _RETIRED_ALIASES
        for mechanism in priority
    ):
        raise SettlementMigrationValidationError(STRIPE_REMOVAL_MESSAGE)
    if any(mechanism not in installed for mechanism in priority):
        raise SettlementMigrationValidationError(
            "legacy settlement priority contains an unknown mechanism (value redacted)"
        )
    if len(set(priority)) != len(priority):
        raise SettlementMigrationValidationError(
            "legacy settlement priority contains a duplicate mechanism (value redacted)"
        )
    return priority


def _same_value(left: Any, right: Any) -> bool:
    return _plain(left) == _plain(right)


class _Planner:
    def __init__(
        self,
        document: MutableMapping[str, Any],
        role: SettlementRole,
        installed: InstalledMechanisms,
    ) -> None:
        self.document = document
        self.role = role
        self.installed = installed
        self.actions: list[MigrationAction] = []
        self.notices: list[str] = []
        self.alkahest_seen = False
        self.legacy_priority: list[str] | None = None
        self.legacy_priority_item: Any | None = None
        self.enablement_sources: dict[str, str] = {}

    def move(
        self,
        source: tuple[str, ...],
        destination: tuple[str, ...],
        *,
        value: Any | None = None,
    ) -> None:
        source_item = _lookup(self.document, source)
        if source_item is None:
            return
        moved_item = copy.deepcopy(
            source_item if value is None else tomlkit.item(value)
        )
        if value is not None:
            _copy_trivia(source_item, moved_item)
        destination_item = _lookup(self.document, destination)
        if destination_item is not None and not _same_value(
            destination_item, moved_item
        ):
            raise SettlementMigrationConflict(
                _path_text(source), _path_text(destination)
            )
        if destination_item is None:
            parent = _ensure_table(self.document, destination[:-1])
            parent[destination[-1]] = moved_item
        _delete_path(self.document, source)
        self.actions.append(
            MigrationAction("move", _path_text(source), _path_text(destination))
        )

    def remove(self, source: tuple[str, ...]) -> None:
        if _lookup(self.document, source) is None:
            return
        _delete_path(self.document, source)
        self.actions.append(MigrationAction("remove", _path_text(source)))

    def migrate_alkahest_policy(self) -> None:
        for source_name, (
            destination_name,
            transform,
        ) in _LEGACY_ALKAHEST_FIELDS.items():
            source = (source_name,)
            item = _lookup(self.document, source)
            if item is None:
                continue
            self.alkahest_seen = True
            self.enablement_sources.setdefault("alkahest", _path_text(source))
            moved_value = transform(item) if transform is not None else None
            self.move(
                source,
                ("Settlement", "alkahest", destination_name),
                value=moved_value,
            )

    def migrate_release_models(self) -> None:
        section_path = ("Settlement", "alkahest")
        section = _lookup(self.document, section_path)
        if not isinstance(section, Mapping):
            return
        flags = ("oracle_gated", "interruptible")
        present = [name for name in flags if name in section]
        for name in present:
            if type(_plain(section[name])) is not bool:
                raise SettlementMigrationValidationError(
                    f"Settlement.alkahest.{name} must be a boolean (value redacted)"
                )
        enabled = [name for name in present if _plain(section[name]) is True]
        if len(enabled) > 1:
            raise SettlementMigrationConflict(
                "Settlement.alkahest.oracle_gated", "Settlement.alkahest.interruptible"
            )
        destination = (*section_path, "release_models")
        models = enabled or ["recipient"]
        if present:
            source = enabled[0] if enabled else present[0]
            self.move((*section_path, source), destination, value=models)
            for name in present:
                self.remove((*section_path, name))
        elif "release_models" not in section:
            _ensure_table(self.document, section_path)["release_models"] = models
            self.actions.append(MigrationAction("set", _path_text(destination)))

    def migrate_address_books(self) -> None:
        """Move each retired address-book key into ``Settlement.alkahest.address_books``.

        A chain's own key names that chain's book. The section key named one
        book for every chain, so it moves to the one configured chain, or to
        the chains whose own keys name that same book; where neither says which
        chains it served, the operator must, and migration refuses. A chain
        named two different books is refused too. An empty key names nothing
        and is removed.

        A seller serviced every chain's claims against the section key's book,
        and read the chain's own key for publication, verification, and
        refunds. On a configured chain the section key does not move to, its
        claims change to that chain's book in the table, or to the SDK's
        built-in addresses where it has none; migration names each such chain,
        so the change is seen before it is written. No buyer read the section
        key, so a buyer's migration names none.
        """
        configured: list[str] = []
        chain_books: dict[str, tuple[tuple[str, ...], Any]] = {}
        empty: list[tuple[str, ...]] = []
        for chains_name in ("Chains", "chains"):
            chains = self.document.get(chains_name)
            if not isinstance(chains, Mapping):
                continue
            for chain_name, chain in chains.items():
                if not isinstance(chain, Mapping):
                    continue
                name = str(chain_name)
                if name not in configured:
                    configured.append(name)
                if _CHAIN_BOOK_KEY not in chain:
                    continue
                source = (chains_name, name, _CHAIN_BOOK_KEY)
                item = chain[_CHAIN_BOOK_KEY]
                if not _book_text(item):
                    empty.append(source)
                    continue
                if name in chain_books and _book_text(chain_books[name][1]) != _book_text(item):
                    raise SettlementMigrationConflict(
                        _path_text(chain_books[name][0]), _path_text(source)
                    )
                chain_books.setdefault(name, (source, item))

        moves: list[tuple[tuple[str, ...], str, Any]] = [
            (source, name, item) for name, (source, item) in chain_books.items()
        ]
        section_source = ("Settlement", "alkahest", _SECTION_BOOK_KEY)
        section_item = _lookup(self.document, section_source)
        if section_item is not None and not _book_text(section_item):
            empty.append(section_source)
        elif section_item is not None:
            book = _book_text(section_item)
            if len(configured) == 1:
                served = configured
            else:
                served = [
                    name
                    for name, (_source, item) in chain_books.items()
                    if _book_text(item) == book
                ]
            if not served:
                raise SettlementMigrationError(
                    f"cannot tell which chains {_path_text(section_source)} served; "
                    f"name each chain's book under {_path_text(_ADDRESS_BOOKS)}"
                )
            moves.extend((section_source, name, section_item) for name in served)
            unreached = [name for name in configured if name not in served]
        else:
            unreached = []

        books = _lookup(self.document, _ADDRESS_BOOKS)
        planned: dict[str, tuple[tuple[str, ...], Any]] = {}
        for source, name, item in moves:
            current = books.get(name) if isinstance(books, Mapping) else None
            if current is not None and _book_text(current) != _book_text(item):
                raise SettlementMigrationConflict(
                    _path_text(source), _path_text((*_ADDRESS_BOOKS, name))
                )
            if name in planned and _book_text(planned[name][1]) != _book_text(item):
                raise SettlementMigrationConflict(
                    _path_text(planned[name][0]), _path_text(source)
                )
            planned.setdefault(name, (source, item))

        if self.role == "seller":
            for name in unreached:
                has_book = name in planned or (
                    isinstance(books, Mapping) and books.get(name) is not None
                )
                now = (
                    _path_text((*_ADDRESS_BOOKS, name))
                    if has_book
                    else "the SDK's built-in addresses"
                )
                self.notices.append(
                    f"{_path_text(section_source)} no longer applies to chain "
                    f"{name}: its claims are serviced against {now}"
                )

        if planned:
            table = _ensure_table(self.document, _ADDRESS_BOOKS)
            for name, (_source, item) in planned.items():
                if name not in table:
                    # Trimmed, as the table requires, keeping a comment the
                    # retired key carried.
                    moved = tomlkit.item(_book_text(item))
                    _copy_trivia(item, moved)
                    table[name] = moved
        for source, name, _item in moves:
            if _lookup(self.document, source) is not None:
                _delete_path(self.document, source)
            self.actions.append(
                MigrationAction(
                    "move", _path_text(source), _path_text((*_ADDRESS_BOOKS, name))
                )
            )
        for source in empty:
            self.remove(source)

    def migrate_priority(self) -> None:
        source = ("settlement", "mechanism_priority")
        legacy_item = _lookup(self.document, source)
        if legacy_item is not None:
            self.legacy_priority = _normalized_priority(legacy_item, self.installed)
            self.legacy_priority_item = copy.deepcopy(legacy_item)
            for mechanism in self.legacy_priority:
                key = "alkahest"
                self.enablement_sources[key] = _path_text(source)
            _delete_path(self.document, source)
            self.actions.append(
                MigrationAction("move", _path_text(source), "Settlement.priority")
            )

        destination = ("Settlement", "priority")
        current_item = _lookup(self.document, destination)
        current = (
            _normalized_priority(current_item, self.installed)
            if current_item is not None
            else None
        )
        derived = list(self.legacy_priority or current or [])
        if self.alkahest_seen and ALKAHEST_MECHANISM not in derived:
            derived.append(ALKAHEST_MECHANISM)

        if (
            self.legacy_priority is not None
            and current is not None
            and current != derived
        ):
            raise SettlementMigrationConflict(
                "settlement.mechanism_priority", "Settlement.priority"
            )
        if derived and current is None:
            parent = _ensure_table(self.document, ("Settlement",))
            if (
                self.legacy_priority_item is not None
                and _plain(self.legacy_priority_item) == derived
            ):
                parent["priority"] = self.legacy_priority_item
            else:
                priority = tomlkit.array()
                priority.extend(derived)
                parent["priority"] = priority
        elif current is not None and current != derived:
            conflict_source = next(
                iter(self.enablement_sources.values()),
                "settlement.mechanism_priority",
            )
            raise SettlementMigrationConflict(conflict_source, "Settlement.priority")

        if self.actions and derived:
            self._set_enabled("alkahest", ALKAHEST_MECHANISM in derived)

    def _set_enabled(self, key: str, enabled: bool) -> None:
        section = _lookup(self.document, ("Settlement", key))
        if section is None and not enabled:
            return
        parent = _ensure_table(self.document, ("Settlement", key))
        current = parent.get("enabled")
        if current is not None and _plain(current) is not enabled:
            raise SettlementMigrationConflict(
                self.enablement_sources.get(key, f"Settlement.{key}.enabled"),
                f"Settlement.{key}.enabled",
            )
        if current is None:
            parent["enabled"] = enabled

    def run(self) -> tuple[MigrationAction, ...]:
        if any(
            _lookup(self.document, path) is not None for path in _LEGACY_HOSTED_TABLES
        ):
            raise SettlementMigrationError(
                "hosted settlement configuration is not supported"
            )
        self.migrate_alkahest_policy()
        self.migrate_address_books()
        self.migrate_priority()
        self.migrate_release_models()
        return tuple(self.actions)


def is_legacy_settlement_path(path: str) -> bool:
    """Return whether a dotted config-edit path belongs to the retired hierarchy."""

    normalized = path.strip().lower()
    if normalized in {
        "hostedsettlement",
        "hosted_settlement",
        "oracle_gated_listings",
        "trusted_oracle_address",
        "interruptible_listings",
        "interruptible_oracle_address",
        "settlement.hosted",
        "settlement.mechanism_priority",
        f"settlement.alkahest.{_SECTION_BOOK_KEY}",
        "settlement.alkahest.oracle_gated",
        "settlement.alkahest.interruptible",
    }:
        return True
    if normalized.startswith(
        ("hostedsettlement.", "hosted_settlement.", "settlement.hosted.")
    ):
        return True
    parts = normalized.split(".")
    return (
        len(parts) >= 3
        and parts[0] == "chains"
        and parts[-1] == _CHAIN_BOOK_KEY
    )


def reject_legacy_settlement_path(path: str, *, command: str) -> None:
    """Reject editing a retired key with the exact role migration command."""

    if is_legacy_settlement_path(path):
        raise SettlementMigrationError(
            f"legacy settlement path {path!r} is not supported; run `{command}`"
        )


def environment_renames(
    environ: Mapping[str, str], *, role: SettlementRole
) -> tuple[EnvironmentRename, ...]:
    """Project supported marketplace environment aliases without reading values."""

    renames: list[EnvironmentRename] = []
    if role == "seller":
        exact = {
            "STOREFRONT_ORACLE_GATED_LISTINGS": (
                "STOREFRONT_SETTLEMENT__ALKAHEST__RELEASE_MODELS"
            ),
            "STOREFRONT_TRUSTED_ORACLE_ADDRESS": (
                "STOREFRONT_SETTLEMENT__ALKAHEST__TRUSTED_ORACLE_ADDRESSES"
            ),
            "STOREFRONT_INTERRUPTIBLE_LISTINGS": (
                "STOREFRONT_SETTLEMENT__ALKAHEST__RELEASE_MODELS"
            ),
            "STOREFRONT_INTERRUPTIBLE_ORACLE_ADDRESS": (
                "STOREFRONT_SETTLEMENT__ALKAHEST__INTERRUPTIBLE_ORACLE_ADDRESSES"
            ),
        }
        for name in environ:
            destination = exact.get(name)
            if destination is not None:
                renames.append(EnvironmentRename(name, destination))
    else:
        old = "MARKET_SETTLEMENT__MECHANISM_PRIORITY"
        if old in environ:
            renames.append(EnvironmentRename(old, "MARKET_SETTLEMENT__PRIORITY"))
    return tuple(sorted(renames, key=lambda item: item.source))


def _validate_candidate(
    text: str,
    *,
    role: SettlementRole,
    validator: ConfigValidator | None,
    installed: InstalledMechanisms,
) -> Mapping[str, Any]:
    try:
        parsed = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, UnicodeError) as exc:
        raise SettlementMigrationValidationError(
            "migrated configuration is not valid TOML (values redacted)"
        ) from exc

    settlement = parsed.get("Settlement")
    if settlement is not None:
        if not isinstance(settlement, dict):
            raise SettlementMigrationValidationError("Settlement must be a table")
        if any(key in settlement for key in RETIRED_MECHANISMS.values()):
            raise SettlementMigrationValidationError(STRIPE_REMOVAL_MESSAGE)
        unknown_sections = set(settlement) - {
            "schema_version",
            "priority",
            *installed.values(),
        }
        if unknown_sections:
            raise SettlementMigrationValidationError(
                "Settlement contains an unknown key (value redacted)"
            )
        schema_version = settlement.get(
            "schema_version", SETTLEMENT_CONFIG_SCHEMA_VERSION
        )
        if (
            type(schema_version) is not int
            or schema_version != SETTLEMENT_CONFIG_SCHEMA_VERSION
        ):
            raise SettlementMigrationValidationError(
                "Settlement.schema_version must match the installed schema"
            )
        priority = settlement.get("priority", [])
        normalized = _normalized_priority(priority, installed)
        if normalized != priority:
            raise SettlementMigrationValidationError(
                "Settlement.priority must use canonical mechanism identifiers"
            )
        # The migration maps legacy Alkahest keys, so it owns their field set;
        # every other installed section is left to the caller's typed validator.
        for key in ("alkahest",):
            section = settlement.get(key)
            if section is not None and not isinstance(section, dict):
                raise SettlementMigrationValidationError(
                    f"Settlement.{key} must be a table"
                )
            if isinstance(section, dict):
                allowed = _ALKAHEST_FIELDS
                if set(section) - allowed:
                    raise SettlementMigrationValidationError(
                        f"Settlement.{key} contains an unknown key (value redacted)"
                    )
            if (
                isinstance(section, dict)
                and "enabled" in section
                and not isinstance(section["enabled"], bool)
            ):
                raise SettlementMigrationValidationError(
                    f"Settlement.{key}.enabled must be a boolean"
                )

    _reject_remaining_legacy(parsed)
    if validator is not None:
        try:
            validator(parsed, role)
        except SettlementMigrationError:
            raise
        except Exception as exc:
            raise SettlementMigrationValidationError(
                "migrated configuration failed typed validation (values redacted)"
            ) from exc
    return parsed


def _plain_leaves(
    table: Mapping[str, Any], prefix: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], Any]]:
    leaves: list[tuple[tuple[str, ...], Any]] = []
    for key, value in table.items():
        path = (*prefix, str(key))
        if isinstance(value, Mapping):
            leaves.extend(_plain_leaves(value, path))
        else:
            leaves.append((path, value))
    return leaves


def _reject_remaining_legacy(parsed: Mapping[str, Any]) -> None:
    for path in _LEGACY_HOSTED_TABLES:
        if _lookup(parsed, path) is not None:
            raise SettlementMigrationValidationError(
                f"legacy settlement path {_path_text(path)} remains"
            )
    for name in _LEGACY_ALKAHEST_FIELDS:
        if name in parsed:
            raise SettlementMigrationValidationError(
                f"legacy settlement path {name} remains"
            )
    if "settlement" in parsed:
        raise SettlementMigrationValidationError(
            "legacy settlement path settlement remains"
        )
    for chains_name in ("Chains", "chains"):
        chains = parsed.get(chains_name)
        if not isinstance(chains, Mapping):
            continue
        for chain_name, chain in chains.items():
            if isinstance(chain, Mapping) and _CHAIN_BOOK_KEY in chain:
                raise SettlementMigrationValidationError(
                    "legacy settlement path "
                    f"{chains_name}.{chain_name}.{_CHAIN_BOOK_KEY} remains"
                )
    section_key = ("Settlement", "alkahest", _SECTION_BOOK_KEY)
    if _lookup(parsed, section_key) is not None:
        raise SettlementMigrationValidationError(
            f"legacy settlement path {_path_text(section_key)} remains"
        )


def _write_all(fd: int, content: bytes) -> None:
    view = memoryview(content)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("short configuration write")
        view = view[written:]


def _fsync_directory(directory: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(directory, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_temp(directory: Path, name: str, content: bytes, mode: int) -> Path:
    fd, raw_path = tempfile.mkstemp(prefix=f".{name}.", suffix=".tmp", dir=directory)
    path = Path(raw_path)
    try:
        os.fchmod(fd, mode)
        _write_all(fd, content)
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        path.unlink(missing_ok=True)
        raise
    os.close(fd)
    return path


def _create_file(path: Path, content: bytes, mode: int) -> None:
    """Create ``path`` whole, refusing one that exists: its bytes are staged in a
    private file beside it and linked into place, so the path holds all of them
    or does not exist, whenever the process stops."""
    staged = _write_temp(path.parent, path.name, content, mode)
    try:
        os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _source_is_unchanged(
    path: Path, original: bytes, original_stat: os.stat_result
) -> bool:
    current = path.lstat()
    signature = (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns)
    expected = (
        original_stat.st_dev,
        original_stat.st_ino,
        original_stat.st_size,
        original_stat.st_mtime_ns,
    )
    return signature == expected and path.read_bytes() == original


class _BackupBesideFile(Enum):
    """The backup a migration writes: an exact copy at ``<file>.bak``."""

    BESIDE = "beside"


#: ``atomic_write_with_backup``'s default backup, ``<file>.bak`` beside the file.
BACKUP_BESIDE_FILE = _BackupBesideFile.BESIDE


def _private_mode(original_stat: os.stat_result) -> int:
    source_mode = stat.S_IMODE(original_stat.st_mode)
    return source_mode if source_mode & 0o077 == 0 else source_mode & ~0o077


def _refuse_if_changed(path: Path, original: bytes, original_stat: os.stat_result) -> None:
    if not _source_is_unchanged(path, original, original_stat):
        raise StaleConfigurationError(
            "configuration changed while its replacement was being prepared; retry"
        )


def atomic_write_with_backup(
    path: Path,
    *,
    original: bytes,
    candidate: bytes,
    original_stat: os.stat_result,
    backup_path: Path | None | _BackupBesideFile = BACKUP_BESIDE_FILE,
) -> Path | None:
    """Atomically replace one unchanged file, first backing up its exact bytes.

    The backup is created exclusively, so an existing backup refuses the
    replacement, at the file's mode with group and other access removed:
    ``<file>.bak`` by default, ``backup_path`` where the caller names one, and
    none when ``backup_path`` is ``None``. The file is compared with
    ``original`` and ``original_stat`` before the backup and again before the
    replacement, so a change made meanwhile refuses it with
    ``StaleConfigurationError`` and nothing written. Returns the backup's path,
    or ``None`` when none was written.
    """

    mode = _private_mode(original_stat)
    if backup_path is BACKUP_BESIDE_FILE:
        backup: Path | None = path.with_name(f"{path.name}.bak")
    else:
        backup = backup_path
    temporary = _write_temp(path.parent, path.name, candidate, mode)
    backup_created = False
    replaced = False
    try:
        _refuse_if_changed(path, original, original_stat)
        if backup is not None:
            _create_file(backup, original, mode)
            backup_created = True
            _fsync_directory(backup.parent)
            _refuse_if_changed(path, original, original_stat)
        os.replace(temporary, path)
        replaced = True
        _fsync_directory(path.parent)
        return backup
    except BaseException:
        temporary.unlink(missing_ok=True)
        if replaced:
            rollback = _write_temp(path.parent, path.name, original, mode)
            try:
                os.replace(rollback, path)
                _fsync_directory(path.parent)
            finally:
                rollback.unlink(missing_ok=True)
        if backup_created and backup is not None:
            backup.unlink(missing_ok=True)
            _fsync_directory(backup.parent)
        raise


@dataclass(frozen=True, slots=True)
class GuardedRemoval:
    """What a guarded removal did, naming paths and never content.

    ``removed`` is true when the file held the written bytes and is gone.
    Otherwise the file had changed and nothing was deleted: ``kept_at`` is the
    file's path when it is back there, or its private name beside it when a
    new file had taken the path meanwhile.
    """

    removed: bool
    kept_at: Path | None = None


def guarded_remove(
    path: Path,
    *,
    written_sha256: str,
    rename: Callable[[Path, Path], object] = os.rename,
) -> GuardedRemoval:
    """Remove ``path`` only while it holds the bytes whose SHA-256 is given.

    The file is first renamed to a private name in its own directory, so an
    edit either lands in the renamed file, where the comparison finds it, or
    makes a new file at the path, which the removal never touches. A renamed
    file whose bytes differ, that is not a regular file, or that cannot be
    read is linked back to the path, which replaces nothing there; when a new
    file has taken the path, the renamed file stays under its private name. A
    missing file raises ``FileNotFoundError``. ``rename`` makes the move to the
    private name; whatever happens at the path after it is what the removal
    must survive.
    """

    directory = path.parent
    holding = Path(tempfile.mkdtemp(prefix=f".{path.name}.", suffix=".removing", dir=directory))
    held = holding / path.name
    try:
        rename(path, held)
    except BaseException:
        holding.rmdir()
        raise
    try:
        _fsync_directory(directory)
        held_stat = held.lstat()
        unchanged = (
            stat.S_ISREG(held_stat.st_mode)
            and hashlib.sha256(held.read_bytes()).hexdigest() == written_sha256
        )
    except BaseException:
        # An unjudged file is not the writer's to delete: put it back.
        _restore_held(held, path)
        raise
    if unchanged:
        held.unlink()
        holding.rmdir()
        _fsync_directory(directory)
        return GuardedRemoval(removed=True)
    return GuardedRemoval(removed=False, kept_at=_restore_held(held, path))


def _restore_held(held: Path, path: Path) -> Path:
    """Link a held file back to ``path`` without replacing a file there.

    Returns where the file is now: ``path``, or its private name when a new
    file has taken the path.
    """

    try:
        os.link(held, path, follow_symlinks=False)
    except FileExistsError:
        return held
    held.unlink()
    held.parent.rmdir()
    _fsync_directory(path.parent)
    return path


def _holding_directories(path: Path) -> list[Path]:
    """Each holding directory a guarded removal of ``path`` may have left: named
    as the removal names them, a real directory, the caller's, and private."""
    named = re.compile(rf"\.{re.escape(path.name)}\.[A-Za-z0-9_]+\.removing")
    found = []
    for entry in sorted(path.parent.iterdir()):
        if named.fullmatch(entry.name) is None:
            continue
        status = entry.lstat()
        if (
            stat.S_ISDIR(status.st_mode)
            and status.st_uid == os.geteuid()
            and stat.S_IMODE(status.st_mode) & 0o077 == 0
        ):
            found.append(entry)
    return found


def _holds_written(held: Path, written_sha256: str) -> bool:
    """Whether ``held`` is a regular file holding the bytes of that digest."""
    return (
        stat.S_ISREG(held.lstat().st_mode)
        and hashlib.sha256(held.read_bytes()).hexdigest() == written_sha256
    )


def recover_guarded_removal(path: Path, *, written_sha256: str) -> GuardedRemoval | None:
    """Finish a guarded removal of ``path`` that was stopped part way.

    A removal stopped after its rename leaves the file in a private holding
    directory beside the path. It is judged as ``guarded_remove`` judges it: the
    written bytes are deleted; anything else is linked back to the path, which
    replaces nothing there. An empty holding directory is removed. Returns what
    was done with the files found, or ``None`` when no holding directory held
    one. Where the directories cannot be judged safely — one holds something
    other than the removed file, or more than one holds a changed file — nothing
    in them is restored or deleted, and ``kept_at`` names the first such place.
    """

    written: list[Path] = []
    changed: list[Path] = []
    unknown: list[Path] = []
    for holding in _holding_directories(path):
        entries = list(holding.iterdir())
        if not entries:
            holding.rmdir()
        elif [entry.name for entry in entries] != [path.name]:
            unknown.append(holding)
        elif _holds_written(entries[0], written_sha256):
            written.append(entries[0])
        else:
            changed.append(entries[0])
    if unknown or len(changed) > 1:
        return GuardedRemoval(removed=False, kept_at=(unknown or changed)[0])
    for held in written:
        held.unlink()
        held.parent.rmdir()
    _fsync_directory(path.parent)
    if changed:
        return GuardedRemoval(removed=False, kept_at=_restore_held(changed[0], path))
    return GuardedRemoval(removed=True) if written else None


def migrate_settlement_config(
    path: str | os.PathLike[str],
    *,
    role: SettlementRole,
    check: bool = False,
    write: bool = False,
    backup: bool = False,
    installed: InstalledMechanisms,
    validator: ConfigValidator | None = None,
    environ: Mapping[str, str] | None = None,
) -> SettlementMigrationResult:
    """Check or atomically migrate one role TOML document.

    ``installed`` names the role's installed mechanisms, from the same
    registrations its runtime composes. Exactly one of ``check`` and ``write`` is required. Write mode requires an
    explicit backup opt-in. Candidate validation and all conflict checks happen
    before the first filesystem mutation.
    """

    if check == write:
        raise SettlementMigrationError("choose exactly one of check or write")
    if check and backup:
        raise SettlementMigrationError("backup is only valid with write mode")
    if write and not backup:
        raise SettlementMigrationError("write mode requires backup")
    if role not in ("buyer", "seller"):
        raise SettlementMigrationError("role must be buyer or seller")

    config_path = Path(path)
    try:
        source_stat = config_path.lstat()
    except FileNotFoundError as exc:
        raise SettlementMigrationError(
            f"configuration file does not exist: {config_path}"
        ) from exc
    if stat.S_ISLNK(source_stat.st_mode) or not stat.S_ISREG(source_stat.st_mode):
        raise SettlementMigrationError(
            "configuration path must be a regular, non-symlink file"
        )
    original = config_path.read_bytes()
    try:
        text = original.decode("utf-8")
        document = tomlkit.parse(text)
    except (UnicodeError, tomlkit.exceptions.ParseError) as exc:
        raise SettlementMigrationValidationError(
            "configuration is not valid UTF-8 TOML (values redacted)"
        ) from exc

    planned = copy.deepcopy(document)
    planner = _Planner(planned, role, installed)
    actions = planner.run()
    notices = tuple(planner.notices)
    candidate_text = tomlkit.dumps(planned)
    _validate_candidate(
        candidate_text, role=role, validator=validator, installed=installed
    )
    candidate = candidate_text.encode("utf-8")
    changed = bool(actions)
    renames = environment_renames(environ or {}, role=role)

    if check or not changed:
        return SettlementMigrationResult(
            path=config_path,
            changed=changed,
            written=False,
            actions=actions,
            environment_renames=renames,
            notices=notices,
        )
    if validator is None:
        raise SettlementMigrationValidationError(
            "write mode requires a typed settlement candidate validator"
        )

    backup_path = atomic_write_with_backup(
        config_path,
        original=original,
        candidate=candidate,
        original_stat=source_stat,
    )
    return SettlementMigrationResult(
        path=config_path,
        changed=True,
        written=True,
        actions=actions,
        backup_path=backup_path,
        environment_renames=renames,
        notices=notices,
    )


def format_migration_result(result: SettlementMigrationResult) -> tuple[str, ...]:
    """Render a sanitized, deterministic CLI report."""

    lines: list[str] = []
    for action in result.actions:
        if action.kind == "set":
            lines.append(f"set {action.source} (value redacted)")
        elif action.destination is None:
            lines.append(f"remove {action.source} (value redacted)")
        else:
            lines.append(
                f"move {action.source} -> {action.destination} (value redacted)"
            )
    for rename in result.environment_renames:
        lines.append(
            f"rename environment {rename.source} -> {rename.destination} (value redacted)"
        )
    lines.extend(f"note: {notice}" for notice in result.notices)
    if not result.changed:
        lines.append("No settlement configuration migration changes.")
    elif result.written:
        lines.append(f"Migrated {result.path} atomically.")
        if result.backup_path is not None:
            lines.append(f"Backup: {result.backup_path}")
    else:
        lines.append(f"Settlement configuration migration required for {result.path}.")
    return tuple(lines)
