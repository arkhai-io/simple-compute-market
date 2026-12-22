# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../../.python-version 2>/dev/null),$(error ../../.python-version not found))
export UV_BUILD_CONSTRAINT := $(or $(wildcard $(abspath ../../build-constraints.txt)),$(error ../../build-constraints.txt not found))
# Every wheel's member times are .source-date-epoch's, whatever the environment sets.
export SOURCE_DATE_EPOCH := $(or $(shell cat ../../.source-date-epoch 2>/dev/null),$(error ../../.source-date-epoch not found))

# On its own the component builds into its own dist/; nothing in this repository
# installs it, so no root target builds it into the wheelhouse.
DIST_DIR ?= dist

.PHONY: build test test-unit typecheck

build: ## Build the component's wheel, its vectors inside it, into DIST_DIR, dist/ by default
	uv build --wheel --out-dir $(DIST_DIR)

test: typecheck test-unit ## Type-check the package, then run its unit tests and its external-process integration tests

test-unit: ## Run the unit tests, the vectors and the structure test among them, and the git helper's and built wheel's external-process integration tests
	uv run pytest tests -q

typecheck: ## Type-check the package
	uv run mypy src --strict
