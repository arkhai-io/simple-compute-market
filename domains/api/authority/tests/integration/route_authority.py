"""An authority composed for a library integration test: its migrated database, the site ledger, the key service, and the route registry."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from arkhai_api.issuance import KeyDisposition, fulfillment_id, issuance_request
from arkhai_api_contracts.models import Route
from market_identity import Identity
from market_resource_pools import ResourcePool, ResourcePoolFacts
from market_site.ledger import CapacityLedgerService
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority import (
    KeysService,
    RouteLedger,
    RouteRegistry,
    create_db_engine,
    create_session_factory,
    initialize,
    migrate_database,
)

from tests.integration.profiles import CHAIN, CONFIG, LABEL, PROFILE

OWNER = Identity(scheme="eip191", identifier="0xabcd000000000000000000000000000000000001")
OTHER_POOL = "second"


@dataclass
class Authority:
    path: Path
    session_factory: sessionmaker[Session]
    ledger: CapacityLedgerService
    keys: KeysService
    routes: RouteRegistry

    def rows(self, query: str, *args) -> list[tuple]:
        with sqlite3.connect(self.path) as connection:
            return [tuple(row) for row in connection.execute(query, args)]

    def declaration(self, resource_id: str) -> dict | None:
        return next((r for r in self.ledger.list_resources() if r["resource_id"] == resource_id), None)

    def addresses(self) -> dict[str, str]:
        return dict(self.rows("SELECT route_id, base_url FROM route_endpoints"))

    def issue(
        self,
        negotiation_id: str,
        *,
        service: str,
        resource_id: str,
        quantity: int = 5,
        key_id: str | None = None,
        result_versions: list[int] | None = None,
        capacity_reservation_id: str | None = None,
    ) -> dict:
        key_mode = "new" if key_id is None else "existing"
        request = issuance_request(
            LABEL, negotiation_id=negotiation_id, owner=OWNER, service=service,
            resource_id=resource_id, quantity=quantity, key=KeyDisposition(mode=key_mode, key_id=key_id),
        )
        return self.keys.issue(
            fulfillment_id=request.fulfillment_id, negotiation_id=negotiation_id,
            owner_scheme=OWNER.scheme.value, owner_id=OWNER.identifier, service=service,
            resource_id=resource_id, quantity=quantity, key_mode=key_mode, key_id=key_id,
            request_digest=request.request_digest, result_versions=result_versions,
            capacity_reservation_id=capacity_reservation_id,
        )

    def hold(self, negotiation_id: str, *, resource_id: str, units: int = 5) -> dict:
        """The quota hold a purchase places at acceptance, under its fulfillment identity."""
        fulfillment = fulfillment_id(LABEL, negotiation_id)
        held = self.ledger.reserve(
            placement_key=f"{fulfillment}:acceptance",
            claim={"offering_mode": PROFILE.offering_mode, "resource_id": resource_id, "units": units},
            deal_ref={"escrow_uid": fulfillment, "negotiation_id": negotiation_id},
        )
        assert held is not None
        return held

    def set_attributes(self, resource_id: str, attributes: dict) -> None:
        """Write a declaration's attributes in the database itself, as nothing the authority serves can for a route."""
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "UPDATE capacity_buckets SET attributes = ? WHERE backing_resource_id = ?",
                (json.dumps(attributes), resource_id),
            )


def compose(tmp_path: Path, ledger_class: type[CapacityLedgerService] = RouteLedger) -> Authority:
    path = tmp_path / "authority.db"
    engine = create_db_engine(f"sqlite:///{path}", is_sqlite=True)
    migrate_database(engine, CHAIN)
    initialize(engine, PROFILE)
    with Session(engine) as session, session.begin():
        session.add(
            ResourcePool(
                id=OTHER_POOL, label="Second Pool", provider=PROFILE.pool_provider,
                enabled=True, policy_tags=PROFILE.pool_policy_tags(),
            )
        )
    session_factory = create_session_factory(engine)
    ledger = ledger_class(session_factory, pool_facts=ResourcePoolFacts())
    return Authority(
        path=path,
        session_factory=session_factory,
        ledger=ledger,
        keys=KeysService(session_factory=session_factory, capacity_ledger=ledger, config=CONFIG),
        routes=RouteRegistry(session_factory=session_factory, capacity_ledger=ledger, config=CONFIG),
    )


def route(
    route_id: str = "weather",
    *,
    service: str = "weather",
    pool_id: str = "default",
    units: int = 100,
    enabled: bool = True,
    base_url: str = "https://api.provider.example",
    kind: str = "example.v1",
) -> Route:
    return Route(
        route_id=route_id,
        pool_id=pool_id,
        capacity={"units": units},
        enabled=enabled,
        endpoint={"base_url": base_url},
        resource={"kind": kind, "service": service},
    )


def entry(route_id: str = "weather", **fields) -> str:
    built = route(route_id, **fields)
    return (
        f"  - route_id: {built.route_id}\n"
        f"    pool_id: {built.pool_id}\n"
        f"    capacity: {{units: {built.capacity.units}}}\n"
        f"    enabled: {str(built.enabled).lower()}\n"
        f"    endpoint: {{base_url: \"{built.endpoint.base_url}\"}}\n"
        f"    resource: {{kind: {built.resource['kind']}, service: {built.resource['service']}}}\n"
    )


def document(*entries: str) -> str:
    return "routes:\n" + "".join(entries)
