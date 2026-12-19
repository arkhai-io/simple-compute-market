"""The registry clients' sync and async surfaces keep one contract.

The guard sits with the registry, which owns the contract both clients call.
"""

from __future__ import annotations

import inspect

from registry_client import RegistryClient, SyncRegistryClient


def test_registry_clients_keep_descriptor_method_parity() -> None:
    assert inspect.signature(
        RegistryClient.get_registry_descriptor
    ) == inspect.signature(SyncRegistryClient.get_registry_descriptor)
    assert inspect.signature(
        RegistryClient.get_rfq_filter_spec
    ) == inspect.signature(SyncRegistryClient.get_rfq_filter_spec)
    async_bootstrap = inspect.signature(
        RegistryClient.bootstrap_registry_descriptor
    ).parameters
    sync_bootstrap = inspect.signature(
        SyncRegistryClient.bootstrap_registry_descriptor
    ).parameters
    assert [
        (name, parameter.kind, parameter.default)
        for name, parameter in async_bootstrap.items()
    ] == [
        (name, parameter.kind, parameter.default)
        for name, parameter in sync_bootstrap.items()
    ]
    assert "allow_insecure_http" in async_bootstrap
    assert {"signer", "caller_role"}.isdisjoint(async_bootstrap)


RFQ_METHODS = (
    "create_rfq",
    "get_rfq",
    "search_rfqs",
    "list_own_rfqs",
    "move_rfq_deadline",
    "close_rfq",
    "respond_to_rfq",
    "withdraw_rfq_response",
    "dismiss_rfq_response",
    "select_rfq_response",
    "list_own_rfq_responses",
    "get_rfq_introduction",
    "end_rfq_introduction",
)


def test_registry_clients_keep_rfq_method_parity() -> None:
    for name in RFQ_METHODS:
        assert inspect.signature(getattr(RegistryClient, name)) == inspect.signature(
            getattr(SyncRegistryClient, name)
        ), name


ADMIN_METHODS = (
    "get_admin_status",
    "set_time",
    "pause_loop",
    "resume_loop",
    "run_loop_cycle",
    "preview_loop",
    "delete_introduction",
    "take_down_rfq",
    "get_admin_rfq",
)


def test_registry_clients_keep_admin_method_parity() -> None:
    for name in ADMIN_METHODS:
        assert inspect.signature(getattr(RegistryClient, name)) == inspect.signature(
            getattr(SyncRegistryClient, name)
        ), name


def test_registry_clients_keep_write_access_check_parity() -> None:
    assert inspect.signature(RegistryClient.check_write_access) == inspect.signature(
        SyncRegistryClient.check_write_access
    )
