"""The API-credit storefront's client, generated from its API specification.

``signed_client`` builds a :class:`CreditsStorefrontClient`, whose methods are the
specification's operations and whose answers are the classes of
``apicredits_storefront_client.generated.models``, with ``settle_evm`` and
``settle_agreement`` for the two forms of a settle. ``unsigned_client`` builds one with no
credential, for the listings and the health anybody may read. An answer that is not a verified success
raises :class:`RefusalError`.
"""

from market_signed_http import PathValueRefused, RefusalError, Unverified, request_identity

from apicredits_storefront_client.signed import CreditsStorefrontClient, signed_client, specification, unsigned_client

__all__ = [
    "CreditsStorefrontClient",
    "PathValueRefused",
    "RefusalError",
    "Unverified",
    "request_identity",
    "signed_client",
    "specification",
    "unsigned_client",
]
