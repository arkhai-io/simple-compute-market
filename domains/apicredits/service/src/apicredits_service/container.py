"""Composition root: build order and resolved singletons.

Plain module-level wiring — no provider framework. ``init()`` runs once
in the FastAPI lifespan; routers resolve services per request through
``lambda: resolved_X`` (the same access pattern the provisioning
service converged on, without the machinery it converged away from).
"""

from __future__ import annotations

from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from request_replay import ReplayStore
from sqlalchemy.orm import Session, sessionmaker

from apicredits_service.config import settings
from market_site.ledger import CapacityLedgerService
from apicredits_service.db.database import (
    create_db_engine,
    create_session_factory,
    initialise_database,
)
from apicredits_service.services.keys_service import KeysService

resolved_session_factory: "sessionmaker[Session] | None" = None
resolved_capacity_ledger_service: "CapacityLedgerService | None" = None
resolved_keys_service: "KeysService | None" = None
resolved_replay_store: "ReplayStore | None" = None


def init() -> None:
    """Build the engine, check and initialise the database, and wire the services.

    The database must already be migrated by ``apicredits-service-migrate``;
    one that is not is refused here, before any service is built.
    """
    global resolved_session_factory
    global resolved_capacity_ledger_service
    global resolved_keys_service
    global resolved_replay_store

    engine = create_db_engine(settings.database_url, settings.is_sqlite)
    initialise_database(engine)
    resolved_session_factory = create_session_factory(engine)
    # The admission core's replay store, over the credits database itself, so a
    # replay is refused across a restart. A file-backed engine opens a
    # connection per checkout, so a replay step never shares a request's.
    resolved_replay_store = sqlalchemy_replay_store(engine)
    # No eligibility invariant: token quota resources carry no host.
    # Uses the domain-neutral
    # unit_claim_keys default (("units",)) and mirror dimension default
    # ("units") — a quota is counted in units and has no other alias.
    resolved_capacity_ledger_service = CapacityLedgerService(
        session_factory=resolved_session_factory,
    )
    resolved_keys_service = KeysService(
        session_factory=resolved_session_factory,
        capacity_ledger=resolved_capacity_ledger_service,
    )
