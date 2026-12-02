"""Authenticated site intent reports, separate from capacity-return callbacks."""

import asyncio
import logging

from market_deal_servicing import EndSession
from market_deal_servicing.evidence import in_transaction
from compute_provisioning_contracts import LEASE_ENDED_CALLBACK, LeaseEndedEvent, SignedLeaseEndedReport
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted
from market_deal_lifecycle_contracts.models import DeliveryView
from market_identity import ExactRetry

from market_storefront import container
from market_storefront.admission import SERVICE_ROLE, admission, path_resource, site_peer_principals

logger = logging.getLogger(__name__)
router = APIRouter(tags=["lifecycle"])

#: The status answering a report of a reservation outside any committed deal.
NO_DEAL = "no_deal"


@router.post(LEASE_ENDED_CALLBACK["path"], response_model=DeliveryView)
async def lease_ended(
    capacity_reservation_id: str,
    request: Request,
    admitted: Admitted = admission(
        LEASE_ENDED_CALLBACK["operation"],
        roles=(SERVICE_ROLE,),
        exact_retry=ExactRetry.RERUN,
        resource=path_resource("capacity_reservation_id"),
    ),
) -> DeliveryView:
    lifecycle = getattr(container.resolved_settlement_composition, "lifecycle", None)
    if lifecycle is None:
        raise HTTPException(status_code=503, detail="Delivery lifecycle is unavailable")
    body = await request.body()
    try:
        report = SignedLeaseEndedReport.model_validate_json(body)
        event = LeaseEndedEvent.model_validate_json(report.payload)
        if event.capacity_reservation_id != capacity_reservation_id:
            raise ValueError("report reservation differs from callback path")
        if admitted.request.principal not in site_peer_principals((event.site_id,)):
            # Any configured site's peer is admitted; only the reporting
            # site's own peer may report its leases.
            raise HTTPException(status_code=403, detail="caller is not the reporting site's service peer")
        try:
            negotiation_id = await asyncio.to_thread(
                lifecycle.reservation_deal, capacity_reservation_id, event.site_id,
            )
        except KeyError:
            # Capacity can be reserved administratively, outside a committed
            # deal. Its lease's end is acknowledged with nothing recorded: a
            # 404 would read to the site as a storefront that takes no reports,
            # and park every later report to this storefront with it.
            return JSONResponse({"status": NO_DEAL})
        await asyncio.to_thread(lifecycle.ingress.site_report, negotiation_id, body=body, headers={})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown committed reservation") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Delivery intent is durable before any physical or financial I/O. A
    # transient site failure must not discard an acknowledged signed report.
    try:
        await lifecycle.end.drive_physical(negotiation_id)
    except Exception:
        logger.exception("VM report physical end awaits recovery for %s", negotiation_id)
    return await in_transaction(lifecycle.path, lambda conn: EndSession(conn).view(negotiation_id))
