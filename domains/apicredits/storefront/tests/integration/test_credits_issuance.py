"""A deal issued by the credits service, through the storefront's client.

Application integration: the storefront's routes, admission core, database, settlement
service and issuance are real, and so is the client of the credits service, which answers in
memory.
"""

from __future__ import annotations

import pytest

import apicredits_storefront.container as container
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.services.fulfillment_service import build_api_credit_failure_policy
from tests._settings_overrides import settings_overrides
from tests.credits_authority import CreditsAuthority
from tests.integration.test_payment_settlement import NEGOTIATION, harness  # noqa: F401 - harness is a fixture


@pytest.fixture
async def paid(harness, monkeypatch):  # noqa: F811 - the fixture above
    """A paid deal over a storefront issuing through the authority it is given."""

    async def build(authority: CreditsAuthority):
        h = await harness()
        h.serve()
        h.composition.domain = get_market_domain_contract()
        h.composition.credits_client = authority.service()
        monkeypatch.setattr(container, "resolved_failure_policy", build_api_credit_failure_policy())
        return h

    with settings_overrides(**{"fulfillment.failure_policy.actions": ["emit_event"]}):
        yield build


async def test_an_issuance_answered_unsigned_is_refused_as_unauthenticated(paid, monkeypatch):
    authority = CreditsAuthority(signs=False)
    h = await paid(authority)
    failures = []

    class Policy:
        async def apply(self, _db, context):
            failures.append(context["reason"])

    monkeypatch.setattr(container, "resolved_failure_policy", Policy())

    settled = await h.buyer.settle_agreement(NEGOTIATION)

    assert settled.status == "failed"
    assert settled.tenant_credentials is None
    assert failures == ["unauthenticated_service"]
    assert len(authority.sent) == 1


async def test_an_issuance_whose_answer_was_lost_is_sent_again_unchanged_and_granted_once(paid):
    authority = CreditsAuthority(lost=1)
    h = await paid(authority)

    pending = await h.buyer.settle_agreement(NEGOTIATION)
    ready = await h.buyer.settle_agreement(NEGOTIATION)

    assert (pending.status, pending.retryable) == ("provisioning", True)
    assert ready.status == "ready"
    first, second = authority.sent
    assert first == second
    assert len(authority.grants) == 1
