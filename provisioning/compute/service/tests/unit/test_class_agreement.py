"""The classes written by hand that stand in for a schema of the service's specification.

Unit: each is held to its schema over instances made from it.
"""

from __future__ import annotations

from bare_metal_provisioning_adapter.handlers import BareMetalEvaluateJobRequest
from compute_provisioning_contracts import (
    ConnectionSubmission,
    FulfillmentScheduleRequest,
    HostCreate,
    HostDefinitionsImportRequest,
    HostKeyCaptureRequest,
    HostUpdate,
    LeaseForceRelease,
    LeaseReleaseOversight,
    LeaseRetryRelease,
    LeaseTermination,
    MockRuleCreate,
    RelayCreate,
    RelayGrantKeyActivate,
    RelayTokenRotate,
    RelayUpdate,
)
from market_authenticated_requests.fixtures.class_agreement import disagreements
from market_identity import Identity
from market_resource_pools_contracts import PoolImportRequest
from market_site import CapacityDefinitionsImportRequest
from market_site.http_models import (
    CommitRequest,
    ProbeRequest,
    ReleaseRequest,
    ReserveRequest,
    ResourceRegisterRequest,
    TruncateLeaseRequest,
)
from vm_provisioning_adapter.models.system_model import EvaluateJobRequest
from vm_provisioning_adapter.models.vm_request_model import CreateVmRequest, VmActionRequest


def test_every_mapped_class_agrees_with_its_schema() -> None:
    mapped = (
        BareMetalEvaluateJobRequest,
        CapacityDefinitionsImportRequest,
        CommitRequest,
        ConnectionSubmission,
        CreateVmRequest,
        EvaluateJobRequest,
        FulfillmentScheduleRequest,
        HostCreate,
        HostDefinitionsImportRequest,
        HostKeyCaptureRequest,
        HostUpdate,
        Identity,
        LeaseForceRelease,
        LeaseReleaseOversight,
        LeaseRetryRelease,
        LeaseTermination,
        MockRuleCreate,
        PoolImportRequest,
        ProbeRequest,
        RelayCreate,
        RelayGrantKeyActivate,
        RelayTokenRotate,
        RelayUpdate,
        ReleaseRequest,
        ReserveRequest,
        ResourceRegisterRequest,
        TruncateLeaseRequest,
        VmActionRequest,
    )

    assert disagreements("compute_provisioning_service", *mapped) == []
