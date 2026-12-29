"""Domain-neutral state and evidence helpers for complete market deals."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable

import httpx
import pytest

#: How long a client a scenario keeps holds an idle connection. A service closes
#: one idle for five seconds, its server's default, and httpx keeps one as
#: long by default, so a request sent about then meets a connection the server is
#: closing and fails with no answer, whether or not it may be sent again.
IDLE_CONNECTION_SECONDS = 2.0


def kept_transport() -> httpx.HTTPTransport:
    """The transport of a service client kept between stages: it drops an idle
    connection before the service does. httpx reads no proxy
    from the environment for a client given its transport."""
    return httpx.HTTPTransport(limits=httpx.Limits(keepalive_expiry=IDLE_CONNECTION_SECONDS))


class DealStage(str, Enum):
    """Observable stages every deployable market domain must prove."""

    DISCOVERY = "discovery"
    NEGOTIATION = "negotiation"
    SETTLEMENT = "settlement"
    DELIVERY = "delivery"
    TEARDOWN = "teardown"


_STAGE_ORDER = tuple(DealStage)


@dataclass
class DomainDealState:
    """Schema-opaque state shared by VM, API-credit, and bare-metal scenarios.

    Stable market identities live in named fields. Domain results remain opaque in
    ``delivery`` and ``teardown`` so shared test machinery never guesses a VM host,
    API key, Physical Resource, site, executor, or provider object.
    """

    domain_identity: str
    listing_id: str | None = None
    negotiation_id: str | None = None
    settlement_id: str | None = None
    fulfillment_ref: str | None = None
    delivery: Any | None = None
    teardown: Any | None = None
    _completed: list[DealStage] = field(default_factory=list)

    def complete(self, stage: DealStage, **bindings: Any) -> None:
        """Record one stage in order without interpreting domain payloads."""

        expected = _STAGE_ORDER[len(self._completed)] if len(self._completed) < len(
            _STAGE_ORDER
        ) else None
        if stage is not expected:
            raise AssertionError(
                f"{self.domain_identity} deal stage {stage.value!r} arrived while "
                f"{getattr(expected, 'value', None)!r} was expected"
            )
        for name, value in bindings.items():
            if not hasattr(self, name):
                raise AttributeError(f"DomainDealState has no binding {name!r}")
            current = getattr(self, name)
            if current is not None and current != value:
                raise AssertionError(
                    f"{self.domain_identity} deal changed {name} from "
                    f"{current!r} to {value!r}"
                )
            setattr(self, name, value)
        self._completed.append(stage)

    def assert_complete(self) -> None:
        """Require discovery through domain-defined teardown evidence."""

        if tuple(self._completed) != _STAGE_ORDER:
            missing = [stage.value for stage in _STAGE_ORDER if stage not in self._completed]
            raise AssertionError(
                f"{self.domain_identity} deal is incomplete; missing stages={missing}"
            )


def require_state(state: object, *fields: str) -> None:
    """Skip a dependent scenario stage when an earlier state field is absent."""

    for name in fields:
        value = getattr(state, name, None)
        if not value:
            pytest.skip(
                f"Prerequisite not satisfied: {type(state).__name__}.{name} is "
                f"{value!r}. An earlier stage likely failed."
            )


def ordered_event_groups(
    events: Iterable[dict[str, Any]],
    *event_groups: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Return one event from each ordered public-mechanism boundary group."""

    remaining = iter(events)
    matched: list[dict[str, Any]] = []
    for expected in event_groups:
        if not expected:
            raise ValueError("event group cannot be empty")
        for event in remaining:
            if event.get("event") in expected:
                matched.append(event)
                break
        else:
            seen = [event.get("event") for event in matched]
            raise AssertionError(
                f"run did not emit one of {expected!r} after ordered events {seen!r}"
            )
    return matched


def ordered_events(
    events: Iterable[dict[str, Any]],
    *event_names: str,
) -> list[dict[str, Any]]:
    """Return named run events in order, failing on an absent lifecycle boundary."""

    return ordered_event_groups(events, *((name,) for name in event_names))


#: Credential-shaped runs masked out of any process output copied into test
#: evidence: long hexadecimal (wallet keys, 0x-prefixed material) and long
#: opaque base64url (issued API-credit secrets, ed25519 keys). Deliberately
#: wider than the material actually expected — over-masking costs a reader
#: nothing, under-masking writes a key into CI output forever.
_CREDENTIAL_SHAPED = re.compile(
    r"(0x)?[0-9a-fA-F]{32,}|[A-Za-z0-9_-]{32,}",
)


def _redacted(text: str, *, limit: int = 1200) -> str:
    """Mask credential-shaped runs in process output, then tail it.

    A command that refuses before writing its first run-log event leaves its
    reason only on stderr, and withholding stderr entirely left three
    consecutive runs unable to say which refusal fired. Masking is what makes
    that output safe to quote; the refusals themselves name config keys and
    mechanism IDs, which survive masking intact.
    """
    if not text:
        return "<empty>"
    return _CREDENTIAL_SHAPED.sub("<redacted>", text)[-limit:]


def assert_market_run_succeeded(run: Any, *, command: str) -> None:
    """Report a bounded, secret-safe CLI failure without domain assumptions."""

    if run.returncode == 0:
        return
    events = run.events_or_empty()
    if events:
        detail = f"run events={[event.get('event', '?') for event in events]!r}"
    else:
        detail = (
            "no run-log was written, so the command failed before emitting its "
            "first event"
        )
    raise AssertionError(
        f"{command} failed rc={run.returncode}; {detail}.\n"
        f"{_terminal_event_detail(events)}"
        f"stderr (redacted tail): {_redacted(run.stderr())}\n"
        "Full role-scoped process output is not copied into test evidence: it "
        "may contain a transient domain credential."
    )


#: How many trailing run-log events to quote in full.
_TERMINAL_EVENT_TAIL = 3


def _terminal_event_detail(events: list[Any]) -> str:
    """Quote the last few run-log events, not just their names.

    The name list says which phase was reached and nothing about why it
    stopped. Every field that answers "why" travels in the event *body*:
    a `settlement_poll` carries the seller's terminal status, `run_ended`
    carries the outcome and error, and a `*_failed` event carries its
    reason. A poll that returns `failed` therefore looked identical in the
    failure message to one that timed out, and identifying which cost a
    run.

    Deliberately domain-neutral -- no key is named, the trailing events are
    quoted whatever they are -- and redacted on the same terms as stderr,
    because a terminal settlement body can carry issued credentials.
    """
    if not events:
        return ""
    tail = events[-_TERMINAL_EVENT_TAIL:]
    try:
        rendered = json.dumps(tail, sort_keys=True, default=str)
    except (TypeError, ValueError):
        rendered = repr(tail)
    return f"last events (redacted): {_redacted(rendered)}\n"
