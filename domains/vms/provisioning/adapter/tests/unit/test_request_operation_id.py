"""A job route's operation ID is its request's, so a repeat finds the first job."""

from __future__ import annotations

from types import SimpleNamespace

from market_authenticated_requests.application import ADMITTED_KEY
from vm_provisioning_adapter.controllers.route_binding import request_operation_id


def _request(request_id="request-1", identifier="caller-a"):
    """A request as the admission core leaves it once admitted: its admission in
    the request's state."""
    principal = SimpleNamespace(scheme=SimpleNamespace(value="ed25519"), identifier=identifier)
    admitted = SimpleNamespace(request=SimpleNamespace(principal=principal, request_id=request_id))
    return SimpleNamespace(state=SimpleNamespace(**{ADMITTED_KEY: admitted}))


def test_a_repeat_of_a_request_derives_the_same_operation_id():
    first = request_operation_id(_request(), action="check", host="kvm1")

    assert first is not None
    assert first == request_operation_id(_request(), action="check", host="kvm1")


def test_the_operation_id_differs_by_request_caller_action_and_target():
    base = request_operation_id(_request(), action="check", host="kvm1")
    others = {
        request_operation_id(_request(request_id="request-2"), action="check", host="kvm1"),
        request_operation_id(_request(identifier="caller-b"), action="check", host="kvm1"),
        request_operation_id(_request(), action="diagnose", host="kvm1"),
        request_operation_id(_request(), action="check", host="kvm2"),
        request_operation_id(_request(), action="check", host="kvm1", vm_name="vm-1"),
    }

    assert base not in others
    assert len(others) == 5


def test_a_request_the_core_did_not_admit_names_no_operation():
    unadmitted = SimpleNamespace(state=SimpleNamespace())

    assert request_operation_id(unadmitted, action="check", host="kvm1") is None
