---
tags: [repository, packaging, versioning, python]
---

# Published packages

What a marketplace release of this repository comprises, which of its Python
distributions are released, how they are named, what each depends on, and how a release
is recorded. A marketplace release is the set of bytes a deployment validated, and
nothing else reaches a public channel: this repository's continuous integration builds
and tests and publishes nothing, merging to `dev` or `main` publishes nothing, and
pushing a tag runs no publishing workflow. A public version is permanent, and only the
deployment knows which bytes passed, so no workflow holds a credential that could
publish
([the deployment and state specification, "Continuous integration publishes nothing"](../../../openspec/specs/deployment-state/spec.md#requirement-continuous-integration-publishes-nothing)).
A release is a default-branch commit loaded under its revision as a release candidate,
validated and promoted by the deployment, recorded by its bill of materials, and only
then published. How a change versions its packages is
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
- `development_images`: dev-env and the e2e-tests image, which a release candidate's
  validation runs and no release ships.

Every key is required except `npm`. The reader refuses a missing or unknown key, a
duplicated name or distribution, a value of the wrong kind, and an `npm` list present
but empty. The publish targets, the load, the lanes' release-image mode and the binary
build read the declaration, and `make check-release-components` refuses a second list
of components in a workflow, publish target or lane target
([`packaging-checks.md`](packaging-checks.md#checks)). The Makefile still says how each
component is built: `build-candidate` names its build targets, and a dry-run test holds
it to the declaration, so a component joins the release with its declaration entry
beside its own build.

The npm package of the credits middleware is built and tested but is not a release
component: a package whose candidate bytes cannot be stored under the revision has no
validated bytes. It joins the declaration as
`"npm": [{"path": "domains/apicredits/middleware/typescript"}]` once a development
registry serves npm and a `push-npm` target loads it; until then no marketplace release
records or publishes it.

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
| `arkhai-core-buyer` | `core/buyer/` | `arkhai-core`, `arkhai-core-registry-client`, `arkhai-injected-time`, `arkhai-kit-config`, `arkhai-kit-delivery`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime` |
| `arkhai-core-storefront` | `core/storefront/` | `arkhai-core`, `arkhai-core-registry-client`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-config`, `arkhai-kit-identity`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations` |
| `arkhai-core-storefront-client` | `core/storefront-client/` | `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-core-registry-client` | `core/registry-client/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-kit-site` | `kit/site/` | `arkhai-eventing`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-identity`, `arkhai-kit-schema-migrations` |
| `arkhai-kit-site-client` | `kit/site-client/` | `arkhai-injected-time`, `arkhai-kit-identity`, `arkhai-kit-resource-pools-contracts` |
| `arkhai-kit-capability-shape` | `kit/capability-shape/` | none |
| `arkhai-kit-capability-admissibility` | `kit/capability-admissibility/` | `arkhai-kit-capability-shape` |
| `arkhai-kit-capability-pricing` | `kit/capability-pricing/` | `arkhai-kit-capability-shape` |
| `arkhai-kit-schema-migrations` | `kit/schema-migrations/` | none |
| `arkhai-kit-capacity-publication` | `kit/capacity-publication/` | `arkhai-core-storefront`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-site-client` |
| `arkhai-kit-introduction-custody-contracts` | `kit/introduction-custody-contracts/` | none |
| `arkhai-kit-introduction-custody` | `kit/introduction-custody/` | `arkhai-injected-time`, `arkhai-keyset-aead`, `arkhai-kit-introduction-custody-contracts` |
| `arkhai-core-registry` | `core/registry/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-introduction-custody`, `arkhai-kit-introduction-custody-contracts`, `arkhai-kit-schema-migrations`, `arkhai-request-replay` |
| `arkhai-kit-contact-exchange` | `kit/contact-exchange/` | `arkhai-core`, `arkhai-core-storefront-client`, `arkhai-kit-introduction-custody-contracts`, `arkhai-kit-settlement-runtime` |
| `arkhai-kit-contact-exchange-storefront` | `kit/contact-exchange-storefront/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-contact-exchange`, `arkhai-kit-identity`, `arkhai-kit-introduction-custody`, `arkhai-kit-introduction-custody-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime` |
| `arkhai-kit-delivery` | `kit/delivery/` | `arkhai-injected-time`, `arkhai-kit-identity` (`events` extra: `arkhai-eventing`) |
| `arkhai-kit-delivery-apprise` | `kit/delivery-apprise/` | `arkhai-kit-delivery` |
| `arkhai-kit-fulfillment` | `kit/fulfillment/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site` |
| `arkhai-kit-pool-overrides` | `kit/pool-overrides/` | `arkhai-injected-time`, `arkhai-kit-identity`, `arkhai-kit-schema-migrations`, `arkhai-kit-site-client` |
| `arkhai-kit-resource-pools` | `kit/resource-pools/` | `arkhai-injected-time`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations` |
| `arkhai-kit-resource-pools-contracts` | `kit/resource-pools-contracts/` | `arkhai-kit-capability-admissibility`, `arkhai-kit-capability-shape` |
| `arkhai-kit-resource-pools-client` | `kit/resource-pools-client/` | `arkhai-kit-resource-pools-contracts` |
| `arkhai-kit-storefront` | `kit/storefront/` | `arkhai-core`, `arkhai-core-storefront`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-authenticated-requests`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime` |
| `arkhai-compute` | `domains/compute/` | `arkhai-kit-capability-shape` |
| `arkhai-bare-metal` | `domains/bare_metal/` | `arkhai-compute`, `arkhai-core`, `arkhai-kit-capability-shape`, `arkhai-kit-resource-pools-contracts` (`storefront` extra: `arkhai-core-storefront`) |
| `arkhai-bare-metal-storefront` | `domains/bare_metal/storefront/` | `arkhai-bare-metal`, `arkhai-compute`, `arkhai-compute-delivery`, `arkhai-compute-provisioning-client`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-core-registry-client`, `arkhai-core-storefront`, `arkhai-core-storefront-client`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-authenticated-requests`, `arkhai-kit-capacity-publication`, `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-kit-contact-exchange-storefront`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-client`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-deal-servicing`, `arkhai-kit-delivery`, `arkhai-kit-delivery-apprise`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime`, `arkhai-kit-policy`, `arkhai-kit-pool-overrides`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime`, `arkhai-kit-site-client`, `arkhai-kit-storefront` |
| `arkhai-bare-metal-buyer` | `domains/bare_metal/buyer/` | `arkhai-bare-metal`, `arkhai-compute`, `arkhai-core`, `arkhai-core-buyer`, `arkhai-core-registry-client`, `arkhai-core-storefront-client`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-contact-exchange`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-buyer`, `arkhai-kit-deal-lifecycle-client`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity`, `arkhai-kit-settlement-runtime` |
| `arkhai-bare-metal-provisioning-adapter` | `domains/bare_metal/provisioning/adapter/` | `arkhai-bare-metal`, `arkhai-compute-provisioning`, `arkhai-compute-provisioning-ansible`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-fulfillment`, `arkhai-kit-resource-pools` |
| `arkhai-vms` | `domains/vms/domain/` | `arkhai-compute`, `arkhai-core`, `arkhai-kit-capability-admissibility`, `arkhai-kit-capability-pricing`, `arkhai-kit-capability-shape`, `arkhai-kit-resource-pools-contracts` (`storefront` extra: `arkhai-core-storefront`) |
| `arkhai-vms-listings` | `domains/vms/listings/` | `arkhai-kit-alkahest`, `arkhai-kit-capability-admissibility`, `arkhai-kit-identity`, `arkhai-kit-resource-pools-contracts`, `arkhai-vms` (`overrides` extra: `arkhai-kit-pool-overrides`) |
| `arkhai-vms-negotiation` | `domains/vms/negotiation/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-vms`, `arkhai-vms-listings` |
| `arkhai-vms-settlement` | `domains/vms/settlement/` | `arkhai-kit-alkahest`, `arkhai-vms-listings` |
| `arkhai-vms-buyer` | `domains/vms/buyer/` | `arkhai-compute`, `arkhai-core`, `arkhai-core-buyer`, `arkhai-core-storefront-client`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-buyer`, `arkhai-kit-deal-lifecycle-client`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime`, `arkhai-vms`, `arkhai-vms-listings`, `arkhai-vms-negotiation` |
| `arkhai-vms-provisioning-operator-client` | `domains/vms/provisioning/client/` | `arkhai-compute-provisioning-contracts` |
| `arkhai-vms-provisioning-adapter` | `domains/vms/provisioning/adapter/` | `arkhai-compute-provisioning`, `arkhai-compute-provisioning-ansible`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-fulfillment`, `arkhai-kit-resource-pools`, `arkhai-kit-schema-migrations`, `arkhai-vms`, `arkhai-vms-provisioning-operator-client` |
| `arkhai-compute-provisioning` | `provisioning/compute/` | `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-eventing`, `arkhai-injected-time`, `arkhai-kit-config`, `arkhai-kit-fulfillment`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site` |
| `arkhai-compute-provisioning-contracts` | `provisioning/compute/contracts/` | `arkhai-core`, `arkhai-kit-identity` |
| `arkhai-compute-delivery` | `domains/compute/delivery/` | `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-kit-capacity-publication`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-deal-servicing`, `arkhai-kit-identity`, `arkhai-kit-site-client` |
| `arkhai-compute-provisioning-client` | `provisioning/compute/client/` | `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-identity` |
| `arkhai-compute-provisioning-ansible` | `provisioning/compute/ansible/` | `arkhai-compute-provisioning`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-kit-config` |
| `arkhai-compute-provisioning-service` | `provisioning/compute/service/` | `arkhai-compute-provisioning`, `arkhai-compute-provisioning-ansible`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-core-storefront-client`, `arkhai-eventing`, `arkhai-injected-time`, `arkhai-kit-authenticated-requests`, `arkhai-kit-config`, `arkhai-kit-delivery`, `arkhai-kit-delivery-apprise`, `arkhai-kit-fulfillment`, `arkhai-kit-identity`, `arkhai-kit-resource-pools`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-site`, `arkhai-request-replay` (`adapters` extra: `arkhai-bare-metal-provisioning-adapter`, `arkhai-vms-provisioning-adapter`) |
| `arkhai-vms-storefront` | `domains/vms/storefront/` | `arkhai-bare-metal`, `arkhai-bare-metal-storefront`, `arkhai-compute`, `arkhai-compute-delivery`, `arkhai-compute-provisioning-client`, `arkhai-compute-provisioning-contracts`, `arkhai-core`, `arkhai-core-registry-client`, `arkhai-core-storefront`, `arkhai-core-storefront-client`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-authenticated-requests`, `arkhai-kit-capability-admissibility`, `arkhai-kit-capacity-publication`, `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-kit-contact-exchange-storefront`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-deal-lifecycle-client`, `arkhai-kit-deal-lifecycle-contracts`, `arkhai-kit-deal-servicing`, `arkhai-kit-delivery`, `arkhai-kit-delivery-apprise`, `arkhai-kit-fulfillment`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime`, `arkhai-kit-policy`, `arkhai-kit-pool-overrides`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime`, `arkhai-kit-site`, `arkhai-kit-site-client`, `arkhai-kit-storefront`, `arkhai-vms`, `arkhai-vms-listings`, `arkhai-vms-negotiation`, `arkhai-vms-settlement` |
| `arkhai-apicredits-domain` | `domains/apicredits/` | `arkhai-core`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-payments`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime` |
| `arkhai-apicredits-buyer` | `domains/apicredits/buyer/` | `arkhai-apicredits-domain`, `arkhai-core`, `arkhai-core-buyer`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-config`, `arkhai-kit-deal-lifecycle`, `arkhai-kit-identity`, `arkhai-kit-policy`, `arkhai-kit-settlement-runtime` |
| `arkhai-apicredits-middleware` | `domains/apicredits/middleware/python/` | `arkhai-injected-time` (`signed` extra: `arkhai-kit-identity`) |
| `arkhai-apicredits-storefront` | `domains/apicredits/storefront/` | `arkhai-apicredits-domain`, `arkhai-core`, `arkhai-core-registry-client`, `arkhai-core-storefront`, `arkhai-core-storefront-client`, `arkhai-injected-time`, `arkhai-kit-alkahest`, `arkhai-kit-arkhai-mediation`, `arkhai-kit-arkhai-payments`, `arkhai-kit-authenticated-requests`, `arkhai-kit-capacity-publication`, `arkhai-kit-config`, `arkhai-kit-identity`, `arkhai-kit-negotiation-runtime`, `arkhai-kit-policy`, `arkhai-kit-resource-pools-contracts`, `arkhai-kit-schema-migrations`, `arkhai-kit-settlement-runtime`, `arkhai-kit-site-client`, `arkhai-kit-storefront` |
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
   layout-2 record carries a well-formed `arkhai:inventory`;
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
to [`operational-commands.md`, "A repository offers its consumers commands, not internals"](../engineering/operational-commands.md#a-repository-offers-its-consumers-commands-not-internals).
Each reads git and the files it is given, and no store, and needs no credential. Each
exits 0 with exactly one line beginning `OK:` on standard output, or non-zero with every
refusal on standard error and nothing on standard output; run bare, each refuses,
naming the parameter it needs, and changes nothing. GNU make exits 2 whenever a recipe
fails, so through `make` a refusal and a bare run share a status, and the contract
promises only zero and non-zero: a caller trusts the `OK:` line only with exit 0. Run
with `make -C <checkout>` or under a parent make, a check prints no directory line, and
a relative `BOM=` or `PACKAGE=` is read from the checkout's root.
`scripts/tests/test_release_check_commands.py` runs each target and holds it to the
contract.

### The bill of materials

This repository owns the bill of materials' layouts, which `scripts/release_bom.py`
reads: layout 1, in which the records through `marketplace-v0.5.0` are cut, and layout
2, the layout of a build's inventory and of a release's record derived from it. The
deployer produces each release's record, since only it knows which build passed, and
checks it with `make check-release-bom` before it is committed. The content identities
each layout holds, one per component kind,
[the deployment and state specification](../../../openspec/specs/deployment-state/spec.md#requirement-the-release-bill-of-materials-holds-content-identities-only)
requires. Layout 1:

- the document is CycloneDX 1.6 with no serial number, timestamp or tools entry, so its
  identity is the SHA-256 of its bytes as committed;
- its subject, `marketplace`, carries the release semver, the public vcs link, and the
  properties `arkhai:bom-layout` = `1` and `arkhai:source-revision`, the full commit
  every component was built from;
- each component has bom-ref `<kind>/<name>`, its kind one of `wheel`, `image`, `chart`,
  `binary` and `npm`; the chart states its digest as the property
  `arkhai:content-digest`, the other kinds theirs as a hash, and the binary also states
  `arkhai:platform` = `linux/amd64`;
- an image's purl is `pkg:oci/arkhai@sha256%3A<digest>?tag=<name>-<rev9>`, and a wheel's
  `pkg:pypi/<distribution>@<version>?file_name=<its wheel file>`;
- no registry host, project or path appears anywhere, purls included.

Every identity the record holds is a content identity, because development tags,
revision tags and a registry's contents are rewritten as developers and operators
iterate and guarantee nothing. Holding content identities only is also why `AGENTS.md`'s
exceptions admit the record to the public repository.

A product version is distinct from a distribution version. Wheels and the chart keep
the versions they were built with; images and the binary have no version of their own.
The release semver appears once, on the subject.

#### Layout 2

Layout 2 is layout 1 with the differences below, and every adopter of the convention
writes this one layout. What is not listed is layout 1's: CycloneDX 1.6, `version` 1, no
serial number, timestamp or tools; `metadata.lifecycles` `[{"phase": "post-build"}]`; the
subject's type, bom-ref and name and its one `vcs` link; bom-ref `<kind>/<name>`;
lowercase hex, 64 characters for SHA-256 and 128 for npm's SHA-512; and no registry host,
project or path anywhere, so no purl carries a `repository_url`.

- The subject's properties are `arkhai:bom-layout` = `2`, `arkhai:source-revision` (the
  full commit, or the nearest one for an uncommitted build) and `arkhai:uncommitted` =
  `true` or `false`, always present.
- A document whose subject has no version is a build's inventory. A release's record has
  the release semver as its subject's version and carries `arkhai:inventory` =
  `sha256:<64 hex>`, the inventory's document digest, as a fourth property; an inventory
  carries none.
- An image's purl tag is the name the load writes, `<name>-<rev9>`, or
  `<name>-<rev9>-dirty` for an uncommitted build.
- A chart's identity is its package's SHA-256, a `hashes` entry, in place of
  `arkhai:content-digest`; an uncommitted build's chart is versioned
  `<x.y.z>-dirty.g<rev9>`.
- Two kinds are added: `dev-image`, a development image, and `file`, a plain file. This
  repository declares no file, so a record holding one is refused as undeclared.

| Kind | `type` | Keys | Version | Identity |
|---|---|---|---|---|
| `wheel` | `library` | `type`, `bom-ref`, `name`, `version`, `hashes`, `purl` | its own | SHA-256 of the wheel |
| `image` | `container` | `type`, `bom-ref`, `name`, `hashes`, `purl` | none | manifest digest |
| `dev-image` | `container` | as `image` | none | manifest digest |
| `chart` | `application` | `type`, `bom-ref`, `name`, `version`, `hashes` | its own | SHA-256 of the package |
| `binary` | `application` | `type`, `bom-ref`, `name`, `hashes`, `properties` (`arkhai:platform` = `linux/amd64`) | none | SHA-256 of the binary |
| `file` | `file` | `type`, `bom-ref`, `name`, `hashes` | none | SHA-256 of the file |
| `npm` | `library` | layout 1's | its own | layout 1's SHA-512 |

An inventory of one build, its digests placeholders:

```json
{"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
 "metadata": {"lifecycles": [{"phase": "post-build"}],
   "component": {"type": "application", "bom-ref": "marketplace", "name": "marketplace",
     "externalReferences": [{"type": "vcs", "url": "https://github.com/arkhai-io/simple-compute-market"}],
     "properties": [{"name": "arkhai:bom-layout", "value": "2"},
                    {"name": "arkhai:source-revision", "value": "<40 hex>"},
                    {"name": "arkhai:uncommitted", "value": "false"}]}},
 "components": [
   {"type": "container", "bom-ref": "image/registry", "name": "registry",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: manifest digest>"}],
    "purl": "pkg:oci/arkhai@sha256%3A<64 hex>?tag=registry-<rev9>"},
   {"type": "container", "bom-ref": "dev-image/dev-env", "name": "dev-env",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: manifest digest>"}],
    "purl": "pkg:oci/arkhai@sha256%3A<64 hex>?tag=dev-env-<rev9>"},
   {"type": "application", "bom-ref": "chart/arkhai-node-operator", "name": "arkhai-node-operator",
    "version": "0.9.0", "hashes": [{"alg": "SHA-256", "content": "<64 hex: package SHA-256>"}]},
   {"type": "library", "bom-ref": "wheel/arkhai-kit-identity", "name": "arkhai-kit-identity",
    "version": "0.8.0", "hashes": [{"alg": "SHA-256", "content": "<64 hex: wheel SHA-256>"}],
    "purl": "pkg:pypi/arkhai-kit-identity@0.8.0?file_name=arkhai_kit_identity-0.8.0-py3-none-any.whl"},
   {"type": "application", "bom-ref": "binary/market", "name": "market",
    "hashes": [{"alg": "SHA-256", "content": "<64 hex: binary SHA-256>"}],
    "properties": [{"name": "arkhai:platform", "value": "linux/amd64"}]}]}
```

**The record transform.** A release's record is derived from the inventory that ran,
and an outside producer applies exactly this, and nothing else:

1. drop every component whose bom-ref begins `dev-image/`;
2. set the subject's `version` to the release semver;
3. append to the subject's properties `{"name": "arkhai:inventory", "value":
   "sha256:<hex>"}`, where `<hex>` is the lowercase SHA-256 of the inventory's bytes as
   stored.

`arkhai:bom-layout` stays `2`, every other field and value is unchanged, and the
record's own identity is the SHA-256 of its bytes as committed. This repository offers no
command that applies it: the deployer, which knows which inventory ran, is the one
producer of a committed record, and `make check-release-bom` checks what it produced.
