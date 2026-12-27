"""Typed publication approval methods over a storefront client's generic transport.

The core storefront client carries no market's vocabulary, so these methods wrap
its market-neutral ``authenticated_request``. ``PublicationApprovalClient``
wraps the async client and ``SyncPublicationApprovalClient`` the sync one, with
identical method signatures. Operations and resources come from
``approval_contract``, the module the storefront's binding admits them with.
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from typing import Any, Protocol

from .approval_contract import (
    ADMIN_ROLE,
    APPROVE_OPERATION,
    LIST_OPERATION,
    PUBLICATION_APPROVALS_PATH,
    ApprovalListResponse,
    ApproveResponse,
    approval_resource,
)


class _Transport(Protocol):
    def authenticated_request(self, method: str, path: str, **kwargs: Any) -> Any: ...


def _approve(
    derivation_key: str, terms_digest: str, epoch: int
) -> tuple[tuple, dict[str, Any]]:
    body = {"derivation_key": derivation_key, "terms_digest": terms_digest, "epoch": epoch}
    return ("POST", PUBLICATION_APPROVALS_PATH), {
        "role": ADMIN_ROLE, "operation": APPROVE_OPERATION,
        "resource": approval_resource(derivation_key), "body": body,
    }


def _list() -> tuple[tuple, dict[str, Any]]:
    return ("GET", PUBLICATION_APPROVALS_PATH), {
        "role": ADMIN_ROLE, "operation": LIST_OPERATION, "resource": None,
    }


class PublicationApprovalClient:
    """Publication approval methods over an async storefront client."""

    def __init__(self, client: _Transport) -> None:
        self._client = client

    async def approve_publication(
        self,
        derivation_key: str,
        terms_digest: str,
        *,
        epoch: int,
        request_id: str | None = None,
    ) -> ApproveResponse:
        """Approve one derivation key at its candidate's current terms digest,
        in the withdrawal epoch reported beside it.

        A refusal raises the transport's error carrying the route's
        ``ApprovalRefusal``: ``candidate_unknown`` (404),
        ``candidate_unavailable`` (503, retryable), ``terms_digest_malformed``
        (422), or ``terms_digest_stale`` (409) naming the current digest.
        """
        args, kwargs = _approve(derivation_key, terms_digest, epoch)
        return ApproveResponse.model_validate(
            await self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )

    async def list_publication_approvals(
        self, *, request_id: str | None = None
    ) -> ApprovalListResponse:
        args, kwargs = _list()
        return ApprovalListResponse.model_validate(
            await self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )


class SyncPublicationApprovalClient:
    """Publication approval methods over a sync storefront client."""

    def __init__(self, client: _Transport) -> None:
        self._client = client

    def approve_publication(
        self,
        derivation_key: str,
        terms_digest: str,
        *,
        epoch: int,
        request_id: str | None = None,
    ) -> ApproveResponse:
        """Approve one derivation key at its candidate's current terms digest;
        see ``PublicationApprovalClient.approve_publication``."""
        args, kwargs = _approve(derivation_key, terms_digest, epoch)
        return ApproveResponse.model_validate(
            self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )

    def list_publication_approvals(
        self, *, request_id: str | None = None
    ) -> ApprovalListResponse:
        args, kwargs = _list()
        return ApprovalListResponse.model_validate(
            self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )


def approve_command(
    program: str, entry: Mapping[str, Any], storefront_url: str | None = None
) -> str:
    """The command approving an awaiting ``entry`` as it was reported, at the
    storefront ``storefront_url`` names when the report came from one."""
    digest = entry.get("pending_digest") or entry["terms_digest"]
    command = (
        f"{program} publish approve {shlex.quote(entry['derivation_key'])} "
        f"--terms {digest} --epoch {entry['epoch']}"
    )
    if storefront_url:
        command += f" --storefront-url {shlex.quote(storefront_url)}"
    return command


def with_approve_commands(
    program: str,
    entries: list[dict[str, Any]],
    storefront_url: str | None = None,
) -> list[dict[str, Any]]:
    """``entries``, each one awaiting approval carrying the command that
    approves it as ``approve_command``."""
    return [
        {**entry, "approve_command": approve_command(program, entry, storefront_url)}
        for entry in entries
    ]


def approval_refusal_lines(body: Any) -> list[str] | None:
    """What a command prints for a refused approval, from the storefront's
    signed answer ``body``: its code, whether to retry, and the current digest,
    site, hold or failed sites it names; ``None`` for any other answer."""
    detail = body.get("detail") if isinstance(body, Mapping) else None
    if not (isinstance(detail, Mapping) and detail.get("code")):
        return None
    retry = ", retryable" if detail.get("retryable") else ""
    lines = [f"Refused: {detail['code']}{retry}: {detail.get('message', '')}"]
    for label, key in (
        ("current terms digest", "current_digest"),
        ("site", "site_id"),
        ("reason", "reason"),
    ):
        if detail.get(key):
            lines.append(f"{label}: {detail[key]}")
    lines.extend(
        f"failed site {site['site_id']}: {site['reason']}"
        for site in detail.get("failed_sites") or ()
    )
    return lines


__all__ = [
    "PublicationApprovalClient",
    "SyncPublicationApprovalClient",
    "approval_refusal_lines",
    "approve_command",
    "with_approve_commands",
]
