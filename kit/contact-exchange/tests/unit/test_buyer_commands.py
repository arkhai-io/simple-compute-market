"""The mechanism's buyer introduction commands over an injected domain context.

The context hands each command a recording stand-in for the calls a buyer's storefront
client supplies, so these tests see what the commands call, what they refuse before
calling, and how they report the storefront's answers.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import typer
from market_contact_exchange import (
    INTRODUCTION_PAYLOADS_DELETED,
    MECHANISM,
    ContactSettlementConfig,
    RecoveredIntroductionRun,
    contact_accepted_obligation_builder,
    create_contact_command_group,
)
from market_core.schemas import SettlementPlan, derive_settlement_option_id
from market_identity import Identity, IdentityScheme
from market_settlement_runtime import derive_obligation_ref
from market_signed_http import RefusalError
from typer.testing import CliRunner

BUYER = Identity(scheme=IdentityScheme.EIP191, identifier="0x" + "11" * 20)
SELLER = Identity(scheme=IdentityScheme.EIP191, identifier="0x" + "22" * 20)
DELETED_AT = "2026-10-01T12:00:00Z"
#: The deleted outcome as the storefront serves it.
DELETED = {"code": INTRODUCTION_PAYLOADS_DELETED, "payloads_deleted_at": DELETED_AT}


def _plan() -> tuple[dict[str, Any], str]:
    params = {
        "profile": "default",
        "channel": "email",
        "terms": "Quoted per engagement.",
        "claimant_principal": SELLER.model_dump(mode="json"),
    }
    option = {
        "option_id": derive_settlement_option_id(
            settlement={"schema": "contact-exchange.v1", **params}
        ),
        "settlement": {"schema": "contact-exchange.v1", **params},
    }

    artifacts = contact_accepted_obligation_builder(
        ContactSettlementConfig(),
        option,
        {"buyer_principal": BUYER, "seller_principal": SELLER, "expiration_unix": 4_000_000_000},
    )
    plan = SettlementPlan.model_validate(
        {"obligations": [artifacts.obligation], "service_terms": dict(artifacts.service_terms)}
    )
    ref = derive_obligation_ref("neg-1", 0, plan.obligations[0].model_dump(mode="json"))
    return plan.model_dump(mode="json"), ref


def _reveal(ref: str) -> dict[str, Any]:
    """The reveal as the storefront serves it to the buyer, with no retention."""

    return {
        "obligation_ref": ref,
        "mechanism": MECHANISM,
        "revealed": True,
        "introduction": {"listing_id": "listing-1"},
        "counterparty_contact": {"email": "seller@example.test"},
    }


class Storefront:
    """``BuyerIntroductionCalls`` answering each call as the storefront would, or raising
    ``refusal`` for every one."""

    def __init__(self, ref: str, refusal: RefusalError | None = None) -> None:
        self.ref = ref
        self.refusal = refusal
        self.calls: list[tuple[Any, ...]] = []

    def start_introduction(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._answer(_reveal(self.ref), "start", body)

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]:
        return self._answer(_reveal(self.ref), "read", obligation_ref)

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._answer(dict(DELETED), "end", obligation_ref, body)

    def _answer(self, answer: dict[str, Any], *call: Any) -> dict[str, Any]:
        self.calls.append(call)
        if self.refusal is not None:
            raise self.refusal
        return answer


def _refusal(status: int, body: Any) -> RefusalError:
    return RefusalError(
        f"start_introduction was refused with HTTP {status}",
        operation_id="start_introduction", status=status, body=body,
    )


class Context:
    def __init__(
        self, *, refusal: RefusalError | None = None, failing_sink: bool = False
    ) -> None:
        self.plan, self.ref = _plan()
        self.storefront = Storefront(self.ref, refusal)
        self.failing_sink = failing_sink
        self.events: list[tuple[str, dict]] = []
        self.delivered: list[Any] = []
        self.recovered_with_delivery: list[bool] = []

    def recover(self, run_id: str, config: str | None, *, deliver: bool) -> RecoveredIntroductionRun:
        self.recovered_with_delivery.append(deliver)

        def deliver_copy(projection):
            if self.failing_sink:
                # A domain's delivery reports failures itself and never raises.
                self.delivered.append("failed")
                return
            self.delivered.append(projection)

        return RecoveredIntroductionRun(
            negotiation_id="neg-1",
            settlement_plan=self.plan,
            calls=self.storefront,
            record=lambda name, **fields: self.events.append((name, fields)),
            deliver=deliver_copy if deliver else None,
        )


def _app(context: Context) -> typer.Typer:
    app = typer.Typer()
    app.add_typer(create_contact_command_group(lambda: context), name="contact")
    return app


def _introduce(context: Context, *contact: str):
    arguments = ["contact", "introduce", "--run-id", "run-1"]
    for entry in contact:
        arguments += ["--contact", entry]
    return CliRunner().invoke(_app(context), arguments)


def test_introduce_starts_records_and_delivers_after_printing() -> None:
    context = Context()
    result = _introduce(context, "email=buyer@example.com")
    assert result.exit_code == 0, result.output
    # Printed as the storefront answered it: no field it did not send.
    assert json.loads(result.output) == _reveal(context.ref)
    assert context.storefront.calls == [
        (
            "start",
            {
                "negotiation_id": "neg-1",
                "obligation_ref": context.ref,
                "contact_payload": {"email": "buyer@example.com"},
            },
        )
    ]
    assert context.events == [("introduction_revealed", {"obligation_ref": context.ref})]
    assert context.delivered == [_reveal(context.ref)]
    assert context.recovered_with_delivery == [True]


def test_a_malformed_contact_is_refused_before_anything_is_recovered() -> None:
    context = Context()
    result = _introduce(context, "email")
    assert result.exit_code != 0
    assert context.recovered_with_delivery == []
    assert context.storefront.calls == []


@pytest.mark.parametrize(
    "contact",
    [
        pytest.param([f"k{index}=v" for index in range(17)], id="17 entries"),
        pytest.param(["email=" + "x" * 513], id="a 513-character value"),
    ],
)
def test_a_contact_over_the_payload_bounds_is_a_usage_error_with_nothing_sent(
    contact: list[str],
) -> None:
    context = Context()
    result = _introduce(context, *contact)
    assert result.exit_code == 2, result.output
    assert "--contact" in result.output
    assert context.storefront.calls == []
    assert context.events == []
    assert context.delivered == []


def test_a_deleted_introduction_is_reported_and_exits_successfully() -> None:
    context = Context(refusal=_refusal(410, {"detail": DELETED}))
    result = _introduce(context, "email=b@example.com")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "obligation_ref": context.ref,
        "revealed": False,
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "payloads_deleted_at": DELETED_AT,
    }
    assert context.events == [
        (
            "introduction_payloads_deleted",
            {"obligation_ref": context.ref, "payloads_deleted_at": DELETED_AT},
        )
    ]
    assert context.delivered == []


def test_a_deleted_introduction_read_is_reported_with_nothing_delivered() -> None:
    context = Context(refusal=_refusal(410, {"detail": DELETED}))
    result = CliRunner().invoke(
        _app(context), ["contact", "introduction", "--run-id", "run-1", "--deliver"]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["code"] == INTRODUCTION_PAYLOADS_DELETED
    assert [name for name, _ in context.events] == ["introduction_payloads_deleted"]
    assert context.delivered == []


@pytest.mark.parametrize(
    "command",
    [
        ("introduce", "--contact", "email=b@example.com"),
        ("introduction",),
        ("introduction", "end"),
    ],
    ids=["introduce", "read", "end"],
)
def test_any_other_refusal_fails_the_command_with_the_storefront_s_reason(command) -> None:
    context = Context(refusal=_refusal(409, {"detail": "not revealed"}))
    result = CliRunner().invoke(_app(context), ["contact", *command, "--run-id", "run-1"])
    assert result.exit_code == 1
    assert "not revealed" in result.stderr
    assert result.stdout == ""
    assert context.events == []
    assert context.delivered == []


def test_reading_sends_the_read_and_delivers_only_when_asked() -> None:
    context = Context()
    plain = CliRunner().invoke(_app(context), ["contact", "introduction", "--run-id", "run-1"])
    assert plain.exit_code == 0, plain.output
    assert json.loads(plain.output) == _reveal(context.ref)
    assert context.delivered == []
    again = CliRunner().invoke(
        _app(context), ["contact", "introduction", "--run-id", "run-1", "--deliver"]
    )
    assert again.exit_code == 0, again.output
    assert context.delivered == [_reveal(context.ref)]
    assert context.recovered_with_delivery == [False, True]
    assert context.storefront.calls == [("read", context.ref)] * 2


def test_a_failing_sink_leaves_the_reveal_printed() -> None:
    context = Context(failing_sink=True)
    result = _introduce(context, "email=b@example.com")
    assert result.exit_code == 0
    assert json.loads(result.output)["revealed"] is True


def test_a_run_that_is_not_an_introduction_is_refused() -> None:
    context = Context()
    context.plan = {"obligations": [], "service_terms": {}}
    result = CliRunner().invoke(_app(context), ["contact", "introduction", "--run-id", "run-1"])
    assert result.exit_code == 2, result.output
    assert "not an introduction deal" in result.output
    assert context.storefront.calls == []


def test_introduction_end_ends_the_run_s_introduction_and_prints_the_deleted_outcome() -> None:
    context = Context()
    result = CliRunner().invoke(_app(context), ["contact", "introduction", "end", "--run-id", "run-1"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "obligation_ref": context.ref,
        "revealed": False,
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "payloads_deleted_at": DELETED_AT,
    }
    assert context.storefront.calls == [("end", context.ref, {"negotiation_id": "neg-1"})]
    assert context.events == [
        (
            "introduction_ended",
            {"obligation_ref": context.ref, "payloads_deleted_at": DELETED_AT},
        )
    ]
    # Ending builds no sinks: nothing is delivered.
    assert context.recovered_with_delivery == [False]
    assert context.delivered == []


def test_introduction_end_refuses_a_run_that_is_not_an_introduction() -> None:
    context = Context()
    context.plan = {"obligations": [], "service_terms": {}}
    result = CliRunner().invoke(_app(context), ["contact", "introduction", "end", "--run-id", "run-1"])
    assert result.exit_code == 2, result.output
    assert "not an introduction deal" in result.output
    assert context.storefront.calls == []


def test_reading_an_introduction_names_its_run() -> None:
    context = Context()
    result = CliRunner().invoke(_app(context), ["contact", "introduction"])
    assert result.exit_code != 0
    assert "--run-id" in result.output
    assert context.recovered_with_delivery == []
