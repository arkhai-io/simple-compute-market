"""The storefront's calls to the credits service it sells for, through that service's client."""

from __future__ import annotations

import logging
from typing import Any

from apicredits_service_client import CreditsServiceClient, RefusalError, signed_client
from arkhai_apicredits.settlement import CreditIssuanceRequest, CreditIssuanceResult

from apicredits_storefront.utils import config

logger = logging.getLogger(__name__)


class CreditsService:
    """The configured credits service. Each call is signed as the storefront, in the
    ``seller`` role, and raises ``RefusalError`` for a refusal or an answer that is not
    verifiably the service's."""

    def __init__(self, client: CreditsServiceClient) -> None:
        self._client = client

    async def submit_credit_issuance(self, request: CreditIssuanceRequest) -> CreditIssuanceResult:
        """Commit or retrieve exactly ``request``'s issuance. Sent again, it is the same
        issuance, whose secret the service answers once."""

        issued = await self._client.submit_credit_issuance(request.model_dump(mode="json", exclude_none=True))
        return CreditIssuanceResult.model_validate(issued.to_dict())

    async def get_key(self, key_id: str) -> dict[str, Any] | None:
        """The key's owner and status, or ``None`` when the service holds no such key."""

        try:
            return (await self._client.get_key(key_id)).to_dict()
        except RefusalError as refusal:
            if refusal.status == 404 and refusal.unverified is None:
                return None
            raise

    async def rollback_issuance(
        self, *, settlement_ref: str, key_id: str, quantity: int, key_mode: str
    ) -> dict[str, Any]:
        """Undo an issuance whose deal failed after the grant was made.

        Takes ``quantity`` back off the key's balance, and revokes a key this deal created,
        which nothing else funds. The service refuses to take back what the buyer has
        already spent. What failed is reported in the answer, for the operator to decide.
        """

        outcome: dict[str, Any] = {"key_id": key_id, "rolled_back": False}
        try:
            await self._client.adjust_key_balance(
                key_id, {"delta": -quantity, "reason": f"rollback:{settlement_ref}"}
            )
            outcome["rolled_back"] = True
        except Exception as exc:
            outcome["reason"] = f"adjust_failed: {exc}"
            logger.warning(
                "[ISSUANCE] rollback adjust failed for %s (settlement %s): %s", key_id, settlement_ref, exc
            )
        if key_mode == "new":
            try:
                await self._client.revoke_key(key_id)
                outcome["revoked"] = True
            except Exception as exc:
                outcome["revoked"] = False
                logger.warning(
                    "[ISSUANCE] rollback revoke failed for %s (settlement %s): %s", key_id, settlement_ref, exc
                )
        return outcome

    async def close(self) -> None:
        await self._client.close()


_service: CreditsService | None = None


def get_credits_service() -> CreditsService:
    """The process's one client of the configured credits service."""

    global _service
    if _service is None:
        _service = CreditsService(
            signed_client(
                config.credits_service_url(),
                signer=config.resolve_identity_signer(),
                role="seller",
                trusted=config.credits_expected_authorities(),
            )
        )
    return _service


async def close_credits_service() -> None:
    """Close the process's client, if it has one; a later call builds another."""

    global _service
    service, _service = _service, None
    if service is not None:
        await service.close()
