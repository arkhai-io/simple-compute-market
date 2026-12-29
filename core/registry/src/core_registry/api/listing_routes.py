"""The handlers of marketplace listings: publication, update, deletion and the reads.

Each write is decided by the registry's write rule, and none grants to an
account: on a gated registry a listing write needs an operator's write key, so a
registry that vets its sellers can trust an account issuer for its buyers without
opening publication to everyone who signs up.
"""

from __future__ import annotations

import base64
from typing import Any, Optional

from fastapi import Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from market_authenticated_requests import Admitted
from market_identity import Identity
from sqlalchemy import desc
from sqlalchemy.orm import Session

from core_registry.api.admission import admitted_request, require_write_access
from core_registry.api.answers import answer
from core_registry.api.api_key_auth import require_read_access
from core_registry.api.filter_eval import FilterParamError, build_criteria, evaluate_all
from core_registry.api.filter_spec import FILTER_SPEC_ETAG_PARAM, compute_etag, get_loaded_spec
from core_registry.api.listing_model import ListingUpdate
from core_registry.api.validate_routes import validate_listing_publication
from core_registry.api.write_attribution import report_target
from core_registry.api.utils import (
    active_identities,
    ensure_publisher_for_identity,
    find_publisher_by_identity,
    order_to_dict,
    publisher_accepts_identity,
    validate_order_status,
)
from core_registry.db.database import get_db
from core_registry.db.models import Listing, utcnow
from core_registry.generated.models import (
    ListingDetail,
    ListingPage,
    ListingPublication,
    ListingPublished,
    ListingUpdated,
)


def publication_evidence(admitted: Admitted) -> dict[str, Any]:
    """The seller's signed request as the registry keeps it: the exact body bytes,
    and the record of every value the seller's signature covers."""

    return {
        "body_base64": base64.b64encode(admitted.body).decode("ascii"),
        "request": admitted.record.model_dump(mode="json"),
    }


async def report_published_listing(request: Request, body: ListingPublication) -> None:
    """Name the listing a publication's body names as its target, before the write
    rule judges it, so a refused publication's line names the listing too: the
    operation binds no resource."""

    listing_id = body.model_dump().get("listing_id")
    if isinstance(listing_id, str) and listing_id:
        report_target(request, listing_id)


async def publish_listing(
    body: ListingPublication,
    admitted: Admitted = Depends(admitted_request),
    _reported: None = Depends(report_published_listing),
    _access: None = Depends(require_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Publish after verifying a body-bound proof by the complete principal."""

    document = body.model_dump()
    validate_listing_publication(document)
    evidence = publication_evidence(admitted)
    listing_id = document.get("listing_id")
    if not isinstance(listing_id, str) or not listing_id:
        raise HTTPException(status_code=400, detail="listing_id is required")

    status = validate_order_status(document.get("status", "open"))
    publisher = ensure_publisher_for_identity(
        db,
        admitted.request.principal,
        storefront_url=document.get("storefront_url"),
    )
    existing = db.query(Listing).filter(Listing.listing_id == listing_id).first()
    if existing:
        if existing.publisher_id != publisher.publisher_id:
            raise HTTPException(
                status_code=403,
                detail="Listing is owned by another publisher",
            )
        existing.published_document = document
        existing.publication = evidence
        updates = dict(existing.updates or {})
        updates.pop("oracle_address", None)
        if "status" in document:
            existing.status = status
            updates.pop("status", None)
        existing.updates = updates
        existing.updated_at = utcnow()
        listing = existing
    else:
        listing = Listing(
            listing_id=listing_id,
            publisher_id=publisher.publisher_id,
            published_document=document,
            publication=evidence,
            updates={},
            listing_resource={},
            status=status,
        )
        db.add(listing)
    db.flush()
    published = ListingPublished(
        listing_id=listing.listing_id,
        publisher_id=publisher.publisher_id,
        publisher_principals=active_identities(publisher).model_dump(mode="json"),
        status=listing.status.value,
        created_at=listing.created_at.isoformat(),
        updated_at=listing.updated_at.isoformat(),
    )
    db.commit()
    return answer(published, status_code=201)


_RESERVED_QUERY_PARAMS = {
    "status",
    "limit",
    "offset",
    "publisher_scheme",
    "publisher_identifier",
    FILTER_SPEC_ETAG_PARAM,
}


async def query_listings(
    request: Request,
    _access: None = Depends(require_read_access),
    status: Optional[str] = "open",
    publisher_scheme: Optional[str] = None,
    publisher_identifier: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    filter_spec_etag: Optional[str] = None,
    if_match: Optional[str] = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Query listings with optional exact-principal owner filtering."""

    if if_match is not None:
        # The ETag travels as the signed query parameter; a header the signature
        # does not cover is refused rather than read or left unchecked.
        raise HTTPException(
            status_code=400,
            detail=f"If-Match is not read on a listing query; send the ETag as {FILTER_SPEC_ETAG_PARAM}",
        )

    spec = get_loaded_spec()
    current_etag = compute_etag(spec)
    if filter_spec_etag is not None and filter_spec_etag != current_etag:
        raise HTTPException(
            status_code=412,
            detail={
                "error": "filter-spec etag mismatch",
                "current_etag": current_etag,
            },
        )

    if (publisher_scheme is None) != (publisher_identifier is None):
        raise HTTPException(
            status_code=400,
            detail="publisher_scheme and publisher_identifier are required together",
        )

    query = db.query(Listing)
    if status:
        query = query.filter(Listing.status == validate_order_status(status))
    if publisher_scheme is not None and publisher_identifier is not None:
        try:
            principal = Identity(
                scheme=publisher_scheme,
                identifier=publisher_identifier,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid publisher principal") from exc
        publisher = find_publisher_by_identity(db, principal)
        if publisher is None:
            query = query.filter(Listing.publisher_id == -1)
        else:
            query = query.filter(Listing.publisher_id == publisher.publisher_id)

    filter_params = {
        key: value
        for key, value in request.query_params.items()
        if key not in _RESERVED_QUERY_PARAMS
    }
    try:
        criteria = build_criteria(spec, filter_params)
    except FilterParamError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Times are whole seconds, so listings stored in one second tie on
    # ``created_at``; the listing id keeps their order stable between reads.
    rows = query.order_by(desc(Listing.created_at), Listing.listing_id).all()
    matched = [
        order_to_dict(row)
        for row in rows
        if evaluate_all(order_to_dict(row), criteria)
    ]
    page = matched[offset : offset + limit]
    return answer(ListingPage(items=page, count=len(page), total_after_filter=len(matched)))


async def update_listing(
    listing_id: str,
    body: ListingUpdate,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Mutate one listing after exact-principal owner authorization."""

    listing = db.query(Listing).filter(Listing.listing_id == listing_id).first()
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    if not publisher_accepts_identity(listing.publisher, admitted.request.principal):
        raise HTTPException(status_code=403, detail="Publisher principal does not own listing")

    unsupported = sorted(body.model_extra or {})
    if unsupported:
        raise HTTPException(status_code=422, detail={"unsupported_update_fields": unsupported})
    evidence = publication_evidence(admitted)
    listing.updates = {
        **(listing.updates or {}),
        **{name: evidence for name in body.model_fields_set},
    }
    if "status" in body.model_fields_set:
        listing.status = validate_order_status(body.status)
    if "oracle_address" in body.model_fields_set:
        listing.oracle_address = body.oracle_address
    listing.updated_at = utcnow()
    db.flush()
    updated = ListingUpdated(
        listing_id=listing.listing_id, status=listing.status.value, updated_at=listing.updated_at.isoformat()
    )
    db.commit()
    return answer(updated)


async def get_listing(
    listing_id: str, _access: None = Depends(require_read_access), db: Session = Depends(get_db)
) -> JSONResponse:
    listing = db.query(Listing).filter(Listing.listing_id == listing_id).first()
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    return answer(ListingDetail(listing=order_to_dict(listing)))


async def delete_listing(
    listing_id: str,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_write_access),
    db: Session = Depends(get_db),
) -> Response:
    """Delete one listing after exact-principal owner authorization."""

    listing = db.query(Listing).filter(Listing.listing_id == listing_id).first()
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    if not publisher_accepts_identity(listing.publisher, admitted.request.principal):
        raise HTTPException(status_code=403, detail="Publisher principal does not own listing")

    db.delete(listing)
    db.commit()
    return Response(status_code=204)
