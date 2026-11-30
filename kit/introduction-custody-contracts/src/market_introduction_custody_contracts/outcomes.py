"""The stable codes of the outcomes a host answers for an introduction.

The deleted outcome states when an introduction's contacts were deleted and
never why, so one code serves every deletion: retention, a participant's end,
an operator's deletion and restore redaction. See
openspec/specs/introduction-custody/spec.md, "A revealed introduction's
contacts change at most once, by redaction".
"""

from __future__ import annotations

#: The stable code of the outcome every introduction surface answers once the
#: contacts have been deleted.
INTRODUCTION_PAYLOADS_DELETED = "introduction_payloads_deleted"

__all__ = ["INTRODUCTION_PAYLOADS_DELETED"]
