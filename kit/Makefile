.PHONY: test test-alkahest test-capability-shape test-capability-pricing test-capability-admissibility test-capacity-publication test-pool-overrides test-config test-contact-exchange test-contact-exchange-storefront test-introduction-custody test-introduction-custody-contracts test-delivery test-delivery-apprise test-identity test-policy test-site test-site-client test-resource-pools-contracts test-resource-pools test-resource-pools-client test-fulfillment test-settlement-runtime test-negotiation-runtime test-storefront dist dist-ci dist-capability-shape dist-capability-pricing dist-capability-admissibility dist-capacity-publication dist-pool-overrides dist-contact-exchange dist-contact-exchange-storefront dist-introduction-custody dist-introduction-custody-contracts dist-delivery dist-delivery-apprise dist-site dist-site-client dist-resource-pools-contracts dist-resource-pools dist-resource-pools-client dist-fulfillment dist-settlement-runtime dist-negotiation-runtime dist-storefront test-arkhai-payments test-schema-migrations dist-schema-migrations test-authenticated-requests dist-authenticated-requests

DIST_DIR ?= ../.dist

KIT_TESTS := test-deal-servicing test-deal-lifecycle-client test-deal-lifecycle-buyer test-arkhai-mediation test-deal-lifecycle test-deal-lifecycle-contracts test-alkahest test-capability-shape test-capability-pricing test-capability-admissibility test-capacity-publication test-pool-overrides test-config test-contact-exchange test-contact-exchange-storefront test-introduction-custody test-introduction-custody-contracts test-delivery test-delivery-apprise test-identity test-policy test-site test-site-client test-resource-pools-contracts test-resource-pools test-resource-pools-client test-fulfillment test-settlement-runtime test-negotiation-runtime test-storefront test-arkhai-payments test-schema-migrations test-authenticated-requests

# How many kits' suites run side by side; 0 runs them one at a time.
TEST_PROCESSES ?= 4

# Each kit's suite is a make of its own, its output printed whole when it ends. `make
# -j` would reach into each kit's Makefile and run its `reinit` beside the tests that
# need it. A failing suite fails the target after the others have run.
test: dist
	@printf '%s\n' $(KIT_TESTS) | xargs -P $(or $(filter-out 0,$(TEST_PROCESSES)),1) -I{} sh -c \
		'output=$$($(MAKE) --no-print-directory {} 2>&1); status=$$?; printf "%s\n" "$$output"; \
		[ $$status -eq 0 ] || echo "FAILED KIT SUITE: {}"; exit $$status'

.PHONY: test-deal-servicing test-deal-lifecycle-client test-deal-lifecycle-buyer dist-deal-lifecycle-buyer

test-deal-servicing:
	cd deal-servicing && $(MAKE) test

test-deal-lifecycle-client:
	cd deal-lifecycle-client && $(MAKE) test

dist-deal-lifecycle-client: dist-deal-lifecycle-contracts
	cd deal-lifecycle-client && $(MAKE) build DIST_DIR=$(abspath $(DIST_DIR))

test-deal-lifecycle-buyer:
	cd deal-lifecycle-buyer && $(MAKE) test

dist-deal-lifecycle-buyer: dist-deal-lifecycle
	cd deal-lifecycle-buyer && $(MAKE) build

.PHONY: test-deal-lifecycle test-deal-lifecycle-contracts dist-deal-lifecycle dist-deal-lifecycle-contracts test-arkhai-mediation dist-arkhai-mediation

dist-deal-servicing: dist-deal-lifecycle
	cd deal-servicing && $(MAKE) build

.PHONY: dist-deal-servicing

test-arkhai-mediation:
	cd arkhai-mediation && $(MAKE) test

dist-arkhai-mediation: dist-deal-lifecycle
	cd arkhai-mediation && $(MAKE) build

test-deal-lifecycle:
	cd deal-lifecycle && $(MAKE) test

dist-deal-lifecycle: dist-deal-lifecycle-contracts
	-mkdir -p $(DIST_DIR)
	cd deal-lifecycle && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_deal_lifecycle-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: lifecycle produced a platform-specific wheel" && exit 1)

test-deal-lifecycle-contracts:
	cd deal-lifecycle-contracts && $(MAKE) test

dist-deal-lifecycle-contracts:
	-mkdir -p $(DIST_DIR)
	cd deal-lifecycle-contracts && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_deal_lifecycle_contracts-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: lifecycle contracts produced a platform-specific wheel" && exit 1)

test-alkahest:
	cd alkahest && $(MAKE) test

test-capacity-publication:
	cd capacity-publication && $(MAKE) test

test-config:
	cd config && $(MAKE) test

test-contact-exchange:
	cd contact-exchange && $(MAKE) test

test-contact-exchange-storefront:
	cd contact-exchange-storefront && $(MAKE) test

test-introduction-custody:
	cd introduction-custody && $(MAKE) test

test-introduction-custody-contracts:
	cd introduction-custody-contracts && $(MAKE) test

test-capability-shape:
	cd capability-shape && $(MAKE) test

test-capability-pricing:
	cd capability-pricing && $(MAKE) test

test-capability-admissibility:
	cd capability-admissibility && $(MAKE) test

test-pool-overrides:
	cd pool-overrides && $(MAKE) test

test-delivery:
	cd delivery && $(MAKE) test

test-delivery-apprise:
	cd delivery-apprise && $(MAKE) test

test-identity:
	cd identity && $(MAKE) test

test-policy:
	cd policy && $(MAKE) test

test-site:
	cd site && $(MAKE) test

test-site-client:
	cd site-client && $(MAKE) test

test-resource-pools-contracts:
	cd resource-pools-contracts && $(MAKE) test

test-resource-pools:
	cd resource-pools && $(MAKE) test

test-resource-pools-client:
	cd resource-pools-client && $(MAKE) test

test-fulfillment:
	cd fulfillment && $(MAKE) test

test-settlement-runtime:
	cd settlement-runtime && $(MAKE) test

test-negotiation-runtime:
	cd negotiation-runtime && $(MAKE) test

test-storefront:
	cd storefront && $(MAKE) test

test-schema-migrations:
	cd schema-migrations && $(MAKE) test

test-authenticated-requests:
	cd authenticated-requests && $(MAKE) test

dist: dist-ci

dist-ci: dist-deal-lifecycle-client dist-deal-lifecycle-buyer dist-deal-servicing dist-arkhai-mediation dist-deal-lifecycle dist-deal-lifecycle-contracts dist-capability-shape dist-capability-pricing dist-capability-admissibility dist-capacity-publication dist-pool-overrides dist-contact-exchange dist-contact-exchange-storefront dist-introduction-custody dist-introduction-custody-contracts dist-delivery dist-delivery-apprise dist-site dist-site-client dist-resource-pools-contracts dist-resource-pools dist-resource-pools-client dist-fulfillment dist-settlement-runtime dist-negotiation-runtime dist-storefront dist-arkhai-payments dist-schema-migrations dist-authenticated-requests

dist-schema-migrations:
	-mkdir -p $(DIST_DIR)
	cd schema-migrations && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_schema_migrations-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-schema-migrations produced a platform-specific wheel" && exit 1)

dist-introduction-custody-contracts:
	-mkdir -p $(DIST_DIR)
	cd introduction-custody-contracts && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_introduction_custody_contracts-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-introduction-custody-contracts produced a platform-specific wheel" && exit 1)

dist-introduction-custody: dist-introduction-custody-contracts
	-mkdir -p $(DIST_DIR)
	cd introduction-custody && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_introduction_custody-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-introduction-custody produced a platform-specific wheel" && exit 1)

dist-authenticated-requests: dist-schema-migrations
	-mkdir -p $(DIST_DIR)
	cd authenticated-requests && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_authenticated_requests-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-authenticated-requests produced a platform-specific wheel" && exit 1)

dist-contact-exchange: dist-settlement-runtime
	-mkdir -p $(DIST_DIR)
	cd contact-exchange && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_contact_exchange-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-contact-exchange produced a platform-specific wheel" && exit 1)

dist-contact-exchange-storefront: dist-contact-exchange dist-introduction-custody
	-mkdir -p $(DIST_DIR)
	cd contact-exchange-storefront && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_contact_exchange_storefront-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-contact-exchange-storefront produced a platform-specific wheel" && exit 1)

dist-capability-shape:
	-mkdir -p $(DIST_DIR)
	cd capability-shape && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_capability_shape-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-capability-shape produced a platform-specific wheel" && exit 1)

dist-capability-pricing: dist-capability-shape
	-mkdir -p $(DIST_DIR)
	cd capability-pricing && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_capability_pricing-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-capability-pricing produced a platform-specific wheel" && exit 1)

dist-capability-admissibility: dist-capability-shape
	-mkdir -p $(DIST_DIR)
	cd capability-admissibility && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_capability_admissibility-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-capability-admissibility produced a platform-specific wheel" && exit 1)

dist-pool-overrides:
	-mkdir -p $(DIST_DIR)
	cd pool-overrides && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_pool_overrides-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-pool-overrides produced a platform-specific wheel" && exit 1)

dist-delivery:
	-mkdir -p $(DIST_DIR)
	cd delivery && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_delivery-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-delivery produced a platform-specific wheel" && exit 1)

dist-delivery-apprise: dist-delivery
	-mkdir -p $(DIST_DIR)
	cd delivery-apprise && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_delivery_apprise-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-delivery-apprise produced a platform-specific wheel" && exit 1)

dist-capacity-publication: dist-site-client
	-mkdir -p $(DIST_DIR)
	cd capacity-publication && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_capacity_publication-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-capacity-publication produced a platform-specific wheel" && exit 1)

dist-site:
	-mkdir -p $(DIST_DIR)
	cd site && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_site-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-site produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-site-client:
	-mkdir -p $(DIST_DIR)
	cd site-client && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_site_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-site-client produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-resource-pools-contracts: dist-capability-admissibility
	-mkdir -p $(DIST_DIR)
	cd resource-pools-contracts && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_resource_pools_contracts-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-resource-pools-contracts produced a platform-specific wheel" && exit 1)

dist-resource-pools: dist-resource-pools-contracts
	-mkdir -p $(DIST_DIR)
	cd resource-pools && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_resource_pools-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-resource-pools produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-resource-pools-client: dist-resource-pools-contracts
	-mkdir -p $(DIST_DIR)
	cd resource-pools-client && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_resource_pools_client-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-resource-pools-client produced a platform-specific wheel" && exit 1)

dist-fulfillment: dist-site dist-resource-pools
	-mkdir -p $(DIST_DIR)
	cd fulfillment && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_fulfillment-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-fulfillment produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-settlement-runtime:
	-mkdir -p $(DIST_DIR)
	cd settlement-runtime && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_settlement_runtime-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-settlement-runtime produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-negotiation-runtime:
	-mkdir -p $(DIST_DIR)
	cd negotiation-runtime && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_negotiation_runtime-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-negotiation-runtime produced a platform-specific wheel — must build inside Docker" && exit 1)

dist-storefront:
	-mkdir -p $(DIST_DIR)
	cd storefront && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_storefront-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-storefront produced a platform-specific wheel — must build inside Docker" && exit 1)


test-arkhai-payments:
	cd arkhai-payments && $(MAKE) test

dist-arkhai-payments:
	-mkdir -p $(DIST_DIR)
	cd arkhai-payments && $(MAKE) build
	@ls $(DIST_DIR)/arkhai_kit_arkhai_payments-*-none-any.whl > /dev/null 2>&1 || \
		(echo "ERROR: arkhai-kit-arkhai-payments produced a platform-specific wheel" && exit 1)
