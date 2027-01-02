# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../../.python-version 2>/dev/null),$(error ../../.python-version not found))
export UV_BUILD_CONSTRAINT := $(or $(wildcard $(abspath ../../build-constraints.txt)),$(error ../../build-constraints.txt not found))
# Every wheel's member times are .source-date-epoch's, whatever the environment sets.
export SOURCE_DATE_EPOCH := $(or $(shell cat ../../.source-date-epoch 2>/dev/null),$(error ../../.source-date-epoch not found))

DIST_DIR ?= ../../.dist

.PHONY: build init reinit test test-unit typecheck

build: ## Build the double's wheel into the repository wheelhouse; its image is built by tools/Makefile (make build-account-lane-double there)
	uv build --wheel --out-dir $(DIST_DIR)

init: reinit ## Create or update the environment

reinit: ## Sync this environment, refreshing the internal wheels its lock installs. Run make dist first.
	python3 ../../scripts/uv_project.py reinit

# The lane CA and the double's certificate are the controls project's, whose own
# make test holds them to their generator.
test: reinit typecheck test-unit ## Run every gate: the type check, then the unit and application integration suite

test-unit: ## Run the unit and application integration suite
	uv run --find-links $(DIST_DIR) pytest tests -q

typecheck: ## Type-check the package
	uv run --find-links $(DIST_DIR) mypy src --strict
