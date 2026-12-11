"""The terms of the retention window's disclosure.

Custody discloses one window per host, built from its running configuration;
these are the literals its disclosure and its configuration share with every
party that reads them. See openspec/specs/introduction-custody/spec.md, "The
retention window is disclosed before commitment and at reveal".
"""

from __future__ import annotations

#: The window's literal for "never delete". A sentinel rather than a null,
#: since TOML, which hosts are configured in, has no null.
INDEFINITE_RETENTION = "indefinite"

#: The disclosure states the window as current policy, which the operator may
#: change or act ahead of at any time, rather than a commitment.
DISCLOSURE_BASIS = "current_policy"
#: The disclosure governs the custody record only: not copies either party's
#: tooling or delivery sinks already hold.
DISCLOSURE_SCOPE = "introduction_record"

__all__ = ["DISCLOSURE_BASIS", "DISCLOSURE_SCOPE", "INDEFINITE_RETENTION"]
