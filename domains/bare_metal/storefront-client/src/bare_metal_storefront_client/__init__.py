"""The bare-metal storefront's client.

The build writes its methods and classes into ``generated/`` from the storefront's API
specification, and Git ignores that folder. The rest of the package is written by hand.

``signed_client`` builds a :class:`BareMetalStorefrontClient`, whose methods are the
specification's operations and whose answers are the classes of
``bare_metal_storefront_client.generated.models``. It adds the two forms of a settle, and a name of
its own for each message a buyer sends its seller about a lease and for the seller's notice.
``unsigned_client`` builds one with no credential, for the listings and the health anybody
may read. An answer that is not a verified success raises :class:`RefusalError`.
"""

from market_signed_http import PathValueRefused, RefusalError, Unverified, request_identity

from bare_metal_storefront_client.signed import BareMetalStorefrontClient, signed_client, specification, unsigned_client

__all__ = [
    "PathValueRefused",
    "RefusalError",
    "Unverified",
    "BareMetalStorefrontClient",
    "request_identity",
    "signed_client",
    "specification",
    "unsigned_client",
]
