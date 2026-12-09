"""The unconfirmed-funding bound a deal's first registration records, from its
listing's trusted binding and the domain's pool-bound reader."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from market_deal_servicing import (
    PoolBound,
    UnresolvedFundingBound,
    UntrustedListing,
    registration_funding_bound,
)


@dataclass(frozen=True)
class _Binding:
    site_id: str
    pool_id: str | None


class _Reader:
    def __init__(self, answer) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str]] = []

    def __call__(self, site_id: str, pool_id: str):
        self.calls.append((site_id, pool_id))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.mark.parametrize("answer", [900, None])
def test_a_pool_the_reader_answers_for_records_its_answer(answer):
    read = _Reader(answer)

    assert registration_funding_bound("listing-a", _Binding("west", "pool-a"), read) == answer
    assert read.calls == [("west", "pool-a")]


def test_a_pool_that_cannot_be_read_records_its_identity_unresolved():
    read = _Reader(PoolBound.UNAVAILABLE)

    assert registration_funding_bound("listing-a", _Binding("west", "pool-a"), read) == (
        UnresolvedFundingBound(site_id="west", pool_id="pool-a")
    )


def test_a_registration_holding_no_reader_records_the_pool_unresolved():
    assert registration_funding_bound("listing-a", _Binding("west", "pool-a"), None) == (
        UnresolvedFundingBound(site_id="west", pool_id="pool-a")
    )


def test_a_binding_naming_no_pool_records_none_without_a_read():
    read = _Reader(900)

    assert registration_funding_bound("listing-a", _Binding("west", None), read) is None
    assert read.calls == []


def test_a_listing_with_no_trusted_binding_is_refused_with_its_diagnosis():
    read = _Reader(900)

    with pytest.raises(UntrustedListing, match="listing 'listing-a' has no trusted binding"):
        registration_funding_bound("listing-a", None, read)
    assert read.calls == []


def test_a_read_that_raises_fails_the_registration():
    with pytest.raises(RuntimeError, match="projection"):
        registration_funding_bound(
            "listing-a", _Binding("west", "pool-a"), _Reader(RuntimeError("projection")),
        )
