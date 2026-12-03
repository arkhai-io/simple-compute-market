"""Startup initialization from the profile: the seeded pool, its declarations, and the pool directory."""

from __future__ import annotations

from typing import Any

from market_resource_pools import ResourcePool, resolve_delivery_deadline
from market_resource_pools_contracts import PoolDeclarationError, resolve_pool_declarations
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority.profile import CapacityProfile


def initialize(engine: Engine, profile: CapacityProfile) -> None:
    """Seed the profile's pool when absent, then refuse any stored pool without valid declarations.

    Runs on every start, after the root has checked the database against the
    migration chain, so a pool an operator changed is kept as it is and a pool
    without declarations stops the service rather than being served. No
    migration seeds the pool: no schema constraint requires it.
    """

    with Session(engine) as session, session.begin():
        if session.get(ResourcePool, profile.pool_id) is None:
            session.add(
                ResourcePool(
                    id=profile.pool_id,
                    label=profile.pool_label,
                    provider=profile.pool_provider,
                    enabled=True,
                    policy_tags=profile.pool_policy_tags(),
                )
            )
    _require_valid_pool_declarations(engine)


def _require_valid_pool_declarations(engine: Engine) -> None:
    failures: list[str] = []
    with Session(engine) as session:
        for pool in session.query(ResourcePool).order_by(ResourcePool.id):
            try:
                resolve_pool_declarations(pool.policy_tags or {})
            except PoolDeclarationError as exc:
                failures.append(f"pool '{pool.id}': {exc}")
    if failures:
        raise RuntimeError(
            "stored resource pools carry invalid declarations: " + "; ".join(failures)
        )


def load_pool_directory(
    session_factory: sessionmaker[Session],
) -> dict[str, dict[str, Any]]:
    """Each stored pool's metadata, as the resource-pool projection carries it.

    Each pool's ``delivery_deadline_seconds`` is the value it resolves through
    the resolver the ledger's pool-facts reader uses, with no provider default,
    as the reader has none; it is omitted where the pool resolves none.
    """

    with session_factory() as session:
        directory: dict[str, dict[str, Any]] = {}
        for pool in session.query(ResourcePool).all():
            projected: dict[str, Any] = {
                "label": pool.label,
                "enabled": bool(pool.enabled),
                "mechanism": pool.provider,
                "policy_tags": dict(pool.policy_tags or {}),
            }
            deadline = resolve_delivery_deadline(pool.policy_tags or {}, pool.provider, None)
            if deadline is not None:
                projected["delivery_deadline_seconds"] = deadline
            directory[pool.id] = projected
        return directory
