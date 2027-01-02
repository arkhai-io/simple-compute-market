# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../../.python-version 2>/dev/null),$(error ../../.python-version not found))
export UV_BUILD_CONSTRAINT := $(or $(wildcard $(abspath ../../build-constraints.txt)),$(error ../../build-constraints.txt not found))
# Every wheel's member times are .source-date-epoch's, whatever the environment sets.
export SOURCE_DATE_EPOCH := $(or $(shell cat ../../.source-date-epoch 2>/dev/null),$(error ../../.source-date-epoch not found))

DIST_DIR ?= ../../.dist

.PHONY: build init reinit test test-postgres

build: ## Build the wheel into the shared .dist/
	uv build --wheel --out-dir $(DIST_DIR)

init: reinit ## Create or update the environment

reinit: ## Reinstall the local package environment
	python3 ../../scripts/uv_project.py reinit

test: reinit ## Run the unit tests and the conformance suite
	uv run pytest tests/unit tests/integration -q

test-postgres: reinit ## Run the store tests' PostgreSQL variants against ARKHAI_TEST_POSTGRES_URL's server
	uv run pytest tests/integration -m postgresql -q
