# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../.python-version 2>/dev/null),$(error ../.python-version not found))
export UV_BUILD_CONSTRAINT := $(or $(wildcard $(abspath ../build-constraints.txt)),$(error ../build-constraints.txt not found))
# Every wheel's member times are .source-date-epoch's, whatever the environment sets.
export SOURCE_DATE_EPOCH := $(or $(shell cat ../.source-date-epoch 2>/dev/null),$(error ../.source-date-epoch not found))

.PHONY: test dist dist-release dist-compute dist-compute-delivery dist-vms dist-vms-listings dist-vms-negotiation dist-vms-settlement dist-bare-metal dist-bare-metal-buyer \
	dist-bare-metal-storefront dist-storefront dist-vms-storefront-client dist-bare-metal-storefront-client dist-provisioning-operator-client dist-provisioning-adapters \
	dist-apicredits-domain dist-apicredits-service dist-apicredits-service-client dist-apicredits-storefront dist-apicredits-storefront-client \
	dist-apicredits-middleware dist-apicredits-sample-app dist-apicredits-buyer \
	dist-buyer test-provisioning-iac test-provisioning-adapter test-storefront \
	test-bare-metal test-compute test-compute-delivery test-vms-domain test-vms-buyer test-vms-storefront-client test-bare-metal-storefront-client test-apicredits test-apicredits-middleware

DIST_DIR ?= $(abspath ../.dist)


# The domains' part of the release set: every domains-scoped wheel but the API-credit
# sample app, the demo API the end-to-end harness drives, which no operator installs.
dist-release: dist-compute dist-compute-delivery dist-vms dist-vms-listings dist-vms-negotiation dist-vms-settlement dist-bare-metal dist-bare-metal-buyer dist-bare-metal-storefront \
	dist-storefront dist-vms-storefront-client dist-bare-metal-storefront-client dist-provisioning-operator-client dist-provisioning-adapters \
	dist-apicredits-domain dist-apicredits-service dist-apicredits-service-client dist-apicredits-storefront dist-apicredits-storefront-client \
	dist-apicredits-middleware dist-apicredits-buyer \
	dist-buyer ## Build every domains-scoped wheel the release set carries

dist: dist-release dist-apicredits-sample-app ## Build every domains-scoped wheel

test: test-storefront test-bare-metal test-compute test-compute-delivery test-vms-domain test-vms-buyer test-vms-storefront-client test-bare-metal-storefront-client test-apicredits test-provisioning-adapter test-provisioning-iac

# ---------------------------------------------------------------------------
# Dist -- leaf wheel-build recipes for domains/-scoped packages, mirroring
# kit/Makefile's existing delegation pattern. Cross-directory prerequisites
# (e.g. kit/ wheels, provisioning/compute's wheel) are NOT expressed here --
# this Makefile has no business knowing about siblings outside domains/;
# they are declared on the root Makefile's `dist-domains` aggregate, which
# builds them before invoking this directory's `dist-release` target; the root
# `dist-apicredits-sample-app` invokes that leaf alone, as it needs no sibling's
# wheel to build. Only prerequisites between two targets both defined in this
# file are expressed here.
# ---------------------------------------------------------------------------

# The compute-family vocabulary every compute domain binds; built first so a
# consumer syncing against .dist finds it beside the domains that depend on it.
dist-compute: ## Build arkhai-compute wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd compute && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-compute produced a platform-specific wheel -- must build inside Docker" && exit 1)

# The compute family's delivery library: the delivery order behind domain ports.
dist-compute-delivery: ## Build arkhai-compute-delivery wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd compute/delivery && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_compute_delivery-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-compute-delivery produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-vms: dist-compute ## Build arkhai-vms wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/domain && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms produced a platform-specific wheel -- must build inside Docker" && exit 1)

# The VM listing, negotiation, and settlement modules are each one wheel,
# mapped from their own directory. Negotiation and settlement depend on
# listings; the storefront and buyer depend on all three.
dist-vms-listings: ## Build arkhai-vms-listings wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/listings && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms_listings-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms-listings produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-vms-negotiation: dist-vms-listings ## Build arkhai-vms-negotiation wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/negotiation && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms_negotiation-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms-negotiation produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-vms-settlement: dist-vms-listings ## Build arkhai-vms-settlement wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/settlement && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms_settlement-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms-settlement produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-bare-metal: dist-compute ## Build arkhai-bare-metal wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd bare_metal && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_bare_metal-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-bare-metal produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-bare-metal-buyer: dist-bare-metal ## Build the bare-metal buyer contribution wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd bare_metal/buyer && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_bare_metal_buyer-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-bare-metal-buyer produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-bare-metal-storefront: dist-bare-metal ## Build the bare-metal storefront contribution wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd bare_metal/storefront && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_bare_metal_storefront-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-bare-metal-storefront produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-storefront: dist-vms dist-vms-listings dist-vms-negotiation dist-vms-settlement dist-bare-metal-storefront ## Build the combined compute-family storefront wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/storefront && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms_storefront-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms-storefront produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-vms-storefront-client: ## Build arkhai-vms-storefront-client wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/storefront-client && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms_storefront_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms-storefront-client produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-bare-metal-storefront-client: ## Build arkhai-bare-metal-storefront-client wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd bare_metal/storefront-client && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_bare_metal_storefront_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-bare-metal-storefront-client produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-provisioning-operator-client: ## Build arkhai-vms-provisioning-operator-client wheel into .dist/ (needs arkhai-compute-provisioning -- see root Makefile)
	-mkdir -p $(DIST_DIR)
	cd vms/provisioning/client && uv build --wheel --out-dir $(DIST_DIR)

dist-provisioning-adapters: dist-bare-metal ## Build VM and bare-metal provisioning adapter wheels (also needs kit + arkhai-compute-provisioning -- see root Makefile)
	-mkdir -p $(DIST_DIR)
	cd vms/provisioning/adapter && uv build --wheel --out-dir $(DIST_DIR)
	cd bare_metal/provisioning/adapter && uv build --wheel --out-dir $(DIST_DIR)

dist-apicredits-domain: ## Build arkhai-apicredits-domain wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_domain-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-domain produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-service: ## Build arkhai-apicredits-service wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/service && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_service-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-service produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-service-client: ## Build arkhai-apicredits-service-client wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/service-client && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_service_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-service-client produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-storefront: dist-apicredits-domain ## Build arkhai-apicredits-storefront wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/storefront && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_storefront-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-storefront produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-storefront-client: ## Build arkhai-apicredits-storefront-client wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/storefront-client && $(MAKE) build DIST_DIR=$(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_storefront_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-storefront-client produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-middleware: ## Build arkhai-apicredits-middleware wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/middleware/python && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_middleware-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-middleware produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-sample-app: ## Build arkhai-apicredits-sample-app wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/sample-app && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_sample_app-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-sample-app produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-apicredits-buyer: dist-apicredits-domain ## Build arkhai-apicredits-buyer wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd apicredits/buyer && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_apicredits_buyer-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-apicredits-buyer produced a platform-specific wheel -- must build inside Docker" && exit 1)

dist-buyer: dist-vms-listings dist-vms-negotiation dist-vms-settlement ## Build arkhai-vms-buyer (the VM buyer domain of the `market` CLI) wheel into .dist/
	-mkdir -p $(DIST_DIR)
	cd vms/buyer && uv build --wheel --out-dir $(DIST_DIR)
	@ls $(DIST_DIR)/arkhai_vms_buyer-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-vms-buyer produced a platform-specific wheel -- must build inside Docker" && exit 1)

# ---------------------------------------------------------------------------
# Test -- leaf test invocations for domains/-scoped packages. Same
# cross-directory-prerequisite rule as the dist targets above: none of
# these declare a dependency on anything outside domains/.
# ---------------------------------------------------------------------------

test-provisioning-iac: ## Ansible IaC shell-logic/contract tests (uv-managed, see vms/provisioning/iac/Makefile)
	cd vms/provisioning/iac && $(MAKE) test

test-storefront: ## Full storefront reinit + test
	cd vms/storefront && $(MAKE) reinit && $(MAKE) test

# Each subproject resolves the wheel directory from its own relative default:
# `uv sync` records the path it is given in the lockfile, so an absolute one
# would rewrite committed locks with the caller's filesystem layout.
test-bare-metal: test-bare-metal-iac ## Bare-metal domain, storefront, buyer, and provisioning adapter tests
	cd bare_metal && $(MAKE) test
	cd bare_metal/storefront && $(MAKE) test
	cd bare_metal/buyer && $(MAKE) test
	cd bare_metal/provisioning/adapter && $(MAKE) test

test-compute: ## Compute-family vocabulary package tests
	cd compute && $(MAKE) test

test-compute-delivery: ## Compute-family delivery library tests
	cd compute/delivery && $(MAKE) test

test-vms-domain: ## VM market-domain package tests
	cd vms/domain && $(MAKE) test

test-vms-buyer: ## Buyer CLI tests
	cd vms/buyer && $(MAKE) test

test-vms-storefront-client: ## The VM storefront's client: its suite and its type check
	cd vms/storefront-client && $(MAKE) test
	cd vms/storefront-client && $(MAKE) typecheck

test-bare-metal-storefront-client: ## The bare-metal storefront's client: its suite and its type check
	cd bare_metal/storefront-client && $(MAKE) test
	cd bare_metal/storefront-client && $(MAKE) typecheck

test-apicredits: ## Full apicredits domain test suite
	cd apicredits && $(MAKE) test

# Compatibility alias for the cross-language middleware parity suite.
test-apicredits-middleware:
	cd apicredits && $(MAKE) test-middleware


test-provisioning-adapter: ## VM provisioning adapter tests against built wheels
	cd vms/provisioning/adapter && $(MAKE) test

.PHONY: test-bare-metal-iac
test-bare-metal-iac:
	cd bare_metal/provisioning/iac && $(MAKE) test
