# Repository Tools

This directory contains repo-owned developer and validation tools that are
larger than a shell wrapper but are not part of the market runtime services,
and standalone infrastructure components: software the market's deployments
run beside them, which is not itself a market service, depends on no internal
package, and can be lifted into a repository of its own as it stands (see
[Standalone infrastructure components](#standalone-infrastructure-components)).

The main purpose of this namespace is to keep operational tooling versioned
with the code it validates. These tools encode repeatable workflows such as
local issue discovery, clean-machine validation, artifact collection, and issue
packet generation, so contributors can reproduce failures without relying on a
private runbook or an ad hoc shell history.

This tooling does not replace the existing unit, integration, smoke, or e2e
tests. Those tests answer whether a specific code path behaves correctly under
the environment they were given. The tools here answer a broader operational
question: what happens when a contributor or clean host tries to build, start,
validate, diagnose, and file issues for the whole repo workflow? They orchestrate
the existing tests, preserve environment and command evidence, make workarounds
explicit, and turn failures into reviewable issue packets.

At a high level, the developer and validation tools are invoked through thin
wrappers in `scripts/`. The wrapper establishes the repository root and runtime environment,
then hands off to the implementation package under `tools/`. Tool packages own
their configs, schemas, tests, and internal modules. User-facing workflow docs
live in `docs/`, while generated outputs stay under ignored `.scm-local/`
directories.

Use the stable entrypoints in `scripts/` from the repository root. A developer or
validation tool's files under `tools/` are implementation packages, configs,
schemas, and tests for those entrypoints.

## Current Tools

### `issue-discovery/`

YAML-driven harness for finding local and clean-machine failures, collecting
artifacts, and preparing issue candidates without silently fixing runtime state.

Stable entrypoint:

```bash
./scripts/issue-discovery --help
```

Modes:

- `strict` runs the configured validation path without applying hidden fixes.
  It is the baseline answer to "what fails on this repo as-is?"
- `continue --with <workaround>` resumes after an explicit named workaround
  from `config/workarounds.yaml`. Use it to move past a known blocker while
  preserving evidence that later results depend on that workaround.
- `profile <name>` runs a narrower diagnostic profile from
  `config/profiles.yaml`, such as a targeted reproduction for a known failure
  class.
- `clean-room plan|script <sequence>` renders a YAML-defined clean-machine
  sequence from `config/clean-room/`. The Multipass wrapper uses this to run
  strict mode first, then explicit continuations, inside a disposable VM.
- `issue list|show|create` inspects generated issue candidates and can create a
  GitHub issue after redaction and duplicate checks.

Primary docs:

- `docs/development/ISSUE_DISCOVERY.md` - operator workflow for strict runs,
  continuations, clean-room runs, artifacts, and issue filing.
- `docs/development/VALIDATION_RUNBOOK.md` - manual validation runbook covering local mock,
  clean Ubuntu/Multipass, and GCP/KVM proof paths.
- `tools/issue-discovery/README.md` - package-level note for the Python tool.

Related wrappers:

- `scripts/issue-discovery` - repo-root wrapper that runs the Python CLI.
- `scripts/bootstrap-clean-host-ubuntu.sh` - prepares a fresh Ubuntu host and
  runs the configured validation command or clean-room sequence.
- `scripts/clean-room/multipass-run.sh` - creates a disposable Multipass VM,
  transfers the current branch, runs the clean-host bootstrap, fetches
  artifacts, and tears down the VM by default.

## Issue Discovery Layout

- `src/issue_discovery/` - CLI, phase runner, artifact collection, redaction,
  clean-room sequence rendering, and issue candidate logic.
- `config/phases/` - YAML phase definitions for local strict runs, targeted
  reproductions, and bootstrap checks.
- `config/clean-room/` - ordered clean-room sequences that compose strict and
  continuation runs.
- `config/profiles.yaml` - named profiles that select phase files and
  environment.
- `config/workarounds.yaml` - explicit continuation workarounds and their
  resume points.
- `config/collectors.yaml` - artifact collectors run after failures or at
  configured points.
- `config/redactions.yaml` - redaction rules applied before issue packets are
  shown or filed.
- `schemas/` - JSON schemas for the YAML config files.
- `tests/` - unit tests for config loading, runner behavior, artifacts,
  redaction, issue candidate generation, bootstrap integration, and clean-room
  rendering.

Generated run output belongs under `.scm-local/` and must not be committed.
Typical locations are:

- `.scm-local/issue-discovery/runs/<run-id>/`
- `.scm-local/clean-room-runs/<vm-name>/`
- `.scm-local/clean-room/`

## Development

Run the issue-discovery test suite from its package directory:

```bash
cd tools/issue-discovery
uv run pytest
```

Run the CLI from the repo root through the wrapper:

```bash
./scripts/issue-discovery --dry-run strict
./scripts/issue-discovery issue list .scm-local/issue-discovery/runs/<run-id>
./scripts/issue-discovery clean-room plan local-vm
```

When changing tool behavior, update tests first or alongside the change. Keep
tool commits separate from generated artifacts and unrelated service lockfiles.

## Standalone infrastructure components

A standalone component is generic infrastructure that is not specific to this
marketplace: it names no host, lease, site, or other market concept, depends on
no internal package — only on third-party distributions and the standard
library — and can be lifted into its own repository as it stands. It owns its
interface, such as a specification, a test vector, or a pins file, and the
market's code conforms to that interface, never the reverse. It carries its own
`LICENSE` and semantic version, and is not invoked through `scripts/`.

`make check-architecture` does not read `tools/`, so each component holds its own
dependency boundary in a structure test, and its tests join `make test` through
a root target.

### `frp-grant-admission/`

An frps server plugin admitting a relay proxy only for the remote port a signed
grant names. Its [README](frp-grant-admission/README.md) is the grant's
specification.

- `make test` (in its directory) runs the unit and in-process integration tests
  with no network; its real-frp tests skip.
- `make test-frp` fetches the frp release `frp-pins.toml` pins, verifies each
  archive against its SHA-256, and runs real `frps` and `frpc` against the
  plugin, failing if any test skips or none runs.
- `make test-floor` runs the unit tests, the test vector included, with each
  runtime dependency at the lowest release the project declares, in an
  environment of its own; it needs the network.
- `make build` builds its wheel into its own `dist/`.
- From the repository root, `make test-frp-grant-admission` runs its `make test`
  and is part of `make test` and the Tests workflow's matrix;
  `make test-frp-grant-admission-frp` and `make test-frp-grant-admission-floor`
  run the other two, which the Tests workflow's `frp · real-frp gate` job runs.
- `make build-frp-grant-admission`, part of `make build`, builds its image from
  its own directory as `arkhai:frp-grant-admission`, which a load (`make load`)
  builds under its revision name and stores.

### `injected-time/`

One source of the time of the world per process (distribution
`arkhai-injected-time`, import `injected_time`): wall time, or an injected
instant a test sets and moves only forward; the one rule reading a time value;
the time file a process with no route of its own reads; and a framework-free
route service each service binds behind its own administrator authentication.
It depends on the standard library alone. Its [README](injected-time/README.md)
is its interface, and its specification is
[`injected-time`](../openspec/specs/injected-time/spec.md). Every published
package reading the time of the world depends on it.

- `make test` (in its directory) type-checks the package and runs its unit and
  integration tests, the structure test holding its boundary among them.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-injected-time` runs its `make test` and
  is part of `make test` and the Tests workflow's matrix; `make
  dist-injected-time`, part of `make dist`, builds its wheel into `.dist/`.

### `keyset-aead/`

Authenticated encryption with associated data under a Tink keyset (distribution
`arkhai-keyset-aead`, import `keyset_aead`): a value encrypted under the keyset's
primary key and bound to the associated data its caller gives, the key id each
ciphertext names read without decrypting, the keysets it admits — AES-256-GCM
AEAD keys with Tink's own output prefix and an enabled primary — and
a re-encryption under the primary key checked before it is returned. It depends on
Tink alone. Its [README](keyset-aead/README.md) is its interface, and its
specification is [`keyset-aead`](../openspec/specs/keyset-aead/spec.md); keysets
are generated and edited with Tinkey, Tink's own tool.

- `make test` (in its directory) type-checks the package and runs its unit tests,
  the structure test holding its boundary among them.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-keyset-aead` runs its `make test` and is
  part of `make test` and the Tests workflow's matrix; `make dist-keyset-aead`,
  part of `make dist`, builds its wheel into `.dist/`.

### `request-replay/`

Replay refusal, exact-retry resolution and in-flight leasing over an opaque request
key (distribution `arkhai-request-replay`, import `request_replay`): a request
reserved before it runs, a second copy or a changed reuse refused, an exact retry
run again or answered its recorded response as its route declares, a lease held
while an attempt runs, every row bounded by an expiry and deleted by a sweep, a
`sqlite3` store and a SQLAlchemy store, the table's statements for each service's
own migrations to run, ASGI helpers, and a harness proving a route may run an exact
retry again. It depends on the standard library alone; its SQLAlchemy store needs
the `sqlalchemy` extra. Its [README](request-replay/README.md) is its interface;
`kit/authenticated-requests` is the market layer over it.

- `make test` (in its directory) type-checks the package and runs its unit tests,
  the structure test holding its boundary among them, and its library-integration
  tests, which run every rule on both stores over real SQLite files.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-request-replay` runs its `make test` and is
  part of `make test` and the Tests workflow's matrix; `make dist-request-replay`,
  part of `make dist`, builds its wheel into `.dist/`.

### `ssh-access-probe/`

An SSH access probe (distribution `arkhai-ssh-access-probe`, import
`ssh_access_probe`): it checks the key a server presents against pinned keys and asks,
without a signature, whether a public key would be accepted for a user (RFC 4252,
section 7), then reports what it observed. It holds no private key, so it never
authenticates or opens a session. It depends on asyncssh, an established SSH client.
Its [README](ssh-access-probe/README.md) is its interface, and says what a probe
proves and what it never does.

- `make test` (in its directory) type-checks the package and runs its unit tests,
  the structure test holding its boundary among them, then its integration tests
  over loopback sockets and a real `sshd`, which skip where `sshd` is absent.
- `make test-sshd` runs the real-`sshd` tests alone and fails if any skips or none
  runs; the Tests workflow's `ssh-access-probe-gate` job runs it.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-ssh-access-probe` runs its `make test` and is
  part of `make test` and the Tests workflow's matrix; `make dist-ssh-access-probe`,
  part of `make dist`, builds its wheel into `.dist/`.

### `eventing/`

One eventing system per service (distribution `arkhai-eventing`, import
`eventing`): declared kinds of event under a versioned envelope, recorded in the
producer's own database transaction, and delivered in order to each destination of
each named consumer, each delivery retried until it succeeds or is abandoned, with per-destination state, park and resume, a
finally sink, routes as SQL conditions evaluated by sqlglot, retention by time per
table, and a framework-free read and status service each service binds behind its
own administrator authentication. It depends on the standard library, SQLAlchemy,
pydantic and sqlglot, and supplies its tables and one schema step per version for
each service's own migration chain to apply. Its [README](eventing/README.md) is its
interface, and its specification is
[`eventing`](../openspec/specs/eventing/spec.md).

- `make test` (in its directory) type-checks the package and runs its unit tests,
  the structure test holding its boundary among them, and its library-integration
  tests over real SQLite files.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-eventing` runs its `make test` and is part of
  `make test` and the Tests workflow's matrix; `make dist-eventing`, part of `make
  dist`, builds its wheel into `.dist/`.

### `build-inventory/`

Layout 2 of a build's CycloneDX inventory and of a release's record (distribution
`arkhai-build-inventory`, import `build_inventory`): the reader, under the profile
each repository sets, refusing every problem at once by a stable code; the
deterministic writer, the record transform and the names a build's artifacts are
stored under; a chart package's member checks, with the `git` helper answering
which member paths Git ignores; the packing contract, the declared packing build,
the check of a packing image's report against it and the exact `docker run` that
packs a chart, with the `packing` module running it; and the layout's test
vectors, package data the built wheel ships, which hold a reader or packer in any
language to the layout and the contract. It depends on the standard library alone,
and its core starts no process. Its [README](build-inventory/README.md) is its
interface, and its specification is
[`build-inventory`](../openspec/specs/build-inventory/spec.md). No script invokes it
as a command: this repository's scripts import its source from this checkout
through `scripts/release_bom.py` — the release checks, to read a layout-2 record
offline under a plain `python3`
([`published-packages.md`, "The release record"](../docs/guidance/repository/published-packages.md#the-release-record)),
and `scripts/pack_chart.py`, to pack the chart
([`package-versions.md`, "The version check"](../docs/guidance/repository/package-versions.md#the-version-check)).

It is built here, by its own `make build`, and is no release component: this
repository distributes it nowhere, and no root target builds it into the
wheelhouse or pushes it.

- `make test` (in its directory) type-checks the package and runs its unit tests,
  the vectors, the packing cases among them, the structure test holding its
  boundary, and its `packing` module through its runner seam, with no Docker; and
  the external-process integration tests of its `git` helper, against real Git in
  a scratch repository, of its core in an interpreter where no process can start,
  and of its built wheel, built and installed with uv and read with no checkout.
- The packing's real `docker run` is external-process integration with Docker in
  `scripts/tests/test_pack_chart.py`, against a stand-in packing image built from
  the public Helm `.helm-version` pins
  ([`chart-render-tests.md`, "The supported Helm"](../docs/guidance/repository/chart-render-tests.md#the-supported-helm)).
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-build-inventory` runs its `make test` and is
  part of `make test` and the Tests workflow's matrix.

### `openapi-build/`

What a repository builds from its OpenAPI 3.1 specifications (distribution
`arkhai-openapi-build`, import `openapi_build`, one command, `openapi-build`): it refuses a
specification no client can be made from, generates Python classes and clients, refuses an
incompatible difference that a specification's version hides, and compiles a TypeScript
client of each. A repository states its services in `openapi-build.toml` and may name a
module of its own rules; this repository's file is at its root, and its rules are
`kit/authenticated-requests`'s. The tool pins the programs it downloads, by SHA-256. Its
[README](openapi-build/README.md) is its interface, and its specification is
[`openapi-build`](../openspec/specs/openapi-build/spec.md). What this repository generates
from a specification, and why, is
[`service-api-contracts`' architecture](../openspec/specs/service-api-contracts/architecture.md).

It is no release component: no root target builds it into the wheelhouse or pushes it.
Another repository takes its published wheel by version and SHA-256. Here it runs from this
checkout's source, and no service, client or kit depends on it or imports it. Generation
needs the standard library alone, so it runs before any wheel is built, and
`scripts/uv_project.py` and `scripts/api_specifications.py` reach its source the same way.

- `make test` (in its directory) type-checks the package and runs its unit tests, the
  structure test holding its boundary among them, and its external-process integration
  tests, over a sample service that names nothing of this marketplace. A test whose
  program the machine has not got skips, except under `API_GENERATORS_REQUIRED=1`.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
- From the repository root, `make test-openapi-build` runs its `make test` and is part of
  `make test` and the Tests workflow's matrix, whose job sets the gate variable.
- `make generate-api-code`, `check-api-specifications`, `compare-api-specifications`,
  `check-typescript-clients` and `install-openapi-generator` run its commands over this
  repository's specifications; the Tests workflow runs the three checks in one job.

## Lane collaborators

A lane collaborator is a stand-in for a service outside this repository, run by
the end-to-end lanes and the local Helm release so a scenario can reach the
service's public interface without an external deployment. Unlike a standalone
component it may import internal kits — it wraps their engines rather than
restating them — and unlike a developer tool it is not invoked through
`scripts/`. Nothing imports it, and it ships only as a development image. A
double takes its producer's decisions from rules a scenario installs, never from
a copy of the producer's logic.

The lane doubles' control contract is the one shared part: a library, not a
collaborator, that every double and the end-to-end harness import, so a
scenario drives a double through a typed client without installing the double.
`make dist` builds its wheel for the doubles' images and the harness; the
release wheelhouse, `make dist-release`, does not carry it
([`published-packages.md`](../docs/guidance/repository/published-packages.md)).

Each lane double's image has its own target in `tools/Makefile`, built with the
repository root as its context so its Dockerfile can copy the wheelhouse. The
root's `make build-tools` builds every lane double's image (the standalone
components' images are `make build`'s); it is part of `make build-dev` and each
lane's `build-e2e-*` target, and nothing pushes the images.

### `drawio-svg/`

Renders a draw.io source to the SVG that is its export (distribution
`arkhai-drawio-svg`, import `drawio_svg`): shapes as shapes and text as text, the
drawing alone, from the source's bytes alone, so the same source renders to the
same bytes anywhere. It draws four kinds of cell, a rounded rectangle, a dot, a
label and a connector, and refuses a source holding anything else, naming every
problem at once by a stable code. Its two commands render each source's export
beside it and check a committed export against its source; a third prints the graph
a source's data states, its boxes and the edges joining them, for whoever holds a
drawing to a model. Its test vectors,
package data the built wheel ships, hold a renderer in any language to the same
exports and refusals. It depends on the standard library alone and starts no
process. Its [README](drawio-svg/README.md) is its interface.

- `make test` (in its directory) type-checks the package, then runs its unit
  tests, the vectors and the structure test among them, and the external-process
  integration tests of its commands and of its built wheel.
- `make build` builds its wheel into its own `dist/`.
- From the repository root, `make test-drawio-svg` runs its `make test` and is part
  of `make test` and the Tests workflow's matrix. `make diagrams` renders every
  diagram's export from its source, and `make check-diagrams`, which the Tests
  workflow's `check · diagrams` job runs, fails where an export is not what its
  source renders ([`diagrams.md`](../docs/guidance/repository/diagrams.md)).

### `payments-lane-double/`

An HTTPS double of the Arkhai Payments service, mirroring its API over the
payments kit's engine, with committed public development fixtures, served under
the lane CA `tools/lane-double-controls/tls/` generates. Its
[README](payments-lane-double/README.md) says what it serves, what its results
establish and what they do not.

- `make test` (in its directory) runs its unit and application-integration
  suites.
- From the repository root, `make test-payments-lane-double` runs its
  `make test` and is part of `make test` and the Tests workflow's matrix.
- `make build-payments-lane-double` in `tools/`, part of the root's
  `make build-tools`, builds `arkhai:payments-lane-double`.

### `mediation-lane-double/`

An HTTPS double of an `arkhai.mediation.v1` dispute authority, reproducing its
API mechanics against the mediation kit's vendored contract, extending holds at
the payments double as the authority's account, and ruling a case only as a
scenario's rule says. Its fixtures — the authority's identity at
`https://mediation-double:8443`, the parties' tokens and the control token — are
committed public development values, and it serves under the same lane CA. Its
[README](mediation-lane-double/README.md) says what it serves, its deviation
from its producer, and what its results establish.

- `make test` (in its directory) runs its unit and application-integration
  suites.
- From the repository root, `make test-mediation-lane-double` runs its
  `make test` and is part of `make test` and the Tests workflow's matrix.
- `make build-mediation-lane-double` in `tools/`, part of the root's
  `make build-tools`, builds `arkhai:mediation-lane-double`.

### `account-lane-double/`

An HTTPS double of the account service, run in the VM lane only, serving the
account service contract the identity kit publishes — RFC 8414 metadata, the
authorization code grant with PKCE and the device grant, refresh by resource
indicator, key writeback, revocation, and account certificates signed with its
fixture's key — and signing in only the account a scenario programs. Its fixture —
the issuer `https://account-double:8443`, the client, the signing key and the
control token — holds committed public development values, and it serves under
the same lane CA. Its [README](account-lane-double/README.md) says what it serves
and its deviation from a producer, of which there is none: it mirrors the
published contract.

- `make test` (in its directory) type-checks the package and runs its unit and
  application-integration suites.
- From the repository root, `make test-account-lane-double` runs its
  `make test` and is part of `make test` and the Tests workflow's matrix.
- From the repository root, `make dist-account-lane-double`, part of `make dist`
  and `make dist-ci`, builds its wheel into `.dist`, from which the buyer CLI's
  login tests install it to run its application in process.
- `make build-account-lane-double` in `tools/`, part of the root's
  `make build-tools`, builds `arkhai:account-lane-double`.

### `lane-double-controls/`

The doubles' control contract (import `lane_double_controls`), which the
API-credit sample app serves too: the rule, fault, time, funding, rotation,
ruling and account models, the control route declarations, the typed
`ControlClient`, the transport-fault middleware, the time control over a party's
injected time, and the lane CA generator and certificates for every double. Its
[README](lane-double-controls/README.md) lists the controls and their refusals.

- `make test` (in its directory) checks the committed certificates, type-checks
  the package, and runs its unit and integration suites.
- From the repository root, `make test-lane-double-controls` runs its
  `make test` and is part of `make test` and the Tests workflow's matrix.

## Adding More Tools

Prefer this structure for new repo-owned tools:

```text
tools/<tool-name>/
  README.md
  pyproject.toml
  src/<package_name>/
  tests/
```

Add a thin wrapper under `scripts/` when the tool is intended to be run from the
repo root. Put user-facing workflow docs under `docs/`, and keep implementation
details in the tool package README.
