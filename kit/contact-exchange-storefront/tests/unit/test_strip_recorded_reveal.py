"""Removing the counterparty's contact from a recorded reveal, and from nothing else."""

from __future__ import annotations

from typing import Any

import pytest
from market_contact_exchange_storefront import (
    IntroductionRecord,
    introduction_payloads_deleted_detail,
    introduction_projection,
    strip_recorded_reveal,
)


def _reveal() -> dict[str, Any]:
    """A reveal as the start and read routes answer it, and as it was recorded."""
    return introduction_projection(
        IntroductionRecord(
            obligation_ref="ab" * 32,
            agreement_ref="neg-1",
            buyer_contact={"email": "buyer@example.com"},
            seller_contact={"telegram": "@capacity_broker"},
            introduction_package={"channel": "telegram", "terms": "Net-30 prose."},
        ),
        for_role="buyer",
        retention={"window_seconds": 3600, "basis": "current_policy", "scope": "introduction_record"},
    )


def test_a_recorded_reveal_loses_only_the_counterparty_contact() -> None:
    reveal = _reveal()
    stripped = strip_recorded_reveal(reveal)
    assert "counterparty_contact" not in stripped
    assert stripped == {key: value for key, value in reveal.items() if key != "counterparty_contact"}
    # The recorded body is not edited in place.
    assert reveal["counterparty_contact"] == {"telegram": "@capacity_broker"}


def test_the_deleted_outcome_is_unchanged() -> None:
    deleted = introduction_payloads_deleted_detail("2026-10-01T12:00:00Z")
    assert strip_recorded_reveal(deleted) == deleted


@pytest.mark.parametrize(
    "body",
    [
        {**_reveal(), "mechanism": "alkahest.v1"},
        {**_reveal(), "revealed": False},
        {**_reveal(), "revealed": "true"},
        {"mechanism": "contact-exchange.v1", "revealed": True},
        {"detail": "introduction completion is temporarily unavailable"},
    ],
    ids=["another-mechanism", "not-revealed", "revealed-not-a-boolean", "no-contact", "a-refusal"],
)
def test_another_mechanism_s_or_shape_s_body_is_unchanged(body: dict[str, Any]) -> None:
    assert strip_recorded_reveal(body) == body


@pytest.mark.parametrize(
    "body",
    [["counterparty_contact"], "counterparty_contact", None, 503],
    ids=["list", "text", "null", "number"],
)
def test_a_body_that_is_not_an_object_is_returned_as_it_is(body: Any) -> None:
    assert strip_recorded_reveal(body) == body
