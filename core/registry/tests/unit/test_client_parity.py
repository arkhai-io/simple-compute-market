"""The calls the registry's client writes by hand take and give the same in both forms.
Those generated from the specification are the generator's own tests'."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

import pytest
from registry_client import RegistryClient, bootstrap_descriptor, bootstrap_descriptor_sync

#: The public methods the client adds to its generated class, but the one that closes it,
#: whose synchronous form is ``with``.
ADDED = {name for name in vars(RegistryClient) if not name.startswith("_")} - {"close"}


def test_each_method_the_client_adds_has_both_forms() -> None:
    synchronous = {name for name in ADDED if name.endswith("_sync")}

    assert "read_descriptor" in ADDED
    assert synchronous == {f"{name}_sync" for name in ADDED - synchronous}


@pytest.mark.parametrize(
    ("asynchronous", "synchronous"),
    [
        (bootstrap_descriptor, bootstrap_descriptor_sync),
        *(
            (getattr(RegistryClient, name.removesuffix("_sync")), getattr(RegistryClient, name))
            for name in sorted(ADDED)
            if name.endswith("_sync")
        ),
    ],
)
def test_a_hand_written_call_has_one_signature(
    asynchronous: Callable[..., Any], synchronous: Callable[..., Any]
) -> None:
    assert inspect.iscoroutinefunction(asynchronous) and not inspect.iscoroutinefunction(synchronous)
    assert inspect.signature(asynchronous) == inspect.signature(synchronous)
