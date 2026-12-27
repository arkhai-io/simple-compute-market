"""Top-level `market-storefront publish` command.

Publication runs inside the storefront as a lifecycle loop: each cycle derives
listings from what the configured sites declare, publishes new ones, refreshes
terms, closes what no longer has a source, and reopens what reconciliation
closed. This command is a client of that loop. It runs or previews one cycle,
or withdraws every open listing, through the storefront's own API; it never
reads the storefront's database and never publishes on its own. Under
``[capacity].publication_approval = "operator"``, ``publish approve`` and
``publish approvals`` are the operator's side of the approval routes.

Terms of sale come only from durable sources — a pool's pricing hint, the
storefront's per-pool override, and ``[pricing]`` configuration — because the
loop re-derives them on every cycle and a term supplied to one command could not
be reproduced.
"""

from __future__ import annotations

import json
from typing import Any

import typer
from market_capacity_publication.approval_client import (
    SyncPublicationApprovalClient,
    approval_refusal_lines,
    approve_command,
    with_approve_commands,
)
from rich import box
from rich.console import Console
from rich.table import Table
from storefront_client import StorefrontClientError, SyncStorefrontClient

from .cli_common import (
    STOREFRONT_FAILURES,
    resolve_storefront_url,
    seller_client,
    storefront_failure_message,
)
from .cli_common import admin_client

PUBLICATION_LOOP = "publication"

#: The command line the approve commands this module prints are run with.
_PROGRAM = "market-storefront"

#: The seller command closing every open listing, as its refusal names it.
ABORT_ALL_COMMAND = "market-storefront publish --abort-all"


def _resolve_url(storefront_url: str | None) -> str:
    return resolve_storefront_url(storefront_url, default_port=8001)


def _admin_client(base_url: str) -> SyncStorefrontClient:
    return admin_client(base_url)


def _seller_client(base_url: str) -> SyncStorefrontClient:
    return seller_client(base_url, command=ABORT_ALL_COMMAND)


def run_cycle(base_url: str, *, dry_run: bool) -> dict[str, Any]:
    """Run or preview one cycle of the storefront's publication loop."""
    with _admin_client(base_url) as client:
        if dry_run:
            return client.admin_dry_run_lifecycle_cycle(PUBLICATION_LOOP)
        return client.admin_run_lifecycle_cycle(PUBLICATION_LOOP)


def close_all_open_listings(base_url: str) -> list[str]:
    """Seller-close every open listing, which reconciliation will not undo."""
    closed: list[str] = []
    with _seller_client(base_url) as client:
        while True:
            page = client.list_listings(status="open", limit=200)
            if not page.listings:
                return closed
            for listing in page.listings:
                client.close_listing(listing.listing_id)
                closed.append(listing.listing_id)


def _print_cycle(
    console: Console, result: dict[str, Any], storefront_url: str | None = None
) -> None:
    title = "Publication cycle (dry run)" if result.get("dry_run") else "Publication cycle"
    table = Table(title=title, box=box.SIMPLE)
    table.add_column("Action")
    table.add_column("Listing / source")
    table.add_column("Reason")
    for action in result.get("actions") or []:
        subject = action.get("listing_id") or action.get("source") or {
            key: action[key]
            for key in ("site_id", "pool_id", "resource_id")
            if key in action
        }
        table.add_row(
            str(action.get("action")),
            str(subject),
            str(action.get("reason") or ""),
        )
    console.print(table)
    _print_awaiting(result, storefront_url)
    counts = result.get("counts") or {}
    console.print(
        ", ".join(f"{name}: {count}" for name, count in counts.items())
        or "Nothing to do."
    )


def _print_awaiting(result: dict[str, Any], storefront_url: str | None) -> None:
    """Each candidate or listing change waiting for approval, with what an
    operator reads before approving and the command that approves it, at the
    storefront the preview named. Printed as plain lines, so a key or digest is
    never wrapped or truncated."""
    awaiting = [
        action for action in result.get("actions") or []
        if action.get("action") == "awaiting_approval"
    ]
    if not awaiting:
        return
    typer.echo("Awaiting approval:")
    for entry in awaiting:
        source = ", ".join(
            f"{label} {entry[key]}"
            for label, key in (
                ("site", "site_id"),
                ("pool", "pool_id"),
                ("resource", "physical_resource_id"),
                ("listing", "listing_id"),
            )
            if entry.get(key) is not None
        )
        typer.echo(f"  {source}")
        typer.echo(f"    derivation key: {entry['derivation_key']}")
        digest = entry.get("pending_digest") or entry["terms_digest"]
        if "pending_digest" in entry:
            typer.echo(f"    approved digest: {entry['approved_digest']}")
            typer.echo(f"    pending digest: {digest}")
            typer.echo(f"    differing fields: {', '.join(entry['fields'])}")
        else:
            typer.echo(f"    terms digest: {digest}")
        typer.echo(f"    epoch: {entry['epoch']}")
        typer.echo(f"    identity and terms: {json.dumps(entry['terms'], sort_keys=True)}")
        typer.echo(
            f"    approve: {approve_command(_PROGRAM, entry, storefront_url)}"
        )


def approve_publication(
    base_url: str, derivation_key: str, terms_digest: str, epoch: int
) -> Any:
    """Approve one derivation key at one terms digest, in the epoch previewed
    with it, as the operator."""
    with _admin_client(base_url) as client:
        return SyncPublicationApprovalClient(client).approve_publication(
            derivation_key, terms_digest, epoch=epoch
        )


def list_publication_approvals(base_url: str) -> Any:
    """Each site's approvals, awaiting candidates and held ones."""
    with _admin_client(base_url) as client:
        return SyncPublicationApprovalClient(client).list_publication_approvals()


def _emit(value: Any) -> None:
    typer.echo(json.dumps(value.model_dump(mode="json"), indent=2, sort_keys=True))


def _emit_approvals(listed: Any, storefront_url: str | None) -> None:
    report = listed.model_dump(mode="json")
    for site in report["sites"]:
        site["awaiting"] = with_approve_commands(
            _PROGRAM, site["awaiting"], storefront_url
        )
    typer.echo(json.dumps(report, indent=2, sort_keys=True))


def _failed(exc: Exception) -> typer.Exit:
    """Print why a request failed: a refused approval by its code, naming the
    current digest, hold or failed sites the storefront's signed answer states."""
    lines = approval_refusal_lines(
        exc.body if isinstance(exc, StorefrontClientError) else None
    )
    if lines is None:
        typer.secho(storefront_failure_message(exc), err=True, fg=typer.colors.RED)
    else:
        typer.secho("\n".join(lines), err=True, fg=typer.colors.RED)
    return typer.Exit(code=1)


_STOREFRONT_URL = typer.Option(
    None,
    "--storefront-url",
    "-a",
    help="Storefront base URL (default: base_url from storefront.toml).",
)


def _base_url(context: typer.Context, storefront_url: str | None) -> str:
    """The storefront a subcommand talks to: its own ``--storefront-url``, else
    the one given to ``publish``."""
    return _resolve_url(storefront_url or context.obj)


def register(app: typer.Typer) -> None:
    """Register the top-level `market-storefront publish` command and its
    approval subcommands."""
    publish_app = typer.Typer()

    @publish_app.callback(invoke_without_command=True)
    def publish(
        context: typer.Context,
        dry_run: bool = typer.Option(
            False,
            "--dry-run",
            help="Report what one publication cycle would do, and do none of it.",
        ),
        abort_all: bool = typer.Option(
            False,
            "--abort-all",
            help=(
                "Close every open listing as the seller. Reconciliation does not "
                "reopen a listing its seller closed; resume one to re-list it."
            ),
        ),
        storefront_url: str | None = _STOREFRONT_URL,
    ) -> None:
        """Run, or preview, one cycle of the storefront's publication loop."""
        context.obj = storefront_url
        if context.invoked_subcommand is not None:
            if dry_run or abort_all:
                raise typer.BadParameter(
                    "--dry-run and --abort-all do not apply to "
                    f"`publish {context.invoked_subcommand}`"
                )
            return
        console = Console()
        if abort_all and dry_run:
            raise typer.BadParameter("--abort-all cannot be combined with --dry-run")
        base_url = _resolve_url(storefront_url)
        try:
            if abort_all:
                closed = close_all_open_listings(base_url)
                console.print(f"Closed {len(closed)} listing(s).")
                return
            _print_cycle(console, run_cycle(base_url, dry_run=dry_run), storefront_url)
        except STOREFRONT_FAILURES as exc:
            typer.secho(storefront_failure_message(exc), err=True, fg=typer.colors.RED)
            raise typer.Exit(code=1) from exc

    @publish_app.command("approve")
    def approve(
        context: typer.Context,
        derivation_key: str = typer.Argument(
            ..., help="The candidate's derivation key, as a preview reports it."
        ),
        terms: str = typer.Option(
            ...,
            "--terms",
            help="The terms digest being approved: sha256: and 64 hex digits.",
        ),
        epoch: int = typer.Option(
            ...,
            "--epoch",
            min=0,
            help="The withdrawal epoch previewed with those terms.",
        ),
        storefront_url: str | None = _STOREFRONT_URL,
    ) -> None:
        """Approve a candidate's current terms, so publication may offer them."""
        try:
            _emit(approve_publication(
                _base_url(context, storefront_url), derivation_key, terms, epoch
            ))
        except STOREFRONT_FAILURES as exc:
            raise _failed(exc) from exc

    @publish_app.command("approvals")
    def approvals(
        context: typer.Context,
        storefront_url: str | None = _STOREFRONT_URL,
    ) -> None:
        """List each site's approvals and the candidates awaiting or held."""
        try:
            _emit_approvals(
                list_publication_approvals(_base_url(context, storefront_url)),
                storefront_url or context.obj,
            )
        except STOREFRONT_FAILURES as exc:
            raise _failed(exc) from exc

    app.add_typer(publish_app, name="publish")
