"""Builds every provisioning client the harness uses, and states its requests and reads its
answers in the forms the scenarios compare."""

from __future__ import annotations

from typing import Any

from compute_provisioning_client import (
    ComputeProvisioningClient,
    RefusalError,
    signed_client,
    specification,
)
from compute_provisioning_client.generated.models import PolicyTags, SystemStatus, SystemStatusComponent
from compute_provisioning_contracts import (
    EventListResponse,
    LeaseView,
    RelayLeaseListResponse,
    RelayLeaseView,
)
from market_signed_http.fixtures.answer_check import AnswerCheck
from pydantic import BaseModel

from tests.helpers.network import kept_transport


def checked_provisioning_client(url: str, **options: Any) -> ComputeProvisioningClient:
    """A client of the provisioning service at ``url`` that holds every whole answer to the
    service's API specification. ``options`` are ``signed_client``'s: the signer, its role,
    the principals trusted to answer, and a timeout."""

    return signed_client(
        url, transport=AnswerCheck(kept_transport(), specification(), url), **options
    )


def stated(request: BaseModel) -> dict[str, Any]:
    """The members ``request`` was given, as the client sends them. A pool's tags are given
    as their class, which keeps a tag the specification does not name."""

    members = request.model_dump(mode="json", exclude_unset=True)
    if members.get("policy_tags") is not None:
        members["policy_tags"] = PolicyTags.from_dict(members["policy_tags"])
    return members


def service_status(client: ComputeProvisioningClient) -> SystemStatus:
    """The service's status, whether it reads itself healthy or degraded.

    A degraded status is a verified 503 whose body is the status, which the client raises.
    """

    try:
        return client.get_system_status_sync()
    except RefusalError as degraded:
        if degraded.unverified is not None or degraded.status != 503:
            raise
        status = SystemStatus.from_dict(degraded.body)
        assert status is not None
        return status


def component(status: SystemStatus, name: str) -> SystemStatusComponent | None:
    """The status's component of that name, or none."""

    return next((found for found in status.components if found.name == name), None)


def lease_view(client: ComputeProvisioningClient, capacity_reservation_id: str) -> LeaseView:
    """The reservation's lease in the compute family's class, whose instants compare."""

    return LeaseView.model_validate(client.get_lease_sync(capacity_reservation_id).to_dict())


def relay_leases(client: ComputeProvisioningClient, relay_id: str) -> list[RelayLeaseView]:
    """The relay's leases in the compute family's class, whose instants compare."""

    page = client.list_relay_leases_sync(relay_id)
    return RelayLeaseListResponse.model_validate(page.to_dict()).leases


def operator_events(client: ComputeProvisioningClient, **query: Any) -> EventListResponse:
    """The operator events ``query`` selects, in the compute family's class, whose attributes
    are plain values."""

    return EventListResponse.model_validate(client.list_events_sync(**query).to_dict())
