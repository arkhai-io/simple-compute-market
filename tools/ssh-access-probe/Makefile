# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../../.python-version 2>/dev/null),$(error ../../.python-version not found))
export UV_BUILD_CONSTRAINT := $(or $(wildcard $(abspath ../../build-constraints.txt)),$(error ../../build-constraints.txt not found))
# Every wheel's member times are .source-date-epoch's, whatever the environment sets.
export SOURCE_DATE_EPOCH := $(or $(shell cat ../../.source-date-epoch 2>/dev/null),$(error ../../.source-date-epoch not found))

# The repository's `make dist` passes its wheelhouse; on its own the component
# builds into its own dist/.
DIST_DIR ?= dist

.PHONY: build test test-unit test-integration test-sshd typecheck

build: ## Build the component's wheel into DIST_DIR, dist/ by default
	uv build --wheel --out-dir $(DIST_DIR)

test: typecheck test-unit test-integration ## Type-check the package, then run its unit and integration tests; the sshd tests skip where sshd is absent

test-unit: ## Run the unit tests, the structure test holding the component's boundary among them
	uv run pytest tests/unit -q

test-integration: ## Run the tests over real sockets and, where sshd is installed, a real sshd
	uv run pytest tests/integration tests/sshd -q

test-sshd: ## Run the tests that start a real sshd; fails if any skips or none runs
	SSHD_GATE=1 uv run pytest tests/sshd -q -rs

typecheck: ## Type-check the package
	uv run mypy src --strict
