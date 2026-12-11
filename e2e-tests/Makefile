# PyPI intermittently serves 5xx where internal package names should
# 404 (they resolve from .dist); back off through the flap instead of
# failing after uv's default 3 tries.
# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../.python-version 2>/dev/null),$(error ../.python-version not found))

export UV_HTTP_RETRIES ?= 10

PYTHON      ?= python3

# Default profile if none supplied
ACTIVE_PROFILES ?= local
CONFIG_DIRECTORY ?= $(CURDIR)/config
MODULE ?= contracts

# Path to the monorepo .dist/ wheel directory, relative to e2e-tests/.
# Used by uv when resolving pure-Python internal packages (arkhai-vms-buyer,
# arkhai-kit-policy, arkhai-vms-storefront, and the VM operator client) that are distributed as wheels rather than editable
# source installs.  The Dockerfile passes --find-links /dist on the uv sync
# CLI instead; this variable is for local development only.
DIST_DIR ?= ../.dist

.PHONY: build venv test test-unit test-integration test-e2e test-e2e-vm test-e2e-bare-metal test-e2e-apicredits test-e2e-inference \
	pull-release-images e2e-vm-down e2e-vm-logs e2e-bare-metal-down e2e-bare-metal-logs e2e-apicredits-down e2e-apicredits-logs \
	e2e-inference-down e2e-inference-logs

# -----------------------------------------------------------------------
# Setup
# -----------------------------------------------------------------------

init-venv:
	uv venv --allow-existing

init: init-venv reinit

reinit: init-venv
	python3 ../scripts/uv_project.py reinit

# -----------------------------------------------------------------------
# Build
# -----------------------------------------------------------------------

IMAGE_NAME ?= arkhai
IMAGE_TAG  ?= e2e-tests
GIT_SUFFIX := $(shell git rev-parse --short=9 HEAD)
# Appended to the image's tag; the root Makefile's IMAGE_SUFFIX. A suffixed build
# is tagged per change alone: a commit tag would keep one image per validated commit.
# The targets that run the image use the bare tag, as the pipeline lanes do.
# Exported, since the lanes' Compose files name each release image
# `arkhai:<local>${IMAGE_SUFFIX:-}`.
IMAGE_SUFFIX ?=
export IMAGE_SUFFIX

build: build-images

# The image records the wheelhouse's digest, which a missing declared wheel refuses.
build-images: reinit
	digest=$$(python3 ../scripts/wheelhouse_digest.py) && \
	cd .. && docker build --build-arg WHEELHOUSE_DIGEST=$$digest -t $(IMAGE_NAME):$(IMAGE_TAG)$(IMAGE_SUFFIX) -f e2e-tests/Dockerfile .
	$(if $(IMAGE_SUFFIX),,docker tag $(IMAGE_NAME):$(IMAGE_TAG) $(IMAGE_NAME):$(IMAGE_TAG)-$(GIT_SUFFIX))

test:
	ACTIVE_PROFILES=$(ACTIVE_PROFILES) \
	CONFIG_DIRECTORY=$(CONFIG_DIRECTORY) \
	.venv/bin/pytest $(PYTEST_ARGS)

test-unit: reinit ## Unit tests only; no stack or external services
	.venv/bin/pytest tests/unit $(PYTEST_ARGS)

test-integration: reinit ## Integration tests of the harness's own helpers across a real boundary, such as a loopback server; no stack
	.venv/bin/pytest tests/integration $(PYTEST_ARGS)

# MODULE is a pytest marker expression, so it may be `a or b`.
test-module:
	ACTIVE_PROFILES=$(ACTIVE_PROFILES) \
	CONFIG_DIRECTORY=$(CONFIG_DIRECTORY) \
	.venv/bin/pytest -m "$(MODULE)" $(PYTEST_ARGS)

test-container-module:
	docker run --rm -it \
		--network=market \
		-e ACTIVE_PROFILES=$(ACTIVE_PROFILES) \
		-e CONFIG_DIRECTORY=/app/config \
		-v $(CONFIG_DIRECTORY):/app/config:ro \
		$(IMAGE_NAME):$(IMAGE_TAG) \
		.venv/bin/pytest -m "$(MODULE)" $(PYTEST_ARGS)

# -----------------------------------------------------------------------
# Tests — buyer machine (in-network, realistic two-machine topology)
# -----------------------------------------------------------------------
# Runs the buyer-side e2e from a one-shot container attached to the seller's
# compose network, so discovery resolves the registry-advertised seller URL
# (bob-storefront:8001) and the `market` subprocess reaches it directly — no
# host port-forward or --seller override. Uses `docker run` (not `compose
# run`) so it works under daemonless podman, where the docker-compose
# provider can't reach a daemon.
#
# Prereqs: a lane's stack is up and the test image is built; a lane target
# below does both, and this target alone reruns markers against its stack.
#
# NETWORK defaults to the VM lane project's default network; each lane target
# passes its own.
NETWORK ?= simple-market-service_default
BUYER_MODULE ?= e2e_deal_buyer_cli or e2e_buy
# The VM lane's scenarios. `e2e_alkahest_escrow_codecs` and
# `e2e_alkahest_trusted_oracle` need only the chain and its funded buyer and
# seller wallets, and stay here; `multi_registry` reads VM's two registries;
# `e2e_non_erc20_settlement` settles native-token and ERC1155 escrows against
# the dev chain's own deployments. `e2e_vm_real_provisioning` is in no lane: it
# provisions on a real KVM host an operator provides, which the pipeline never
# has, and runs from the operator's machine through `test-module`;
# `e2e_vm_live_rate_servicing` and `e2e_vm_live_dispute` are in no lane either:
# they need external payments and, for the disputes, mediation targets, refuse
# the lane's own doubles, and a deployment runs them through `test-module`
# against a topology it prepared; so is `e2e_account_login_live`, which needs a
# hosted account service and the hosted web client's evidence, and which no
# lane's `e2e_account_login` selects, a marker expression naming whole markers.
# The six
# `e2e_vm_dispute_*` scenarios each run on a deal of their own, and each removes
# its rules from the lane's doubles when it ends, so they need no order among
# themselves; lane time only moves forward, and a module after the hold-passed
# one starts where that one left it. `e2e_vm_recurring_purchase` ends its
# deal by the buyer's own stop before the deal's delivery deadline;
# `e2e_vm_rate_servicing`'s rows each end a deal of their own, lane time set
# as far as the maximum term's Agreement end, the setup rows on the lane's
# setup-priced option alone, and the non-delivery rows each removing their
# rules from the lane's doubles when they end; `e2e_vm_rate_watchdog` runs the
# shipped `market buy` in the harness's process on a deal of its own; and
# `e2e_vm_rate_dispute`'s thirteen rows each file a case on a rate deal of their
# own, removing any rules they install on the lane's doubles when they end;
# the buyer's end with the payment authority unreachable makes the payments
# double unavailable only while its buyer first ends the deal, the penalty's
# cap rows list the lane's setup-priced option alone, the case over a
# paid-out part sets lane time past its stopped part's release, so a module
# after it starts where it left it, the contested case carrying both
# parties' evidence runs `market buy` in the harness's process, and the two
# revision rows terminate their own lease at the site with event delivery held.
# `e2e_vm_activation_lapse` sets lane time past its deal's activation deadline,
# a few minutes ahead, and releases the lease it leaves; every module after it
# starts from that instant. `e2e_pool_declared_modes` stops at the reservation
# boundary: its reserve is refused before a reservation exists, so it leaves
# none for a later module. `e2e_buyer_rfq` signs in three accounts of its own
# at registry-b and closes the RFQ it posts; it reserves nothing.
E2E_MODULE ?= e2e_vm_payment_deal or e2e_vm_payment_purchase or e2e_vm_recurring_purchase \
              or e2e_vm_activation_lapse \
              or e2e_vm_rate_servicing or e2e_vm_rate_watchdog or e2e_vm_rate_dispute \
              or e2e_deal or e2e_deal_buyer_cli or e2e_buy or multi_registry \
              or e2e_vm_dispute_ruled_end or e2e_vm_dispute_discount or e2e_vm_dispute_lost_filing \
              or e2e_vm_dispute_mediation_unavailable or e2e_vm_dispute_payments_hold \
              or e2e_vm_dispute_hold_passed \
              or e2e_compute_dynamic_listings or e2e_alkahest_escrow_codecs \
              or e2e_alkahest_trusted_oracle \
              or e2e_listing_shapes or e2e_vm_introduction \
              or e2e_non_erc20_settlement or e2e_pool_declared_modes \
              or e2e_account_login or e2e_buyer_rfq
# The API-credit lane's scenarios. The payment deal runs against the lane's
# payments double.
E2E_APICREDITS_MODULE ?= e2e_credits_deal or e2e_credits_payment_deal
# The inference lane's scenario.
E2E_INFERENCE_MODULE ?= e2e_inference_deal
# The bare-metal lane's scenarios. `e2e_bare_metal_deal` is in neither lane: it
# needs a real whole host to SSH into, which the pipeline never has.
# `e2e_bare_metal_rate_dispute`'s six rows each file a case on a whole-host
# rate deal of their own, removing any rules they install on the lane's doubles
# when they end; the buyer's end with the payment authority unreachable makes
# the payments double unavailable only while its buyer first ends the deal, the
# contested case carrying both parties' evidence runs `market bare-metal buy` in
# the harness's process, and the revision row terminates its own lease at the
# site with event delivery held.
E2E_BARE_METAL_MODULE ?= e2e_bare_metal_publication or e2e_bare_metal_introduction \
                         or e2e_bare_metal_unbacked_introduction or e2e_bare_metal_mock_deal \
                         or e2e_bare_metal_payment_deal or e2e_bare_metal_recurring_purchase \
                         or e2e_bare_metal_rate_servicing or e2e_bare_metal_rate_watchdog \
                         or e2e_bare_metal_rate_dispute

# The runner's profiles, from config/: each lane target layers the shared
# payments profile and its own, `docker,payments-lane,<lane>-lane`, so the
# payment scenarios reach the lane's payments and mediation doubles; unset, the
# runner has neither target, as a run against none does. A rerun against a lane's
# stack passes that lane's list. The lane CA, which issues both doubles'
# certificates, is mounted where config-payments-lane.yml's ca_bundle_paths name
# it; nothing else reaches the runner's environment.
RUNNER_PROFILES ?= docker

test-buyer-machine:
	docker run --rm \
		--network=$(NETWORK) \
		-e ACTIVE_PROFILES=$(RUNNER_PROFILES) \
		-e CONFIG_DIRECTORY=/app/config \
		-v $(abspath $(CURDIR)/../tools/lane-double-controls/tls/lane-ca.pem):/run/lane-doubles/lane-ca.pem:ro \
		-v $(CURDIR)/tests:/app/tests:ro \
		-v $(CURDIR)/src:/app/src:ro \
		-v $(CURDIR)/config:/app/config:ro \
		-v $(CURDIR)/conftest.py:/app/conftest.py:ro \
		-v $(CURDIR)/pyproject.toml:/app/pyproject.toml:ro \
		$(IMAGE_NAME):$(IMAGE_TAG) \
		.venv/bin/pytest -m "$(BUYER_MODULE)" $(PYTEST_ARGS)

# -----------------------------------------------------------------------
# Tests — CI (HTML report, no colour, exit-on-first-fail)
# -----------------------------------------------------------------------

test-ci:
	ACTIVE_PROFILES=$(ACTIVE_PROFILES) \
	CONFIG_DIRECTORY=$(CONFIG_DIRECTORY) \
	.venv/bin/pytest \
		--html=pytest-report.html \
		--self-contained-html \
		--no-header \
		-p no:cacheprovider \
		$(PYTEST_ARGS)

# -----------------------------------------------------------------------
# Tests — end-to-end lanes
# -----------------------------------------------------------------------
# Each lane is one market domain's stack, as a compose project of its own, so
# its network and volumes never mix with another lane's: `test-e2e-<lane>`
# takes its stack down, builds the images it runs, brings it up, and runs the
# lane's markers from the test image on its network under the lane's runner
# profiles. `e2e-<lane>-down` and `e2e-<lane>-logs` are the one other place each
# lane's files and project are named; the pipeline collects logs and tears down
# through them.
#
# A lane target names only its Compose files and project, and the run's
# provisioning and release-image modes. Every value the stack reads is in a committed file -- the
# overlays, the registry and site profiles, the secret overlays -- which is what
# lets a lane run without repository secrets; see dev-env/identities/README.md.
#
# The base stacks are assembled by `include`, which resolves each included
# file's relative paths against that file's own directory; the development
# bindings are layered with `-f`, because an including file cannot redefine a
# service it imported. Each project is named explicitly, so a local run and the
# pipeline share one network name whatever the checkout directory is called.

# PROVISIONING_MODE, `mock` unless the run says `real`, is exported to Compose,
# which gives it to the provisioning services as their last profile; anything
# else is refused before a stack is touched.
PROVISIONING_MODE ?= mock
export PROVISIONING_MODE
E2E_REQUIRE_PROVISIONING_MODE = $(if $(filter mock real,$(PROVISIONING_MODE)),,$(error PROVISIONING_MODE must be mock or real, not '$(PROVISIONING_MODE)'))

# RELEASE_IMAGES=1 runs a release candidate's images in place of the lane's own
# builds, since images do not rebuild to the same digest. IMAGE_SUFFIX names the
# candidate's images, as `-<rev9>`; pull them first with pull-release-images. A
# lane then builds no release image (the root build-e2e-* targets skip them), and
# scripts/release_images.py, reading the declaration, checks that each release
# image the lane's Compose files run is present before anything is torn down or
# built, and once the stack is up records the manifest digest each runs in
# .snapshot/e2e-release-images-<lane>.json. Unset, a lane builds every image.
RELEASE_IMAGES ?=
E2E_REQUIRE_RELEASE_IMAGES = $(if $(filter-out 1,$(RELEASE_IMAGES)),$(error RELEASE_IMAGES must be 1 or unset, not '$(RELEASE_IMAGES)'))
RELEASE_IMAGES_SCRIPT := python3 scripts/release_images.py
# Each expands to nothing without RELEASE_IMAGES. A suffix and the compose
# arguments begin with `-`, so each is passed as `--option=value`.
# $(1): the compose arguments.
e2e_check_release_images = $(if $(RELEASE_IMAGES),cd .. && $(RELEASE_IMAGES_SCRIPT) check --suffix="$(IMAGE_SUFFIX)" --compose="$(1)")
# $(1): the lane; $(2): the compose arguments.
e2e_record_release_images = $(if $(RELEASE_IMAGES),cd .. && $(RELEASE_IMAGES_SCRIPT) record --lane $(1) --suffix="$(IMAGE_SUFFIX)" --compose="$(2)")

# A release candidate's images for RELEASE_IMAGES=1: each declared release image,
# pulled from DOCKER_REGISTRY by its published name and IMAGE_SUFFIX, and tagged
# with the local name the lanes' Compose files run.
DOCKER_REGISTRY ?=
pull-release-images:
	cd .. && $(RELEASE_IMAGES_SCRIPT) pull --registry="$(DOCKER_REGISTRY)" --suffix="$(IMAGE_SUFFIX)"

# Bring a lane's stack up. On failure, print the state and each container's
# output *here*, in the failing step: `up --wait` reports only which container
# went unhealthy, never why, and leaving it to the pipeline's log collection
# puts the answer in an artifact that has to be downloaded separately.
# $(1): the compose arguments.
define e2e_up
docker compose $(1) up -d --wait \
	|| { \
	  echo "::group::compose ps"; \
	  docker compose $(1) ps -a; \
	  echo "::endgroup::"; \
	  for svc in $$(docker compose $(1) ps -a --services); do \
	    echo "::group::logs $$svc"; \
	    docker compose $(1) logs --no-color --tail=120 "$$svc" || true; \
	    echo "::endgroup::"; \
	  done; \
	  exit 1; \
	}
endef

# The VM, bare-metal and API-credit lanes run the payments lane double
# (compose.payments-double.yml), and their payment storefronts settle against it. Once the stack is up, each storefront
# checks its payments access from its own container -- its configuration, its CA
# mount and its secret overlay's key -- by an authenticated read of the seller's
# own balance at the double, and a failed check fails the lane by name before any
# scenario runs, rather than leaving the payment scenarios to fail one by one. The
# check prints one JSON line naming the step that failed. The seller's account
# comes from the double's fixtures. $(1): the compose arguments; $(2): the
# storefront service; $(3): its command.
PAYMENTS_LANE_ENV := python3 -I $(abspath $(CURDIR)/../tools/payments-lane-double/scripts/lane_env.py)
define e2e_check_payments
docker compose $(1) exec -T $(2) \
	$(3) check-payments --account "$$($(PAYMENTS_LANE_ENV) seller-account)" \
	|| { echo "::error::$(2) cannot use the lane's payments double; its check-payments line above names the step" >&2; exit 1; }
endef

# The stacks run one after another, never side by side on one host: each names
# its chain container `anvil` and publishes fixed host ports (8545 in every
# stack; 8080 and 8081 in the VM and bare-metal stacks). The order is a recipe
# of recursive calls, not a list of prerequisites, because `make -j` runs a
# target's prerequisites concurrently and GNU Make 4.3 has no `.WAIT`. The
# pipeline runs each lane as a job of its own instead.
test-e2e:
	$(MAKE) test-e2e-vm
	$(MAKE) e2e-vm-down
	$(MAKE) test-e2e-bare-metal
	$(MAKE) e2e-bare-metal-down
	$(MAKE) test-e2e-apicredits
	$(MAKE) e2e-apicredits-down
	$(MAKE) test-e2e-inference

# VM lane: Bob's and Alice's storefronts and provisioning authorities, the two
# VM registries, the payments double, and the dev chain. Bob settles payments
# against the double; Alice does not.
E2E_VMS_PROJECT := simple-market-service
E2E_VMS_COMPOSE := -p $(E2E_VMS_PROJECT) -f compose.vms.yml -f compose.vms-local.yml \
	-f compose.payments-double.yml -f compose.vms-lane.yml

test-e2e-vm:
	@$(E2E_REQUIRE_PROVISIONING_MODE)
	@$(E2E_REQUIRE_RELEASE_IMAGES)
	$(call e2e_check_release_images,$(E2E_VMS_COMPOSE))
	cd .. && docker compose $(E2E_VMS_COMPOSE) down -v --remove-orphans
	cd .. && $(MAKE) build-e2e-vm RELEASE_IMAGES=$(RELEASE_IMAGES)
	cd .. && $(call e2e_up,$(E2E_VMS_COMPOSE))
	$(call e2e_record_release_images,vm,$(E2E_VMS_COMPOSE))
	cd .. && $(call e2e_check_payments,$(E2E_VMS_COMPOSE),bob-storefront,market-storefront)
	$(MAKE) test-buyer-machine NETWORK=$(E2E_VMS_PROJECT)_default BUYER_MODULE="$(E2E_MODULE)" \
		RUNNER_PROFILES=docker,payments-lane,vms-lane

e2e-vm-down:
	cd .. && docker compose $(E2E_VMS_COMPOSE) down -v --remove-orphans

e2e-vm-logs:
	@cd .. && docker compose $(E2E_VMS_COMPOSE) logs --no-color

# Bare-metal lane: one site, the bare-metal storefront, its registry, the
# payments double, and the dev chain; the storefront runs its development
# configuration (domains/bare_metal/storefront/storefront.dev.toml and its
# secrets overlay); see compose.bare-metal-local.yml.
E2E_BARE_METAL_PROJECT := simple-market-bare-metal
E2E_BARE_METAL_COMPOSE := -p $(E2E_BARE_METAL_PROJECT) \
	-f compose.bare-metal.yml -f compose.dev.yml \
	-f compose.payments-double.yml -f compose.bare-metal-local.yml

test-e2e-bare-metal:
	@$(E2E_REQUIRE_PROVISIONING_MODE)
	@$(E2E_REQUIRE_RELEASE_IMAGES)
	$(call e2e_check_release_images,$(E2E_BARE_METAL_COMPOSE))
	cd .. && docker compose $(E2E_BARE_METAL_COMPOSE) down -v --remove-orphans
	cd .. && $(MAKE) build-e2e-bare-metal RELEASE_IMAGES=$(RELEASE_IMAGES)
	cd .. && $(call e2e_up,$(E2E_BARE_METAL_COMPOSE))
	$(call e2e_record_release_images,bare-metal,$(E2E_BARE_METAL_COMPOSE))
	cd .. && $(call e2e_check_payments,$(E2E_BARE_METAL_COMPOSE),bare-metal-storefront,bare-metal-storefront)
	$(MAKE) test-buyer-machine NETWORK=$(E2E_BARE_METAL_PROJECT)_default BUYER_MODULE="$(E2E_BARE_METAL_MODULE)" \
		RUNNER_PROFILES=docker,payments-lane,bare-metal-lane

e2e-bare-metal-down:
	cd .. && docker compose $(E2E_BARE_METAL_COMPOSE) down -v --remove-orphans

e2e-bare-metal-logs:
	@cd .. && docker compose $(E2E_BARE_METAL_COMPOSE) logs --no-color

# API-credit lane: the credits registry, service, storefront, and sample app,
# the lane's own compute-schema registry, the payments double, and the dev
# chain; see compose.apicredits-lane.yml.
E2E_APICREDITS_PROJECT := simple-market-apicredits
E2E_APICREDITS_COMPOSE := -p $(E2E_APICREDITS_PROJECT) -f compose.apicredits.yml \
	-f compose.apicredits-local.yml -f compose.payments-double.yml -f compose.apicredits-lane.yml

test-e2e-apicredits:
	@$(E2E_REQUIRE_PROVISIONING_MODE)
	@$(E2E_REQUIRE_RELEASE_IMAGES)
	$(call e2e_check_release_images,$(E2E_APICREDITS_COMPOSE))
	cd .. && docker compose $(E2E_APICREDITS_COMPOSE) down -v --remove-orphans
	cd .. && $(MAKE) build-e2e-apicredits RELEASE_IMAGES=$(RELEASE_IMAGES)
	cd .. && $(call e2e_up,$(E2E_APICREDITS_COMPOSE))
	$(call e2e_record_release_images,apicredits,$(E2E_APICREDITS_COMPOSE))
	cd .. && $(call e2e_check_payments,$(E2E_APICREDITS_COMPOSE),credits-storefront,apicredits-storefront)
	$(MAKE) test-buyer-machine NETWORK=$(E2E_APICREDITS_PROJECT)_default BUYER_MODULE="$(E2E_APICREDITS_MODULE)" \
		RUNNER_PROFILES=docker,payments-lane,apicredits-lane

e2e-apicredits-down:
	cd .. && docker compose $(E2E_APICREDITS_COMPOSE) down -v --remove-orphans

e2e-apicredits-logs:
	@cd .. && docker compose $(E2E_APICREDITS_COMPOSE) logs --no-color

# Inference lane: the inference registry, service, gateway, model stub, and
# storefront, the lane's own compute and API-credit registries, the lane doubles,
# and the dev chain; see compose.inference-lane.yml. Inference settles through
# Alkahest alone, so no scenario pays through the payments double; the lane runs
# both doubles so its registries recommend the dispute authority every lane does.
E2E_INFERENCE_PROJECT := simple-market-inference
E2E_INFERENCE_COMPOSE := -p $(E2E_INFERENCE_PROJECT) -f compose.inference.yml \
	-f compose.inference-local.yml -f compose.payments-double.yml -f compose.inference-lane.yml

test-e2e-inference:
	@$(E2E_REQUIRE_RELEASE_IMAGES)
	$(call e2e_check_release_images,$(E2E_INFERENCE_COMPOSE))
	cd .. && docker compose $(E2E_INFERENCE_COMPOSE) down -v --remove-orphans
	cd .. && $(MAKE) build-e2e-inference RELEASE_IMAGES=$(RELEASE_IMAGES)
	cd .. && $(call e2e_up,$(E2E_INFERENCE_COMPOSE))
	$(call e2e_record_release_images,inference,$(E2E_INFERENCE_COMPOSE))
	$(MAKE) test-buyer-machine NETWORK=$(E2E_INFERENCE_PROJECT)_default BUYER_MODULE="$(E2E_INFERENCE_MODULE)" \
		RUNNER_PROFILES=docker,payments-lane,inference-lane

e2e-inference-down:
	cd .. && docker compose $(E2E_INFERENCE_COMPOSE) down -v --remove-orphans

e2e-inference-logs:
	@cd .. && docker compose $(E2E_INFERENCE_COMPOSE) logs --no-color
