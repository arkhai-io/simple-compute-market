"""Compute provisioning's migration chain.

The chain begins with one baseline per package whose tables the database
holds, each fixed DDL reproducing what the marketplace v0.3.0 release built on
a fresh database, composed in foreign-key order: the resource pools every
pool-scoped table names, the relays, VM's pool configuration, the hosts, the
jobs, this service's own tables, the fulfillment aggregate, and the site
ledger. Every migration merged after that release follows, in order, the
admission core's replay table among them. A
database recording every ID the v0.3.0 chain recorded is adopted at the
baseline; any other database the chain did not build is refused.

Every migration takes only the database connection, never the service's
configuration, so one database migrates to one schema and one set of rows
under any configuration.
See openspec/specs/deployment-state/spec.md#requirement-service-owned-migration-history.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import Connection, text

from compute_provisioning.hosts import ConnectionEnvelope, ProtectedValue
from compute_provisioning.hosts.migrations import BASELINE as HOSTS_BASELINE
from compute_provisioning.hosts.migrations import mark_hosts_for_key_adoption
from compute_provisioning.jobs.migrations import BASELINE as JOBS_BASELINE
from compute_provisioning.jobs.migrations import MIGRATIONS as JOBS_MIGRATIONS
from compute_provisioning.relays.migrations import BASELINE as RELAYS_BASELINE
from compute_provisioning_ansible.connection import SSH_CONNECTION_KIND, SshConnectionCodec
from market_fulfillment.migrations import BASELINE as FULFILLMENT_BASELINE
from market_resource_pools.migrations import BASELINE as POOLS_BASELINE
from market_authenticated_requests.sqlalchemy_support import SQLALCHEMY_REPLAY_TABLE_MIGRATION
from market_schema_migrations import Chain, Migration
from market_site.migrations import BASELINE as SITE_BASELINE
from market_site.migrations import MIGRATIONS as SITE_MIGRATIONS
# VM's pool configuration is VM's table, held in this database; VM's package
# owns its baseline.
from vm_provisioning_adapter.migrations import BASELINE as VM_BASELINE

logger = logging.getLogger(__name__)

SERVICE = "compute provisioning"
COMMAND = "compute-provisioning-migrate"

_SERVICE_BASELINE_DDL = (
    """
    CREATE TABLE provisioning_replay_reservations (
        principal_scheme VARCHAR NOT NULL,
        principal_identifier VARCHAR NOT NULL,
        request_id VARCHAR NOT NULL,
        request_hash VARCHAR NOT NULL,
        dispatch_lease_expires_at DATETIME NOT NULL,
        dispatch_attempt_count INTEGER DEFAULT '1' NOT NULL,
        response_status INTEGER,
        response_body JSON,
        response_body_empty BOOLEAN DEFAULT '0' NOT NULL,
        response_media_type VARCHAR,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
        completed_at DATETIME,
        PRIMARY KEY (principal_scheme, principal_identifier, request_id)
    )
    """,
    """
    CREATE TABLE capacity_release_callback_outbox (
        capacity_reservation_id VARCHAR NOT NULL,
        attempt_count INTEGER DEFAULT '0' NOT NULL,
        last_error TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
        last_attempted_at DATETIME,
        delivered_at DATETIME,
        PRIMARY KEY (capacity_reservation_id)
    )
    """,
    """
    CREATE TABLE lease_end_report_outbox (
        event_id VARCHAR NOT NULL,
        capacity_reservation_id VARCHAR NOT NULL,
        peer VARCHAR NOT NULL,
        report TEXT NOT NULL,
        parked BOOLEAN DEFAULT '0' NOT NULL,
        attempt_count INTEGER DEFAULT '0' NOT NULL,
        last_error TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
        last_attempted_at DATETIME,
        delivered_at DATETIME,
        PRIMARY KEY (event_id)
    )
    """,
    "CREATE INDEX ix_lease_end_report_outbox_capacity_reservation_id "
    "ON lease_end_report_outbox (capacity_reservation_id)",
    """
    CREATE TABLE provisioning_trusted_principals (
        role VARCHAR NOT NULL,
        principal_scheme VARCHAR NOT NULL,
        principal_identifier VARCHAR NOT NULL,
        generation INTEGER NOT NULL,
        valid_until DATETIME,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
        PRIMARY KEY (role, principal_scheme, principal_identifier)
    )
    """,
    """
    CREATE TABLE provisioning_identity_rotation_audit (
        nonce VARCHAR NOT NULL,
        role VARCHAR NOT NULL,
        current_scheme VARCHAR NOT NULL,
        current_identifier VARCHAR NOT NULL,
        replacement_scheme VARCHAR NOT NULL,
        replacement_identifier VARCHAR NOT NULL,
        overlap_seconds INTEGER NOT NULL,
        intent_expires_at INTEGER NOT NULL,
        applied_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
        PRIMARY KEY (nonce)
    )
    """,
    """
    CREATE TABLE definition_document_imports (
        document_kind VARCHAR NOT NULL,
        digest VARCHAR NOT NULL,
        imported_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
        PRIMARY KEY (document_kind)
    )
    """,
)


def _create_service_baseline(connection: Connection) -> None:
    for statement in _SERVICE_BASELINE_DDL:
        connection.exec_driver_sql(statement)


class MigrationDataError(RuntimeError):
    """Stored data a migration cannot map without guessing; it rewrote nothing."""


def _json_mapping(value: Any, *, label: str) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise MigrationDataError(f"{label} is not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise MigrationDataError(f"{label} must be a JSON object")
    return value


_SSH_VERSION_2 = 2
_SSH_VERSION_3 = 3


def _rewrite_ssh_connections_to_version_2(connection: Connection) -> None:
    """Rewrite every host's ``ssh`` connection stored at version 1 to version 2.

    The v0.3.0 chain stored hosts at ``ssh`` version 1, which no codec serves,
    so such a host runs no work and every job dispatched to it fails before
    its playbook. Version 2 is version 1 with one optional field,
    ``public_port``, which falls back to the connection's port when absent, so
    the mapping is exact: the version changes and the public fields and
    protected values stay byte for byte as stored. Each connection's public
    fields are first checked by the ``ssh`` codec, which neither encrypts nor
    decrypts; if it refuses any, the migration fails naming every refused host
    and rewrites none.

    This step writes version 2. Validation uses only the fields that version
    2 and version 3 share; a version-1 row cannot already carry a host pin.

    Only the host row holds a connection: a job names its host and reads the
    host's connection when it is dispatched, so an unfinished job runs against
    the rewritten one.
    """
    rows = _validated_legacy_ssh_hosts(connection, 1, _SSH_VERSION_2)
    for host_id in rows:
        connection.execute(
            text("UPDATE hosts SET connection_version = :version WHERE host_id = :host_id"),
            {"version": _SSH_VERSION_2, "host_id": host_id},
        )
    if rows:
        logger.info(
            "Rewrote %d ssh connection(s) from version 1 to version %d",
            len(rows),
            _SSH_VERSION_2,
        )


def _validated_legacy_ssh_hosts(
    connection: Connection, source_version: int, destination_version: int
) -> list[str]:
    """Validate the named version's rows before writing any of them."""
    codec = SshConnectionCodec()
    rows = connection.execute(
        text(
            "SELECT host_id, connection_public, connection_protected FROM hosts "
            "WHERE connection_kind = :kind AND connection_version = :version "
            "ORDER BY host_id"
        ),
        {"kind": SSH_CONNECTION_KIND, "version": source_version},
    ).mappings().all()
    refused: list[str] = []
    for row in rows:
        try:
            public = _json_mapping(
                row["connection_public"], label=f"hosts {row['host_id']} connection_public"
            )
            protected = _json_mapping(
                row["connection_protected"],
                label=f"hosts {row['host_id']} connection_protected",
            )
            if "host_keys" in public:
                raise ValueError("a connection from before host pinning cannot state host_keys")
            codec.validate(
                ConnectionEnvelope(
                    kind=SSH_CONNECTION_KIND,
                    version=_SSH_VERSION_3,
                    public=public,
                    protected={
                        name: ProtectedValue.from_stored(value)
                        for name, value in protected.items()
                    },
                )
            )
        except (MigrationDataError, ValueError, KeyError, TypeError) as exc:
            refused.append(f"host {row['host_id']!r}: {exc}")
    if refused:
        raise MigrationDataError(
            f"{len(refused)} ssh connection(s) stored at version {source_version} are not valid at "
            f"version {destination_version}, so none was rewritten; restore a database "
            f"backup with valid connection records for these hosts, then rerun the migration:\n  "
            + "\n  ".join(refused)
        )
    return [row["host_id"] for row in rows]


def _rewrite_ssh_connections_to_version_3(connection: Connection) -> None:
    """Mark every upgraded host for adoption without altering its stored fields."""
    host_ids = _validated_legacy_ssh_hosts(connection, _SSH_VERSION_2, _SSH_VERSION_3)
    mark_hosts_for_key_adoption(connection, host_ids, _SSH_VERSION_3)
    if host_ids:
        logger.info("Marked %d SSH hosts for host-key adoption", len(host_ids))


def _drop_provisioning_replay_reservations(connection: Connection) -> None:
    """Drop the replay table version 2 requests were reserved in.

    The admission core's replay table holds the service's reservations, and a
    request signed under the profile those rows reserved is refused as an
    unsupported protocol, so they protect nothing; replay rows are not
    evidence. SQLite keeps a dropped table's pages, so the migration frees
    space and the run compacts the file after the chain.
    """
    connection.exec_driver_sql("DROP TABLE provisioning_replay_reservations")


def _add_capacity_release_request_origin(connection: Connection) -> None:
    """Record each pending capacity-released notification's request origin.

    A notification is resent under one request identity until the storefront
    acknowledges it, and its signed origin is part of that identity's request,
    so the origin is stored when the notification is first queued. A row queued
    before the column existed takes the instant it was queued.
    """
    connection.exec_driver_sql(
        "ALTER TABLE capacity_release_callback_outbox "
        "ADD COLUMN request_origin INTEGER NOT NULL DEFAULT 0"
    )
    if connection.dialect.name == "sqlite":
        queued_at = "CAST(strftime('%s', created_at) AS INTEGER)"
    else:
        queued_at = "CAST(EXTRACT(EPOCH FROM created_at) AS INTEGER)"
    connection.exec_driver_sql(
        f"UPDATE capacity_release_callback_outbox SET request_origin = {queued_at}"
    )


def _add_rotation_answers(connection: Connection) -> None:
    """Keep each applied principal rotation's answer in its audit row.

    A repeat of an applied rotation is answered as it was applied, from its
    audit. A rotation audited before the answer was kept takes it from the
    trusted principals the rotation wrote: the replacement's generation and the
    current principal's end of overlap, which a later rotation of the same role
    may since have moved.
    """
    connection.exec_driver_sql(
        "ALTER TABLE provisioning_identity_rotation_audit "
        "ADD COLUMN generation INTEGER NOT NULL DEFAULT 0"
    )
    connection.exec_driver_sql(
        "ALTER TABLE provisioning_identity_rotation_audit "
        "ADD COLUMN current_valid_until DATETIME NOT NULL DEFAULT '1970-01-01 00:00:00'"
    )
    connection.exec_driver_sql(
        """
        UPDATE provisioning_identity_rotation_audit SET
            generation = COALESCE((
                SELECT principal.generation FROM provisioning_trusted_principals AS principal
                WHERE principal.role = provisioning_identity_rotation_audit.role
                AND principal.principal_scheme = provisioning_identity_rotation_audit.replacement_scheme
                AND principal.principal_identifier = provisioning_identity_rotation_audit.replacement_identifier
            ), 0),
            current_valid_until = COALESCE((
                SELECT principal.valid_until FROM provisioning_trusted_principals AS principal
                WHERE principal.role = provisioning_identity_rotation_audit.role
                AND principal.principal_scheme = provisioning_identity_rotation_audit.current_scheme
                AND principal.principal_identifier = provisioning_identity_rotation_audit.current_identifier
            ), applied_at)
        """
    )


SERVICE_BASELINE: Migration[Connection] = Migration(
    "v0_3_0_baseline_compute_provisioning_service", _create_service_baseline
)
"""This service's own tables as the v0.3.0 release built them."""

SSH_CONNECTIONS_VERSION_2: Migration[Connection] = Migration(
    "20261108_001_ssh_connections_version_2", _rewrite_ssh_connections_to_version_2
)

SSH_CONNECTIONS_VERSION_3: Migration[Connection] = Migration(
    "20261119_001_ssh_connections_version_3", _rewrite_ssh_connections_to_version_3
)

DROP_PROVISIONING_REPLAY_RESERVATIONS: Migration[Connection] = Migration(
    "20261129_001_drop_provisioning_replay_reservations",
    _drop_provisioning_replay_reservations,
    frees_space=True,
)

CAPACITY_RELEASE_REQUEST_ORIGIN: Migration[Connection] = Migration(
    "20261129_002_capacity_release_request_origin", _add_capacity_release_request_origin
)

ROTATION_ANSWERS: Migration[Connection] = Migration(
    "20261129_003_rotation_answers", _add_rotation_answers
)

FLOOR_IDS: tuple[str, ...] = (
    "20260603_001_ansible_jobs_escrow_uid",
    "20260603_002_hosts_public_host",
    "20260603_003_vm_leases_table",
    "20260603_004_vm_leases_allocation_id",
    "20260707_001_site_allocations_executor_fields",
    "20260713_001_ansible_jobs_contract_fields",
    "20260713_002_resource_pools_and_hosts_pool_id",
    "20260720_001_multidimensional_capacity",
    "20260722_001_pools7_capacity_model_cutover",
    "20260724_001_legacy_vm_leases_to_fulfillment",
    "20260724_002_drop_vm_leases_table",
    "20260803_001_ansible_pool_config_vm_size_defaults",
    "20260804_001_hosts_gpu_model",
    "20260811_001_provisioning_replay_reservations",
    "20260815_001_pool_declared_offering_modes",
    "20260901_001_relay_reachable_hosts",
    "20260911_001_reservation_offering_mode_name",
    "20260921_001_host_identity",
    "20260921_002_capacity_declaration_contract",
    "20260921_003_capacity_declaration_attributes",
    "20260921_004_legacy_host_capacity_declarations",
    "20260922_001_pool_advertisement_and_backing",
    "20260927_001_drop_reservation_release_mirror",
    "20261002_001_host_connection_envelope",
    "20261002_002_job_envelopes",
    "20261002_003_bare_metal_job_shapes",
    "20261005_001_drop_job_contract_version",
    "20261005_002_reservation_release_requested_at",
    "20261006_001_drop_job_deal_correlation",
    "20261006_002_vm_job_backed_fulfillment",
    "20261006_003_vm_fulfillment_request_names_no_guest",
    "20261006_004_active_fulfillment_targets_on_reservations",
    "20261019_001_vm_provider_identity",
    "20261023_001_vm_pool_playbook_optional",
    "20261023_002_hosts_pool_optional",
    "20261027_001_vm_fulfillment_request_carries_no_connectivity",
    "20261028_001_retired_reservation_states",
    "20261028_002_hosts_drop_gpu_columns",
    "20261101_001_pool_relays",
    "20261101_002_relay_grant_keys",
    "20261101_003_relay_lease_grants",
    "20261102_001_lease_end_reports",
    "20261106_001_reservation_activated_at",
)
"""Every ID the v0.3.0 release's chain recorded on a database it built."""

CHAIN: Chain[Connection] = Chain(
    service=SERVICE,
    command=COMMAND,
    baselines=(
        POOLS_BASELINE,
        RELAYS_BASELINE,
        VM_BASELINE,
        HOSTS_BASELINE,
        JOBS_BASELINE,
        SERVICE_BASELINE,
        FULFILLMENT_BASELINE,
        SITE_BASELINE,
    ),
    migrations=(
        *SITE_MIGRATIONS,
        SSH_CONNECTIONS_VERSION_2,
        *JOBS_MIGRATIONS,
        SSH_CONNECTIONS_VERSION_3,
        SQLALCHEMY_REPLAY_TABLE_MIGRATION,
        DROP_PROVISIONING_REPLAY_RESERVATIONS,
        CAPACITY_RELEASE_REQUEST_ORIGIN,
        ROTATION_ANSWERS,
    ),
    floor_ids=FLOOR_IDS,
)
