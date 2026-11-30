"""The bounds on everything a host hands custody, and the canonical JSON custody writes.

One validator bounds every contact at every ingress: custody applies it on
reveal, hold and promotion, before anything is written; a host checking a
contact before it reaches custody, such as one read from configuration, and a
party checking a contact before sending it call the same function, so no copy
of a bound can drift from custody's.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

MAX_CONTACT_ENTRIES = 16
MAX_CONTACT_KEY_CHARS = 64
MAX_CONTACT_VALUE_CHARS = 512
MAX_ROLE_CHARS = 64
#: Far above the introduction context a host carries, while still keeping one
#: introduction record a bounded amount of storage.
MAX_CONTEXT_BYTES = 65_536


def canonical_json(value: Any) -> bytes:
    """``value`` as canonical JSON in UTF-8: sorted keys, no insignificant space.

    Associated data and stored values are compared and bound byte for byte, so
    one value always encodes to the same bytes.
    """

    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def validate_contact_payload(value: Mapping[str, str]) -> dict[str, str]:
    """Bound one opaque contact payload.

    At most 16 entries, each key 1 to 64 characters and each value non-blank and
    at most 512 characters. An empty payload is a contact: it is admitted, and a
    revealed introduction holding one is not absent.
    """

    payload = dict(value)
    if len(payload) > MAX_CONTACT_ENTRIES:
        raise ValueError(f"contact payload allows at most {MAX_CONTACT_ENTRIES} entries")
    for key, item in payload.items():
        if not isinstance(key, str) or not key or len(key) > MAX_CONTACT_KEY_CHARS:
            raise ValueError("contact payload keys must be short and non-empty")
        if not isinstance(item, str) or not item.strip() or len(item) > MAX_CONTACT_VALUE_CHARS:
            raise ValueError("contact payload values must be non-blank and bounded")
    return payload


def validate_role(role: str) -> str:
    """Bound one host-supplied role label: non-blank, at most 64 characters.

    Custody interprets no label, and two parties of one introduction may share
    one: each slot is bound by its own name, not by its label.
    """

    if not isinstance(role, str) or not role.strip() or len(role) > MAX_ROLE_CHARS:
        raise ValueError(
            f"a role label must be non-blank and at most {MAX_ROLE_CHARS} characters"
        )
    return role


def validate_context(context: Mapping[str, Any] | None) -> dict[str, Any]:
    """Bound one host-supplied introduction context, ``None`` being an empty one.

    The context must be a JSON object that survives a round trip through JSON
    unchanged — so a repeated reveal compares equal to the stored one — and its
    canonical JSON at most 65,536 bytes in UTF-8.
    """

    if context is None:
        return {}
    if not isinstance(context, Mapping):
        raise ValueError("an introduction context must be a JSON object")
    value = dict(context)
    try:
        encoded = canonical_json(value)
    except (TypeError, ValueError):
        raise ValueError("an introduction context must be a JSON object") from None
    if json.loads(encoded) != value:
        raise ValueError("an introduction context must be a JSON object")
    if len(encoded) > MAX_CONTEXT_BYTES:
        raise ValueError(
            f"an introduction context allows at most {MAX_CONTEXT_BYTES} bytes of canonical JSON"
        )
    return value


__all__ = [
    "MAX_CONTACT_ENTRIES",
    "MAX_CONTACT_KEY_CHARS",
    "MAX_CONTACT_VALUE_CHARS",
    "MAX_CONTEXT_BYTES",
    "MAX_ROLE_CHARS",
    "canonical_json",
    "validate_contact_payload",
    "validate_context",
    "validate_role",
]
