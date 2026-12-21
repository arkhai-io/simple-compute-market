"""A reservation's create job and its activation, for either compute family.

A deal becomes active when the storefront's settlement is observed, which these
tests do not run; ``activate`` writes the state that observation leaves, as
service-internal state setup, so a test can read what an active fulfillment
serves.
"""

from __future__ import annotations

from market_fulfillment.fulfillment_persistence import SettlementRepository

from compute_provisioning_service import container as _container_module


def create_job_id(capacity_reservation_id: str) -> str:
    """The create job the dispatch recorded on the reservation: a bare-metal
    grant, or a VM create."""
    reservation = _container_module.resolved_capacity_ledger_service.get_reservation(
        capacity_reservation_id
    )
    job_id = reservation.get("create_job_id")
    assert job_id, "the dispatch recorded no create handle on the reservation"
    return job_id


def activate(capacity_reservation_id: str, provisioned_resource_id: str) -> None:
    """Record the reservation's provisioned resource and make it active."""
    with _container_module.resolved_session_factory() as db:
        SettlementRepository().add_provisioned_resource(
            db,
            capacity_reservation_id=capacity_reservation_id,
            provisioned_resource_id=provisioned_resource_id,
        )
        SettlementRepository().transition(db, capacity_reservation_id, "active")
        db.commit()
