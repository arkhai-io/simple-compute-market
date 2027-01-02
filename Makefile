# The release checks, the load and its inventory step print exactly one line on
# stdout. Make prints its directory there under -C or a parent make, so a run of one
# prints none, nor do the steps the load runs as its own sub-makes, which inherit the
# flag. This precedes every $(shell), which would print the directory before the flag
# is read.
RELEASE_CHECKS := check-release-bom check-release-versions check-release-record chart-content-digest load inventory
ifneq ($(filter $(RELEASE_CHECKS),$(MAKECMDGOALS)),)
MAKEFLAGS += --no-print-directory
endif
# PyPI intermittently serves 5xx where internal package names should
# 404 (they resolve from .dist); back off through the flap instead of
# failing after uv's default 3 tries.
# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat .python-version 2>/dev/null),$(error .python-version not found))
# Every wheel builds with the build requirements build-constraints.txt pins; a
# subproject's Makefile exports it too, since each also runs on its own.
export UV_BUILD_CONSTRAINT := $(or $(wildcard $(abspath build-constraints.txt)),$(error build-constraints.txt not found))
# Every wheel's member times are .source-date-epoch's, Hatchling's own default,
# 2020-02-02, whatever the environment sets, so a wheel's bytes follow its sources
# alone; a subproject's Makefile reads it too.
export SOURCE_DATE_EPOCH := $(or $(shell cat .source-date-epoch 2>/dev/null),$(error .source-date-epoch not found))
# The orchestrator's session starts here but runs each step in a change's own
# clone, whose Makefile exports its own path. Handing this checkout's path on would
# tie a clone's builds to a file a branch switch here can delete, wherever the
# clone's branch does not export it itself.
ifneq ($(filter orchestrate,$(MAKECMDGOALS)),)
unexport UV_BUILD_CONSTRAINT
endif

export UV_HTTP_RETRIES ?= 10

# A release candidate's revision, nine characters on every revision tag and store
# version; Git's default abbreviation grows with the repository. It is empty outside
# a repository, as in a load's snapshot, whose build runs every image target under an
# IMAGE_SUFFIX and so writes no revision tag from it; each subproject's is the same.
GIT_SUFFIX := $(shell git rev-parse --short=9 HEAD 2>/dev/null)
GIT_NAME   ?= simple-compute-market
FOUNDRY_VERSION := v1.5.1
DIST_DIR := ${CURDIR}/.dist

# The targets that name no file, grouped by action.
.PHONY: init init-arkhai-core-registry init-bare-metal-storefront init-buyer init-prerequisites \
	init-storefront init-submodules init-zero-tier
.PHONY: diagrams generate-api-code helm-values-schema
.PHONY: install-gitleaks install-openapi-generator
.PHONY: lock review-locks
.PHONY: dist dist-account-lane-double dist-alkahest dist-apicredits-sample-app \
	dist-arkhai-core-buyer dist-arkhai-core-registry dist-arkhai-core-storefront dist-ci \
	dist-ci-kits dist-clean dist-compute-provisioning dist-compute-provisioning-ansible \
	dist-compute-provisioning-client dist-compute-provisioning-contracts \
	dist-compute-provisioning-service dist-config dist-core dist-domains dist-eventing \
	dist-identity dist-injected-time dist-keyset-aead dist-kits dist-lane-double-controls \
	dist-policy dist-registry-client dist-release dist-release-set dist-request-replay \
	dist-specification-reader dist-ssh-access-probe
.PHONY: build build-anvil-state build-apicredits-sample-app build-apicredits-service \
	build-apicredits-storefront build-bare-metal-storefront build-declared build-dev \
	build-dev-env build-e2e-apicredits build-e2e-bare-metal build-e2e-base \
	build-e2e-native-gate build-e2e-vm build-frp-grant-admission build-market-binary \
	build-provisioning build-registry build-seller build-storefront build-test-image \
	build-tools
.PHONY: chart-content-digest inventory load load-build load-charts load-cli load-images \
	load-wheels pack-chart
.PHONY: test test-account-lane-double test-bare-metal-iac-native test-build-inventory \
	test-compute-provisioning test-compute-provisioning-ansible \
	test-compute-provisioning-client test-compute-provisioning-contracts test-core \
	test-deployment test-deployment-packaging test-domains test-drawio-svg test-e2e-unit \
	test-eventing test-frp-grant-admission test-frp-grant-admission-floor \
	test-frp-grant-admission-frp test-injected-time test-keyset-aead test-kits \
	test-lane-double-controls test-mediation-lane-double test-openapi-build \
	test-payments-lane-double test-provisioning test-provisioning-iac \
	test-provisioning-iac-native test-registry test-registry-client \
	test-registry-postgres test-release-tooling test-request-replay test-rl \
	test-ssh-access-probe test-ssh-access-probe-sshd
.PHONY: architecture-report audit-secrets check-api-specifications check-architecture \
	check-architecture-change check-architecture-dependencies check-architecture-kinds \
	check-architecture-layers check-architecture-scope check-build-requirements \
	check-capability-index check-comment-hygiene check-diagrams check-doc-citations \
	check-environment-reads check-guidance check-history-wording check-local-imports \
	check-locks check-market-binary check-packaging check-project-layout \
	check-public-content check-python-version check-release-bom check-release-components \
	check-release-record check-release-versions check-repository check-secrets \
	check-time-reads check-typescript-clients check-uv-setup check-uv-version \
	check-version-bumps check-workflow-credentials compare-api-specifications \
	pre-push
.PHONY: record-capacity validate-ci validate-helm validate-local validate-parallel
.PHONY: fetch-e2e-logs run-ci run-e2e
.PHONY: deploy deploy-dev-env deploy-docker deploy-helm deploy-provisioning deploy-registry \
	deploy-storefront helm-topology-check helm-topology-down helm-topology-secrets \
	helm-topology-up registry-install registry-keys registry-mint-key registry-secrets \
	seller-check-host seller-install seller-keys seller-secrets stop
.PHONY: code-snapshot last-diff review-diff review-wheelhouse review-wheelhouse-prepare \
	review-wheelhouse-scope
.PHONY: help

# ---------------------------------------------------------------------------
# Dist — build pure-Python wheels for internal packages before image builds.
#
# These wheels are placed in .dist/ (gitignored) and consumed by downstream
# Docker images via --find-links.  Only pure-Python packages (py3-none-any
# wheels) should be built here; packages with native extensions must be built
# inside the Docker build context.
# ---------------------------------------------------------------------------
# The release set alone: every internal wheel but those only tests depend on —
# the lane doubles' control contract and the API-credit sample app — since no
# operator installs one.
dist-release: ## Build the wheel set a release carries.
	$(MAKE) dist-release-set

# Every internal wheel but the lane doubles' control contract and the API-credit
# sample app.
dist-release-set:dist-injected-time dist-keyset-aead dist-request-replay dist-ssh-access-probe dist-eventing dist-identity dist-core dist-arkhai-core-buyer dist-arkhai-core-storefront dist-arkhai-core-registry dist-kits dist-alkahest dist-config dist-policy dist-compute-provisioning-contracts dist-compute-provisioning-client dist-compute-provisioning dist-compute-provisioning-ansible dist-domains dist-compute-provisioning-service dist-registry-client

# The release set and the wheels only tests depend on: the lane doubles' control
# contract, which the lanes' images install from .dist, for the e2e runner image,
# the lane doubles' images and the sample app's; the API-credit sample app, for
# its image in the API-credit lane; and the account double, whose application the
# buyer CLI's login tests run in process.
dist: dist-release-set dist-lane-double-controls dist-account-lane-double dist-apicredits-sample-app


# These targets build in a directory whose wheels carry code generated from a
# specification, so it is made current first, under -j too.
dist-apicredits-sample-app dist-arkhai-core-registry dist-compute-provisioning-client dist-compute-provisioning-service dist-domains dist-registry-client: generate-api-code

# Each service's API is built by the component under tools/, which reads
# openapi-build.toml. What it generates, installs or compiles needs the standard library
# alone, so those targets run it from its source in this checkout.
OPENAPI_BUILD = PYTHONPATH=tools/openapi-build/src python3 -m openapi_build

generate-api-code: ## Make each service's classes and client current with its specification: generated, or taken from the user's cache, only where an input or a file changed
	@$(OPENAPI_BUILD) generate

dist-ci: dist-injected-time dist-keyset-aead dist-request-replay dist-ssh-access-probe dist-eventing dist-identity dist-core dist-arkhai-core-buyer dist-arkhai-core-storefront dist-arkhai-core-registry dist-ci-kits dist-alkahest dist-config dist-policy dist-compute-provisioning-contracts dist-compute-provisioning-client dist-compute-provisioning dist-compute-provisioning-ansible dist-domains dist-compute-provisioning-service dist-registry-client dist-lane-double-controls dist-account-lane-double dist-apicredits-sample-app ## Build repository-owned Python wheels without fetching separately released artifacts.

dist-domains: dist-core dist-arkhai-core-buyer dist-arkhai-core-storefront dist-registry-client dist-ci-kits dist-compute-provisioning dist-compute-provisioning-ansible ## Build every domains-scoped wheel the release set carries through the domain aggregate
	cd domains && $(MAKE) dist-release DIST_DIR=$(DIST_DIR)

dist-apicredits-sample-app: ## Build the API-credit sample app's wheel into .dist/
	cd domains && $(MAKE) dist-apicredits-sample-app DIST_DIR=$(DIST_DIR)

dist-policy: ## Build arkhai-kit-policy wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd kit/policy && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_kit_policy-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-policy produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-compute-provisioning-contracts: ## Build the compute provisioning family's wire-contract wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd provisioning/compute/contracts && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute_provisioning_contracts-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-compute-provisioning-contracts produced a platform-specific wheel" && exit 1)

dist-compute-provisioning-client: dist-compute-provisioning-contracts ## Build the compute provisioning family's client wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd provisioning/compute/client && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute_provisioning_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-compute-provisioning-client produced a platform-specific wheel" && exit 1)

dist-compute-provisioning: dist-ci-kits dist-compute-provisioning-contracts ## Build arkhai-compute-provisioning wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd provisioning/compute && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute_provisioning-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-compute-provisioning produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-compute-provisioning-ansible: dist-compute-provisioning ## Build the compute family kit's Ansible implementation wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd provisioning/compute/ansible && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute_provisioning_ansible-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-compute-provisioning-ansible produced a platform-specific wheel" && exit 1)

dist-compute-provisioning-service: dist-ci-kits dist-compute-provisioning dist-domains ## Build the extracted compute service wheel.
	-mkdir -p $(DIST_DIR)
	cd provisioning/compute/service && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute_provisioning_service-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: compute provisioning service produced a platform-specific wheel" && exit 1)

dist-registry-client: ## Build arkhai-core-registry-client wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd core/registry-client && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_core_registry_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-core-registry-client produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-arkhai-core-registry: dist-registry-client ## Build arkhai-core-registry wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd core/registry && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_core_registry-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-core-registry produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-identity: ## Build arkhai-kit-identity wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd kit/identity && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_kit_identity-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-identity produced a platform-specific wheel" && exit 1)

dist-core: ## Build arkhai-core wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd core && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_core-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-core produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-arkhai-core-buyer: ## Build arkhai-core-buyer wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd core/buyer && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_core_buyer-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-core-buyer produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-arkhai-core-storefront: ## Build arkhai-core-storefront wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd core/storefront && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_core_storefront-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-core-storefront produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-kits: ## Build kit-owned wheels into .dist/
	$(MAKE) -C kit dist DIST_DIR=$(DIST_DIR)

dist-ci-kits: ## Build kit-owned wheels that do not require separately released artifacts.
	$(MAKE) -C kit dist-ci DIST_DIR=$(DIST_DIR)

dist-alkahest: ## Build arkhai-kit-alkahest wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd kit/alkahest && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_kit_alkahest-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-alkahest produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-config: ## Build arkhai-kit-config wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd kit/config && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_kit_config-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-config produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-injected-time: ## Build the standalone time component's wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/injected-time && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_injected_time-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-injected-time produced a platform-specific wheel" && exit 1)

dist-keyset-aead: ## Build the standalone keyed-encryption component's wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/keyset-aead && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_keyset_aead-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-keyset-aead produced a platform-specific wheel" && exit 1)

dist-request-replay: ## Build the standalone replay component's wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/request-replay && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_request_replay-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-request-replay produced a platform-specific wheel" && exit 1)

dist-ssh-access-probe: ## Build the standalone SSH access probe's wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/ssh-access-probe && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_ssh_access_probe-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-ssh-access-probe produced a platform-specific wheel" && exit 1)

dist-eventing: ## Build the standalone eventing component's wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/eventing && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_eventing-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-eventing produced a platform-specific wheel" && exit 1)

dist-lane-double-controls: ## Build the lane doubles' control-contract wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/lane-double-controls && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/lane_double_controls-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: lane-double-controls produced a platform-specific wheel" && exit 1)

dist-account-lane-double: ## Build the account service double's wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd tools/account-lane-double && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/account_lane_double-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: account-lane-double produced a platform-specific wheel" && exit 1)

# The wheels the services' own reader of a specification comes in, for a check that
# calls it.
dist-specification-reader: dist-identity dist-injected-time dist-request-replay
	$(MAKE) -C kit dist-authenticated-requests DIST_DIR=$(DIST_DIR)

# The chart is packed only by `docker run` of the packing image the deployer
# supplies, HELM_PACK_IMAGE=<ref>@sha256:<digest>, refused unless it reports the
# build helm/helm-build.json declares (scripts/pack_chart.py). Every other Helm
# command runs the developer's own Helm, which .helm-version pins for CI.
pack-chart: ## Pack the declared chart into .dist/ with the packing image HELM_PACK_IMAGE=<ref>@sha256:<digest>, checked against helm/helm-build.json; prints the package's path and SHA-256
	python3 scripts/pack_chart.py --image "$(HELM_PACK_IMAGE)" --dist-dir "$(DIST_DIR)"

# How many processes a parallel suite runs in, here and in each subproject's Makefile,
# whose own default is the same; 0 runs it in one, for debugging.
TEST_PROCESSES ?= 4

# `loadgroup` keeps the tests of one xdist_group in one process, as those sharing a
# Docker fixture need, and hands out the rest as processes come free.
test-release-tooling: dist-identity ## Run the scripts' tests, among them the release declaration's, its checks', and the wheelhouse's; TESTS names files or node ids to run alone, PYTEST_ARGS adds pytest's own options (-k, -x)
	uv run --no-project --with-requirements scripts/tests/requirements.txt --find-links "$(DIST_DIR)" \
		pytest -q -n $(TEST_PROCESSES) --dist loadgroup \
		-o tmp_path_retention_policy=failed $(PYTEST_ARGS) $(or $(TESTS),scripts/tests)

# The RL policy's inference needs torch, which no default environment installs, so
# `make test` skips these tests. Each project's `rl` extra goes into an environment
# removed afterwards, leaving the project's own as it is. The wheelhouse is named
# relative to the project, as its lock names it: uv rewrites the lock to follow the
# path it is given.
RL_PYTEST = environment=$$(mktemp -d) && trap 'rm -rf "$$environment"' EXIT && \
	UV_PROJECT_ENVIRONMENT="$$environment" uv run --extra rl --find-links ../../../.dist pytest

test-rl: dist-ci ## Run the RL policy's inference tests, the storefront's and the VM buyer's; downloads torch
	cd domains/vms/storefront && $(RL_PYTEST) tests/unit/test_rl_middleware.py
	cd domains/vms/buyer && $(RL_PYTEST) tests/test_buyer_client.py

test-deployment-packaging: test-release-tooling ## Run release tooling plus Helm schema/render contracts.
	$(MAKE) -C helm test-render

dist-clean: ## Remove .dist/ directory
	rm -rf $(DIST_DIR)

test: test-domains test-core test-kits test-compute-provisioning-contracts test-compute-provisioning-client test-compute-provisioning test-compute-provisioning-ansible test-provisioning test-provisioning-iac test-registry test-registry-postgres test-registry-client test-e2e-unit test-deployment-packaging test-frp-grant-admission test-injected-time test-build-inventory test-drawio-svg test-openapi-build test-keyset-aead test-request-replay test-ssh-access-probe test-eventing test-lane-double-controls test-payments-lane-double test-mediation-lane-double test-account-lane-double ## Run every unit and integration suite; the docker-compose e2e scenarios and cluster `helm test` are separate

test-domains:
	$(MAKE) -C domains test

# One of domains/Makefile's targets, run with this Makefile's environment: CI runs
# each target of the domains' `test` as its own job, `make domains-test-storefront`.
domains-%:
	$(MAKE) -C domains $*

test-core:
	cd core && make test

test-compute-provisioning-contracts:
	cd provisioning/compute/contracts && $(MAKE) test

test-compute-provisioning-client:
	cd provisioning/compute/client && $(MAKE) test

test-compute-provisioning:
	cd provisioning/compute && make test

test-compute-provisioning-ansible:
	cd provisioning/compute/ansible && make test

test-provisioning:
	cd provisioning/compute/service && make test

test-provisioning-iac:
	$(MAKE) -C provisioning/compute/iac test

test-registry:
	cd core/registry && make reinit && make test

# The PostgreSQL gate: custody's store tests and the registry's integration suite,
# their PostgreSQL variants alone, under POSTGRES_REQUIRED=1, so a variant fails
# rather than skips. CI names its service container's server in
# ARKHAI_TEST_POSTGRES_URL; without one, the gate starts a disposable server of its
# own and removes it. Where neither a URL nor a running Docker is at hand, as in a
# default `make test` on such a machine, it is skipped, saying so, unless
# POSTGRES_REQUIRED=1 makes the skip a failure.
test-registry-postgres:
ifeq ($(strip $(ARKHAI_TEST_POSTGRES_URL)),)
	@if docker info >/dev/null 2>&1; then \
		bash scripts/with-disposable-postgres.sh $(MAKE) test-registry-postgres; \
	elif [ "$(POSTGRES_REQUIRED)" = "1" ]; then \
		echo "test-registry-postgres: no ARKHAI_TEST_POSTGRES_URL and no running Docker, and POSTGRES_REQUIRED=1 refuses to skip" >&2; \
		exit 1; \
	else \
		echo "test-registry-postgres: skipped; no ARKHAI_TEST_POSTGRES_URL and no running Docker"; \
	fi
else
	cd kit/introduction-custody && POSTGRES_REQUIRED=1 $(MAKE) test-postgres
	cd core/registry && $(MAKE) reinit && POSTGRES_REQUIRED=1 $(MAKE) test-integration-postgres
endif

test-registry-client:
	cd core/registry-client && $(MAKE) test

# The standalone frps admission plugin under tools/: its default suite needs no
# network and skips the real-frp tests, which its gate runs with the floor run.
test-frp-grant-admission:
	$(MAKE) -C tools/frp-grant-admission test

test-frp-grant-admission-frp: ## Run the frps admission plugin against the real frp its pins file names; fetches frp
	$(MAKE) -C tools/frp-grant-admission test-frp

test-frp-grant-admission-floor: ## Run the frps admission plugin's unit tests with its runtime dependencies at their declared floors
	$(MAKE) -C tools/frp-grant-admission test-floor

# The standalone time component under tools/: its type check, then its unit tests,
# the structure test holding its standard-library-only boundary among them.
test-injected-time:
	$(MAKE) -C tools/injected-time test

# The standalone layout-2 component under tools/: its type check, its unit tests,
# the vectors and the structure test holding its boundary among them, and the
# external-process integration tests of its git helper, of its core where no
# process can start, and of its built wheel installed with no checkout. It is
# built here by its own `make build` and is no release component, so no dist-
# target builds it.
test-build-inventory:
	$(MAKE) -C tools/build-inventory test

# The standalone diagram renderer under tools/: its type check, its unit tests, the
# vectors and the structure test holding its boundary among them, and the
# external-process integration tests of its commands and of its built wheel
# installed with no checkout. It is built here by its own `make build` and is no
# release component, so no dist- target builds it.
test-drawio-svg:
	$(MAKE) -C tools/drawio-svg test

# The standalone builder from specifications under tools/: its type check, its unit
# tests, the structure test holding its boundary among them, and the external-process
# integration tests of what the pinned generators, oasdiff and the TypeScript compiler
# make of a sample service, and of its built wheel installed with no checkout. It is
# built here by its own `make build` and is no release component, so no dist- target
# builds it.
test-openapi-build:
	$(MAKE) -C tools/openapi-build test

# Every diagram's draw.io source: not the archived changes', whose diagrams are
# records, nor the renderer's own test vectors, which its tests hold. The renderer
# runs from its source in this checkout, on the standard library alone, so neither
# target needs an environment.
DIAGRAM_SOURCES = $(shell git ls-files -- '*.drawio' ':!openspec/changes/archive' ':!tools/drawio-svg')
DRAWIO_SVG = PYTHONPATH=tools/drawio-svg/src python3 -m drawio_svg

diagrams: ## Render every diagram's SVG export from its draw.io source, beside it
	@$(DRAWIO_SVG) render $(DIAGRAM_SOURCES)

check-diagrams: ## Fail if a diagram's SVG export is missing or is not what its draw.io source renders, or a source holds what the renderer does not draw
	@$(DRAWIO_SVG) check $(DIAGRAM_SOURCES)

# The standalone keyed-encryption component under tools/: its type check, then its
# unit tests, the structure test holding its Tink-only boundary among them.
test-keyset-aead:
	$(MAKE) -C tools/keyset-aead test

# The standalone replay component under tools/: its type check, its unit tests, the
# structure test holding its boundary among them, and its library-integration tests
# over real SQLite files through both of its stores.
test-request-replay:
	$(MAKE) -C tools/request-replay test

# The standalone SSH access probe under tools/: its type check, its unit tests, the
# structure test holding its boundary among them, and its tests against a real sshd,
# which skip where sshd is absent.
test-ssh-access-probe:
	$(MAKE) -C tools/ssh-access-probe test

test-ssh-access-probe-sshd: ## Run the SSH access probe against a real sshd; fails if any test skips or none runs
	$(MAKE) -C tools/ssh-access-probe test-sshd

# The standalone eventing component under tools/: its type check, then its unit
# tests, the structure test holding its boundary among them, and its
# library-integration tests over real SQLite files.
test-eventing:
	$(MAKE) -C tools/eventing test

# The lane doubles' control contract under tools/: the committed lane CA and leaves,
# its type check, then its unit and integration suite.
test-lane-double-controls:
	$(MAKE) -C tools/lane-double-controls test

# The lanes' payments double under tools/: its unit and in-process application
# integration suite.
test-payments-lane-double:
	$(MAKE) -C tools/payments-lane-double test

# The lanes' mediation double under tools/: its unit and in-process application
# integration suite.
test-mediation-lane-double:
	$(MAKE) -C tools/mediation-lane-double test

# The VM lane's account service double under tools/: its type check, then its
# unit and in-process application integration suite, held to the identity kit's
# published contract vectors.
test-account-lane-double:
	$(MAKE) -C tools/account-lane-double test

# The e2e project's own helper tests, unit and integration (across a real boundary
# such as a loopback server, with no stack); its scenarios need the docker-compose
# stack.
test-e2e-unit:
	cd e2e-tests && $(MAKE) test-unit test-integration

test-kits:
	cd kit && make test

#Basic flow: build (optional), init (downloads if not built), run
# `build` produces the production artifacts: the runtime images and the buyer
# CLI binary. `build-dev` adds the test chain + integration-test image needed
# for the local e2e stack.
#
# Every image copies `.dist/` and the dev chain's state is generated from it,
# so the wheels must be complete before any of them starts. Under `make -j` a
# target's prerequisites run concurrently, and the GNU Make the pipeline's
# runners carry (4.3) has no `.WAIT` to order them, so these targets order
# their steps as recipe lines of recursive calls instead. Only the images,
# which share nothing but `.dist/`, are built in parallel.
#
# IMAGE_SUFFIX, empty by default, is appended to every image tag a build target
# writes, here and in each subproject the image targets delegate to, which is
# passed it explicitly. A change's Helm validation builds with
# `IMAGE_SUFFIX=-<change>` and deploys those tags, so two changes' builds never
# write one tag (scripts/change_namespace.py). Compose, the pipeline lanes, and
# an owner's own deployments use the bare tags, except that the lanes' Compose
# files name each release image with IMAGE_SUFFIX when it is set in their
# environment, as a lane running a release candidate's images sets it
# (e2e-tests/Makefile).
#
# Every `docker build` here and in each subproject's Makefile states
# `--platform=linux/amd64 --provenance=false --sbom=false`. Without the platform,
# BuildKit builds for the host's architecture, so an arm64 host would write images
# the amd64 cluster cannot run; without the others, BuildKit under Docker's
# containerd image store attaches attestations, which make a pushed image an index
# rather than an image manifest (scripts/tests/test_image_build_flags.py).
IMAGE_SUFFIX ?=

build: ## Build the wheels, the release's market binary, and every runtime image
	$(MAKE) init-prerequisites
	$(MAKE) dist
	$(MAKE) build-market-binary
	$(MAKE) -j4 build-registry build-storefront build-bare-metal-storefront build-provisioning
	$(MAKE) -j4 build-apicredits-service build-apicredits-storefront build-apicredits-sample-app build-frp-grant-admission

build-dev: ## Build everything `build` does, the dev chain image, the test image, and the lane doubles
	$(MAKE) build
	$(MAKE) build-dev-env
	$(MAKE) build-test-image
	$(MAKE) build-tools

# One end-to-end lane's images: the wheels, the dev chain with its baked state,
# the test image (which installs `market` from the wheels, so no lane needs
# the release's binary), and the runtime images that lane's stack runs. Each lane job
# builds only its own; build-dev keeps building everything for local use. The
# pipeline runs a lane target on a fresh checkout, so this target, not its
# caller, makes the wheels first, ordered as `build` orders its steps.
#
# With RELEASE_IMAGES=1 the lane runs a release candidate's pulled images, which
# IMAGE_SUFFIX names (e2e-tests/Makefile), so a lane target builds no declared
# release image, and builds the rest with no suffix: the lanes' Compose files run
# those by their bare tags. Unsuffixed, the dev chain's and the test image's builds
# also write their revision tags.
E2E_IMAGE_SUFFIX = $(if $(RELEASE_IMAGES),,$(IMAGE_SUFFIX))
e2e_release_builds = $(if $(RELEASE_IMAGES),,$(1))

build-e2e-base:
	$(MAKE) init-prerequisites
	$(MAKE) dist
	$(MAKE) build-dev-env IMAGE_SUFFIX=$(E2E_IMAGE_SUFFIX)
	$(MAKE) build-test-image IMAGE_SUFFIX=$(E2E_IMAGE_SUFFIX)

build-e2e-vm: build-e2e-base ## Build the VM end-to-end lane's images
	$(MAKE) -j4 $(call e2e_release_builds,build-registry build-storefront build-provisioning) \
		build-tools IMAGE_SUFFIX=$(E2E_IMAGE_SUFFIX)

build-e2e-bare-metal: build-e2e-base ## Build the bare-metal end-to-end lane's images
	$(MAKE) -j4 $(call e2e_release_builds,build-registry build-provisioning build-bare-metal-storefront) \
		build-tools IMAGE_SUFFIX=$(E2E_IMAGE_SUFFIX)

build-e2e-apicredits: build-e2e-base ## Build the API-credit end-to-end lane's images
	$(MAKE) -j5 $(call e2e_release_builds,build-registry) build-apicredits-service \
		build-apicredits-storefront build-apicredits-sample-app build-tools IMAGE_SUFFIX=$(E2E_IMAGE_SUFFIX)

# The native Ansible gate's image: only the provisioning image and the wheels it
# installs, since the gate composes no stack, so no dev chain and no test image.
# The pipeline runs it on a fresh checkout, so the wheels come first, as the lane
# targets make them.
build-e2e-native-gate: ## Build the provisioning image the native Ansible gate runs in
	$(MAKE) init-prerequisites
	$(MAKE) dist
	$(MAKE) build-provisioning

# Seller-only build: the runtime images a seller actually needs (the two
# storefronts and `arkhai:compute-provisioning`) and the release's wheel set,
# whose digest each image records. Skips `build-registry` (sellers point at
# someone else's registry).
build-seller: init-prerequisites dist-release-set ## Build only what a seller needs: storefront + provisioning images.
	$(MAKE) -j3 build-storefront build-bare-metal-storefront build-provisioning

# The release's `market` binary: the buyer CLI frozen with every declared buyer
# domain, installed from its locked project, core/buyer/market-binary, in the
# build image that project's Dockerfile pins by digest. scripts/market_binary.py
# reads the binary's name and output from the declaration entry this target
# builds, and derives what the freeze needs; check-market-binary holds the
# project's dependencies to the declaration. The image's smoke test runs
# `market plugins`. Like the image targets, it builds no wheels: run `make dist`
# first.
MARKET_BINARY = python3 scripts/market_binary.py --target $@
build-market-binary: ## Build the release's linux/amd64 market binary from the wheelhouse into its declared path
	name=$$($(MARKET_BINARY) name) && \
	output=$$($(MARKET_BINARY) output-dir) && \
	entry_point=$$($(MARKET_BINARY) entry-point) && \
	options=$$($(MARKET_BINARY) pyinstaller-options) && \
	echo "Freezing $$entry_point as $$output/$$name" && \
	docker build --platform=linux/amd64 --provenance=false --sbom=false -f core/buyer/market-binary/Dockerfile \
		--build-arg "BINARY_NAME=$$name" \
		--build-arg "ENTRY_POINT=$$entry_point" \
		--build-arg "PYINSTALLER_OPTIONS=$$options" \
		--output "type=local,dest=$$output" .

# Regenerate the baked Anvil state + Alkahest address book by running
# EnvTestManager once and snapshotting its chain (see dev-env/generate_state.py).
# Runs through the storefront venv, which pins alkahest_py; the relative
# --find-links keeps domains/vms/storefront/uv.lock paths portable.
build-anvil-state:
	cd kit/alkahest && uv run --find-links ../../.dist python ../../dev-env/generate_state.py

build-dev-env: build-anvil-state
	cd dev-env && make build IMAGE_SUFFIX=$(IMAGE_SUFFIX)

build-registry:
	cd core/registry && make build IMAGE_SUFFIX=$(IMAGE_SUFFIX)

build-storefront:
	cd domains/vms/storefront && make build IMAGE_SUFFIX=$(IMAGE_SUFFIX)

# The image records the wheelhouse's digest, which a missing declared wheel refuses.
build-bare-metal-storefront:
	digest=$$(python3 scripts/wheelhouse_digest.py) && \
	docker build --platform=linux/amd64 --provenance=false --sbom=false --ulimit nofile=65536:65536 \
		-f domains/bare_metal/storefront/Dockerfile \
		--build-arg WHEELHOUSE_DIGEST=$$digest \
		-t arkhai:bare-metal-storefront$(IMAGE_SUFFIX) .
	$(if $(IMAGE_SUFFIX),,docker tag arkhai:bare-metal-storefront arkhai:bare-metal-storefront-$(GIT_SUFFIX))

build-provisioning:
	cd provisioning/compute/service && make build IMAGE_SUFFIX=$(IMAGE_SUFFIX)

# Native gates run the Ansible, collections, playbooks and tests packaged in the
# candidate image, with loopback networking only. A separate parse pass uses the
# shared configuration and roles path the service exports for its jobs.
PROVISIONING_IMAGE ?= arkhai:compute-provisioning$(IMAGE_SUFFIX)
test-bare-metal-iac-native: ## Native helper account/IPC/mount checks in a disposable private container
	@docker image inspect $(PROVISIONING_IMAGE) >/dev/null 2>&1 || { \
		echo "no $(PROVISIONING_IMAGE) image: build it first, with make build-provisioning" >&2; exit 1; }
	docker run --rm --user 0 --network none --pid="" --ipc private \
		--cap-add SYS_ADMIN --security-opt apparmor=unconfined \
		--tmpfs /work:rw,nosuid,nodev,mode=0755 \
		-v "$(CURDIR)/domains/bare_metal/provisioning/iac:/iac:ro" -w /iac \
		-e BARE_METAL_DISPOSABLE_NATIVE=private-container-v1 \
		-e PYTHON=/home/appuser/ansible-venv/bin/python \
		$(PROVISIONING_IMAGE) bash scripts/native_cleanup_gate.sh

test-provisioning-iac-native: ## Run family and VM IaC native Ansible tests in the built provisioning image
	@docker image inspect $(PROVISIONING_IMAGE) >/dev/null 2>&1 || { \
		echo "no $(PROVISIONING_IMAGE) image: build it first, with make build-provisioning" >&2; exit 1; }
	docker run --rm --network none \
		-w /opt/domains/vms/provisioning/iac \
		-e PYTHON=/home/appuser/ansible-venv/bin/python \
		$(PROVISIONING_IMAGE) bash scripts/native_ansible_gate.sh
	docker run --rm --network none \
		-w /opt/provisioning/compute/iac \
		-e PYTHON=/home/appuser/ansible-venv/bin/python \
		$(PROVISIONING_IMAGE) bash scripts/native_ansible_gate.sh
	docker run --rm --network none -e ANSIBLE_LOG_PATH=/dev/null \
		$(PROVISIONING_IMAGE) bash /opt/provisioning/compute/iac/scripts/image_syntax_gate.sh

# API-credits domain images (item 6). Built from the repo root so each
# Dockerfile's `COPY .dist/` + `COPY domains/` resolve. The api-credits
# registry reuses arkhai:registry (built by build-registry) with a
# different filter-spec mounted at runtime.
build-apicredits-service:
	docker build --platform=linux/amd64 --provenance=false --sbom=false --ulimit nofile=65536:65536 -f domains/apicredits/service/Dockerfile -t arkhai:apicredits-service$(IMAGE_SUFFIX) .

build-apicredits-storefront:
	docker build --platform=linux/amd64 --provenance=false --sbom=false --ulimit nofile=65536 -f domains/apicredits/storefront/Dockerfile -t arkhai:apicredits-storefront$(IMAGE_SUFFIX) .

build-apicredits-sample-app:
	docker build --platform=linux/amd64 --provenance=false --sbom=false --ulimit nofile=65536:65536 -f domains/apicredits/sample-app/Dockerfile -t arkhai:apicredits-sample-app$(IMAGE_SUFFIX) .

# The frps admission plugin builds from its own directory, which is the whole of its
# build context; the image carries the plugin's own version, read from its project.
FRP_GRANT_ADMISSION_DIR := tools/frp-grant-admission
# Hoisted into a variable: macOS-shipped GNU Make 3.81 refuses `$$` inside single
# quotes inside `$(shell ...)`.
FRP_GRANT_ADMISSION_VERSION_SED := s/^version = "\(.*\)"$$/\1/p
build-frp-grant-admission: ## Build the frps admission plugin's image
	docker build --platform=linux/amd64 --provenance=false --sbom=false --ulimit nofile=65536:65536 \
		--build-arg VERSION=$(shell sed -n '$(FRP_GRANT_ADMISSION_VERSION_SED)' $(FRP_GRANT_ADMISSION_DIR)/pyproject.toml) \
		-f $(FRP_GRANT_ADMISSION_DIR)/Dockerfile \
		-t arkhai:frp-grant-admission$(IMAGE_SUFFIX) $(FRP_GRANT_ADMISSION_DIR)
	$(if $(IMAGE_SUFFIX),,docker tag arkhai:frp-grant-admission arkhai:frp-grant-admission-$(GIT_SUFFIX))

build-test-image:
	cd e2e-tests && make build IMAGE_SUFFIX=$(IMAGE_SUFFIX)

# The lane doubles' images, which lanes and the local release run and nothing
# pushes; each is built by its own target in tools/Makefile.
build-tools: ## Build the lane doubles' images
	cd tools && $(MAKE) build IMAGE_SUFFIX=$(IMAGE_SUFFIX)

#Init should complete all deployment times set up steps required prior to your standalone run statements
#The less of these the better but sometimes you get things like helm repo add or terraform init that can't be avoided.
# `make init` builds the internal wheels and resolves dependencies for the buyer,
# both storefronts, and the registry. Each project's Makefile owns its own venv;
# we just delegate so a fresh clone has one entry point. Run `make build`
# separately for Docker images.
init: init-prerequisites init-submodules init-buyer init-storefront init-bare-metal-storefront init-arkhai-core-registry

# The uv installed here is the repository's minimum (scripts/check_uv_version.py):
# init's reinit refuses an older one.
init-prerequisites:
	@command -v uv >/dev/null 2>&1 || { echo "uv is not installed. Installing uv..."; curl -LsSf https://astral.sh/uv/0.12.22/install.sh | sh; source $HOME/.local/bin/env; }

init-submodules:
	GIT_TRACE=1 GIT_CURL_TRACE=1 git submodule update --init

# ZeroTier overlay install (sudo). Standalone — run by whoever sets up the
# overlay network; not pulled into `build` so a default build needs no sudo.
init-zero-tier:
	cd scripts/zerotier && make install

# Each role's environment installs every internal package its lock names from
# .dist, so each builds the whole repository wheelhouse first. A hand-kept subset
# drifts from the locks, and the gap shows only in a checkout whose .dist no
# earlier build has filled, such as a fresh clone.
init-buyer: dist-ci
	cd domains/vms/buyer && make init

init-storefront: dist-ci
	cd domains/vms/storefront && make init

# The bare-metal chart's and the release topology's render checks load their
# rendered configuration with this environment's storefront; without it they
# skip, which validation fails.
init-bare-metal-storefront: dist-ci
	cd domains/bare_metal/storefront && make init

init-arkhai-core-registry: dist-ci
	cd core/registry && make init

# Top-level Helm deploy consumes pre-existing Secret names from helm/values.yaml;
# credential files never pass through Helm values, while a host definitions
# document, which names keys by path and carries none, is the provisioning
# chart's `definitions.hosts` value. It keeps the release's volumes on
# uninstall; a local development cluster is deployed with
# `make -C helm deploy-local` instead (docs/guidance/repository/local-clusters.md).
deploy: deploy-helm

deploy-helm:
	$(MAKE) -C helm deploy

# The local two-release topology on a development cluster: several storefronts
# per registry. Release 1 is `make -C helm deploy-local`'s release; release 2 is
# the bare-metal storefront and its own provisioning service, publishing to
# release 1's registry (helm/bare-metal-release-values.yaml). helm/Makefile's
# topology targets say what each installs, needs, and checks; helm-topology-secrets
# creates the Secrets both releases read and the deal test's buyer-profile volume,
# from development values only.
helm-topology-secrets: ## Create the local two-release Helm topology's Secrets and the buyer-profile volume, from development values (cast and kubectl)
	$(MAKE) -C helm topology-secrets

helm-topology-up: ## Install the local two-release Helm topology (the umbrella, then the bare-metal seller release on its registry) and restart its Deployments, all but dev-env's, onto rebuilt images
	$(MAKE) -C helm topology-up

helm-topology-down: ## Uninstall the local two-release Helm topology, the bare-metal seller release first
	$(MAKE) -C helm topology-down

helm-topology-check: ## Run both releases' helm tests against the installed two-release topology
	$(MAKE) -C helm topology-check

# A first deployment's steps, as the seller and indexer quickstarts run them
# (scripts/operator_release.py). Each acts only on what its parameters name, given on
# the command line: `given` ignores a variable of that name in the environment, where
# a shell may set NAME or HOST. HELM_CONTEXT, the cluster's context, is read from
# either, and is the current one when neither gives it. DIR is the operator's directory
# outside the checkout. `quoted` hands a value to the shell as one word, unread.
quoted = '$(subst ','\'',$(1))'
given = $(call quoted,$(if $(findstring command line,$(origin $(1))),$($(1))))
OPERATOR_RELEASE = python3 scripts/operator_release.py
OPERATOR_NAMESPACE = --namespace $(call given,NAMESPACE) --context $(call quoted,$(HELM_CONTEXT))

seller-keys: ## Generate a seller's signing keys and provisioning SSH key in DIR=<directory>/keys, keeping any that exist
	@$(OPERATOR_RELEASE) keys seller --dir $(call given,DIR)

seller-secrets: ## Create a seller's Secrets in NAMESPACE=<namespace> from the files in DIR=<directory>, keeping any that exist ([HELM_CONTEXT=<context>])
	@$(OPERATOR_RELEASE) secrets seller --dir $(call given,DIR) $(OPERATOR_NAMESPACE)

seller-install: ## Install or upgrade a seller's two charts, SELLER=vm|bare-metal, in NAMESPACE=<namespace> from the values files in DIR=<directory>, and wait for each ([HELM_CONTEXT=<context>])
	@$(OPERATOR_RELEASE) install seller --seller $(call given,SELLER) --dir $(call given,DIR) $(OPERATOR_NAMESPACE)

seller-check-host: ## Reach a host from the provisioning pod with its mounted key (SELLER=vm|bare-metal NAMESPACE=<namespace> HOST=<ssh_host> HOST_USER=<ssh_user> HOST_KEY="<type> <base64>" [HOST_PORT=<ssh_port>, 22 when not given] [HELM_CONTEXT=<context>])
	@$(OPERATOR_RELEASE) check-host --seller $(call given,SELLER) --host $(call given,HOST) --host-port $(call given,HOST_PORT) --host-user $(call given,HOST_USER) --host-key $(call given,HOST_KEY) $(OPERATOR_NAMESPACE)

registry-keys: ## Generate a registry's signing key in DIR=<directory>/keys, keeping one that exists
	@$(OPERATOR_RELEASE) keys registry --dir $(call given,DIR)

registry-secrets: ## Create a registry's Secrets in NAMESPACE=<namespace> from the files in DIR=<directory>, keeping any that exist ([HELM_CONTEXT=<context>])
	@$(OPERATOR_RELEASE) secrets registry --dir $(call given,DIR) $(OPERATOR_NAMESPACE)

registry-install: ## Install or upgrade the registry's chart in NAMESPACE=<namespace> from the values file in DIR=<directory>, and wait for it ([HELM_CONTEXT=<context>])
	@$(OPERATOR_RELEASE) install registry --dir $(call given,DIR) $(OPERATOR_NAMESPACE)

registry-mint-key: ## Mint an API key at a registry and print it: URL=<registry URL> NAME=<who holds it> SCOPE=read|write, with the administrator key of DIR=<directory>/config-secret.env
	@$(OPERATOR_RELEASE) mint-key --dir $(call given,DIR) --url $(call given,URL) --name $(call given,NAME) --scope $(call given,SCOPE)

## Docker-run based local deploy (legacy, still useful for local dev without k8s).
deploy-docker: deploy-dev-env deploy-registry deploy-storefront deploy-provisioning

#docker run -it --rm -v ./dev-env/state:/state arkhai:dev-env-$(GIT_SUFFIX) anvil --load-state /state/state.json
deploy-dev-env:
	cd dev-env && make deploy

deploy-registry:
	cd core/registry && make deploy

deploy-storefront:
	cd domains/vms/storefront && make deploy

deploy-provisioning:
	cd provisioning/compute/service && make deploy

test-deployment:
	cd e2e-tests && make test

stop:
	docker ps -aq | xargs -r docker stop

# ---------------------------------------------------------------------------
# The load (scripts/load.py): one build of the tree, stored in one environment's
# stores, one per kind of artifact, and described by its inventory. make load runs
# its six steps in order and stops at the first that refuses:
#   load-build   — builds everything once and writes nothing remote: the
#                  wheelhouse (dist), the chart packed by the packing image
#                  HELM_PACK_IMAGE=<ref>@sha256:<digest>, the version check over
#                  both, and the binary and every declared image and development
#                  image from that wheelhouse (build-declared); dist and
#                  build-declared run in a snapshot of the tree as Git would
#                  commit it, which holds no file Git ignores; it writes the build
#                  record, .dist/build-record.json, holding each artifact's identity
#                  and the destination below, defaults applied
#   load-wheels  — $(AR_PREFIX)-wheels, each wheel as package <distribution>,
#                  version <rev9>[-dirty]
#   load-images  — $(AR_PREFIX)-docker, each image as arkhai:<name>-<rev9>[-dirty]
#                  and its bare arkhai:<name>
#   load-charts  — $(AR_PREFIX)-helm, the chart at its version, or its dirty one
#   load-cli     — $(AR_PREFIX)-cli, the binary as package market, version
#                  <rev9>[-dirty]
#   inventory    — INVENTORY_BUCKET, the build's layout-2 inventory, written once as
#                  inventories/simple-compute-market/sha256-<hex>.cdx.json
# Each stage and inventory reads the record, refusing, writing nothing, a tree or a
# destination other than the record's; inventory refuses until every artifact the
# record names is pushed. make load's and inventory's standard output is the one
# line OK: simple-compute-market inventory sha256:<hex>; everything else goes to
# standard error. AR_PROJECT and AR_LOCATION are required; AR_PREFIX defaults to
# AR_PROJECT, and INVENTORY_BUCKET to $(AR_PROJECT)-inventories.
# ---------------------------------------------------------------------------
AR_PROJECT ?=
AR_LOCATION ?=
AR_PREFIX   ?= $(AR_PROJECT)
# With no AR_PROJECT the bucket has no default, so a bare run names INVENTORY_BUCKET
# as required beside AR_PROJECT and AR_LOCATION.
INVENTORY_BUCKET ?= $(if $(AR_PROJECT),$(AR_PROJECT)-inventories)
LOAD_COMMAND = python3 scripts/load.py --project "$(AR_PROJECT)" --location "$(AR_LOCATION)" \
	--prefix "$(AR_PREFIX)" --inventory-bucket "$(INVENTORY_BUCKET)"

# Everything a load stores but its wheels and the chart's package, built from the
# wheelhouse already in .dist: the market binary, and every release and development
# image, each under IMAGE_SUFFIX where it is set, as a load's build sets it. It builds
# no wheels, so the load that runs it stores the wheelhouse these were built from,
# and packs no chart, which a load packs itself. A load runs it, after dist, in its
# snapshot of the tree (scripts/load.py), passing the snapshot's own DIST_DIR.
build-declared: ## Build the market binary and the release and development images from .dist, building no wheels
	$(MAKE) build-market-binary
	$(MAKE) -j4 build-registry build-storefront build-bare-metal-storefront build-provisioning build-frp-grant-admission
	$(MAKE) build-dev-env
	$(MAKE) build-test-image

load: ## Load the tree into AR_PROJECT and AR_LOCATION, packing the chart with HELM_PACK_IMAGE=<ref>@sha256:<digest>: build once, store each kind in its store, store the inventory; prints its digest on one OK: line
	@$(MAKE) load-build
	@$(MAKE) load-wheels
	@$(MAKE) load-images
	@$(MAKE) load-charts
	@$(MAKE) load-cli
	@$(MAKE) inventory

load-build: ## Build the tree once for a load into AR_PROJECT and AR_LOCATION, packing the chart with HELM_PACK_IMAGE=<ref>@sha256:<digest>, and write its build record; writes nothing remote
	@$(LOAD_COMMAND) build --pack-image "$(HELM_PACK_IMAGE)"

load-wheels: ## Push the recorded build's wheels to <prefix>-wheels under its revision
	@$(LOAD_COMMAND) wheels

load-images: ## Push the recorded build's images and development images to <prefix>-docker under their revision and bare tags
	@$(LOAD_COMMAND) images

load-charts: ## Push the recorded build's chart package to <prefix>-helm
	@$(LOAD_COMMAND) charts

load-cli: ## Push the recorded build's binary to <prefix>-cli under its revision
	@$(LOAD_COMMAND) cli

inventory: ## Store the recorded build's inventory in INVENTORY_BUCKET once every artifact is pushed, and print its digest on one OK: line
	@$(LOAD_COMMAND) inventory

# Reviw and agent targets

# ---------------------------------------------------------------------------
# check-comment-hygiene — mechanical sweep for the change workflow's rule that code
# names no change (arkhai-change-workflow's guidance, "Change references"; the file
# types are market-change-workflow's README, "The closing checks"): change IDs,
# section/task numbers, change-document filenames, and OpenSpec change names must
# never appear in code outside openspec/. The scans, their file types, and their
# exclusions are scripts/check_comment_hygiene.py's, with their reasons.
# ---------------------------------------------------------------------------
check-comment-hygiene: ## Fail if change-ID/task-number references leak outside openspec/
	@python3 scripts/check_comment_hygiene.py

# check-time-reads — one time source per process
# (docs/guidance/engineering/implementation.md, "One time source per process"):
# no direct wall-clock read in production source or the lane doubles. The forms
# it refuses and its scope are scripts/check_time_reads.py's. check-packaging
# runs it.
check-time-reads: ## Fail on a direct wall-clock read (time.time, datetime.now, …) in production source or the lane doubles, naming each file and line
	@python3 scripts/check_time_reads.py

# check-environment-reads — a service's settings reach it through its
# configuration system (docs/guidance/repository/service-configuration.md): no
# read of the process environment in a service's source but its resolver
# variables and the reads its pyproject.toml declares, and no declaration that
# matches no read. What counts as a read, the projects scanned and the exemption
# are scripts/check_environment_reads.py's. check-packaging runs it.
check-environment-reads: ## Fail on a service's undeclared read of its process environment, or a declaration matching no read, naming each file and line
	@python3 scripts/check_environment_reads.py

# ---------------------------------------------------------------------------
# check-doc-citations — citations resolve (docs/guidance/engineering/documentation.md),
# here every openspec/, docs/, tools/, scripts/, e2e-tests/, and .agents/ path
# cited by a document (market-change-workflow's README, "The closing checks"):
# each must resolve on this branch, and an unresolvable one is a blocking defect
# rather than a stale link.
#
# A tombstoned target is refused as an absent one is: it still exists on disk
# although its content is gone. The check imports the prune utility's predicate
# from scripts/tombstones.py, so it refuses links to files the utility will
# delete.
#
# Archived changes are excluded: they record what was true when archived. A
# change runs this during its own closeout, while its citations are still
# expected to hold.
# ---------------------------------------------------------------------------
# Pass CHANGE=<name> to scope to one change's own documents, active or archived,
# which is what a closeout gates on: a change owes the citations it wrote, and
# gating it on the whole repository's documentation debt would let one stale
# runbook block everyone else's archival.
check-doc-citations: ## Fail if a document cites a path that is absent or tombstoned (CHANGE=<name> to scope)
	@python3 scripts/check_doc_citations.py "$(CHANGE)"

# Each storefront chart's values schema carries one definition generated from
# that storefront's typed configuration models; it keeps secret-marked fields
# out of the chart's pass-through config. Each storefront names the schema files
# it writes -- VM's storefront chart and the umbrella's storefront definition, and
# the bare-metal chart's -- and its generator runs in that storefront's own
# environment (make init-storefront; make -C domains/bare_metal/storefront init),
# whose test suite fails when a committed definition is stale.
helm-values-schema: ## Regenerate each storefront's config definition in its Helm values schemas
	cd domains/vms/storefront && uv run --frozen --no-sync python -m market_storefront.values_schema write --root ../../..
	cd domains/bare_metal/storefront && uv run --frozen --no-sync python -m arkhai_bare_metal_storefront.values_schema write --root ../../..

# An older uv writes locks at an older revision; uv_project.py refuses it too, but
# this prerequisite refuses before the wheelhouse is built, even under -j.
lock: check-uv-version ## Relock projects against current wheels without installing anything (PROJECTS="dir ..." narrows it)
	@$(MAKE) --no-print-directory dist
	python3 scripts/uv_project.py lock $(PROJECTS)

check-uv-version: ## Fail if the installed uv is older than the minimum that writes this repository's locks
	@python3 scripts/check_uv_version.py

check-packaging: dist ## Run every packaging check against the tree and a freshly built wheelhouse
	@$(MAKE) --no-print-directory check-uv-setup check-locks check-python-version check-build-requirements check-project-layout check-architecture check-release-components check-time-reads check-environment-reads

# Every rule of scripts/check_release_components.py; check-workflow-credentials
# and check-market-binary each run one of them alone.
check-release-components: ## Fail if a workflow, publish target, or lane target lists release components itself, a workflow holds a publishing credential, the market binary's project bundles other than the declared buyer CLI and domains, or a Makefile abbreviates a revision other than to nine characters
	@python3 scripts/check_release_components.py

check-workflow-credentials: ## Fail if a workflow holds a credential that could publish, or names a publishing step
	@python3 scripts/check_release_components.py --rule credentials

check-market-binary: ## Fail unless the market binary's project depends on exactly the declared buyer CLI and buyer domains
	@python3 scripts/check_release_components.py --rule market-binary

# The release checks are commands a consumer runs
# (docs/guidance/repository/published-packages.md, "The release record"): each
# reads git and files alone, exits 0 with one OK: line on stdout or non-zero with
# every refusal on stderr, and, run bare, refuses naming what it needs and changes
# nothing. Its run prints no directory line (RELEASE_CHECKS, at the top).
check-release-versions: ## Fail if a wheel or the chart keeps a version an earlier marketplace release recorded with other contents, in layout 1 or 2: the subject is PACKAGE=<chart package> with the wheelhouse in .dist, or TAG=marketplace-v<semver>, that tag's own record; it never packs
	@test -n "$(PACKAGE)$(TAG)" || { echo "check-release-versions: name the subject, PACKAGE=<chart package> with the wheelhouse in .dist, or TAG=marketplace-v<semver>" >&2; exit 1; }
	@python3 scripts/check_release_versions.py $(if $(PACKAGE),--package "$(PACKAGE)") $(if $(TAG),--tag "$(TAG)")

check-release-record: ## Fail unless TAG=marketplace-v<semver> records a marketplace release in the shape the cut makes, in layout 1 or 2
	@test -n "$(TAG)" || { echo "check-release-record: name the tag, TAG=marketplace-v<semver>" >&2; exit 1; }
	@python3 scripts/check_release_record.py "$(TAG)"

check-release-bom: ## Fail unless BOM=<path> is a release's bill of materials, in layout 1 or 2, naming exactly the release components the declaration at its own source revision declares
	@test -n "$(BOM)" || { echo "check-release-bom: name the record, BOM=<path to its bill of materials>" >&2; exit 1; }
	@python3 scripts/check_release_bom.py "$(BOM)"

chart-content-digest: ## Print PACKAGE=<chart package>'s layout-1 content digest on one OK: line, to compare it with a layout-1 record
	@test -n "$(PACKAGE)" || { echo "chart-content-digest: name the package, PACKAGE=<chart package>" >&2; exit 1; }
	@python3 scripts/chart_content_digest.py "$(PACKAGE)"

check-uv-setup: ## Fail if a reinit target or image install names internal packages instead of deriving them
	@python3 scripts/check_uv_setup.py

check-locks: ## Fail if a lock is not current with its project, the wheels in .dist, or the repository (run make dist first)
	@python3 scripts/check_locks.py

check-python-version: ## Fail if anything selects a Python version other than .python-version
	@python3 scripts/check_python_version.py

check-build-requirements: ## Fail if a project's build requirement is not pinned in build-constraints.txt, or a uv build does not apply it and export SOURCE_DATE_EPOCH from .source-date-epoch
	@python3 scripts/check_build_requirements.py

check-project-layout: ## Fail if a distribution is not one package under src/ or cannot install editable
	@python3 scripts/check_project_layout.py

# Checking and comparing read this repository's own rules of a specification, a module of
# the services' reader, so both run the build tool in its locked environment with that
# reader's wheels added, each named by its file.
SPECIFICATION_READER = $$(python3 scripts/uv_project.py wheels --project kit/authenticated-requests)
OPENAPI_BUILD_WITH_RULES = uv run --locked --project tools/openapi-build --no-dev $(SPECIFICATION_READER) openapi-build

check-api-specifications: dist-specification-reader ## Refuse a service's specification that is no OpenAPI 3.1, that its service would refuse at startup, or that no client can be made from, naming the operation and the field; and one openapi-build.toml does not name, or a mapped class that does not exist
	$(OPENAPI_BUILD_WITH_RULES) check
	python3 scripts/api_specifications.py

compare-api-specifications: dist-specification-reader ## Refuse a service's specification that differs incompatibly from itself on the branch the change lands on, or in the newest release holding it, without the version that takes, naming the operation ([CHANGE_BASE=dev])
	$(OPENAPI_BUILD_WITH_RULES) compare$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

check-typescript-clients: ## Refuse a service's specification whose generated TypeScript client does not compile under --strict; needs node
	@$(OPENAPI_BUILD) compile-typescript

# check-architecture -- the package layer, scope, and kind rules of
# docs/guidance/repository/package-layers.md, over every import and every declared
# internal dependency, against docs/development/ARCHITECTURE.toml. Each part
# runs alone; any part failing fails the whole. It reads only the tree, so it
# needs no wheelhouse and no project environment.
check-architecture: ## Fail if a package breaks a layer, scope, dependency, or kind rule no exception row excuses
	@status=0; \
	for part in layers scope dependencies kinds; do \
		python3 scripts/check_architecture_$$part.py || status=1; \
	done; \
	exit $$status

check-architecture-layers: ## Fail on an upward dependency, a same-layer cycle, a scope outside its layer's bounds, an unclassified project, a stale override, or an invalid rules file
	@python3 scripts/check_architecture_layers.py

check-architecture-scope: ## Fail on a dependency or identity literal outside a package's scope
	@python3 scripts/check_architecture_scope.py

check-architecture-dependencies: ## Fail on an undeclared internal import; warn on an unexplained declaration
	@python3 scripts/check_architecture_dependencies.py

check-architecture-kinds: ## Fail on a dependency outside a kind or package allowlist, an undeclared third-party import in an allowlisted package, or an imported plugin
	@python3 scripts/check_architecture_kinds.py

# A change owes the rows it owns, as it owes the citations it wrote: it may not
# be archived while it owns an exception or override row.
check-architecture-change: ## Fail while CHANGE=<name> owns an architecture exception or override row
	@if [ -z "$(CHANGE)" ]; then echo "CHANGE=<name> is required" >&2; exit 2; fi
	@status=0; \
	for part in layers scope dependencies kinds; do \
		python3 scripts/check_architecture_$$part.py --change "$(CHANGE)" || status=1; \
	done; \
	if [ $$status -eq 0 ]; then echo "OK: $(CHANGE) owns no architecture row."; fi; \
	exit $$status

architecture-report: ## Write the full architecture report, no exception applied (OUT=<path>, else stdout)
	@python3 scripts/architecture_report.py $(if $(OUT),--out "$(OUT)")

# `zip -y` stores a symlink as a link. Without it the agent-skill links under
# .claude/skills and .codex/skills unzip as empty directories, and the snapshot no
# longer shows which skills each harness loads.
code-snapshot: ## Zip all git-tracked files for sharing (excludes gitignored artifacts).
	@mkdir -p .artifacts
	@OUTFILE="$(CURDIR)/.artifacts/$(GIT_NAME)-$(GIT_SUFFIX).zip"; \
	echo "Creating $$OUTFILE ..."; \
	git ls-files --recurse-submodules | zip -y -@ "$$OUTFILE"; \
	SIZE=$$(du -sh "$$OUTFILE" | cut -f1); \
	echo "Done: $$OUTFILE ($$SIZE)"

# review-diff must capture untracked new files, not only modifications to
# tracked ones -- a reviewer needs to see everything under review, and
# `git diff HEAD` alone is silent about paths git has never seen. `git add
# -A -N .` (intent-to-add) makes new paths visible to the diff without
# staging their content; the trailing `git reset` unwinds the index back
# to exactly its pre-run state, so the target's own "without changing git
# state" guarantee still holds once it completes.
review-diff: ## Write a binary-safe HEAD-relative diff for review without changing git state; not while a round view is open, when the branch points at the round's base rather than its commit
	@mkdir -p .artifacts
	@OUTFILE="${CURDIR}/.artifacts/$(GIT_NAME)-${GIT_SUFFIX}.diff"; \
	echo "Creating $$OUTFILE ..."; \
	git add -A -N .; \
	git diff --binary HEAD > "$$OUTFILE"; \
	git reset -q; \
	echo "Done: $$OUTFILE"

last-diff: ## Write a binary-safe diff for the most recent commit; not while a round view is open, when the branch points at the round's base rather than its commit
	@mkdir -p .artifacts
	@OUTFILE="${CURDIR}/.artifacts/$(GIT_NAME)-${GIT_SUFFIX}-last.diff"; \
	echo "Creating $$OUTFILE ..."; \
	git diff --binary HEAD^ HEAD > "$$OUTFILE"; \
	echo "Done: $$OUTFILE"

review-locks: ## Refresh selected project lockfiles against current repository wheels.
	@if [ -z "$${REVIEW_PROJECTS}" ]; then echo "REVIEW_PROJECTS names no projects" >&2; exit 1; fi
	python3 scripts/uv_project.py lock $${REVIEW_PROJECTS}

# The change workflow's targets — each step, the review, the round view, the
# workflow's checks, and the guarded push — exist only where the workflow is
# installed, as its handbook sets it up: they are the make fragment of the
# installed `arkhai-change-workflow`, at the path `change-workflow fragment`
# prints, and the closing checks below, which call its command. Without the command
# on the path nothing is included and nothing is printed, so CI's logs carry no
# note: every build, suite, and release target works, and a workflow target is
# make's own "no rule". The checks the workflow's steps run here — `check-repository`,
# `check-guidance`, a change's citations, `record-capacity` — reach its command. A value of the owner's machine, such as HELM_ALL_SCENARIOS or
# HELM_CONTEXT given to `make validate`, reaches the Helm part's command through the
# environment: make exports a variable set on its command line to every command it
# runs, the validation session included, and the part's own make reads it there.
# WITHOUT_CHANGE_WORKFLOW, set to anything, leaves the workflow out where it is
# installed, as the scripts' tests do: asking the command starts it once per make.
CHANGE_WORKFLOW_FRAGMENT := $(if $(WITHOUT_CHANGE_WORKFLOW),,$(shell command -v change-workflow >/dev/null 2>&1 && change-workflow fragment))
ifneq ($(strip $(CHANGE_WORKFLOW_FRAGMENT)),)
include $(CHANGE_WORKFLOW_FRAGMENT)

# Declared phony here only: a phony target with no rule is one make has, so declared
# outside the conditional it would do nothing and succeed where the workflow is absent.
.PHONY: check-change check-spec-index check-decision-destinations check-citations design-review

# The owner's complete closing check is the workflow's whole `pre-commit`: its
# default checks, then this repository's `check-repository`, each once. Run as the
# engine runs it before a commit, a worktree changing a path outside the inert
# paths runs the functional hooks first.
check-change: ## Run the change workflow's pre-commit for a change: its default checks — the change index, the task list, the agent skills, the specification indexes, decision destinations, the strict OpenSpec validation — then check-repository; when the worktree changes a path outside the inert paths, relocking, the packaging check, and every suite first (CHANGE=<change> [CHANGE_BASE=<the branch it lands on; the one its clone recorded>])
	@$(CHANGE_WORKFLOW) run pre-commit "$(CHANGE)"$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

# An indexed capability's spec.md held to its index.md
# (openspec/README.md#the-index-check). With CHANGE=<name> that
# change's deltas count as its archive will leave them, since closeout writes the
# index before the archive merges them.
check-spec-index: ## Fail if an indexed capability's spec.md and index.md disagree on its requirement ids, the change workflow's default check (CHANGE=<name> counts its deltas)
	@$(CHANGE_WORKFLOW) check spec-index $(if $(strip $(CHANGE)),"$(CHANGE)")

check-decision-destinations: ## Fail if a `### D<n>` decision of a change's design has no bullet starting `D<n>` in its proposal's "Knowledge to promote", the change workflow's default check (CHANGE=<change>)
	@$(CHANGE_WORKFLOW) check decisions "$(CHANGE)"

# The workflow's default citation check, turned off in .agents/workflow.toml, as
# scripts/check_citations.py keeps it: every document but the attachments, run
# under the engine's interpreter, since it imports the engine's modules. That is the
# `python` beside the command, links resolved: the command's first line names
# `/bin/sh` where it is installed as a shell script. Named with a change, it reports
# what the change wrote or broke since the merge-base with the branch it lands on.
CHANGE_WORKFLOW_PYTHON = $(dir $(realpath $(shell command -v change-workflow)))python

check-citations: ## Fail if a citation does not resolve — a path, a link and its anchor, a test's node id, a requirement id, or a workflow guidance section — the workflow's default citation check, reading every document but the attachments (CHANGE=<change> [CHANGE_BASE=<branch>] to scope)
	@$(CHANGE_WORKFLOW_PYTHON) scripts/check_citations.py$(if $(strip $(CHANGE)), "$(CHANGE)")$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

design-review: ## Design review of an OpenSpec change in Codex, continuing the last design reviewer (CHANGE=<change> [FRESH=1])
	@$(MAKE) --no-print-directory review CHANGE="$(CHANGE)" KIND=design
endif

# Read from the makefiles' text, so the targets inside the conditional above are
# skipped where the workflow is not installed and they do not exist.
help: ## List the targets with their help text, the change workflow's among them where it is installed
	@awk -F ':.*## ' -v installed='$(CHANGE_WORKFLOW_FRAGMENT)' \
		'/^ifneq \(\$$\(strip \$$\(CHANGE_WORKFLOW_FRAGMENT\)\),\)$$/ { skip = installed == "" } \
		/^endif$$/ { skip = 0 } \
		!skip && /^[A-Za-z0-9_.-]+:.*## / { printf "%-36s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

check-repository: ## Run this repository's own closing checks of a change — comment hygiene, its citations, history wording, version bumps, local imports, the capability index, and the guidance's layering — printing only failures and one pass line; the workflow's pre-commit hook (CHANGE=<change> [CHANGE_BASE=<the branch it lands on; the one its clone recorded>])
	@python3 scripts/check_change.py "$(CHANGE)"$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

check-history-wording: ## Fail if a comment or docstring line added since the merge-base with the branch the change lands on describes history ([CHANGE_BASE=dev])
	@python3 scripts/check_history_wording.py$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

check-version-bumps: ## Fail if a package version differs from its version at the merge-base with the branch the change lands on by more than one SemVer step ([CHANGE_BASE=dev])
	@python3 scripts/check_version_bumps.py$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

check-local-imports: ## Fail if an import added inside a function since the merge-base with the branch the change lands on has no comment giving its reason ([CHANGE_BASE=dev])
	@python3 scripts/check_local_imports.py$(if $(strip $(CHANGE_BASE)), --base "$(CHANGE_BASE)")

check-capability-index: ## Fail if a capability with a spec.md has no row in openspec/specs/README.md, or a row links nothing
	@python3 scripts/check_capability_index.py

# The guidance's layering (arkhai-change-workflow's guidance, "The layers of
# guidance"); `scripts/check_guidance.py --list [--tag <tag>]` and
# `--list-exceptions` print the guidance set and its exception rows.
check-guidance: ## Fail if a guidance file lacks one layer tag, carries a tag no vocabulary of its layer or a lower one defines, a vocabulary row is carried by no file, a vocabulary or exception table is malformed, an exception row cites no guidance file or names a kind other than selects or overrides, guidance links to a higher layer, or a citation of a guidance file names an anchor no heading of it has
	@python3 scripts/check_guidance.py

record-capacity: ## Record in helm/validation-capacity.toml the memory a change's latest validation measured, from the current Helm attempt of the tree its validated commit holds, with when and from which change; when it measured none, leave the file as it is and say so; run by archive cleanup (CHANGE=<change>)
	@python3 scripts/validate_slice.py capacity --change "$(CHANGE)"

HELM_CONTEXT ?= docker-desktop

# The tree or commit a validation target's evidence describes, as the change
# workflow's engine fills `{tree}` and `{commit}`; each target refuses one the
# checkout does not hold, and without one describes what it holds.
TREE ?=
COMMIT ?=

validate-local: ## Clear the wheelhouse, check packaging, and run every suite on the worktree as it stands, without changing it, keeping the evidence under .artifacts/evidence/<tree>/local/; not while a round view is open, when the branch points at the round's base rather than its commit ([TREE=<tree>])
	@python3 scripts/validate_slice.py local $(if $(strip $(TREE)),--tree "$(TREE)")

WORKFLOW ?=
CI_AFTER_RUN ?=

validate-ci: ## Validate HEAD on a CI run dispatched by run-ci: wait for the run newer than CI_AFTER_RUN, keep its job logs, and class each failure against the same job in the latest completed dev run of code the branch contains, keeping the evidence under .artifacts/evidence/<commit>/ci-<workflow>/; not while a round view is open, when the branch points at the round's base rather than its commit (WORKFLOW=<file> CI_AFTER_RUN=<id> [COMMIT=<commit>])
	@python3 scripts/validate_slice.py ci --workflow "$(WORKFLOW)" $(if $(strip $(CI_AFTER_RUN)),--after-run "$(CI_AFTER_RUN)") $(if $(strip $(COMMIT)),--commit "$(COMMIT)")

validate-helm: ## Validate the worktree's tree on the Helm charts in the change's namespace: preflights, the change's images, render checks, the release upgraded from zero over deleted volumes, the pipeline's scenarios as a pod there, keeping the evidence under .artifacts/evidence/<tree>/helm/; not while a round view is open, when the branch points at the round's base rather than its commit (CHANGE=<change> HELM_CONTEXT=docker-desktop [TREE=<tree>] [HELM_ALL_SCENARIOS=1])
	@python3 scripts/validate_slice.py helm --context "$(HELM_CONTEXT)" $(if $(CHANGE),--change "$(CHANGE)") $(if $(filter 1,$(HELM_ALL_SCENARIOS)),--all-scenarios) $(if $(strip $(TREE)),--tree "$(TREE)")

# It deploys, so it is named as a validation and its script outside `check_*`:
# six steps' rules allow any `make check-*`, and closeout's `python3 scripts/check_*`.
validate-parallel: ## Run two changes' clones' Helm parts at the same moment and report whether each kept to its own namespace, tags, and scenario pod, and what it left in its namespace (CLONES="<clone> <clone>" HELM_CONTEXT=docker-desktop)
	@python3 scripts/validate_parallel.py --context "$(HELM_CONTEXT)" $(CLONES)

# Each dispatch ends its output with the newest run of its workflow on the branch
# before the dispatch, alone on the last line: the marker validation's collect
# waits past (fetch-e2e-logs' E2E_AFTER_RUN, validate-ci's CI_AFTER_RUN).
run-e2e: ## Run the E2E GitHub Actions workflow on the current branch, ending with the newest run of it there before the dispatch; not while a round view is open, when the branch points at the round's base rather than its commit
	@python3 scripts/ci_evidence.py pipeline

run-ci: ## Dispatch a CI workflow validation may dispatch on the current branch, refusing any other, ending with the newest run of it there before the dispatch; not while a round view is open, when the branch points at the round's base rather than its commit (WORKFLOW=<file>)
	@python3 scripts/ci_evidence.py dispatch "$(WORKFLOW)"

E2E_LOG_DIR ?= $(CURDIR)/.artifacts/e2e-logs
E2E_RUN_ID ?=
E2E_COMMIT ?=
E2E_AFTER_RUN ?=

# With COMMIT, the fetch is validation's pipeline evidence for that commit: the run
# dispatched for it, its logs and summary.json under
# .artifacts/evidence/<commit>/pipeline/<attempt>/, and no archive.
fetch-e2e-logs: ## Wait for an E2E run, fetch its logs, and zip the resulting directory; with COMMIT, keep them as the pipeline evidence of that commit instead ([COMMIT=<commit>] [E2E_AFTER_RUN=<id>])
	@$(CURDIR)/scripts/fetch-e2e-logs.py \
		$(if $(strip $(COMMIT)),--evidence "$(COMMIT)",--output-dir "$(E2E_LOG_DIR)") \
		$(if $(strip $(E2E_RUN_ID)),--run-id "$(E2E_RUN_ID)") \
		$(if $(strip $(E2E_COMMIT)),--commit "$(E2E_COMMIT)") \
		$(if $(strip $(E2E_AFTER_RUN)),--after-run "$(E2E_AFTER_RUN)")


install-gitleaks: ## Install the gitleaks release scripts/gitleaks-pins.toml pins, verified against its sha256; needs no root and does nothing when it is already on PATH ([GITLEAKS_INSTALL_DIR=~/.local/bin])
	@python3 scripts/install_gitleaks.py$(if $(strip $(GITLEAKS_INSTALL_DIR)), --dir "$(GITLEAKS_INSTALL_DIR)")

install-openapi-generator: ## Install the OpenAPI Generator and Java runtime tools/openapi-build pins under the user's cache, verified against their sha256s; does nothing when they are installed
	@$(OPENAPI_BUILD) install

check-public-content: ## Scan staged changes for recognizable private content, and for private keys and provider credentials through the pinned gitleaks
	@status=0; \
	python3 scripts/check_public_content.py --staged || status=1; \
	python3 scripts/check_secrets.py --staged || status=1; \
	exit $$status

REMOTE ?=

# Git gives a pre-push hook its ref updates on standard input, which both checks
# read, so they are read once and given to each; either refuses the push. The
# updates go on with no newline added: Git runs the hook with no input when every
# ref is up to date, and a blank line would be read as a malformed update. The
# repository's Git hook and the workflow's guarded push both run this.
pre-push: ## Run both public-content checks on what a push would send, as Git runs a pre-push hook: the ref updates on standard input (REMOTE=<remote>)
	@if [ -z "$(REMOTE)" ]; then echo "ERROR: pre-push needs REMOTE=<remote>" >&2; exit 2; fi; \
	updates=$$(cat); status=0; \
	printf '%s' "$$updates" | python3 scripts/check_public_content.py --pre-push "$(REMOTE)" || status=1; \
	printf '%s' "$$updates" | python3 scripts/check_secrets.py --pre-push "$(REMOTE)" || status=1; \
	exit $$status

check-secrets: ## Scan staged changes for private keys and provider credentials through the pinned gitleaks (.gitleaks.toml)
	@python3 scripts/check_secrets.py --staged

audit-secrets: ## Report what every gitleaks rule finds in HEAD's tracked tree, refusing nothing; read it before an official build ships (scripts/gitleaks-audit.toml)
	@python3 scripts/check_secrets.py --audit
