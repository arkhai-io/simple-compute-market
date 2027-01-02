"""The handler of the capacity-definitions import, this host's own and not the site
authority's.

It is the operator's submission path for the document the service can also mount at
startup. It always reconciles, because the operator has asked, and records no digest, so
a later startup still compares the mounted document with the one it last reconciled
itself.
"""

from __future__ import annotations

from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from market_site import CapacityDefinitionsImportRequest, CapacityDefinitionsImportResponse

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.services.definition_documents import (
    reconcile_capacity_document,
)


def import_capacity_definitions(
    body: CapacityDefinitionsImportRequest,
) -> CapacityDefinitionsImportResponse:
    ledger = require_composed(
        lambda: _container_module.resolved_capacity_ledger_service, "the capacity ledger"
    )
    session_factory = require_composed(
        lambda: _container_module.resolved_session_factory, "the database"
    )
    # Serialized through the commit: a declaration's checks against
    # stored state hold only until something else commits.
    with ledger.serialized(), session_factory() as db:
        outcome = reconcile_capacity_document(db, ledger, body.yaml_text)
        applied = outcome.valid and not body.validate_only
        if applied:
            db.commit()
        else:
            db.rollback()
    result = CapacityDefinitionsImportResponse(
        applied=applied, diff=outcome.diff, problems=list(outcome.problems)
    )
    if not outcome.valid and not body.validate_only:
        raise ProvisioningRouteError(422, result.model_dump())
    return result
