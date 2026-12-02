"""What the lease lifecycle observed of a lease it read as due.

A lease is due at its lease end, or, with an activation deadline and no
recorded activation, at the earlier of the two. A caller that read a lease as
due decides how to release it before it writes; an activation or a truncation
recorded between the read and the write would make the write act on a lease
that is not due, or report the wrong end. So a transition out of
``leased`` may carry this observation, and the ledger refuses it, writing
nothing, where the lease differs from it. The observation holds every value
``list_lease_due`` decides dueness on; a value the due rule gains is added here.
See openspec/specs/site-capacity/spec.md, "The lease lifecycle's writes are
conditional transitions".
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LeaseObservation:
    """A lease's end, its activation deadline, and whether it was activated,
    as a reservation view states them."""

    lease_end_utc: str | None
    activation_deadline_utc: str | None
    activated: bool

    @classmethod
    def of(cls, reservation: Mapping[str, Any]) -> LeaseObservation:
        """The observation a reservation view states, as the due read returns it."""
        return cls(
            lease_end_utc=reservation.get("lease_end_utc"),
            activation_deadline_utc=reservation.get("activation_deadline_utc"),
            activated=reservation.get("activated_at_utc") is not None,
        )
