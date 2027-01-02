# Every uv command in this Makefile uses the repository's declared Python version.
export UV_PYTHON := $(or $(shell cat ../../.python-version 2>/dev/null),$(error ../../.python-version not found))

GIT_SUFFIX := $(shell git rev-parse --short=9 HEAD 2>/dev/null)
# Appended to the image's tag; the root Makefile's IMAGE_SUFFIX. A suffixed build
# is tagged per change alone: a commit tag would keep one image per validated commit.
IMAGE_SUFFIX ?=

# Path to the monorepo .dist/ wheel directory, relative to core/registry/.
# Used by uv when resolving pure-Python internal packages distributed as wheels
# (arkhai-core-registry-client).  The Dockerfile passes --find-links /dist on the
# uv sync CLI instead; this variable is for local development only.
DIST_DIR ?= ../../.dist

# How many processes a parallel suite runs in; 0 runs it in one, for debugging.
TEST_PROCESSES ?= 4

# ==============================================================================
# Installation & Setup
# ==============================================================================

init: init-uv reinit

reinit:
	python3 ../../scripts/uv_project.py reinit

# The repository's minimum uv (scripts/check_uv_version.py): reinit refuses an older one.
init-uv:
	@command -v uv >/dev/null 2>&1 || { echo "uv is not installed. Installing uv..."; curl -LsSf https://astral.sh/uv/0.12.22/install.sh | sh; source $HOME/.local/bin/env; }

build: reinit build-images

# The image records the wheelhouse's digest, which a missing declared wheel refuses.
build-images:
	digest=$$(python3 ../../scripts/wheelhouse_digest.py) && \
	docker build --platform=linux/amd64 --provenance=false --sbom=false --ulimit nofile=65536:65536 -f Dockerfile --build-arg WHEELHOUSE_DIGEST=$$digest -t arkhai:registry$(IMAGE_SUFFIX) ../..
	$(if $(IMAGE_SUFFIX),,docker tag arkhai:registry arkhai:registry-$(GIT_SUFFIX))

deploy:
	docker run --rm -d --network market --name registry --env-file ./.env.docker-compose --env-file ../../shared-env/.env -p 8080:8080 arkhai:registry

smoke:
	curl localhost:8080/health

# ==============================================================================
# Server Targets
# ==============================================================================

# Serve the registry API server
# Usage: make serve [PORT=8080]

ENV_FILE := $(if $(wildcard .env.local),.env.local,$(if $(wildcard .env),.env,))
ENV_ARG := $(if $(ENV_FILE),--env-file $(ENV_FILE),)
# Hoisted into a variable: macOS-shipped GNU Make 3.81 mis-parses
# ``$$`` inside single quotes inside ``$(shell ...)`` and refuses the
# whole Makefile with "unterminated call to function `shell'". Also
# uses POSIX [[:space:]] instead of GNU sed's \s for BSD-sed compat.
ENV_SED_PROG := /^[[:space:]]*\#/d;/^[[:space:]]*$$/d;s/=.*//
ifneq (,$(ENV_FILE))
  include $(ENV_FILE)
  export $(shell sed '$(ENV_SED_PROG)' $(ENV_FILE))
endif

serve:
	@bash -c 'set -e; \
	PORT="$(or $(PORT),8080)"; \
	HOST="$(or $(HOST),0.0.0.0)"; \
	ZT_NETWORK="$(ZEROTIER_NETWORK)"; \
	ENV_ARG="$(ENV_ARG)"; \
	if [ -n "$$ZT_NETWORK" ]; then \
		if ! command -v zerotier-cli >/dev/null 2>&1; then \
			echo "Error: ZeroTier CLI not found. Install with: cd ../infra && make install" >&2; \
			exit 1; \
		fi; \
		NODE_ID=$$(sudo zerotier-cli info | cut -d " " -f3); \
	fi; \
	echo "==============================================================================="; \
	echo "| 🚀 Starting Registry/Indexer server...                                     |"; \
	echo "|                                                                             |"; \
	echo "| 🌐 Server will be available at: http://$$HOST:$$PORT                          |"; \
	if [ -n "$$ENV_ARG" ]; then \
		echo "| ✅ Loading environment from: $(ENV_FILE)                                           |"; \
	else \
		echo "| ⚠️  No .env file found - using environment variables or defaults            |"; \
	fi; \
	echo "|                                                                             |"; \
	if [ -n "$$ZT_NETWORK" ]; then \
		echo "| 🌐 ZeroTier network: $$ZT_NETWORK                                       |"; \
	else \
		echo "| ⚠️  ZEROTIER_NETWORK not set - skipping ZeroTier join                       |"; \
	fi; \
	echo "==============================================================================="; \
	if [ -n "$$ZT_NETWORK" ]; then \
		trap "echo Leaving ZeroTier network $$ZT_NETWORK; sudo zerotier-cli leave $$ZT_NETWORK" INT EXIT; \
		echo Connecting to ZeroTier network $$ZT_NETWORK; \
		echo ZeroTier node ID: $$NODE_ID; \
		sudo zerotier-cli join $$ZT_NETWORK; \
	fi; \
	uv run uvicorn core_registry.main:app --host $$HOST --port $$PORT --reload $$ENV_ARG'

# ==============================================================================
# Database Management
# ==============================================================================

# Adopt a v0.3.0 database and upgrade to the script head; the registry refuses
# to start on a database this has not migrated.
migrate:
	uv run registry-migrate

# Create a new migration
# Usage: make create-migration MESSAGE="description"
create-migration:
	@if [ -z "$(MESSAGE)" ]; then \
		echo "Usage: make create-migration MESSAGE=\"description\""; \
		exit 1; \
	fi
	uv run alembic revision --autogenerate -m "$(MESSAGE)"

# ==============================================================================
# Testing & Code Quality
# ==============================================================================

# Run tests
test: reinit test-unit test-integration

test-unit:
	uv run pytest tests/unit/ -v

test-integration:
	uv run pytest -n $(TEST_PROCESSES) --dist worksteal tests/integration/ -v

# The integration suite's PostgreSQL variants alone, against the server
# ARKHAI_TEST_POSTGRES_URL names; the root Makefile's test-registry-postgres runs it.
test-integration-postgres:
	uv run pytest -n $(TEST_PROCESSES) --dist worksteal tests/integration/ -m postgresql -v

# Run code quality checks
lint:
	uv run ruff check .
	uv run ruff format . --check
	uv run mypy src/

# Format code
format:
	uv run ruff format .
	uv run ruff check --fix .
