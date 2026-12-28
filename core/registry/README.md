# Listing Registry

FastAPI service that stores published marketplace listings and serves
them through a filter-spec-driven discovery API. Every request is signed under
the marketplace's version 3 request profile and admitted through the admission
core (`kit/authenticated-requests`), which reserves it, resolves an exact retry
as its route declares, and signs every answer.
Stable publisher rows and listings are owned through canonical
`{scheme, identifier}` principal bindings.

## Features

- `GET /listings` with filter-spec-driven discovery (filters declared
  in `filter-spec.yaml`; a stale `filter_spec_etag` query parameter is
  refused with 412).
- `POST /listings` lazily creates a stable publisher on first verified
  publication.
- Ed25519 and EIP-191 principals use the same signer-injected wire contract.
- Publisher identity rotation requires proofs by both the current and
  replacement principals, with bounded overlap and explicit retirement.
- Optional API-key auth, gated independently for read and write
  (`REGISTRY_REQUIRE_READ_API_KEY`, `REGISTRY_REQUIRE_WRITE_API_KEY`);
  keys carry a read/write scope.
- Authority-authenticated self-description at
  `/.well-known/arkhai/registry-descriptor.json`.

## Quick start (local Compose)

```bash
# From repo root — brings up anvil (contracts pre-baked), both VM registries,
# both VM storefronts and their provisioning services. The base topology starts
# only with its development overlay, which carries each service's binds.
docker compose -f compose.vms.yml -f compose.vms-local.yml up -d

curl http://localhost:8080/health
```

Every read of listings, publishers and the filter specification is a signed request,
which the registry's client makes; an unsigned one is answered 400.

## Running standalone

```bash
cd core/registry
uv sync
export DATABASE_URL=sqlite:///./indexer.db
uv run registry-migrate        # or `make migrate`; the registry refuses an unmigrated database
uv run uvicorn core_registry.main:app --port 8080
```

`make serve` starts the server alone, so run `make migrate` first.

## Configuration files

Every setting below is read by its environment variable name from these
sources, a later one overriding an earlier one on a key both state:

1. the dotenv files `.env.local`, `.env` and `/app/shared-env/.env`, in that
   order, each skipped when absent;
2. one profile env file per entry of `ACTIVE_PROFILES`, a comma-separated list,
   each read as `config-<profile>.env` from `CONFIG_DIRECTORY` (the working
   directory when unset), in the listed order and skipped when absent;
3. the process environment.

`CONFIG_DIRECTORY` and `ACTIVE_PROFILES` are not settings: they select which
files configure the registry. A profile file has the dotenv form, so a JSON
value such as `REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES` is written
on one single-quoted line, and a hex identifier stays a string:

```
# config-bare-metal-registry.env: public development values (Anvil's well-known
# account 3), never for a public network
REGISTRY_AUTHORITY_ID=bare-metal-registry
REGISTRY_AUTHORITY_IDENTIFIER=0x90f79bf6eb2c4f870365e785982e1f101e93b906
REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES='[{"account": "...", ...}]'
```

`REGISTRY_FILTER_SPEC_PATH` names the filter specification the registry serves,
in a profile file or the environment; unset, it serves the packaged
`src/core_registry/filter-spec.yaml`.

## API key auth

Read access (discovery, lookups) and write access (publish/update/delete
listings and publisher rotation) gate independently via `REGISTRY_REQUIRE_READ_API_KEY`
and `REGISTRY_REQUIRE_WRITE_API_KEY`. When a gate is on, the matching
routes require `Authorization: Bearer <key>` against an active row in
`api_keys`; write routes additionally require the key's scope to be
`write` (a write key also satisfies reads). Operators mint keys via
`POST /admin/api-keys` (gated by `REGISTRY_ADMIN_API_KEY`), passing
`scope: read|write`; a single write-scoped bootstrap key can be seeded
via `REGISTRY_BOOTSTRAP_API_KEY` on first start.

## Registry descriptor

Startup requires `REGISTRY_DESCRIPTOR_BASE_URL`,
`REGISTRY_DESCRIPTOR_DISPLAY_NAME`, and
`REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY`. The service combines those public
operator assertions with the active authority signer, filter-spec schema, and
read gate. If reads require an API key,
`REGISTRY_DESCRIPTOR_ACCESS_ACQUISITION_POINTER` is also required; public
registries reject that setting.

`REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES` lists the dispute
authorities the registry recommends
([configuration](../../openspec/specs/registry-discovery/configuration.md)). Startup
refuses an entry a role's own `[[Dispute]]` configuration would refuse, and the
descriptor serves the optional keys an entry states and omits the others.

The descriptor read is a public operation: its request carries only a request
identity, and the registry answers it signed over that identity. Any client can
bootstrap from only an `https` URL with
`RegistryClient.bootstrap_registry_descriptor()`, which verifies the response
against the principals carried in the descriptor, and refuses a descriptor naming
another base URL, before returning it; `allow_insecure_http=True` admits a plain
`http` URL for a local or test registry. A normally constructed, externally
pinned client uses `get_registry_descriptor()` instead. The endpoint does not
require the registry read key, so a caller can discover the acquisition pointer
first. Its signed response proves possession of the registry signing credential;
it is not third-party endorsement of the operator or URL.

Recorded outcomes answer an exact retry of a publication, update or deletion for
`AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS` (a day when unset),
and expired replay rows are swept every
`AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS` (a day when unset).

## Database

- Dev: SQLite (`DATABASE_URL=sqlite:///./indexer.db`)
- Production: Postgres (`DATABASE_URL=postgresql://...`)

Schema is managed by Alembic, whose scripts are packaged with the registry
(`src/core_registry/alembic/`) and begin at one baseline revision, the schema the
v0.3.0 release builds. `registry-migrate` adopts a v0.3.0 database at that
baseline and upgrades to the script head, reading only `DATABASE_URL` and
`LOG_LEVEL` from the registry's settings files; `registry-migrate --check` reports
the database's state and the revisions that differ without changing anything.
The registry refuses to start on a database the command has not brought to its
script head, and refuses a database from before v0.3.0 or one with tables but no
recorded revision as unsupported, to be replaced by a fresh one. A revision that
drops a table marks the database owed a compaction, and on SQLite the command runs
`VACUUM` after the upgrade, outside any transaction. The chart runs
the command as an init container and Compose before the application; locally,
`make migrate`.

## API endpoints

Service documentation is served at `/docs` (Swagger UI). The interesting
endpoints:

- `GET /health`
- `GET /publishers` / `GET /publishers/{publisher_id}`
- `POST /listings` (recorded: an exact retry is answered with its outcome)
- `GET /listings` (filter-spec-driven discovery)
- `PUT /listings/{listing_id}` (recorded)
- `DELETE /listings/{listing_id}` (recorded)
- `POST /publishers/{publisher_id}/identity-rotations`
- `POST /publishers/{publisher_id}/identity-rotations/{nonce}/retire`
- `GET /filter-spec` (returns the active filter spec + ETag)
- `GET /.well-known/arkhai/registry-descriptor.json` (a public operation, answered signed)
- `GET /.well-known/arkhai/registry-descriptor.json` (signed self-description)
- `POST /admin/api-keys` (admin)
- `GET /api/v1/system/config`
- `GET /api/v1/system/stats`

## Identity format

Publishers have stable local IDs and one or more lifecycle bindings to strict
marketplace principals. EIP-191 identifiers are normalized lowercase
addresses; Ed25519 identifiers are canonical unpadded base64url public keys.
Authorization compares the complete principal, never identifier text alone.
