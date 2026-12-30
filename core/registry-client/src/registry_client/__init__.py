"""The registry's client.

The build writes its methods and classes into ``generated/`` from the registry's API
specification, and Git ignores that folder. The rest of the package is written by hand.

``signed_client`` builds a :class:`RegistryClient`, whose methods are the specification's
operations and whose answers are the classes of ``registry_client.generated.models``. An
answer that is not a verified success raises :class:`RefusalError`.
"""

from market_core import RegistryDescriptor
from market_signed_http import PathValueRefused, RefusalError, Unverified, request_identity

from registry_client.bootstrap import bootstrap_descriptor, bootstrap_descriptor_sync
from registry_client.certificates import AdmissionRequiredError, CertificateSource, NoCertificate
from registry_client.publishers import publisher_trust, signed_rotation
from registry_client.query import (
    CompiledResourceQuery,
    FilterVocabularyError,
    ResourceQueryCompilationError,
    compile_resource_query,
    resource_query_descriptors,
    schema_identity,
)
from registry_client.signed import RegistryClient, signed_client, specification

__all__ = [
    "AdmissionRequiredError",
    "CertificateSource",
    "CompiledResourceQuery",
    "FilterVocabularyError",
    "NoCertificate",
    "PathValueRefused",
    "RefusalError",
    "RegistryClient",
    "RegistryDescriptor",
    "ResourceQueryCompilationError",
    "Unverified",
    "bootstrap_descriptor",
    "bootstrap_descriptor_sync",
    "compile_resource_query",
    "publisher_trust",
    "request_identity",
    "resource_query_descriptors",
    "schema_identity",
    "signed_client",
    "signed_rotation",
    "specification",
]
