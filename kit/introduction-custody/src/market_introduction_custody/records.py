"""What custody returns, and every refusal it raises.

A read has three results: ``None`` for an identifier never revealed, a
:class:`RevealedIntroduction` with both contacts, and a
:class:`RedactedIntroduction` — the deleted outcome — stating when its contacts
were deleted and never why. A host answers the deleted outcome under one code,
``INTRODUCTION_PAYLOADS_DELETED`` in ``market_introduction_custody_contracts``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

Slot = Literal["a", "b"]
"""One of an introduction's two slots."""


@dataclass(frozen=True, slots=True)
class Party:
    """One party of an introduction: the host's role label and its contact."""

    role: str
    contact: dict[str, str]


@dataclass(frozen=True, slots=True)
class RevealedIntroduction:
    """An introduction whose contacts are held. An empty contact is present."""

    introduction_id: str
    a: Party
    b: Party
    context: dict[str, Any]
    revealed_at: datetime
    promoted_from: str | None


@dataclass(frozen=True, slots=True)
class RedactedIntroduction:
    """The tombstone of an introduction whose contacts were deleted."""

    introduction_id: str
    role_a: str
    role_b: str
    context: dict[str, Any]
    revealed_at: datetime
    redacted_at: datetime
    promoted_from: str | None


@dataclass(frozen=True, slots=True)
class HeldContact:
    """One party's contact, held before any introduction exists."""

    held_id: str
    role: str
    contact: dict[str, str]
    held_at: datetime


@dataclass(frozen=True, slots=True)
class RestoreRedaction:
    """How many introductions restore redaction redacts and held contacts it discards."""

    introductions: int
    held_contacts: int


class CustodyError(Exception):
    """A custody operation was refused. Every refusal writes nothing."""


class IntroductionRedactedError(CustodyError):
    """The introduction's contacts were deleted: the deleted outcome."""

    def __init__(self, introduction: RedactedIntroduction) -> None:
        super().__init__(
            f"introduction {introduction.introduction_id!r} was redacted at "
            f"{introduction.redacted_at.isoformat()}"
        )
        self.introduction = introduction


class IntroductionConflictError(CustodyError):
    """The introduction already exists and differs from what the operation would create."""


class IntroductionNotRevealedError(CustodyError):
    """The identifier was never revealed, so there is no contact access to end."""

    def __init__(self, introduction_id: str) -> None:
        super().__init__(f"introduction {introduction_id!r} was never revealed")
        self.introduction_id = introduction_id


class HeldContactConflictError(CustodyError):
    """A different contact or role is already held under the identifier."""


class ContactNotHeldError(CustodyError):
    """The held contact is gone, and no introduction was promoted from it."""

    def __init__(self, held_id: str) -> None:
        super().__init__(f"no contact is held under {held_id!r}")
        self.held_id = held_id


class ContactUnreadableError(CustodyError):
    """A stored ciphertext did not decrypt where it is stored: it was moved or
    forged. The message names where it is stored and nothing it holds."""


class ContactVerificationError(CustodyError):
    """A contact written to a new place did not decrypt to the value it was made
    from, so nothing was written."""


class KeysetConfigurationError(CustodyError):
    """The host's keyset setting is absent or not a keyset custody admits. The
    message names the setting and never the setting's value."""


class MissingKeysError(CustodyError):
    """Stored ciphertexts name keys the keyset does not hold."""

    def __init__(self, key_ids: frozenset[int]) -> None:
        names = ", ".join(str(key_id) for key_id in sorted(key_ids))
        super().__init__(
            f"stored introduction contacts are encrypted under keys the keyset lacks: {names}"
        )
        self.key_ids = key_ids


__all__ = [
    "ContactNotHeldError",
    "ContactUnreadableError",
    "ContactVerificationError",
    "CustodyError",
    "HeldContact",
    "HeldContactConflictError",
    "IntroductionConflictError",
    "IntroductionNotRevealedError",
    "IntroductionRedactedError",
    "KeysetConfigurationError",
    "MissingKeysError",
    "Party",
    "RedactedIntroduction",
    "RestoreRedaction",
    "RevealedIntroduction",
    "Slot",
]
