"""The buyer's introduction commands, owned by the mechanism.

Starting an introduction from an accepted run, re-reading it, re-delivering it,
and ending it are the same in every domain, so they live here once and every domain buyer
mounts them, as a mechanism's buyer commands are mounted under
``settlement <mechanism>``. What differs by domain -- how a recorded run is
reloaded under that domain's configuration and registry trust, the calls its
storefront's client makes, the run log, and the buyer's own sinks --
arrives through the context the domain supplies, so this kit depends on no buyer
role package. What is done around those calls is
:mod:`market_contact_exchange.introductions`'.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol

import typer
from market_core.schemas import SettlementPlan
from market_settlement_runtime import derive_obligation_ref
from market_signed_http import RefusalError
from pydantic import BaseModel, ValidationError

from .calls import BuyerIntroductionCalls
from .introductions import BuyerIntroductions, IntroductionPayloadsDeleted
from .routes import IntroductionStart
from .settlement_config import MECHANISM


@dataclass(frozen=True)
class RecoveredIntroductionRun:
    """One accepted run, reloaded by the domain buyer for an introduction command.

    ``calls`` are signed as the buyer, and their answers verified against the
    publisher set the domain resolves. ``deliver`` is the
    buyer's own delivery bound to this deal, or None when the command was not
    asked to deliver. ``record`` appends one event to the run's log.
    """

    negotiation_id: str
    settlement_plan: Mapping[str, Any] | None
    calls: BuyerIntroductionCalls
    record: Callable[..., None]
    deliver: Callable[[Mapping[str, Any]], None] | None = None


class IntroductionCommandContext(Protocol):
    """What a domain buyer supplies to the mechanism's introduction commands."""

    def recover(
        self, run_id: str, config: str | None, *, deliver: bool
    ) -> RecoveredIntroductionRun:
        """Reload ``run_id``; with ``deliver``, build the buyer's sinks first.

        Sinks are built before anything is revealed: a misconfigured sink is
        the operator's own mistake and should surface before anything
        irreversible happens.
        """
        ...


def parse_contact(entries: list[str]) -> dict[str, str]:
    """Read ``key=value`` contact entries, refusing anything else.

    Only the entries' form is checked here: the payload's bounds are the start
    route's, which its request model applies before anything is sent.
    """

    payload: dict[str, str] = {}
    for entry in entries:
        key, separator, value = entry.partition("=")
        if not separator or not key.strip() or not value.strip():
            raise typer.BadParameter("contact entries must be key=value pairs")
        payload[key.strip()] = value.strip()
    return payload


def introduction_obligation_ref(run: RecoveredIntroductionRun) -> str:
    """The accepted run's one introduction obligation, re-derived."""

    if run.settlement_plan is None:
        raise typer.BadParameter("accepted run has no settlement plan")
    plan = SettlementPlan.model_validate(run.settlement_plan)
    if len(plan.obligations) != 1 or plan.obligations[0].mechanism != MECHANISM:
        raise typer.BadParameter("accepted run is not an introduction deal")
    return derive_obligation_ref(
        run.negotiation_id,
        0,
        plan.obligations[0].model_dump(mode="json"),
    )


def _echo(value: Any) -> None:
    typer.echo(json.dumps(value, ensure_ascii=True, sort_keys=True, default=str))


def _answer(model: BaseModel) -> dict[str, Any]:
    """The storefront's answer as it sent it: only the fields it set."""

    return model.model_dump(mode="json", exclude_unset=True)


def _contact_refused(error: ValidationError) -> typer.BadParameter:
    """A start its request model refused, as a usage error on ``--contact``.

    The contact is the one thing the start carries that the operator typed: the
    negotiation and the obligation reference come from the accepted run, whose
    reference derivation already refuses an empty negotiation.
    """

    reasons = "; ".join(detail["msg"] for detail in error.errors())
    return typer.BadParameter(reasons, param_hint="--contact")


@contextmanager
def _reporting_refusal() -> Iterator[None]:
    """Ends the command with the storefront's reason where it refuses the call."""

    try:
        yield
    except RefusalError as refused:
        said = str(refused)
        typer.echo(said if refused.reason == said else f"{said}: {refused.reason}", err=True)
        raise typer.Exit(1) from refused


def _report_deleted(run: RecoveredIntroductionRun, deleted: IntroductionPayloadsDeleted) -> None:
    """Report that the storefront deleted this introduction's contact payloads.

    An outcome, not a failure: the deal stands, but the storefront holds
    neither party's contact any more, so there is nothing to print as a reveal
    and nothing to deliver. Copies this buyer already delivered are untouched.
    """

    run.record(
        "introduction_payloads_deleted",
        obligation_ref=deleted.obligation_ref,
        payloads_deleted_at=deleted.payloads_deleted_at,
    )
    _echo(deleted.outcome())


def create_contact_command_group(
    context_factory: Callable[[], IntroductionCommandContext],
) -> typer.Typer:
    """Build ``introduce``, and ``introduction`` with ``introduction end``, over a
    domain buyer's context."""

    group = typer.Typer(
        no_args_is_help=True,
        help="Introduction-only settlement: exchange contacts after an accepted deal.",
    )

    @group.command("introduce")
    def introduce(
        run_id: str = typer.Option(...),
        contact: list[str] = typer.Option(
            ...,
            "--contact",
            help="Your contact payload as key=value entries (repeatable).",
        ),
        config: str | None = typer.Option(None, "--config"),
    ) -> None:
        """Start the introduction: supply your contact, receive the seller's."""

        context = context_factory()
        payload = parse_contact(contact)
        run = context.recover(run_id, config, deliver=True)
        obligation_ref = introduction_obligation_ref(run)
        try:
            request = IntroductionStart(
                negotiation_id=run.negotiation_id,
                obligation_ref=obligation_ref,
                contact_payload=payload,
            )
        except ValidationError as refused:
            raise _contact_refused(refused) from refused
        try:
            with _reporting_refusal():
                projection = _answer(BuyerIntroductions(run.calls).start(request))
        except IntroductionPayloadsDeleted as deleted:
            _report_deleted(run, deleted)
            return
        run.record("introduction_revealed", obligation_ref=obligation_ref)
        _echo(projection)
        # After the answer is printed: delivery is never fatal, since the
        # reveal is durable and re-readable.
        if run.deliver is not None:
            run.deliver(projection)

    introduction = typer.Typer(
        invoke_without_command=True,
        help="Re-read the revealed introduction, or end it.",
    )

    @introduction.callback()
    def read_introduction(
        ctx: typer.Context,
        run_id: str | None = typer.Option(None, "--run-id"),
        deliver: bool = typer.Option(
            False,
            "--deliver",
            help="Send the introduction to your configured sinks again.",
        ),
        config: str | None = typer.Option(None, "--config"),
    ) -> None:
        """Re-read the revealed introduction; the reveal is durable."""

        if ctx.invoked_subcommand is not None:
            return
        if run_id is None:
            raise typer.BadParameter("a run is required", param_hint="--run-id")
        context = context_factory()
        run = context.recover(run_id, config, deliver=deliver)
        obligation_ref = introduction_obligation_ref(run)
        try:
            with _reporting_refusal():
                projection = _answer(BuyerIntroductions(run.calls).read(obligation_ref))
        except IntroductionPayloadsDeleted as deleted:
            _report_deleted(run, deleted)
            return
        _echo(projection)
        if run.deliver is not None:
            run.deliver(projection)

    @introduction.command("end")
    def end_introduction(
        run_id: str = typer.Option(...),
        config: str | None = typer.Option(None, "--config"),
    ) -> None:
        """End the introduction: the storefront deletes both parties' contacts.

        Ending it again converges. Copies either side already delivered are
        untouched.
        """

        context = context_factory()
        run = context.recover(run_id, config, deliver=False)
        obligation_ref = introduction_obligation_ref(run)
        with _reporting_refusal():
            outcome = BuyerIntroductions(run.calls).end(
                obligation_ref, negotiation_id=run.negotiation_id
            )
        run.record(
            "introduction_ended",
            obligation_ref=obligation_ref,
            payloads_deleted_at=outcome.payloads_deleted_at,
        )
        _echo({"obligation_ref": obligation_ref, "revealed": False, **_answer(outcome)})

    group.add_typer(introduction, name="introduction")
    return group


__all__ = [
    "IntroductionCommandContext",
    "RecoveredIntroductionRun",
    "create_contact_command_group",
    "introduction_obligation_ref",
    "parse_contact",
]
