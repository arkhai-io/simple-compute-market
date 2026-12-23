export UV_PYTHON := $(or $(shell cat ../../../.python-version 2>/dev/null),$(error ../../../.python-version not found))

.PHONY: test
test:
	uv run pytest tests -q --ignore=tests/real

# Fetches both pinned frp archives from their release, so it needs the network.
.PHONY: test-real-archives
test-real-archives:
	uv run pytest tests/real -q -rs -s

.PHONY: native-ansible-gate
native-ansible-gate:
	bash scripts/native_ansible_gate.sh
