"""Introduction custody: the contacts of every introduction a host makes.

Custody holds an introduction's two contacts, encrypted under a keyset held
outside the database and bound to where each is stored; redacts them one way,
through one deletion operation, by retention, a participant's end, an
operator's deletion or restore redaction; re-encrypts them when the keyset
rotates; and holds a single party's contact before its introduction exists. It
knows nothing of any host's domain: the host supplies each introduction's
identifier, its parties' role labels and an opaque context, and authorizes
every caller itself. See openspec/specs/introduction-custody/spec.md.
"""

from .keys import KeyHoldings, check_stored_keys, key_holdings, load_keyset
from .records import (
    ContactNotHeldError,
    ContactUnreadableError,
    ContactVerificationError,
    CustodyError,
    HeldContact,
    HeldContactConflictError,
    IntroductionConflictError,
    IntroductionNotRevealedError,
    IntroductionRedactedError,
    KeysetConfigurationError,
    MissingKeysError,
    Party,
    RedactedIntroduction,
    RestoreRedaction,
    RevealedIntroduction,
    Slot,
)
from .rekey import REKEY_BATCH_LIMIT, IntroductionRekey
from .retention import (
    DISCLOSURE_BASIS,
    DISCLOSURE_SCOPE,
    INDEFINITE_RETENTION,
    SWEEP_BATCH_LIMIT,
    IntroductionRetentionSweep,
    RetentionPolicy,
    retention_disclosure,
)
from .schema import CUSTODY_TABLES, SCHEMA_STATEMENTS, schema_statements
from .store import (
    IntroductionCustody,
    discard,
    end,
    format_timestamp,
    preview_restored,
    redact,
    redact_restored,
)
from .validation import (
    canonical_json,
    validate_contact_payload,
    validate_context,
    validate_role,
)

__all__ = [
    "CUSTODY_TABLES",
    "DISCLOSURE_BASIS",
    "DISCLOSURE_SCOPE",
    "INDEFINITE_RETENTION",
    "REKEY_BATCH_LIMIT",
    "SCHEMA_STATEMENTS",
    "SWEEP_BATCH_LIMIT",
    "ContactNotHeldError",
    "ContactUnreadableError",
    "ContactVerificationError",
    "CustodyError",
    "HeldContact",
    "HeldContactConflictError",
    "IntroductionConflictError",
    "IntroductionCustody",
    "IntroductionNotRevealedError",
    "IntroductionRedactedError",
    "IntroductionRekey",
    "IntroductionRetentionSweep",
    "KeyHoldings",
    "KeysetConfigurationError",
    "MissingKeysError",
    "Party",
    "RedactedIntroduction",
    "RestoreRedaction",
    "RetentionPolicy",
    "RevealedIntroduction",
    "Slot",
    "canonical_json",
    "check_stored_keys",
    "discard",
    "end",
    "format_timestamp",
    "key_holdings",
    "load_keyset",
    "preview_restored",
    "redact",
    "redact_restored",
    "retention_disclosure",
    "schema_statements",
    "validate_contact_payload",
    "validate_context",
    "validate_role",
]
