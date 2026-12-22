"""The settings a connection installs, by the paths its ownership mark names them.

A connection installs a registry write key at ``[registry.auth]."<url>"`` for each
registry it was issued one for, and, when it is ``paid``, the Payments key at
``[Settlement.arkhai_payments].api_key`` and the Mediation key as the ``api_key``
of the ``[[DisputeCredential]]`` bound to its authority's ``(interface, origin,
account, record_key)``. Each is named in ``[StorefrontConnection.installed] owns``
by its path, with the SHA-256 of the value installed there.

Section and key names are read in any case, as a storefront's loader reads them.
A registry's URL is matched as a storefront matches it when it looks its write
key up, by ``market_config.registry_url.normalize_registry_url``: a spelling that
differs only in the case of the scheme or host, or in a trailing slash, names the
same setting, and of two spellings the later wins.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import tomlkit
from market_config.registry_url import normalize_registry_url
from tomlkit.items import AoT, Array, InlineTable, Item

from core_storefront.connection_config import ConnectionCase, OwnedSetting

PAYMENTS_KEY_SETTING = "Settlement.arkhai_payments.api_key"
"""The Payments key's path in the ownership mark."""

_REGISTRY_PATH = re.compile(r'registry\.auth\."(?P<url>.+)"')
_DISPUTE_PATH = re.compile(r"DisputeCredential\[(?P<binding>.+)\]\.api_key")

#: The two forms a Payments or Mediation key is stated in: the key itself, or the
#: name of the environment variable holding it.
KEY_FORMS = ("api_key", "api_key_env")

#: The form a registry write key is stated in: the ``[registry.auth]`` entry.
REGISTRY_KEY_FORM = "key"


def sha256_hex(value: str) -> str:
    """The SHA-256 of an installed value, as its ownership mark records it."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def lookup(mapping: Any, name: str) -> Any | None:
    """``mapping``'s entry named ``name`` in any case, ``None`` when it has none
    or is not a mapping."""
    if not isinstance(mapping, Mapping):
        return None
    if name in mapping:
        return mapping[name]
    lowered = name.lower()
    for key, value in mapping.items():
        if str(key).lower() == lowered:
            return value
    return None


def _document_key(container: Mapping[str, Any], name: str) -> str | None:
    """The spelling ``container`` already uses for ``name``, in any case."""
    if name in container:
        return name
    lowered = name.lower()
    for key in container:
        if str(key).lower() == lowered:
            return str(key)
    return None


def document_table(
    container: MutableMapping[str, Any], name: str, *, holds_values: bool = False
) -> MutableMapping[str, Any]:
    """The table ``container`` holds as ``name`` in any case, created when absent:
    as ``[parent.name]`` when it ``holds_values``, otherwise as a table that only
    holds tables, so it gets no header of its own.

    An existing table is written into under its own spelling, so a section the
    seller wrote as ``[settlement.arkhai_payments]`` is not doubled by a second
    ``[Settlement.arkhai_payments]`` the loader would merge into it.
    """
    key = _document_key(container, name)
    if key is None:
        table = tomlkit.table(is_super_table=not holds_values)
        container[name] = table
        return table
    existing = container[key]
    if not isinstance(existing, MutableMapping):
        raise ConnectionSettingError(f"{name} must be a table where the connection installs into it")
    return existing


def set_document_value(container: MutableMapping[str, Any], name: str, value: Any) -> None:
    """Set ``name`` in ``container`` under the spelling it already has, keeping the
    comment that followed the value it replaces."""
    key = _document_key(container, name)
    if key is None:
        container[name] = value
        return
    old = container[key]
    new = tomlkit.item(value)
    old_trivia = getattr(old, "trivia", None)
    if isinstance(old, Item) and old_trivia is not None and isinstance(new, Item):
        new.trivia.comment_ws = old_trivia.comment_ws
        new.trivia.comment = old_trivia.comment
    container[key] = new


class ConnectionSettingError(ValueError):
    """The overlay cannot take a connection's value where it belongs; names the
    setting, never a value."""


@dataclass(frozen=True, slots=True)
class DisputeBinding:
    """The authority a Mediation key is bound to, as a ``[[DisputeCredential]]``
    names it."""

    interface: str
    origin: str
    account: str
    record_key: str

    def fields(self) -> dict[str, str]:
        return {
            "interface": self.interface,
            "origin": self.origin,
            "account": self.account,
            "record_key": self.record_key,
        }

    def matches(self, entry: Any) -> bool:
        """Whether a ``[[DisputeCredential]]`` entry binds this authority."""
        return isinstance(entry, Mapping) and all(
            lookup(entry, name) == value for name, value in self.fields().items()
        )


class ConnectionSetting:
    """One setting a connection installs: its ownership path, the forms another
    layer may state it in, and where the overlay holds its value."""

    forms: ClassVar[tuple[str, ...]] = KEY_FORMS

    @property
    def setting(self) -> str:
        raise NotImplementedError

    def stated(self, settings: Mapping[str, Any]) -> tuple[str, ...]:
        """The forms ``settings`` state this credential in."""
        raise NotImplementedError

    def value(self, settings: Mapping[str, Any]) -> Any | None:
        """The value ``settings`` hold at this setting itself, ``None`` when none."""
        raise NotImplementedError

    def install(self, document: MutableMapping[str, Any], value: str) -> None:
        """Write ``value`` at this setting in a TOML document."""
        raise NotImplementedError

    def spellings(self, settings: Mapping[str, Any]) -> tuple[str, ...]:
        """The names ``settings`` state this setting under, in their order, where
        one setting can be written more than one way; otherwise none."""
        return ()

    def owned_digest(self, owned: Mapping[str, str]) -> str | None:
        """The digest an ownership mark holds for this setting, ``None`` when it
        does not list it."""
        return owned.get(self.setting)

    def effective_value(self, settings: Mapping[str, Any]) -> Any | None:
        """The value resolved ``settings`` give this setting in the form a
        connection installs, ``None`` when they give none or state another form."""
        if self.stated(settings) != (self.forms[0],):
            return None
        return self.value(settings)


@dataclass(frozen=True, slots=True)
class RegistryKeySetting(ConnectionSetting):
    """A registry's write key, ``[registry.auth]."<url>"``."""

    url: str
    forms: ClassVar[tuple[str, ...]] = (REGISTRY_KEY_FORM,)

    @property
    def setting(self) -> str:
        return f'registry.auth."{self.url}"'

    def stated(self, settings: Mapping[str, Any]) -> tuple[str, ...]:
        return (REGISTRY_KEY_FORM,) if self.value(settings) is not None else ()

    @staticmethod
    def _auth(settings: Mapping[str, Any]) -> Mapping[str, Any]:
        auth = lookup(lookup(settings, "registry"), "auth")
        return auth if isinstance(auth, Mapping) else {}

    def names(self, url: str) -> bool:
        """Whether ``url`` is a spelling of this setting's registry."""
        return normalize_registry_url(url) == normalize_registry_url(self.url)

    def spellings(self, settings: Mapping[str, Any]) -> tuple[str, ...]:
        return tuple(str(key) for key in self._auth(settings) if self.names(str(key)))

    def value(self, settings: Mapping[str, Any]) -> Any | None:
        found = self.spellings(settings)
        return self._auth(settings)[found[-1]] if found else None

    def owned_digest(self, owned: Mapping[str, str]) -> str | None:
        exact = owned.get(self.setting)
        if exact is not None:
            return exact
        for path, digest in owned.items():
            match = _REGISTRY_PATH.fullmatch(path)
            if match is not None and self.names(match["url"]):
                return digest
        return None

    def install(self, document: MutableMapping[str, Any], value: str) -> None:
        auth = document_table(document_table(document, "registry"), "auth", holds_values=True)
        found = self.spellings(document)
        if found:
            # Replaced under the spelling already there, so the table never
            # names one registry twice.
            set_document_value(auth, found[-1], value)
        else:
            auth[self.url] = value


@dataclass(frozen=True, slots=True)
class PaymentsKeySetting(ConnectionSetting):
    """The Payments key, ``[Settlement.arkhai_payments].api_key``."""

    @property
    def setting(self) -> str:
        return PAYMENTS_KEY_SETTING

    @staticmethod
    def _section(settings: Mapping[str, Any]) -> Any:
        return lookup(lookup(settings, "Settlement"), "arkhai_payments")

    def stated(self, settings: Mapping[str, Any]) -> tuple[str, ...]:
        section = self._section(settings)
        return tuple(form for form in KEY_FORMS if lookup(section, form) is not None)

    def value(self, settings: Mapping[str, Any]) -> Any | None:
        return lookup(self._section(settings), "api_key")

    def install(self, document: MutableMapping[str, Any], value: str) -> None:
        section = document_table(
            document_table(document, "Settlement"), "arkhai_payments", holds_values=True
        )
        set_document_value(section, "api_key", value)


@dataclass(frozen=True, slots=True)
class DisputeKeySetting(ConnectionSetting):
    """The Mediation key, the ``api_key`` of the ``[[DisputeCredential]]`` bound
    to ``binding``'s authority."""

    binding: DisputeBinding

    @property
    def setting(self) -> str:
        b = self.binding
        return (
            f"DisputeCredential[{b.interface}, {b.origin}, {b.account}, {b.record_key}].api_key"
        )

    def _entries(self, settings: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
        entries = lookup(settings, "DisputeCredential")
        if isinstance(entries, Sequence) and not isinstance(entries, (str, bytes)):
            yield from (entry for entry in entries if self.binding.matches(entry))

    def stated(self, settings: Mapping[str, Any]) -> tuple[str, ...]:
        forms: list[str] = []
        for entry in self._entries(settings):
            forms.extend(
                form for form in KEY_FORMS if lookup(entry, form) is not None and form not in forms
            )
            if not any(lookup(entry, form) is not None for form in KEY_FORMS):
                forms.append("binding")
        return tuple(forms)

    def effective_value(self, settings: Mapping[str, Any]) -> Any | None:
        # Two entries for one authority give no one value.
        if len(tuple(self._entries(settings))) != 1:
            return None
        return ConnectionSetting.effective_value(self, settings)

    def value(self, settings: Mapping[str, Any]) -> Any | None:
        for entry in self._entries(settings):
            value = lookup(entry, "api_key")
            if value is not None:
                return value
        return None

    def install(self, document: MutableMapping[str, Any], value: str) -> None:
        key = _document_key(document, "DisputeCredential")
        entries = document[key] if key is not None else None
        if entries is not None and not isinstance(entries, (AoT, Array)):
            raise ConnectionSettingError(
                "DisputeCredential must be an array of tables where the connection installs into it"
            )
        if entries is not None:
            for entry in entries:
                if self.binding.matches(entry):
                    set_document_value(entry, "api_key", value)
                    return
        if isinstance(entries, Array):
            inline = tomlkit.inline_table()
            inline.update({**self.binding.fields(), "api_key": value})
            entries.append(inline)
            return
        table = tomlkit.table()
        for name, item in self.binding.fields().items():
            table[name] = item
        table["api_key"] = value
        if entries is None:
            aot = tomlkit.aot()
            aot.append(table)
            document["DisputeCredential"] = aot
        else:
            entries.append(table)


@dataclass(frozen=True, slots=True)
class ConnectionValues:
    """What a connection installs: its id, its case, and each credential issued.

    ``registry_keys`` maps each registry's URL to its write key. ``payments_key``
    and ``dispute_key`` are a ``paid`` connection's Payments and Mediation keys, the
    latter bound to ``dispute``'s authority. No secret is in the ``repr``.
    """

    connection: str
    case: ConnectionCase
    registry_keys: Mapping[str, str] = field(default_factory=dict, repr=False)
    payments_key: str | None = field(default=None, repr=False)
    dispute: DisputeBinding | None = None
    dispute_key: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if (self.dispute is None) != (self.dispute_key is None):
            raise ConnectionSettingError(
                "a Mediation key and the DisputeCredential binding it installs under go together"
            )

    def entries(self) -> tuple[tuple[ConnectionSetting, str], ...]:
        """Each setting the connection installs with its value, in mark order."""
        entries: list[tuple[ConnectionSetting, str]] = [
            (RegistryKeySetting(url), key) for url, key in self.registry_keys.items()
        ]
        if self.payments_key is not None:
            entries.append((PaymentsKeySetting(), self.payments_key))
        if self.dispute is not None and self.dispute_key is not None:
            entries.append((DisputeKeySetting(self.dispute), self.dispute_key))
        return tuple(entries)

    def settings(self) -> tuple[ConnectionSetting, ...]:
        return tuple(setting for setting, _ in self.entries())

    def owns(self) -> tuple[OwnedSetting, ...]:
        """The ownership mark: each installed setting's path and value's digest."""
        return tuple(
            OwnedSetting(setting=setting.setting, sha256=sha256_hex(value))
            for setting, value in self.entries()
        )


def setting_at(path: str) -> ConnectionSetting | None:
    """The setting an ownership mark's ``path`` names, ``None`` for a path naming
    no setting a connection installs."""
    if path == PAYMENTS_KEY_SETTING:
        return PaymentsKeySetting()
    registry = _REGISTRY_PATH.fullmatch(path)
    if registry is not None:
        return RegistryKeySetting(registry["url"])
    dispute = _DISPUTE_PATH.fullmatch(path)
    if dispute is None:
        return None
    fields = dispute["binding"].split(", ")
    if len(fields) != 4:
        return None
    return DisputeKeySetting(DisputeBinding(*fields))


def owned_digests(overlay: Mapping[str, Any]) -> dict[str, str]:
    """The ownership mark an overlay holds: each listed setting's digest."""
    installed = lookup(lookup(overlay, "StorefrontConnection"), "installed")
    owns = lookup(installed, "owns")
    if not isinstance(owns, Sequence) or isinstance(owns, (str, bytes)):
        return {}
    digests: dict[str, str] = {}
    for entry in owns:
        setting, digest = lookup(entry, "setting"), lookup(entry, "sha256")
        if isinstance(setting, str) and isinstance(digest, str):
            digests[setting] = digest
    return digests


def install_marker(document: MutableMapping[str, Any], values: ConnectionValues) -> None:
    """Write ``[StorefrontConnection.installed]``: the connection, its case, and
    its ownership mark, keeping any other key the marker holds."""
    installed = document_table(
        document_table(document, "StorefrontConnection"), "installed", holds_values=True
    )
    set_document_value(installed, "connection", values.connection)
    set_document_value(installed, "case", values.case)
    owns = tomlkit.array()
    for owned in values.owns():
        entry: InlineTable = tomlkit.inline_table()
        entry.update({"setting": owned.setting, "sha256": owned.sha256})
        owns.append(entry)
    owns.multiline(True)
    set_document_value(installed, "owns", owns)


__all__ = [
    "KEY_FORMS",
    "PAYMENTS_KEY_SETTING",
    "REGISTRY_KEY_FORM",
    "ConnectionSetting",
    "ConnectionSettingError",
    "ConnectionValues",
    "DisputeBinding",
    "DisputeKeySetting",
    "PaymentsKeySetting",
    "RegistryKeySetting",
    "install_marker",
    "lookup",
    "owned_digests",
    "setting_at",
    "sha256_hex",
]
