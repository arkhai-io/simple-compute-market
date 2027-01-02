"""The calls this kit makes of one site, which each storefront supplies from its own client."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from core_storefront.capacity import SiteCapacityAuthority


class SiteCapacityCalls(SiteCapacityAuthority, Protocol):
    """One site's reservations, its availability, and its feed of capacity events.

    Each raises the client's own error where the site refuses or does not answer.
    """

    @property
    def base_url(self) -> str:
        """The site's address, which the event poller logs."""
        ...

    async def release(
        self,
        *,
        capacity_reservation_id: str,
        failure_reason: str | None = None,
        failure_message: str | None = None,
    ) -> dict[str, Any] | None:
        """Return a reservation's capacity, saying why where it follows a failure."""
        ...

    async def events_after(
        self, after_version: int, *, limit: int = 500
    ) -> tuple[Sequence[Mapping[str, Any]], int]:
        """The events after ``after_version``, oldest first, and the feed's newest version."""
        ...
