"""The publication approval routes' handling, without a web framework.

Each storefront binds the approve and list operations with its own router and
administrator authentication, as it binds the pool-override routes, so the kit
carries no framework dependency. Every refusal is a
:class:`PublicationApprovalRouteError` carrying the HTTP status and an
:class:`ApprovalRefusal` with its stable code.

The approve route derives the candidate's current terms before it answers,
through the storefront's derivation hook, so nothing is recorded against terms
the route could not check. A derivation key is a fixed-size hash of its site and
source, so an unmatched key cannot be traced to a site: a key a listing holds is
judged against that listing's site alone, and a key nothing matches is refused
as retryable while any configured site's derivation failed in the request, and
as unknown only once every site derived. See
openspec/specs/storefront-publication/spec.md, "An operator previews and
approves publication".
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import ValidationError

from .approval_contract import (
    CANDIDATE_UNAVAILABLE,
    CANDIDATE_UNKNOWN,
    REFUSAL_STATUS,
    TERMS_DIGEST_MALFORMED,
    TERMS_DIGEST_STALE,
    NO_CANDIDATE_DERIVED,
    WITHDRAWN_DURING_APPROVAL,
    ApprovalListResponse,
    ApprovalRecord,
    ApprovalRefusal,
    ApproveRequest,
    ApproveResponse,
    FailedSite,
    SiteApprovals,
)
from .approvals import (
    PublicationApproval,
    PublicationApprovalMode,
    RecordedApproval,
    is_terms_digest,
)


class ApprovalRecordStore(Protocol):
    """What the routes read and write of the approval record; the kit's
    ``SQLitePublicationApprovalStore`` is the storefronts' implementation."""

    async def record_approval(
        self, derivation_key: str, terms_digest: str, *, epoch: int, approved_by: str
    ) -> RecordedApproval | None: ...

    async def current_epochs(self) -> dict[str, int]: ...

    async def approvals(self) -> list[PublicationApproval]: ...


@dataclass(frozen=True)
class DerivedKey:
    """One derivation key a site's derivation reached.

    ``terms_digest`` is its candidate's current digest. ``hold`` names why it
    cannot be approved now -- the gate's hold, or why its candidate could not
    be derived -- and its digest is then ``None``, since a held candidate's
    digest is never named as current. ``awaiting`` marks a candidate, or a
    listing's change, waiting for an approval. ``entry`` is what the list route
    reports of it.
    """

    derivation_key: str
    terms_digest: str | None = None
    hold: str | None = None
    awaiting: bool = False
    entry: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SiteApprovalDerivation:
    """One configured site's derivation as the routes read it.

    ``failure`` names why the site's derivation failed, when it did.
    ``candidates`` are the keys it derived, held or awaiting; ``listing_keys``
    the derivation keys of the listings the site's sources bound.
    """

    site_id: str
    failure: str | None = None
    candidates: Sequence[DerivedKey] = ()
    listing_keys: frozenset[str] = frozenset()


#: Derive every configured site now, as a preview of the publication cycle does.
ApprovalDerivationHook = Callable[[], Awaitable[Sequence[SiteApprovalDerivation]]]


class PublicationApprovalRouteError(Exception):
    """A refused request; ``status_code`` is the HTTP status to answer with."""

    def __init__(self, status_code: int, detail: Any) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


def _refuse(refusal: ApprovalRefusal) -> PublicationApprovalRouteError:
    return PublicationApprovalRouteError(
        REFUSAL_STATUS[refusal.code], refusal.model_dump(mode="json", exclude_none=True)
    )


def _record(approval: PublicationApproval) -> ApprovalRecord:
    return ApprovalRecord.model_validate(approval.as_dict())


class PublicationApprovalRouteService:
    """Record and list publication approvals on behalf of a storefront's routes.

    ``store`` is ``None`` when the storefront composed no approval store; both
    operations then answer 503. ``wake`` runs once an approval is recorded, so
    the publication loop runs without waiting out its interval; it changes
    nothing while the lifecycle loops are held.
    """

    def __init__(
        self,
        store: ApprovalRecordStore | None,
        *,
        mode: PublicationApprovalMode,
        derive: ApprovalDerivationHook,
        wake: Callable[[], None] = lambda: None,
    ) -> None:
        self._store = store
        self._mode = mode
        self._derive = derive
        self._wake = wake

    def _require_store(self) -> ApprovalRecordStore:
        if self._store is None:
            raise PublicationApprovalRouteError(
                503, "storefront publication approvals are unavailable"
            )
        return self._store

    async def approve(
        self, body: ApproveRequest | Mapping[str, Any], *, approved_by: str
    ) -> ApproveResponse:
        """Record an approval of the candidate's current digest in the epoch the
        request names, while that is its key's current one; an approval already
        recorded there succeeds unchanged.

        Refused, recording nothing: a digest of any other form than ``sha256:``
        and 64 lowercase hexadecimal digits as ``terms_digest_malformed``; a key
        whose candidate is held or cannot be derived, or an unmatched key while
        a site's derivation failed, as the retryable ``candidate_unavailable``;
        an unmatched key once every site derived as ``candidate_unknown``; and a
        well-formed digest other than the current one as
        ``terms_digest_stale``, naming the current digest. The current digest in
        any other epoch is the retryable ``candidate_unavailable``, reason
        ``withdrawn_during_approval``: the current epoch is not named, since
        approving in it takes a preview of what it offers. A key a listing holds
        whose site derives no candidate for it is the retryable
        ``candidate_unavailable``, reason ``no_candidate_derived``.
        """
        store = self._require_store()
        if isinstance(body, ApproveRequest):
            request = body
        else:
            try:
                request = ApproveRequest.model_validate(dict(body))
            except (TypeError, ValueError, ValidationError) as exc:
                raise PublicationApprovalRouteError(422, str(exc)) from exc
        if not is_terms_digest(request.terms_digest):
            raise _refuse(ApprovalRefusal(
                code=TERMS_DIGEST_MALFORMED,
                message="a terms digest is sha256: and 64 lowercase hexadecimal digits",
            ))
        key = request.derivation_key
        sites = list(await self._derive())
        matched = self._match(sites, key)
        if matched is None:
            failed = [
                FailedSite(site_id=site.site_id, reason=site.failure)
                for site in sites if site.failure is not None
            ]
            if failed:
                raise _refuse(ApprovalRefusal(
                    code=CANDIDATE_UNAVAILABLE,
                    retryable=True,
                    message="no derived candidate or listing matches the key while a "
                    "site's derivation failed; retry once it derives",
                    failed_sites=failed,
                ))
            raise _refuse(ApprovalRefusal(
                code=CANDIDATE_UNKNOWN,
                message="no candidate derives the key and no listing holds it",
            ))
        site, derived = matched
        if derived is None:
            if site.failure is not None:
                raise _refuse(ApprovalRefusal(
                    code=CANDIDATE_UNAVAILABLE,
                    retryable=True,
                    message="the listing's site could not be derived",
                    site_id=site.site_id,
                    reason=site.failure,
                ))
            raise _refuse(ApprovalRefusal(
                code=CANDIDATE_UNAVAILABLE,
                retryable=True,
                message="a listing holds the key but its site derives no candidate for it",
                site_id=site.site_id,
                reason=NO_CANDIDATE_DERIVED,
            ))
        if derived.hold is not None or derived.terms_digest is None:
            raise _refuse(ApprovalRefusal(
                code=CANDIDATE_UNAVAILABLE,
                retryable=True,
                message="the candidate is held; it cannot be approved until it derives",
                site_id=site.site_id,
                reason=derived.hold or "candidate_unavailable",
            ))
        if request.terms_digest != derived.terms_digest:
            raise _refuse(ApprovalRefusal(
                code=TERMS_DIGEST_STALE,
                message="the digest is not the candidate's current one",
                site_id=site.site_id,
                current_digest=derived.terms_digest,
            ))
        # The store compares the named epoch with the key's as it records, so a
        # withdrawal committed during the derivation, or before a delayed
        # request first ran, records nothing.
        result = await store.record_approval(
            key, request.terms_digest, epoch=request.epoch, approved_by=approved_by
        )
        if result is None:
            raise _refuse(ApprovalRefusal(
                code=CANDIDATE_UNAVAILABLE,
                retryable=True,
                message="the key's offers were withdrawn since these terms were "
                "previewed; preview again and approve what it shows",
                site_id=site.site_id,
                reason=WITHDRAWN_DURING_APPROVAL,
            ))
        self._wake()
        return ApproveResponse(
            **_record(result.approval).model_dump(),
            recorded=result.recorded,
            site_id=site.site_id,
        )

    @staticmethod
    def _match(
        sites: Sequence[SiteApprovalDerivation], key: str
    ) -> tuple[SiteApprovalDerivation, DerivedKey | None] | None:
        """The site whose derivation reaches ``key`` and the key's entry there,
        or the site of the listing holding it, with no entry when that site
        derived no candidate for it."""
        holder: SiteApprovalDerivation | None = None
        for site in sites:
            for derived in site.candidates:
                if derived.derivation_key == key:
                    return site, derived
            if holder is None and key in site.listing_keys:
                holder = site
        return None if holder is None else (holder, None)

    async def list(self) -> ApprovalListResponse:
        """Each configured site's approvals, the candidates awaiting one, and
        those held with their reasons; a site whose derivation failed is
        reported as failed, never as having no candidates."""
        store = self._require_store()
        # Read before the terms are derived, so no entry pairs terms derived
        # ahead of a withdrawal with the epoch after it.
        epochs = await store.current_epochs()
        sites = list(await self._derive())
        approvals = await store.approvals()
        attributed: set[int] = set()
        reported: list[SiteApprovals] = []
        for site in sites:
            keys = {derived.derivation_key for derived in site.candidates} | set(site.listing_keys)
            mine = []
            for index, approval in enumerate(approvals):
                if approval.derivation_key in keys:
                    attributed.add(index)
                    mine.append(_record(approval))
            reported.append(SiteApprovals(
                site_id=site.site_id,
                status="failed" if site.failure is not None else "derived",
                reason=site.failure,
                approvals=mine,
                awaiting=[
                    {**derived.entry, "derivation_key": derived.derivation_key,
                     "terms_digest": derived.terms_digest,
                     "epoch": epochs.get(derived.derivation_key, 0)}
                    for derived in site.candidates if derived.awaiting and derived.hold is None
                ],
                held=[
                    {**derived.entry, "derivation_key": derived.derivation_key,
                     "reason": derived.hold}
                    for derived in site.candidates if derived.hold is not None
                ],
            ))
        return ApprovalListResponse(
            mode=self._mode.value,
            sites=reported,
            unmatched_approvals=[
                _record(approval)
                for index, approval in enumerate(approvals) if index not in attributed
            ],
        )


__all__ = [
    "ApprovalDerivationHook",
    "ApprovalRecordStore",
    "DerivedKey",
    "PublicationApprovalRouteError",
    "PublicationApprovalRouteService",
    "SiteApprovalDerivation",
]
