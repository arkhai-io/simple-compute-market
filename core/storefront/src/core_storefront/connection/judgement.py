"""The judgement of manual values over the configuration the storefront will read.

A connection never overwrites a value it did not install, and that is judged
against what the storefront would read, not the overlay file alone. The candidate
overlay — the overlay with the connection's values merged in — is resolved with the
public configuration and the environment through the storefront's own loader, which
the composition supplies as a ``ConfigurationResolver``; this package knows no
storefront and no mechanism, so it never builds one. The layers below the overlay
are resolved without the storefront's validation, since they need not be valid on
their own — a wallet key may be stated only in the overlay — and only the
candidate is validated. The candidate is refused when:

- the resolved configuration fails the storefront's validation;
- the overlay states a registry the connection would write a key for under two
  spellings of its URL;
- the overlay itself states a credential the connection would install in its other
  form (``api_key_env`` where it would write ``api_key``), which replacing manual
  values does not reach, since the connection writes only the key itself;
- a credential the connection would install is already stated below the overlay,
  in the public configuration, the environment or the packaged defaults, at the
  same setting or in its
  other form (``api_key_env`` beside ``api_key``; a ``[[DisputeCredential]]`` for
  the same authority in either form);
- a list the lower layers resolve to loses an entry once the candidate is
  resolved over them; or
- the overlay already holds a value at a setting the connection would write, and
  its ownership mark does not list that setting with the value's digest, unless the
  seller asked to replace manual values — the value is then replaced where it
  stands, under the seller's spelling of a registry's URL, and the old value kept
  in the operation's backup, which holds the whole old overlay.

Each refusal names the setting, its layer and its form, and where the seller
spells it another way that spelling, and never a value. Every
refusal is gathered before any is raised, so the seller sees them at once.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from core_storefront.connection.overlay import merge_connection_values, parse_overlay
from core_storefront.connection.settings import (
    ConnectionSetting,
    ConnectionValues,
    lookup,
    owned_digests,
    sha256_hex,
)

LAYER_OVERLAY = "secret overlay"
LAYER_PUBLIC = "public configuration"
LAYER_RESOLVED = "resolved configuration"
LAYER_LOWER = "packaged defaults or environment"


class ConfigurationRefused(ValueError):
    """The storefront's own validation refuses a resolved configuration. A
    resolver raises it with a message naming each setting at fault and never a
    value."""


class ConfigurationResolver(Protocol):
    """The storefront's settings resolved over its packaged defaults, its public
    configuration, the given overlay bytes (``None`` for no overlay) and the
    environment, as a plain mapping whose section and key names are read in any
    case. With ``validate``, the storefront's own validation runs over them and
    raises ``ConfigurationRefused`` when it refuses them; without, nothing is
    validated."""

    def __call__(self, overlay: bytes | None, *, validate: bool) -> Mapping[str, Any]: ...


@dataclass(frozen=True, slots=True)
class ManualValueProblem:
    """One reason a candidate overlay is refused, naming no value."""

    setting: str | None
    layer: str
    form: str | None
    reason: str

    def describe(self) -> str:
        where = self.layer if self.form is None else f"{self.layer}, as {self.form}"
        subject = self.setting if self.setting is not None else "the configuration"
        return f"{subject} ({where}): {self.reason}"


class ManualValueRefusal(RuntimeError):
    """The connection would overwrite or contradict a value it does not own."""

    def __init__(self, problems: Sequence[ManualValueProblem]) -> None:
        self.problems = tuple(problems)
        super().__init__(
            "the connection's values cannot be installed: "
            + "; ".join(problem.describe() for problem in self.problems)
        )


def _written_as(setting: ConnectionSetting, settings: Mapping[str, Any]) -> str:
    """How a refusal names the seller's own spelling of ``setting``: nothing where
    it is spelled as the connection spells it."""
    found = setting.spellings(settings)
    if not found or (len(found) == 1 and f'"{found[0]}"' in setting.setting):
        return ""
    return ", written as " + " and ".join(f'"{spelling}"' for spelling in found)


def _spelled_twice(
    current: Mapping[str, Any], values: ConnectionValues
) -> Iterator[ManualValueProblem]:
    for setting in values.settings():
        if len(setting.spellings(current)) > 1:
            yield ManualValueProblem(
                setting=setting.setting,
                layer=LAYER_OVERLAY,
                form=setting.forms[0],
                reason=(
                    "is stated more than once"
                    f"{_written_as(setting, current)}; keep one before connecting"
                ),
            )


def _manual_overlay_values(
    current: Mapping[str, Any], values: ConnectionValues
) -> Iterator[ManualValueProblem]:
    owned = owned_digests(current)
    for setting, _ in values.entries():
        held = setting.value(current)
        if held is None:
            continue
        if setting.owned_digest(owned) == sha256_hex(str(held)):
            continue
        yield ManualValueProblem(
            setting=setting.setting,
            layer=LAYER_OVERLAY,
            form=setting.forms[0],
            reason=(
                f"holds a value this connection did not install{_written_as(setting, current)}; "
                "replace manual values to overwrite it, its old value kept in the "
                "operation's backup"
            ),
        )


def _other_forms_in_overlay(
    current: Mapping[str, Any], values: ConnectionValues
) -> Iterator[ManualValueProblem]:
    for setting in values.settings():
        installed_form = setting.forms[0]
        for form in setting.stated(current):
            if form in (installed_form, "binding"):
                continue
            yield ManualValueProblem(
                setting=setting.setting,
                layer=LAYER_OVERLAY,
                form=form,
                reason=(
                    f"is stated in the secret overlay as {form}, beside which the "
                    f"connection cannot install {installed_form}; remove it before connecting"
                ),
            )


def _stated_below(
    lower: Mapping[str, Any], public: Mapping[str, Any], values: ConnectionValues
) -> Iterator[ManualValueProblem]:
    for setting in values.settings():
        in_public = setting.stated(public)
        for form in setting.stated(lower):
            yield ManualValueProblem(
                setting=setting.setting,
                layer=LAYER_PUBLIC if form in in_public else LAYER_LOWER,
                form=form,
                reason=(
                    f"is already stated below the secret overlay{_written_as(setting, lower)}; "
                    "remove it there before connecting"
                ),
            )


def _is_list(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes))


def _dropped_lists(
    lower: Mapping[str, Any],
    resolved: Any,
    public: Any,
    path: tuple[str, ...] = (),
) -> Iterator[tuple[str, str]]:
    for key, value in lower.items():
        name = str(key)
        spelled = _spelling(name, public)
        here = (*path, spelled)
        candidate = lookup(resolved, name)
        public_value = lookup(public, name)
        if isinstance(value, Mapping):
            yield from _dropped_lists(
                value, candidate if isinstance(candidate, Mapping) else {}, public_value, here
            )
        elif _is_list(value):
            entries = list(candidate) if _is_list(candidate) else []
            if any(entry not in entries for entry in value):
                layer = LAYER_PUBLIC if public_value is not None else LAYER_LOWER
                yield ".".join(here), layer


def _spelling(name: str, public: Any) -> str:
    """``name`` as the public configuration spells it, where it states it."""
    if isinstance(public, Mapping):
        for key in public:
            if str(key).lower() == name.lower():
                return str(key)
    return name


def judge_candidate(
    current: bytes | None,
    values: ConnectionValues,
    *,
    overlay_path: Path,
    public: Mapping[str, Any],
    resolve: ConfigurationResolver,
    replace_manual: bool = False,
) -> bytes:
    """The candidate overlay ``values`` make of ``current``, once judged.

    ``public`` is the public configuration's own settings, which tell a value
    stated there from one only the packaged defaults or the environment state;
    the resolution does not tell those two apart. Raises
    ``ManualValueRefusal`` naming every problem found.
    """

    current_settings = parse_overlay(current, overlay_path)
    candidate = merge_connection_values(current, values, overlay_path)
    problems: list[ManualValueProblem] = list(_spelled_twice(current_settings, values))
    problems.extend(_other_forms_in_overlay(current_settings, values))
    if not replace_manual:
        problems.extend(_manual_overlay_values(current_settings, values))
    lower = resolve(None, validate=False)
    problems.extend(_stated_below(lower, public, values))
    try:
        resolved = resolve(candidate, validate=True)
    except ConfigurationRefused as exc:
        problems.append(
            ManualValueProblem(
                setting=None,
                layer=LAYER_RESOLVED,
                form=None,
                reason=f"fails validation with the connection's values installed: {exc}",
            )
        )
    else:
        problems.extend(
            ManualValueProblem(
                setting=setting,
                layer=layer,
                form=None,
                reason="is a list the secret overlay would drop entries of",
            )
            for setting, layer in _dropped_lists(lower, resolved, public)
        )
    if problems:
        raise ManualValueRefusal(problems)
    return candidate


__all__ = [
    "LAYER_LOWER",
    "LAYER_OVERLAY",
    "LAYER_PUBLIC",
    "LAYER_RESOLVED",
    "ConfigurationRefused",
    "ConfigurationResolver",
    "ManualValueProblem",
    "ManualValueRefusal",
    "judge_candidate",
]
