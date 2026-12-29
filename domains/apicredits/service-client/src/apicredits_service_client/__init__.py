"""The API-credit service's client, generated from its API specification.

``signed_client`` builds a :class:`CreditsServiceClient`, whose methods are the
specification's operations and whose answers are the classes of
``apicredits_service_client.generated.models``. An answer that is not a verified success
raises :class:`RefusalError`.
"""

from market_signed_http import PathValueRefused, RefusalError, Unverified, request_identity

from apicredits_service_client.signed import CreditsServiceClient, signed_client, specification

__all__ = [
    "CreditsServiceClient",
    "PathValueRefused",
    "RefusalError",
    "Unverified",
    "request_identity",
    "signed_client",
    "specification",
]
