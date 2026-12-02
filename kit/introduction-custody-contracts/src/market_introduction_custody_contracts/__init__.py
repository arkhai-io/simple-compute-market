"""Introduction custody's contracts: what a party sending a contact shares with custody.

The bounds on a contact, a role label and a context, the canonical JSON custody
writes, the literals of the retention disclosure and the deleted outcome's
code. They depend on the standard library alone, so a party that only sends
contacts, or reads what a host answers, installs none of custody's store or
keyed encryption, and a sender's check before sending is custody's own. See
openspec/specs/introduction-custody/spec.md, "Contact payloads are bounded by
one validator".
"""

from .outcomes import INTRODUCTION_PAYLOADS_DELETED
from .retention import DISCLOSURE_BASIS, DISCLOSURE_SCOPE, INDEFINITE_RETENTION
from .validation import (
    MAX_CONTACT_ENTRIES,
    MAX_CONTACT_KEY_CHARS,
    MAX_CONTACT_VALUE_CHARS,
    MAX_CONTEXT_BYTES,
    MAX_ROLE_CHARS,
    canonical_json,
    validate_contact_payload,
    validate_context,
    validate_role,
)

__all__ = [
    "DISCLOSURE_BASIS",
    "DISCLOSURE_SCOPE",
    "INDEFINITE_RETENTION",
    "INTRODUCTION_PAYLOADS_DELETED",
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
