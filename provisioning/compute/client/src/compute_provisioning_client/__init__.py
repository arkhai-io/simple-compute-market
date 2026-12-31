"""The provisioning service's client.

The build writes its methods and classes into ``generated/`` from the service's API
specification, and Git ignores that folder. The rest of the package is written by hand.

``signed_client`` builds a :class:`ComputeProvisioningClient`, whose methods are the
specification's operations and whose answers are the classes of
``compute_provisioning_client.generated.models``. An answer that is not a verified success
raises :class:`RefusalError`.

:class:`ProvisioningSite` makes the calls a storefront's shared code states, over one, and
:class:`HostDiagnostics` reads what a host diagnostics job reported.
"""

from market_signed_http import PathValueRefused, RefusalError, Unverified, request_identity

from compute_provisioning_client.host_diagnostics import HostDiagnostics, HostDiagnosticsError
from compute_provisioning_client.signed import ComputeProvisioningClient, signed_client, specification
from compute_provisioning_client.site import ProvisioningSite

__all__ = [
    "ComputeProvisioningClient",
    "HostDiagnostics",
    "HostDiagnosticsError",
    "PathValueRefused",
    "ProvisioningSite",
    "RefusalError",
    "Unverified",
    "request_identity",
    "signed_client",
    "specification",
]
