"""`bare-metal-storefront publish`: one cycle of the storefront's publication loop.

Publication runs inside the storefront as a lifecycle loop over the site
projections it holds. This command is a client of that loop: it runs, or
previews, exactly the cycle the loop's timer runs, through the storefront's
administrator API, whether or not the loops are held, and reports what the
cycle did or would do; or, with ``--abort-all``, closes every open listing as
its seller. Under
``[capacity].publication_approval = "operator"``, ``publish approve`` and
``publish approvals`` are the operator's side of the approval routes. It never
reads or writes the storefront's database and never publishes on its own. It signs and connects as ``admin_cli`` says. See
openspec/specs/storefront-publication/spec.md, "Publication runs as a
controllable storefront lifecycle loop".
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

import typer
from market_capacity_publication.approval_client import (
    SyncPublicationApprovalClient,
    approval_refusal_lines,
    with_approve_commands,
)
from market_capacity_publication.approval_contract import ApproveResponse
from storefront_client import StorefrontClientError

from .admin_cli import storefront_admin_client, storefront_seller_client

#: The publication loop's lifecycle route.
PUBLICATION_ROUTE = "publication"

#: The command line the approve commands this module reports are run with.
_PROGRAM = "bare-metal-storefront"

#: The seller command closing every open listing, as its refusal names it.
ABORT_ALL_COMMAND = "bare-metal-storefront publish --abort-all"


def run_publication_cycle(storefront_url: str | None, *, dry_run: bool) -> dict[str, Any]:
    """Run one publication cycle, or with ``dry_run`` preview one, and return its
    report, each entry awaiting approval carrying its approve command."""
    with storefront_admin_client(storefront_url) as client:
        if dry_run:
            report = client.admin_dry_run_lifecycle_cycle(PUBLICATION_ROUTE)
        else:
            report = client.admin_run_lifecycle_cycle(PUBLICATION_ROUTE)
    actions = [
        with_approve_commands(_PROGRAM, [action], storefront_url)[0]
        if action.get("action") == "awaiting_approval"
        else action
        for action in report.get("actions") or []
    ]
    return {**report, "actions": actions}


@contextlib.contextmanager
def reporting_refusals() -> Iterator[None]:
    """Print a refused approval by its code, naming the current digest, hold or
    failed sites the storefront's signed answer states, and exit with status 1;
    any other failure passes on."""
    try:
        yield
    except StorefrontClientError as exc:
        lines = approval_refusal_lines(exc.body)
        if lines is None:
            raise
        typer.secho("\n".join(lines), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1) from exc


def approve_publication(
    storefront_url: str | None, derivation_key: str, terms_digest: str, epoch: int
) -> ApproveResponse:
    """Approve one derivation key at one terms digest, in the epoch previewed
    with it, as the administrator."""
    with storefront_admin_client(storefront_url) as client:
        return SyncPublicationApprovalClient(client).approve_publication(
            derivation_key, terms_digest, epoch=epoch
        )


def list_publication_approvals(storefront_url: str | None) -> dict[str, Any]:
    """Each site's approvals, awaiting candidates and held ones, each awaiting
    one carrying its approve command."""
    with storefront_admin_client(storefront_url) as client:
        listed = SyncPublicationApprovalClient(client).list_publication_approvals()
    report = listed.model_dump(mode="json")
    for site in report["sites"]:
        site["awaiting"] = with_approve_commands(
            _PROGRAM, site["awaiting"], storefront_url
        )
    return report


def close_all_open_listings(storefront_url: str | None) -> list[str]:
    """Close every open listing as its seller, which reconciliation will not undo.

    A seller's close is durable: no publication cycle reopens it, and an
    administrator's resume re-lists one.
    """
    closed: list[str] = []
    with storefront_seller_client(storefront_url, command=ABORT_ALL_COMMAND) as client:
        while True:
            page = client.list_listings(status="open", limit=200)
            if not page.listings:
                return closed
            for listing in page.listings:
                client.close_listing(listing.listing_id)
                closed.append(listing.listing_id)


__all__ = [
    "PUBLICATION_ROUTE",
    "approve_publication",
    "close_all_open_listings",
    "list_publication_approvals",
    "reporting_refusals",
    "run_publication_cycle",
]
