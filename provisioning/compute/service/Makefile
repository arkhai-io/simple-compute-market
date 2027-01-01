# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../../../.python-version 2>/dev/null),$(error ../../../.python-version not found))

.PHONY: help install reinit serve worker migrate first-use-lease-end test test-unit test-integration clean build build-image deploy

.DEFAULT_GOAL := help

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

DIST_DIR ?= ../../../.dist
# How many processes a parallel suite runs in; 0 runs it in one, for debugging.
TEST_PROCESSES ?= 4
# The image records the wheelhouse's digest, which a missing declared wheel
# refuses. It is also the runtime stage's cache key: Podman does not reliably
# invalidate a runtime-stage COPY when only the builder stage changes.
WHEELHOUSE_DIGEST_COMMAND = python3 ../../../scripts/wheelhouse_digest.py
IAC_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../domains/vms/provisioning/iac)
BARE_METAL_IAC_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../domains/bare_metal/provisioning/iac)

install: reinit ## Install service and development dependencies

reinit: ## Refresh local internal packages and adapters
	python3 ../../../scripts/uv_project.py reinit

serve: ## Start the compute provisioning API and in-process workers
	PROVISIONING_VM_PLAYBOOK_PATH="$(IAC_DIR)/ansible/playbooks/single-tenant/vm-operations.yaml" \
	PROVISIONING_BARE_METAL_PLAYBOOK_PATH="$(BARE_METAL_IAC_DIR)/ansible/playbooks/node-access.yaml" \
	PROVISIONING_MANAGEMENT_VARS_PATH="$(IAC_DIR)/ansible/inventory/management-vars.yaml" \
	uv run --find-links $(DIST_DIR) compute-provisioning-api

worker: ## Start the background-only worker role
	uv run --find-links $(DIST_DIR) compute-provisioning-worker

migrate: ## Apply ordered service-owned database migrations
	uv run --find-links $(DIST_DIR) compute-provisioning-migrate

first-use-lease-end: reinit ## Exercise signed lease-end events and replay with temporary state
	uv run --find-links $(DIST_DIR) python examples/lease_end_first_use.py

test: reinit test-unit test-integration ## Run destination service tests

test-unit: ## Run unit tests
	ACTIVE_PROFILES=mock uv run --find-links $(DIST_DIR) pytest tests/unit -q

test-integration: ## Run integration tests
	ACTIVE_PROFILES=mock uv run --find-links $(DIST_DIR) pytest -n $(TEST_PROCESSES) --dist worksteal tests/integration -q

clean: ## Remove generated files
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .coverage htmlcov

IMAGE_NAME ?= arkhai
IMAGE_TAG ?= compute-provisioning
GIT_SUFFIX := $(shell git rev-parse --short=9 HEAD 2>/dev/null)
# Appended to the image's tag; the root Makefile's IMAGE_SUFFIX. A suffixed build
# is tagged per change alone: a commit tag would keep one image per validated commit.
IMAGE_SUFFIX ?=
APPUSER_UID ?= 1000
APPUSER_GID ?= 1000

build: build-image ## Build the compute provisioning image

build-image: ## Build the wheel-only destination image
	digest=$$($(WHEELHOUSE_DIGEST_COMMAND)) && \
	docker build --platform=linux/amd64 --provenance=false --sbom=false \
		--ulimit nofile=65536 \
		--build-arg APPUSER_UID=$(APPUSER_UID) \
		--build-arg APPUSER_GID=$(APPUSER_GID) \
		--build-arg WHEELHOUSE_DIGEST=$$digest \
		-t $(IMAGE_NAME):$(IMAGE_TAG)$(IMAGE_SUFFIX) \
		-f Dockerfile ../../..
	$(if $(IMAGE_SUFFIX),,docker tag $(IMAGE_NAME):$(IMAGE_TAG) $(IMAGE_NAME):$(IMAGE_TAG)-$(GIT_SUFFIX))

deploy: ## Run the destination image with mock provisioning
	docker run -d --rm --name compute-provisioning \
		-e ACTIVE_PROFILES=docker,mock \
		--network market -p 8081:8081 \
		$(IMAGE_NAME):$(IMAGE_TAG)
