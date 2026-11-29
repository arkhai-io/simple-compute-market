"""Storefront transport adapter for versioned deal-scoped lifecycle events."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

import injected_time
from market_identity import TrustedIdentitySet
from storefront_client import StorefrontClient, StorefrontClientError

from compute_provisioning_contracts import (
    LEASE_ENDED_CALLBACK, LifecycleEvent, LeaseEndedEvent, SignedLeaseEndedReport,
)
from .lease_end_reports import ReportDelivery
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from compute_provisioning_service.db.models import CapacityReleaseCallbackOutbox

from compute_provisioning_service.identity import ProvisioningIdentityContext

logger = logging.getLogger(__name__)


class StorefrontLifecycleEventSink:
    """Deliver each event through one identity-pinned storefront client."""

    def __init__(
        self,
        settings: Any,
        identity: ProvisioningIdentityContext,
        principal_authority: Any,
    ) -> None:
        self._principal_authority = principal_authority
        self._identity = identity
        self._storefront_url = str(
            getattr(settings, "storefront_url", "") or ""
        ).rstrip("/")
        self._client = None
        self._expected_publishers: TrustedIdentitySet | None = None

    async def _storefront(self):
        if not self._storefront_url:
            raise RuntimeError("storefront_url is required")
        expected_publishers = self._principal_authority.active_principals(
            "seller"
        )
        if (
            self._client is None
            or self._expected_publishers != expected_publishers
        ):
            if self._client is not None:
                await self._client.close()
            self._client = StorefrontClient(
                base_url=self._storefront_url,
                signer=self._identity.signer,
                caller_role="service",
                expected_publishers=expected_publishers,
            )
            self._expected_publishers = expected_publishers
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def deliver_lease_end(self, report: SignedLeaseEndedReport) -> ReportDelivery:
        event = LeaseEndedEvent.model_validate_json(report.payload)
        try:
            answer = await (await self._storefront()).authenticated_request(
                "POST", LEASE_ENDED_CALLBACK["path"].format(
                    capacity_reservation_id=event.capacity_reservation_id,
                ), role="service", operation=LEASE_ENDED_CALLBACK["operation"],
                resource=event.capacity_reservation_id, body=report.model_dump(mode="json"),
                request_id="lease-end-" + hashlib.sha256(event.event_id.encode()).hexdigest(),
            )
            return "unsupported" if answer.get("status") == "unsupported" else "delivered"
        except StorefrontClientError as exc:
            return "unsupported" if exc.status_code in {404, 405, 501} else "retry"
        except Exception:
            logger.exception("Lease-ended report delivery failed for event %s", event.event_id)
            return "retry"

    async def deliver(self, event: LifecycleEvent, *, origin: int) -> bool:
        """Send one lifecycle event under its stable request identity and
        ``origin``, the instant its notification was first queued, so every
        resend is the same request re-signed, which the storefront re-runs."""
        request_id = "capacity-release-" + hashlib.sha256(
            event.event_id.encode("utf-8")
        ).hexdigest()
        try:
            if event.event_kind != "capacity_released":
                raise ValueError(
                    f"unsupported storefront lifecycle event {event.event_kind!r}"
                )
            await (await self._storefront()).notify_capacity_released(
                event.capacity_reservation_id,
                site_id=self._identity.storefront_site_id,
                released_at=event.payload.get("released_at"),
                request_id=request_id,
                origin=origin,
            )
            return True
        except StorefrontClientError as exc:
            logger.warning(
                "[LEASE_LIFECYCLE] %s event rejected for reservation %s: %s",
                event.event_kind,
                event.capacity_reservation_id,
                exc,
            )
            return False
        except Exception as exc:
            logger.warning(
                "[LEASE_LIFECYCLE] could not deliver %s event for reservation %s: %s",
                event.event_kind,
                event.capacity_reservation_id,
                exc,
            )
            return False


class SqlAlchemyCapacityReleaseOutbox:
    """Durable pending/acknowledged callback state across service restarts."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def reserve(self, capacity_reservation_id: str) -> None:
        """Queue one reservation's notification, its request origin the instant
        it is first queued; queuing it again keeps the first origin."""

        try:
            with self._session_factory() as session:
                session.add(
                    CapacityReleaseCallbackOutbox(
                        capacity_reservation_id=capacity_reservation_id,
                        request_origin=injected_time.now(),
                    )
                )
                session.commit()
        except IntegrityError:
            return

    def request_origin(self, capacity_reservation_id: str) -> int:
        """The signed request origin every send of one notification carries."""

        with self._session_factory() as session:
            row = session.get(CapacityReleaseCallbackOutbox, capacity_reservation_id)
            if row is None:
                raise RuntimeError("capacity release outbox reservation disappeared")
            return int(row.request_origin)

    def pending(self) -> tuple[str, ...]:
        with self._session_factory() as session:
            rows = (
                session.query(CapacityReleaseCallbackOutbox)
                .filter(CapacityReleaseCallbackOutbox.delivered_at.is_(None))
                .order_by(CapacityReleaseCallbackOutbox.created_at)
                .all()
            )
            return tuple(str(row.capacity_reservation_id) for row in rows)

    def mark_delivered(self, capacity_reservation_id: str) -> None:
        with self._session_factory() as session:
            row = session.get(
                CapacityReleaseCallbackOutbox,
                capacity_reservation_id,
            )
            if row is None:
                raise RuntimeError("capacity release outbox reservation disappeared")
            row.attempt_count += 1
            row.last_attempted_at = injected_time.now_datetime()
            row.delivered_at = row.last_attempted_at
            row.last_error = None
            session.commit()

    def record_failure(
        self,
        capacity_reservation_id: str,
        error: str,
    ) -> None:
        with self._session_factory() as session:
            row = session.get(
                CapacityReleaseCallbackOutbox,
                capacity_reservation_id,
            )
            if row is None:
                raise RuntimeError("capacity release outbox reservation disappeared")
            row.attempt_count += 1
            row.last_attempted_at = injected_time.now_datetime()
            row.last_error = error
            session.commit()


async def notify_storefront_capacity_released(
    settings: Any,
    reservation: dict[str, Any],
    *,
    sink: StorefrontLifecycleEventSink,
    origin: int,
) -> bool:
    """Translate a release fact into the versioned narrow event-sink contract,
    sent under ``origin``, its outbox notification's first queuing instant."""
    released_at = reservation.get("released_at")
    offering_mode = reservation.get("offering_mode")
    if not offering_mode:
        raise ValueError(
            "capacity release cannot be published without offering_mode"
        )
    event = LifecycleEvent(
        event_id=(
            f"capacity_released:{reservation['capacity_reservation_id']}:"
            f"{released_at or reservation.get('updated_at') or 'terminal'}"
        ),
        capacity_reservation_id=str(reservation["capacity_reservation_id"]),
        deal_ref=dict(reservation.get("deal_ref") or {}),
        offering_mode=str(offering_mode),
        event_kind="capacity_released",
        payload={"released_at": released_at},
        occurred_at=injected_time.now_datetime(),
    )
    return await sink.deliver(event, origin=origin)
