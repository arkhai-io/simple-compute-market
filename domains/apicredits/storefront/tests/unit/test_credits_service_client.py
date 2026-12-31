"""The storefront's calls to its credits service: what each sends, and what it reads.

Unit: through the service's own client, over an authority that answers in memory and signs.
"""

from __future__ import annotations

import pytest
from apicredits_service_client import RefusalError, Unverified
from arkhai_apicredits.settlement import CreditIssuanceRequest, CreditKeyTarget
from market_identity.fixtures.messages import development_signer

from tests.credits_authority import CreditsAuthority, issued

BUYER = development_signer("ed25519", index=7).identity
KEY = {
    "key_id": "k1",
    "status": "active",
    "owner_scheme": BUYER.scheme,
    "owner_id": BUYER.identifier,
    "balance": 5,
    "created_at": "2026-01-01T00:00:00+00:00",
}


def _issuance() -> CreditIssuanceRequest:
    return CreditIssuanceRequest.create(
        negotiation_id="deal-1",
        owner=BUYER,
        service="test-service",
        resource_id="quota-main",
        quantity=10,
        key=CreditKeyTarget(mode="new"),
    )


async def test_an_issuance_sends_its_request_whole_and_reads_the_secret():
    request = _issuance()
    authority = CreditsAuthority({"credits_issue": (200, issued(request))})

    result = await authority.service().submit_credit_issuance(request)

    assert (result.key_id, result.secret) == ("k1", "k1.private")
    assert authority.sent == [("credits_issue", request.model_dump(mode="json", exclude_none=True))]


async def test_an_issuance_refused_keeps_the_services_code():
    authority = CreditsAuthority({"credits_issue": (409, {"error": "quota_exhausted", "detail": "no units"})})

    with pytest.raises(RefusalError) as refused:
        await authority.service().submit_credit_issuance(_issuance())

    assert (refused.value.status, refused.value.code) == (409, "quota_exhausted")


async def test_a_key_is_read_and_an_unknown_one_is_none():
    known = CreditsAuthority({"credits_key_get": (200, KEY)})
    unknown = CreditsAuthority({"credits_key_get": (404, {"detail": "no key"})})

    assert await known.service().get_key("k1") == KEY
    assert await unknown.service().get_key("k1") is None


async def test_an_unsigned_answer_that_no_such_key_exists_is_not_believed():
    authority = CreditsAuthority({"credits_key_get": (404, {"detail": "no key"})}, signs=False)

    with pytest.raises(RefusalError) as refused:
        await authority.service().get_key("k1")

    assert refused.value.unverified is Unverified.UNAUTHENTICATED


@pytest.mark.parametrize(("key_mode", "revokes"), [("new", True), ("existing", False)])
async def test_a_rollback_takes_the_grant_back_and_revokes_only_a_key_the_deal_made(key_mode, revokes):
    authority = CreditsAuthority({"credits_key_adjust": (200, KEY), "credits_key_revoke": (200, KEY)})

    outcome = await authority.service().rollback_issuance(
        settlement_ref="payment-1", key_id="k1", quantity=10, key_mode=key_mode
    )

    assert outcome == {"key_id": "k1", "rolled_back": True, **({"revoked": True} if revokes else {})}
    assert authority.sent[0] == ("credits_key_adjust", {"delta": -10, "reason": "rollback:payment-1"})
    assert [path for path, _ in authority.sent[1:]] == (["credits_key_revoke"] if revokes else [])


async def test_a_rollback_the_service_refuses_says_so_and_still_revokes():
    authority = CreditsAuthority(
        {
            "credits_key_adjust": (409, {"error": "insufficient_credits", "detail": "spent"}),
            "credits_key_revoke": (200, KEY),
        }
    )

    outcome = await authority.service().rollback_issuance(
        settlement_ref="payment-1", key_id="k1", quantity=10, key_mode="new"
    )

    assert (outcome["rolled_back"], outcome["revoked"]) == (False, True)
    assert "insufficient_credits" in outcome["reason"]
