"""Introduction-only settlement mechanism: contact exchange.

The mechanism's half every party installs: its registration, the route
contract and wire models of its introduction routes, the calls the buyer, the
seller and the operator make of a storefront and what is done around them, and
the buyer's introduction commands. The
storefront's runtime of the mechanism is ``market_contact_exchange_storefront``,
which depends on this package; this package never imports it, introduction
custody's store, SQLAlchemy or Tink, so a buyer installs none of them. See
docs/guidance/repository/package-layers.md, "Scope".
"""

from .admin_client import IntroductionAdminClient, SyncIntroductionAdminClient
from .buyer_client import IntroductionBuyerClient, SyncIntroductionBuyerClient
from .buyer_commands import (
    IntroductionCommandContext,
    RecoveredIntroductionRun,
    create_contact_command_group,
    introduction_obligation_ref,
    parse_contact,
)
from .calls import BuyerIntroductionCalls, OperatorIntroductionCalls, SellerIntroductionCalls
from .client import ContactExchangeClient
from .direct_calls import DirectIntroductionCalls
from .introductions import (
    BuyerIntroductions,
    IntroductionPayloadsDeleted,
    OperatorIntroductions,
    SellerIntroductions,
)
from .routes import (
    DELETE_INTRODUCTION_PAYLOADS_OPERATION,
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_PAYLOADS_DELETED,
    INTRODUCTION_PAYLOADS_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
    INTRODUCTION_START_OPERATION,
    INTRODUCTION_START_ROUTE,
    IntroductionDeletedOutcome,
    IntroductionEnd,
    IntroductionPayloadsDeletion,
    IntroductionReveal,
    IntroductionStart,
    ObligationRef,
    validate_obligation_ref,
)
from .seller_client import IntroductionSellerClient, SyncIntroductionSellerClient
from .settlement_config import (
    CONTACT_CONFIG_KEY,
    DEFAULT_RETENTION_SECONDS,
    DEFAULT_RETENTION_SWEEP_INTERVAL_SECONDS,
    INTRODUCTION_ASSET,
    MECHANISM,
    ContactOrigin,
    ContactProfile,
    ContactPublicationInput,
    ContactSettlementConfig,
    contact_accepted_obligation_builder,
    contact_buyer_compatibility,
    contact_channel_projection,
    contact_client_factory,
    contact_option_builder,
    contact_payloads,
    contact_preflight,
    create_contact_exchange_registration,
    resolve_seller_contact,
    validate_contact_origins,
    validate_contact_publication_input,
)

__all__ = [
    "CONTACT_CONFIG_KEY",
    "DEFAULT_RETENTION_SECONDS",
    "DEFAULT_RETENTION_SWEEP_INTERVAL_SECONDS",
    "DELETE_INTRODUCTION_PAYLOADS_OPERATION",
    "INTRODUCTION_ASSET",
    "INTRODUCTION_END_OPERATION",
    "INTRODUCTION_END_ROUTE",
    "INTRODUCTION_PAYLOADS_DELETED",
    "INTRODUCTION_PAYLOADS_ROUTE",
    "INTRODUCTION_READ_OPERATION",
    "INTRODUCTION_ROUTE",
    "INTRODUCTION_START_OPERATION",
    "INTRODUCTION_START_ROUTE",
    "MECHANISM",
    "BuyerIntroductionCalls",
    "BuyerIntroductions",
    "ContactExchangeClient",
    "ContactOrigin",
    "ContactProfile",
    "ContactPublicationInput",
    "ContactSettlementConfig",
    "DirectIntroductionCalls",
    "IntroductionAdminClient",
    "IntroductionBuyerClient",
    "IntroductionCommandContext",
    "IntroductionDeletedOutcome",
    "IntroductionEnd",
    "IntroductionPayloadsDeleted",
    "IntroductionPayloadsDeletion",
    "IntroductionReveal",
    "IntroductionSellerClient",
    "IntroductionStart",
    "ObligationRef",
    "OperatorIntroductionCalls",
    "OperatorIntroductions",
    "RecoveredIntroductionRun",
    "SellerIntroductionCalls",
    "SellerIntroductions",
    "SyncIntroductionAdminClient",
    "SyncIntroductionBuyerClient",
    "SyncIntroductionSellerClient",
    "contact_accepted_obligation_builder",
    "contact_buyer_compatibility",
    "contact_channel_projection",
    "contact_client_factory",
    "contact_option_builder",
    "contact_payloads",
    "contact_preflight",
    "create_contact_command_group",
    "create_contact_exchange_registration",
    "introduction_obligation_ref",
    "parse_contact",
    "resolve_seller_contact",
    "validate_contact_origins",
    "validate_contact_publication_input",
    "validate_obligation_ref",
]
