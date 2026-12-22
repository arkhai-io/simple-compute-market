"""The storefront's runtime of the contact-exchange mechanism.

The route service, the composition over a storefront's accepted state, the
introductions held in introduction custody, the seller-dispatch claims beside
them, the migrations, the custody loops and retention. Only a storefront
composes it. The mechanism's registration, route contract, wire models and
clients are ``market_contact_exchange``'s, which this package builds on and
which never imports it, so a caller of the routes installs none of this code.
See docs/guidance/repository/package-layers.md, "Scope".
"""

# Custody's types this package's API returns or raises: the workers the
# composition builds, which a storefront registers as its loops, what a restore
# redaction reports, and the keyset refusals `open_custody_store` raises.
from market_introduction_custody import (
    IntroductionRekey,
    IntroductionRetentionSweep,
    KeysetConfigurationError,
    MissingKeysError,
    RestoreRedaction,
)

from .composition import (
    ContactExchangeComposition,
    IntroductionSettlementRuntime,
    LoadAgreementOrigin,
    LoadNegotiationThread,
    LoadSettlementObligation,
    accepted_introduction,
)
from .custody_loops import (
    INTRODUCTION_REKEY_INTERVAL_SECONDS,
    INTRODUCTION_REKEY_LOOP,
    INTRODUCTION_REKEY_ROUTE,
    rekey_cycle,
    rekey_preview,
    retention_cycle,
    retention_drain,
    retention_preview,
)
from .option_check import seller_contact_check
from .custody_store import (
    BUYER_ROLE,
    KEYSET_SETTING,
    SELLER_ROLE,
    CustodyIntroductionStore,
    introduction_record,
    open_custody_store,
    redact_restored_introductions,
)
from .introduction_routes import (
    INTRODUCTION_COMPLETION_UNAVAILABLE,
    INTRODUCTION_NOT_REVEALED,
    INTRODUCTION_ROUTES,
    SELLER_CONTACT_UNAVAILABLE,
    AuthorizedIntroductionRequest,
    ClaimSellerDispatch,
    DeliverIntroduction,
    IntroductionAgreement,
    IntroductionDisclosure,
    IntroductionNotRevealedError,
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
    IntroductionRoute,
    IntroductionRouteCallbacks,
    IntroductionRouteError,
    IntroductionRouteService,
    LoadIntroduction,
    RedactIntroduction,
    ResolveSellerContact,
    introduction_payloads_deleted_detail,
    introduction_projection,
)
from .migrations import claim_seller_dispatch
from .retention import (
    INTRODUCTION_RETENTION_LOOP,
    INTRODUCTION_RETENTION_ROUTE,
    retention_disclosure,
    retention_policy,
)
from .store import SQLiteSellerDispatchClaims

__all__ = [
    "seller_contact_check",
    "BUYER_ROLE",
    "INTRODUCTION_COMPLETION_UNAVAILABLE",
    "INTRODUCTION_NOT_REVEALED",
    "INTRODUCTION_REKEY_INTERVAL_SECONDS",
    "INTRODUCTION_REKEY_LOOP",
    "INTRODUCTION_REKEY_ROUTE",
    "INTRODUCTION_RETENTION_LOOP",
    "INTRODUCTION_RETENTION_ROUTE",
    "INTRODUCTION_ROUTES",
    "KEYSET_SETTING",
    "SELLER_CONTACT_UNAVAILABLE",
    "SELLER_ROLE",
    "AuthorizedIntroductionRequest",
    "ClaimSellerDispatch",
    "ContactExchangeComposition",
    "CustodyIntroductionStore",
    "DeliverIntroduction",
    "IntroductionAgreement",
    "IntroductionDisclosure",
    "IntroductionNotRevealedError",
    "IntroductionPayloadsDeletedError",
    "IntroductionRecord",
    "IntroductionRekey",
    "IntroductionRetentionSweep",
    "IntroductionRoute",
    "IntroductionRouteCallbacks",
    "IntroductionRouteError",
    "IntroductionRouteService",
    "IntroductionSettlementRuntime",
    "KeysetConfigurationError",
    "LoadAgreementOrigin",
    "LoadIntroduction",
    "LoadNegotiationThread",
    "LoadSettlementObligation",
    "MissingKeysError",
    "RedactIntroduction",
    "ResolveSellerContact",
    "RestoreRedaction",
    "SQLiteSellerDispatchClaims",
    "accepted_introduction",
    "claim_seller_dispatch",
    "introduction_payloads_deleted_detail",
    "introduction_projection",
    "introduction_record",
    "open_custody_store",
    "redact_restored_introductions",
    "rekey_cycle",
    "rekey_preview",
    "retention_cycle",
    "retention_disclosure",
    "retention_drain",
    "retention_policy",
    "retention_preview",
]
