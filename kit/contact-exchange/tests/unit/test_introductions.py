"""What the mechanism does around each party's introduction calls: what it refuses before
calling, and what it makes of the answers."""

from __future__ import annotations

from typing import Any

import pytest
from market_signed_http import RefusalError
from pydantic import ValidationError

from market_contact_exchange import (
    INTRODUCTION_PAYLOADS_DELETED,
    MECHANISM,
    BuyerIntroductions,
    IntroductionPayloadsDeleted,
    IntroductionStart,
    OperatorIntroductions,
    SellerIntroductions,
)

REF = "ab" * 32
DELETED_AT = "2026-10-01T12:00:00Z"
DELETED = {"code": INTRODUCTION_PAYLOADS_DELETED, "payloads_deleted_at": DELETED_AT}
REVEALED = {
    "obligation_ref": REF,
    "mechanism": MECHANISM,
    "revealed": True,
    "introduction": {"listing_id": "listing-1"},
    "counterparty_contact": {"email": "party@example.test"},
}


class Calls:
    """Every party's calls: each is recorded, and answered ``answer`` or raises it."""

    def __init__(self, answer: Any) -> None:
        self.made: list[tuple[Any, ...]] = []
        self._answer = answer

    def _record(self, *call: Any) -> dict[str, Any]:
        self.made.append(call)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer

    def start_introduction(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._record("start", body)

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]:
        return self._record("read", obligation_ref)

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._record("end", obligation_ref, body)

    def delete_introduction_payloads(self, obligation_ref: str) -> dict[str, Any]:
        return self._record("delete", obligation_ref)


def _refusal(status: int, body: Any) -> RefusalError:
    return RefusalError(f"refused with HTTP {status}", operation_id="any", status=status, body=body)


def _start(calls: Calls, reference: str = REF) -> Any:
    return BuyerIntroductions(calls).start(
        IntroductionStart(
            negotiation_id="neg-1", obligation_ref=reference, contact_payload={"email": "b@example.test"}
        )
    )


REVEALS = [
    pytest.param(_start, id="buyer-start"),
    pytest.param(lambda calls: BuyerIntroductions(calls).read(REF), id="buyer-read"),
    pytest.param(lambda calls: SellerIntroductions(calls).read(REF), id="seller-read"),
]


@pytest.mark.parametrize("reveal", REVEALS)
def test_a_reveal_is_the_storefront_s_answer_and_no_member_it_left_out(reveal) -> None:
    assert reveal(Calls(REVEALED)).model_dump(exclude_unset=True) == REVEALED


@pytest.mark.parametrize("party", [BuyerIntroductions, SellerIntroductions])
def test_either_party_ends_an_introduction(party) -> None:
    calls = Calls(DELETED)

    assert party(calls).end(REF, negotiation_id="neg-1").model_dump() == DELETED
    assert calls.made == [("end", REF, {"negotiation_id": "neg-1"})]


@pytest.mark.parametrize(("redacted", "deleted_at"), [(True, DELETED_AT), (False, None)], ids=["deleted", "never-revealed"])
def test_an_operator_deletes_an_introduction_s_payloads(redacted, deleted_at) -> None:
    answer = {"obligation_ref": REF, "redacted": redacted, "payloads_deleted_at": deleted_at}
    calls = Calls(answer)

    assert OperatorIntroductions(calls).delete_payloads(REF).model_dump() == answer
    assert calls.made == [("delete", REF)]


@pytest.mark.parametrize("reference", ["", "AB" * 32, "ab" * 31, "ab" * 33, "g" * 64, "ab" * 32 + "\n", "../" + "a" * 61])
@pytest.mark.parametrize(
    "act",
    [
        pytest.param(_start, id="buyer-start"),
        pytest.param(lambda calls, ref: BuyerIntroductions(calls).read(ref), id="buyer-read"),
        pytest.param(lambda calls, ref: BuyerIntroductions(calls).end(ref, negotiation_id="neg-1"), id="buyer-end"),
        pytest.param(lambda calls, ref: SellerIntroductions(calls).read(ref), id="seller-read"),
        pytest.param(lambda calls, ref: SellerIntroductions(calls).end(ref, negotiation_id="neg-1"), id="seller-end"),
        pytest.param(lambda calls, ref: OperatorIntroductions(calls).delete_payloads(ref), id="operator-delete"),
    ],
)
def test_a_malformed_obligation_reference_is_refused_with_nothing_sent(act, reference) -> None:
    calls = Calls(REVEALED)

    with pytest.raises(ValidationError):
        act(calls, reference)

    assert calls.made == []


@pytest.mark.parametrize("party", [BuyerIntroductions, SellerIntroductions])
def test_an_end_naming_no_negotiation_is_refused_with_nothing_sent(party) -> None:
    calls = Calls(DELETED)

    with pytest.raises(ValidationError):
        party(calls).end(REF, negotiation_id="")

    assert calls.made == []


@pytest.mark.parametrize("reveal", REVEALS)
def test_a_deleted_introduction_is_an_outcome(reveal) -> None:
    with pytest.raises(IntroductionPayloadsDeleted) as deleted:
        reveal(Calls(_refusal(410, {"detail": DELETED})))

    assert deleted.value.outcome() == {"obligation_ref": REF, "revealed": False, **DELETED}


@pytest.mark.parametrize("reveal", REVEALS)
@pytest.mark.parametrize(
    "refusal",
    [
        _refusal(410, None),
        _refusal(410, "gone"),
        _refusal(410, {"detail": "expired"}),
        _refusal(410, {"detail": {"code": "another", "payloads_deleted_at": DELETED_AT}}),
        _refusal(409, {"detail": DELETED}),
    ],
    ids=["unverified", "text", "another-410", "another-code", "another-status"],
)
def test_every_other_refusal_is_raised_as_it_is(reveal, refusal) -> None:
    with pytest.raises(RefusalError) as raised:
        reveal(Calls(refusal))

    assert raised.value is refusal
