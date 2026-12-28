"""Introduction custody: the contacts of every introduction a host makes.

Custody holds an introduction's two contacts, encrypted under a keyset held
outside the database and bound to where each is stored; redacts them one way,
through one deletion operation, by retention, a participant's end, an
operator's deletion or restore redaction; re-encrypts them when the keyset
rotates; and holds a single party's contact before its introduction exists. It
knows nothing of any host's domain: the host supplies each introduction's
identifier, its parties' role labels and an opaque context, and authorizes
every caller itself. See openspec/specs/introduction-custody/spec.md.

The bounds custody holds every contact, role label and context to, the canonical
JSON it writes, the retention disclosure's literals and the deleted outcome's
code are its contracts package's, ``market_introduction_custody_contracts``,
which a party sending contacts installs without custody's store or keyed
encryption; each is imported from there, and this package re-exports none.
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
    is_unredacted,
    preview_restored,
    redact,
    redact_restored,
)

__all__ = [
    "CUSTODY_TABLES",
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
    "check_stored_keys",
    "discard",
    "end",
    "format_timestamp",
    "is_unredacted",
    "key_holdings",
    "load_keyset",
    "preview_restored",
    "redact",
    "redact_restored",
    "retention_disclosure",
    "schema_statements",
]
