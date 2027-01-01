import logging
from contextlib import asynccontextmanager

import injected_time
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from market_authenticated_requests import Unauthenticated, install
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_identity import Identity
from market_identity.credential_file import load_credential_file
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from core_registry.api import admission
from core_registry.api.admin_routes import make_time_router
from core_registry.api.api_key_auth import ADMIN_BEARER_SCHEME, seed_bootstrap_key
from core_registry.api.key_issuance_routes import router as key_issuance_router
from core_registry.api.rfq_routes import rfq_refusal_response
from core_registry.api.routes import router
from core_registry.api.write_attribution import WriteAttribution
from core_registry.config import settings
from core_registry.custody import open_registry_custody
from core_registry.db.database import SessionLocal, close_issuance_database, open_issuance_database
from core_registry.db.migrations import require_compatible_database
from core_registry.api.filter_spec import get_loaded_spec
from core_registry.registry_descriptor import build_registry_descriptor
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfq_search import RfqSearch
from core_registry.rfqs import RfqRefused

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper()),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# The process's time source, installed before the application is built and
# before anything reads the time: `TIME_SOURCE`, "wall" unless set "injected";
# any other value refuses startup naming the setting and the value.
injected_time.install(
    injected_time.source_for(
        injected_time.WALL if settings.time_source is None else settings.time_source,
        setting="TIME_SOURCE",
    )
)


def announce_time_source(source: injected_time.TimeSource) -> None:
    """Log an injected source at startup; a wall-time registry logs nothing here."""
    if source.name == injected_time.INJECTED:
        logger.info(
            '[STARTUP] TIME_SOURCE is "injected": time is held at %s until set '
            "through POST /admin/time",
            source.now(),
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown.

    Publishers and their identities are created lazily on first signed
    publish via ``api/utils.py::ensure_publisher_for_identity``; there is
    no background indexer or chain probe.
    """
    logger.info("Starting listing registry service...")
    announce_time_source(injected_time.installed())

    # Before anything opens the database: the application issues no DDL, and
    # serves only a database `registry-migrate` brought to its script head.
    require_compatible_database(settings.database_url)
    if not (
        settings.registry_authority_id
        and settings.registry_authority_scheme
        and settings.registry_authority_identifier
        and settings.registry_authority_credential_file
    ):
        raise RuntimeError(
            "registry authority principal and credential file are required"
        )
    expected_registry = Identity(
        scheme=settings.registry_authority_scheme,
        identifier=settings.registry_authority_identifier,
    )
    # Refuses a file that cannot be read or holds any key but the configured
    # principal's, naming the path and the principal, never the credential.
    registry_signer = load_credential_file(
        settings.registry_authority_credential_file, expected_registry
    )
    # The replay store's own engine on the registry's database: the
    # application's SQLite engine shares one connection between its sessions,
    # and a replay step's transaction must not interleave with a request's.
    admission.bind(
        signer=registry_signer,
        store=sqlalchemy_replay_store(create_engine(settings.database_url)),
        account_issuers=settings.account_issuers,
    )
    app.state.registry_descriptor = build_registry_descriptor(
        base_url=settings.registry_descriptor_base_url,
        display_name=settings.registry_descriptor_display_name,
        operator_identity=settings.registry_descriptor_operator_identity,
        authority_name=settings.registry_authority_id,
        authority_principal=registry_signer.identity,
        filter_spec=get_loaded_spec(),
        require_read_api_key=settings.require_read_api_key,
        acquisition_pointer=(settings.registry_descriptor_access_acquisition_pointer),
        account_issuers=settings.account_issuers,
        require_write_api_key=settings.require_write_api_key,
        rfqs_enabled=settings.rfqs_enabled,
        introduction_retention_seconds=settings.introduction_retention_seconds,
        recommended_dispute_authorities=(
            settings.registry_descriptor_recommended_dispute_authorities
        ),
    )
    logger.info("Database compatible with the registry's migrations")
    if settings.rfqs_enabled:
        # Derived before any route is served: a listing schema the derivation
        # cannot read refuses startup, naming the property.
        declaration = current_rfq_declaration()
        logger.info(
            "[STARTUP] RFQs offered; declaration %s derived from %s version %s",
            declaration.etag,
            declaration.derived_from["id"],
            declaration.derived_from["version"],
        )

    # Bootstrap a single write key from env if configured AND the table
    # is empty.
    if settings.bootstrap_api_key:
        with SessionLocal() as session:
            seed_bootstrap_key(session, settings.bootstrap_api_key)

    # Custody before any route: with RFQs on, the settings refuse a missing or
    # unusable keyset naming the setting, and a keyset lacking a key a stored
    # contact names refuses startup naming the key ids; with them off no keyset
    # is read, and the sweep and the deadline worker keep running so held
    # contacts still leave on time.
    registry_custody = open_registry_custody(
        settings.database_url,
        keyset=settings.custody_keyset(),
        retention_seconds=settings.introduction_retention_seconds,
        deadline_interval_seconds=settings.rfq_deadline_interval_seconds,
        rfq_retention_seconds=settings.rfq_retention_seconds,
    )
    app.state.registry_custody = registry_custody
    logger.info("[STARTUP] Introduction custody loops: %s", ", ".join(registry_custody.loop_names))
    # The engine of the key issuance routes and the exact-key revoke on the
    # registry's database: each of their transactions holds the database's lock
    # and commits alone, so none may share the application's SQLite connection.
    open_issuance_database(settings.database_url)

    try:
        if settings.rfqs_enabled:
            # Once custody accepts the keyset, and before any route is served, so
            # every search narrows by values built under this declaration
            # (``core_registry.rfq_search``).
            with Session(registry_custody.engine) as session:
                rebuilt = RfqSearch(session, declaration).rebuild_if_stale()
            if rebuilt is None:
                logger.info("[STARTUP] RFQ search values current under declaration %s", declaration.etag)
            else:
                logger.info(
                    "[STARTUP] RFQ search values rebuilt for %d RFQ(s) under declaration %s",
                    rebuilt,
                    declaration.etag,
                )
            # Nothing past its window or its deadline while the registry was down
            # is readable once an RFQ route answers.
            await registry_custody.before_rfqs()
        logger.info(f"Listing registry server ready on {settings.host}:{settings.port}")
        async with admission.registry_core.sweeping(), registry_custody.running():
            yield
    finally:
        # Whether startup failed or the registry stopped, nothing controls the
        # loops now, and their engine and the issuance engine are closed.
        del app.state.registry_custody
        registry_custody.engine.dispose()
        close_issuance_database()

    logger.info("Shutting down...")
    logger.info("Shutdown complete")


# Create FastAPI app; ``app``, below, is the application the admission core wraps.
api = FastAPI(
    title="Listing Registry",
    version="0.2.0",
    lifespan=lifespan,
    root_path=settings.root_path,
)


# Add CORS middleware
api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every signed write the write rule judges is logged once its route has
# answered, with the status it answered; added inside the admission core's
# wrapper, below, which signs and sends that answer.
api.add_middleware(WriteAttribution)

# Register routes
api.include_router(router)
# Issuing and withdrawing a key by its issuance id, behind the administrator key.
api.include_router(key_issuance_router)

# A gated write presenting no grant its route accepts is refused 403
# ``admission_required``, naming what the route grants on; the admission core
# signs the answer as it signs every answer a route gives.
api.add_exception_handler(admission.AdmissionRequired, admission.admission_required_response)
# A key the write rule refuses, or a write-key check presenting none, answers its
# status, its code and its detail, so a caller tells a refusal of the key from the
# request admission's refusals of the same statuses.
api.add_exception_handler(admission.KeyRefused, admission.key_refused_response)
# An RFQ operation the registry refuses answers its code and detail, signed as
# every answer is.
api.add_exception_handler(RfqRefused, rfq_refusal_response)

# The time-setting route, mounted only while the source installed above is
# injected: a wall-time registry serves no such route, and its time is changed
# only by reconfiguring and restarting it.
if injected_time.TimeRouteService(injected_time.installed()).settable:
    api.include_router(make_time_router())


def _custom_openapi():
    if api.openapi_schema:
        return api.openapi_schema
    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(
        title=api.title,
        version=api.version,
        routes=api.routes,
    )
    # The administrator key's dependency reads its header itself, so the routes
    # declaring its bearer requirement name a scheme defined here.
    schema.setdefault("components", {}).setdefault("securitySchemes", {})[
        ADMIN_BEARER_SCHEME
    ] = {"type": "http", "scheme": "bearer"}
    # Inject gateway path prefix as the OpenAPI server URL so Swagger UI
    # generates correct curl examples. The FastAPI app root_path above drives
    # the docs page's OpenAPI URL; this servers block drives "try it out".
    if settings.root_path:
        schema["servers"] = [{"url": settings.root_path}]
    api.openapi_schema = schema
    return schema


api.openapi = _custom_openapi

# Every signed route admits its requests through the admission core, which signs
# every answer naming a request, a path no route serves included, and refuses to
# start over a route that neither admits through it nor is marked here. Health,
# the OpenAPI document and the administrator routes, which take the shared
# administrator key rather than a signature, are served unauthenticated.
app = install(
    api,
    admission.registry_core,
    unauthenticated=Unauthenticated.of(
        "/health",
        "/admin/api-keys",
        "/admin/api-keys/{key_id}",
        "/admin/api-keys/issuances/{issuance_id}",
        "/admin/status",
        "/admin/time",
        "/admin/lifecycle/{loop}/pause",
        "/admin/lifecycle/{loop}/resume",
        "/admin/lifecycle/{loop}/run-cycle",
        "/admin/lifecycle/{loop}/preview",
        "/admin/introductions/{introduction_id}",
        "/admin/rfqs/{rfq_id}",
        "/admin/rfqs/{rfq_id}/takedown",
    ),
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "core_registry.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
    )
