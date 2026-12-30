---
tags: [repository, packaging, versioning, python]
---

# Published packages

What a marketplace release of this repository comprises, which of its Python
distributions are released, how they are named, what each depends on, and how a release
is recorded. A marketplace release is the set of bytes a deployer validated, and
nothing in the marketplace release components reaches a public channel but those bytes:
this repository's continuous integration builds and tests and publishes nothing,
merging to `dev` or `main` publishes nothing, and pushing a tag runs no publishing
workflow. A public version is permanent, and only the
deployer knows which bytes passed, so no workflow holds a credential that could
publish
([the deployment and state specification, "Continuous integration publishes nothing"](../../../openspec/specs/deployment-state/spec.md#requirement-continuous-integration-publishes-nothing)).
A release is stated by this repository's own record of it, and by nothing a store
holds: a committed build of a default-branch commit is loaded by `make load` as a
release candidate, named by its inventory's digest; the deployer validates and
promotes it; it is recorded by its `releases/<semver>` branch, its `marketplace-v<semver>`
tag and its bill of materials, derived from that inventory; and only then published.
How a change versions its packages is
[`package-versions.md`](package-versions.md); how the owner loads, cuts, and publishes a
release is [the release handbook](../../release-handbook.md).

## What a release comprises

`manifests/release-components.json` is the one declaration of a release's components,
read through `scripts/release_components.py`:

- `distributions`: every published wheel, by key, source path and distribution name, in
  dependency order;
- `images`: the five release images — `registry`, `storefront`, `provisioning`,
  `bare-metal-storefront`, `frp-grant-admission` — each by its published name, which is
  the tag stem in `arkhai:<name>-<rev9>`, and its local build name (`provisioning` is
  built as `compute-provisioning`);
- `chart`: the deployment chart's directory, `helm/`;
- `binaries`: the `market` binary, with its build target and output path;
- `development_images`: dev-env and the e2e-tests image, which a build's validation
  runs and no release ships.

Every key is required except `npm`. The reader refuses a missing or unknown key, a
duplicated name or distribution, a value of the wrong kind, and an `npm` list present
but empty. The load and its stages, the lanes' release-image mode and the binary build
read the declaration, and `make check-release-components` refuses a second list of
components in a workflow, the load's targets or a lane target
([`packaging-checks.md`](packaging-checks.md#checks)). The Makefile still says how each
component is built: `build-declared`, which the load's build (`make load-build`) runs,
names its build targets, and a dry-run test holds it to the declaration, so a component
joins the release with its declaration entry beside its own build.

The npm package of the credits middleware is built and tested but is not a release
component: a package a load cannot store has no validated bytes. It joins the
declaration as `"npm": [{"path": "domains/apicredits/middleware/typescript"}]` once a
development registry serves npm and a stage of the load stores it; until then no
marketplace release records or publishes it.

## Published packages

Registries, storefronts, provisioning, buyers, and the metering middleware are services
and tools that operators, sellers, and buyers install and run independently. Each of
them is published, along with the libraries and SDK clients they build on. Five other
projects are not: the end-to-end test harness (`arkhai-e2e-tests`), the demo API it
drives (`arkhai-apicredits-sample-app`), the issue-discovery development tool
(`scm-issue-discovery`), the lane doubles' control contract
(`lane-double-controls`), which only the end-to-end harness, the lane doubles, the
sample app and the buyer CLI's tests import, and the account service's double
(`account-lane-double`), whose application the buyer CLI's login tests run in process.

`make dist-release` builds the release's wheel set. It carries no distribution only tests
depend on: `make dist` adds `lane-double-controls`, `arkhai-apicredits-sample-app` and
`account-lane-double` for the lanes, CI and validation, whose images and test
environments install them from `.dist`. `scripts/tests/test_init_targets.py` holds that
they are exactly what `make dist` builds beyond the release set.

Distribution names are prefixed `arkhai-`. PyPI does not namespace distribution names
by organization, so the prefix is the project's namespace. Import names and console
scripts (`market`, `market-storefront`) are independent of the distribution name.

"Internal deps" are a package's dependencies on other repository distributions, required
ones first and then those an extra adds. Every one of them is itself in this table: a
published package installs from PyPI alone, so a dependency the table omits leaves it
uninstallable. Each package's version is the one its `pyproject.toml` declares.

| Package | Path | Internal deps |
|---|---|---|
| `arkhai-injected-time` | `tools/injected-time/` | none |
| `arkhai-keyset-aead` | `tools/keyset-aead/` | none |
| `arkhai-request-replay` | `tools/request-replay/` | none |
| `arkhai-eventing` | `tools/eventing/` | none |
| `arkhai-kit-alkahest` | `kit/alkahest/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-config`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-settlement-runtime` |
| `arkhai-kit-config` | `kit/config/` | `arkhai-kit-settlement-runtime` |
| `arkhai-kit-identity` | `kit/identity/` | `arkhai-injected-time` |
| `arkhai-kit-authenticated-requests` | `kit/authenticated-requests/` | `arkhai-injected-time`, `arkhai-kit-identity`, `arkhai-kit-schema-migrations`, `arkhai-request-replay` |
| `arkhai-kit-signed-http` | `kit/signed-http/` | `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-kit-deal-lifecycle-contracts` | `kit/deal-lifecycle-contracts/` | `arkhai-kit-identity` |
| `arkhai-kit-deal-lifecycle` | `kit/deal-lifecycle/` | `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity` |
| `arkhai-kit-deal-lifecycle-client` | `kit/deal-lifecycle-client/` | `arkhai-injected-time`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity` |
| `arkhai-kit-arkhai-mediation` | `kit/arkhai-mediation/` | `arkhai-injected-time`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity` |
| `arkhai-kit-deal-lifecycle-buyer` | `kit/deal-lifecycle-buyer/` | `arkhai-injected-time`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity` |
| `arkhai-kit-arkhai-payments` | `kit/arkhai-payments/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity`, `arkhai-kit-settlement-runtime` |
| `arkhai-kit-deal-servicing` | `kit/deal-servicing/` | `arkhai-kit-authenticated-requests`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity` |
| `arkhai-kit-policy` | `kit/policy/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-kit-settlement-runtime` | `kit/settlement-runtime/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-schema-migrations` |
| `arkhai-kit-negotiation-runtime` | `kit/negotiation-runtime/` | `arkhai-injected-time`, `arkhai-kit-identity`, `arkhai-kit-policy` |
| `arkhai-core` | `core/` | none |
| `arkhai-core-buyer` | `core/buyer/` | `arkhai-core`, `arkhai-core-registry-client`, `arkhai-injected-time`, `arkhai-kit-config`, `arkhai-kit-delivery`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime`, `arkhai-kit-signed-http` |
| `arkhai-core-storefront` | `core/storefront/` | `arkhai-core`, `arkhai-core-registry-client`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-config`, `arkhai-kit-identity`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations` |
| `arkhai-core-storefront-client` | `core/storefront-client/` | `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-core-registry-client` | `core/registry-client/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-kit-site` | `kit/site/` | `arkhai-eventing`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-identity`, `arkhai-kit-schema-migrations` |
| `arkhai-kit-site-client` | `kit/site-client/` | `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-kit-capability-shape` | `kit/capability-shape/` | none |
| `arkhai-kit-capability-admissibility` | `kit/capability-admissibility/` | `arkhai-kit-capability-shape` |
| `arkhai-kit-capability-pricing` | `kit/capability-pricing/` | `arkhai-kit-capability-shape` |
| `arkhai-kit-schema-migrations` | `kit/schema-migrations/` | none |
| `arkhai-kit-capacity-publication` | `kit/capacity-publication/` | `arkhai-core-storefront`, `arkhai-kit-resource-pools-contracts` |
| `arkhai-kit-introduction-custody-contracts` | `kit/introduction-custody-contracts/` | none |
| `arkhai-kit-introduction-custody` | `kit/introduction-custody/` | `arkhai-injected-time`, `arkhai-keyset-aead`, `arkhai-kit-introduction-custody-contracts` |
| `arkhai-core-registry` | `core/registry/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-introduction-custody`, `arkhai-kit-introduction-custody-contracts`, `arkhai-kit-schema-migrations`, `arkhai-request-replay` |
| `arkhai-kit-contact-exchange` | `kit/contact-exchange/` | `arkhai-core`, `arkhai-core-storefront-client`, `arkhai-kit-introduction-custody-contracts`, `arkhai-kit-settlement-runtime`, `arkhai-kit-signed-http` |
| `arkhai-kit-contact-exchange-storefront` | `kit/contact-exchange-storefront/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-contact-exchange`, `arkhai-kit-identity`, `arkhai-kit-introduction-custody`, `arkhai-kit-introduction-custody-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime` |
| `arkhai-kit-delivery` | `kit/delivery/` | `arkhai-injected-time`, `arkhai-kit-identity` (`events` extra: `arkhai-eventing`) |
| `arkhai-kit-delivery-apprise` | `kit/delivery-apprise/` | `arkhai-kit-delivery` |
| `arkhai-kit-fulfillment` | `kit/fulfillment/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site` |
| `arkhai-kit-pool-overrides` | `kit/pool-overrides/` | `arkhai-injected-time`, `arkhai-kit-schema-migrations`, `arkhai-kit-signed-http` |
| `arkhai-kit-resource-pools` | `kit/resource-pools/` | `arkhai-injected-time`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations` |
| `arkhai-kit-resource-pools-contracts` | `kit/resource-pools-contracts/` | `arkhai-kit-capability-admissibility`, `arkhai-kit-capability-shape` |
| `arkhai-kit-resource-pools-client` | `kit/resource-pools-client/` | `arkhai-kit-resource-pools-contracts` |
| `arkhai-kit-storefront` | `kit/storefront/` | `arkhai-core`, `arkhai-core-storefront`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-authenticated-requests`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime` |
| `arkhai-compute` | `domains/compute/` | `arkhai-kit-capability-shape` |
| `arkhai-bare-metal` | `domains/bare_metal/` | `arkhai-compute`, `arkhai-core`, `arkhai-kit-capability-shape`, `arkhai-kit-resource-pools-contracts` (`storefront` extra: `arkhai-core-storefront`) |
| `arkhai-bare-metal-storefront-client` | `domains/bare_metal/storefront-client/` | `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-bare-metal-storefront` | `domains/bare_metal/storefront/` | `arkhai-bare-metal`, `arkhai-bare-metal-storefront-client`, `arkhai-compute`, `arkhai-compute-delivery`, `arkhai-compute-provisioning-client`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-core-registry-client`, `arkhai-core-storefront`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-authenticated-requests`, `arkhai-kit-capacity-publication`, `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-kit-contact-exchange-storefront`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-deal-servicing`, `arkhai-kit-delivery`, `arkhai-kit-delivery-apprise`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime`, `arkhai-kit-policy`, `arkhai-kit-pool-overrides`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime`, `arkhai-kit-storefront` |
| `arkhai-bare-metal-buyer` | `domains/bare_metal/buyer/` | `arkhai-bare-metal`, `arkhai-compute`, `arkhai-core`, `arkhai-core-buyer`, `arkhai-core-registry-client`, `arkhai-core-storefront-client`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-contact-exchange`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-buyer`, `arkhai-kit-deal-lifecycle-client`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity`, `arkhai-kit-settlement-runtime` |
| `arkhai-bare-metal-provisioning-adapter` | `domains/bare_metal/provisioning/adapter/` | `arkhai-bare-metal`, `arkhai-compute-provisioning`, `arkhai-compute-provisioning-ansible`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-fulfillment`, `arkhai-kit-resource-pools` |
| `arkhai-vms` | `domains/vms/domain/` | `arkhai-compute`, `arkhai-core`, `arkhai-kit-capability-admissibility`, `arkhai-kit-capability-pricing`, `arkhai-kit-capability-shape`, `arkhai-kit-resource-pools-contracts` (`storefront` extra: `arkhai-core-storefront`) |
| `arkhai-vms-listings` | `domains/vms/listings/` | `arkhai-kit-alkahest`, `arkhai-kit-capability-admissibility`, `arkhai-kit-identity`, `arkhai-kit-resource-pools-contracts`, `arkhai-vms` (`overrides` extra: `arkhai-kit-pool-overrides`) |
| `arkhai-vms-negotiation` | `domains/vms/negotiation/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-vms`, `arkhai-vms-listings` |
| `arkhai-vms-settlement` | `domains/vms/settlement/` | `arkhai-kit-alkahest`, `arkhai-vms-listings` |
| `arkhai-vms-buyer` | `domains/vms/buyer/` | `arkhai-compute`, `arkhai-core`, `arkhai-core-buyer`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-buyer`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime`, `arkhai-kit-signed-http`, `arkhai-vms`, `arkhai-vms-listings`, `arkhai-vms-negotiation`, `arkhai-vms-storefront-client` |
| `arkhai-vms-provisioning-operator-client` | `domains/vms/provisioning/client/` | `arkhai-compute-provisioning-contracts` |
| `arkhai-vms-provisioning-adapter` | `domains/vms/provisioning/adapter/` | `arkhai-compute-provisioning`, `arkhai-compute-provisioning-ansible`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-fulfillment`, `arkhai-kit-resource-pools`, `arkhai-kit-schema-migrations`, `arkhai-vms` |
| `arkhai-compute-provisioning` | `provisioning/compute/` | `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-eventing`, `arkhai-injected-time`, `arkhai-kit-config`, `arkhai-kit-fulfillment`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site` |
| `arkhai-compute-provisioning-contracts` | `provisioning/compute/contracts/` | `arkhai-core`, `arkhai-kit-identity` |
| `arkhai-compute-delivery` | `domains/compute/delivery/` | `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-kit-capacity-publication`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-deal-servicing`, `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-compute-provisioning-client` | `provisioning/compute/client/` | `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-compute-provisioning-ansible` | `provisioning/compute/ansible/` | `arkhai-compute-provisioning`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-kit-config` |
| `arkhai-compute-provisioning-service` | `provisioning/compute/service/` | `arkhai-compute-provisioning`, `arkhai-compute-provisioning-ansible`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-core-storefront-client`, `arkhai-eventing`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-config`, `arkhai-kit-delivery`, `arkhai-kit-delivery-apprise`, `arkhai-kit-fulfillment`, `arkhai-kit-identity`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site`, `arkhai-request-replay` (`adapters` extra: `arkhai-bare-metal-provisioning-adapter`, `arkhai-vms-provisioning-adapter`) |
| `arkhai-vms-storefront-client` | `domains/vms/storefront-client/` | `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-vms-storefront` | `domains/vms/storefront/` | `arkhai-bare-metal`, `arkhai-bare-metal-storefront`, `arkhai-compute`, `arkhai-compute-delivery`, `arkhai-compute-provisioning-client`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-core-storefront`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-authenticated-requests`, `arkhai-kit-capability-admissibility`, `arkhai-kit-capacity-publication`, `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-kit-contact-exchange-storefront`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-deal-servicing`, `arkhai-kit-delivery`, `arkhai-kit-delivery-apprise`, `arkhai-kit-fulfillment`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime`, `arkhai-kit-policy`, `arkhai-kit-pool-overrides`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime`, `arkhai-kit-site`, `arkhai-kit-storefront`, `arkhai-vms`, `arkhai-vms-listings`, `arkhai-vms-negotiation`, `arkhai-vms-settlement`, `arkhai-vms-storefront-client` |
| `arkhai-apicredits-domain` | `domains/apicredits/` | `arkhai-core`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-payments`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime`, `arkhai-kit-signed-http` |
| `arkhai-apicredits-storefront-client` | `domains/apicredits/storefront-client/` | `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-apicredits-buyer` | `domains/apicredits/buyer/` | `arkhai-apicredits-domain`, `arkhai-apicredits-storefront-client`, `arkhai-core`, `arkhai-core-buyer`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-config`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime`, `arkhai-kit-signed-http` |
| `arkhai-apicredits-middleware` | `domains/apicredits/middleware/python/` | `arkhai-injected-time` (`signed` extra: `arkhai-kit-identity`) |
| `arkhai-apicredits-storefront` | `domains/apicredits/storefront/` | `arkhai-apicredits-domain`, `arkhai-apicredits-service-client`, `arkhai-apicredits-storefront-client`, `arkhai-core`, `arkhai-core-storefront`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-authenticated-requests`, `arkhai-kit-capacity-publication`, `arkhai-kit-config`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime`, `arkhai-kit-policy`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime`, `arkhai-kit-storefront` |
| `arkhai-apicredits-service-client` | `domains/apicredits/service-client/` | `arkhai-kit-identity`, `arkhai-kit-signed-http` |
| `arkhai-apicredits-service` | `domains/apicredits/service/` | `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-identity`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site`, `arkhai-request-replay` |

This table is documentation, held to the declaration: `scripts/tests/test_publish_matrix.py`
(run by `make test-release-tooling`; it reads only the tree) fails when this table's
packages, paths or internal deps disagree with `manifests/release-components.json` and
each `pyproject.toml`, when a declared distribution depends on a repository distribution
the declaration omits, and when the declaration is out of dependency order. Adding a
package means one declaration entry and a row here. A new distribution's PyPI project is
created by the deployment's first upload of it
([the release handbook, "The deployment's part"](../../release-handbook.md#the-deployments-part)).

## One import package each

No package vendors another's modules: each publishes its one import package
([`packaging-python.md`, "One import package per distribution"](../engineering/packaging-python.md#one-import-package-per-distribution);
this repository's layout in
[`project-layout.md`](project-layout.md)), so a module added under its `src/<package>`
ships without a packaging edit. Code another package needs is its own wheel and a
declared dependency: the VM storefront and buyer depend on `arkhai-vms-listings`,
`arkhai-vms-negotiation`, and `arkhai-vms-settlement` rather than carrying their
sources. Dependencies use lower bounds, so an install resolves however the published
set arrived on PyPI.

## The release record

A marketplace release is recorded last, by one commit on `releases/<semver>` adding the
release's bill of materials as `manifests/release-bom.cdx.json`, tagged
`marketplace-v<semver>`; what the document holds is
["The bill of materials"](#the-bill-of-materials) below.
`make check-release-record TAG=marketplace-v<semver>` (`scripts/check_release_record.py`)
needs no wheelhouse and no Helm. It refuses unless:

1. every branch named `releases/<semver>`, local or remote-tracking as of the last
   fetch, is at the tag's commit, and at least one exists; the commit's parent is
   reachable from the default branch;
2. the commit changes exactly one path, adding `manifests/release-bom.cdx.json`;
3. the document is layout 1 or 2, carries only its layout's fields, and has no URL but
   the public vcs link; it is a record, not a layout-2 inventory, whose subject has no
   version; it is no record of an uncommitted build, which is never released; and a
   layout-2 record carries a well-formed `arkhai:inventory`, and names no artifact by an
   uncommitted build's name (["Layout 2"](#layout-2));
4. its source revision is the parent commit, and its subject's version is the tag's
   semver;
5. its components are unique and exactly the release components the declaration at
   the parent commit declares, naming each missing, extra and duplicated one; no
   development image appears, as an `image` or a `dev-image`;
6. the version check passes with the record as its subject
   ([`package-versions.md`, "The version check"](package-versions.md#the-version-check)).

`make check-release-bom BOM=<path>` (`scripts/check_release_bom.py`) holds a record to
the same rules before it is committed: rule 3, and rule 5 against the declaration at the
record's own `arkhai:source-revision`, read with `git show`, so its verdict follows the
record and not whatever commit the checkout holds. A checkout lacking that commit is
refused, naming the commit and the fetch that brings it. Neither check fetches the
inventory `arkhai:inventory` names.

A release branch never grows past its record: a fix lands on `main` and ships in the
next release. There are no patch releases from a release branch: every marketplace
release is cut from a default-branch commit.

The release checks — `check-release-bom`, `check-release-versions`,
`check-release-record` and `chart-content-digest` — are commands a consumer runs, held
to [`cross-repository.md`, "A repository offers its consumers commands, not internals"](../engineering/cross-repository.md#a-repository-offers-its-consumers-commands-not-internals)
([the deployment and state specification, "A release check is an offline command with one exit contract"](../../../openspec/specs/deployment-state/spec.md#requirement-a-release-check-is-an-offline-command-with-one-exit-contract)).
Each reads git and the files it is given, and no store, and needs no credential. Each
exits 0 with exactly one line beginning `OK:` on standard output, or non-zero with every
refusal on standard error and nothing on standard output; run bare, each refuses,
naming the parameter it needs, and changes nothing. GNU make exits 2 whenever a recipe
fails, so through `make` a refusal and a bare run share a status, and the contract
promises only zero and non-zero: a caller trusts the `OK:` line only with exit 0. Run
with `make -C <checkout>` or under a parent make, a check prints no directory line, and
a relative `BOM=` or `PACKAGE=` is read from the checkout's root.
`make inventory`, the load's last step, holds to the same contract: one `OK:` line naming
the stored inventory's digest, every refusal on standard error, and a bare run refused,
naming the parameters it needs, with nothing written; it alone writes, to the
environment's inventory store. `scripts/tests/test_release_check_commands.py` runs each
target and holds it to the contract.

The checks run under the host's plain `python3`, offline, with nothing built or
installed first. Layout 2 is read by the build-inventory wheel, and
`scripts/release_bom.py` puts the wheel's source in this checkout first on the path,
as the scripts reach each other, so a deployer's `make check-release-bom` on a fresh
checkout needs Python and git alone, whatever `PYTHONPATH` names. The checks run the
wheel's source, not its built bytes; the wheel's own suite, which builds and installs
it, and its own `make build` in `tools/build-inventory/` cover the built form.
[`packaging.md`, "Internal packages are consumed as built artifacts"](../engineering/packaging.md#internal-packages-are-consumed-as-built-artifacts)
does not reach `scripts/`: the rule is a project's, about what its lock resolves, and
`scripts/` is no project and has no lock.

### The bill of materials

A release's bill of materials is CycloneDX 1.6, in one of two layouts:

- **Layout 2**, the layout of a build's inventory and of a release's record derived
  from it, which every repository adopting the convention writes. The build-inventory
  wheel defines it: its README states the layout whole — the document, the kinds, the
  normative inventory, the dirty names and the record transform — and its vectors are
  the layout's normative cases
  ([`tools/build-inventory/README.md`, "Layout 2"](../../../tools/build-inventory/README.md#layout-2);
  [the build-inventory specification](../../../openspec/specs/build-inventory/spec.md)).
- **Layout 1**, in which the records through `marketplace-v0.5.0` are cut. No record is
  cut in it again, and its description is this document as that release left it:
  `git show marketplace-v0.5.0:docs/guidance/repository/published-packages.md`.

`scripts/release_bom.py` reads both. It dispatches on the document's
`arkhai:bom-layout`: a layout-2 document to the wheel's reader under this repository's
profile, below, and a layout-1 record to a frozen reader kept here, each giving the
wheel's `Bom`, so every check reads one type; any other layout is refused. The layout-1
reader, layout 1's content digest
([`package-versions.md`, "The version check"](package-versions.md#the-version-check))
and the dispatch stay in this repository, since no other repository has a layout-1
record. The deployer produces each release's record, since only it knows which build
passed, and checks it with `make check-release-bom` before it is committed. The content
identities each layout holds, one per component kind,
[the deployment and state specification](../../../openspec/specs/deployment-state/spec.md#requirement-the-release-bill-of-materials-holds-content-identities-only)
requires.

Every identity the record holds is a content identity, because development tags,
revision tags and a registry's contents are rewritten as developers and operators
iterate and guarantee nothing. The chart's is its package's SHA-256, packed by the
packing image the deployer supplies, named by its digest
([`package-versions.md`, "The version check"](package-versions.md#the-version-check)):
that digest is the deployer's. The repository names no packing image, neither beside
the packing build `helm/helm-build.json` declares nor in a record, and no evidence
it records names the image's reference or digest: beside the package's SHA-256 it records
the build the image reports. Holding content identities only is also why `AGENTS.md`'s
exceptions admit the record to the public repository.

A product version is distinct from a distribution version. Wheels and the chart keep
the versions they were built with; images and the binary have no version of their own.
The release semver appears once, on the subject.

#### Layout 2

This repository's documents are layout 2 under its profile, `release_bom.PROFILE`:

| Profile field | Here |
|---|---|
| `subject` | `marketplace` |
| `vcs` | `https://github.com/arkhai-io/simple-compute-market`, the repository's public link |
| `oci_namespace` | `arkhai` |
| `npm_group` | `@arkhai` |
| `platforms` | `linux/amd64` |

A record's components are the release components the declaration names: the wheels,
the images, the chart and the binary, and an npm package once one is declared. This
repository declares no file, so a record holding a `file` component is refused as
undeclared, and a `dev-image` is refused as a development image, which the record
transform drops.

The wheel's reader holds every dirty name to the document's `arkhai:uncommitted`, in an
inventory or a record: when it is `true`, every image's tag is `<name>-<rev9>-dirty` and
the chart's version `<x.y.z>-dirty.g<rev9>`; when it is `false`, no image's tag ends
`-dirty` and the chart's version carries no `-dirty` at all. A committed record naming a
dirty artifact is therefore refused by both record checks, naming each component, and a
record stating `true` is refused as an uncommitted build.

**The record transform** is the wheel's `record_from_inventory`, and its README states
it exactly for a producer applying it by hand. This repository offers no command that
applies it: the deployer, which knows which inventory ran, is the one producer of a
committed record, and `make check-release-bom` checks what it produced, by either means.
