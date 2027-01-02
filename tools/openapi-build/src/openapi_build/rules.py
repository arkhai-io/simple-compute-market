"""A repository's own rules: a module its settings name, installed where the tool runs."""

from __future__ import annotations

import importlib
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol

from openapi_build.errors import Refused

_FUNCTIONS = ("problems", "differences")


class Rules(Protocol):
    """What a rules module holds. Each function gives sentences, which are reported as they
    are."""

    def problems(self, document: Mapping[str, Any]) -> Iterable[str]:
        """What is wrong with one specification."""

    def differences(self, old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterable[str]:
        """What differs incompatibly from `old` in `new`."""


class _Module:
    """The rules of one module, which is the repository's code and may fail in any way."""

    def __init__(self, name: str, module: Any) -> None:
        self._name, self._module = name, module

    def _give(self, function: str, *documents: Mapping[str, Any]) -> Sequence[str]:
        try:
            return list(getattr(self._module, function)(*documents))
        except Exception as exc:
            raise Refused(f"the rules module {self._name} failed in {function}: {type(exc).__name__}: {exc}") from exc

    def problems(self, document: Mapping[str, Any]) -> Sequence[str]:
        return self._give("problems", document)

    def differences(self, old: Mapping[str, Any], new: Mapping[str, Any]) -> Sequence[str]:
        return self._give("differences", old, new)


def load(name: str | None) -> Rules | None:
    """The rules module of that name, or none where the settings name none."""

    if name is None:
        return None
    try:
        module = importlib.import_module(name)
    except Exception as exc:
        raise Refused(f"the rules module {name} cannot be imported in the environment this runs in: "
                      f"{type(exc).__name__}: {exc}") from exc
    for function in _FUNCTIONS:
        if not callable(getattr(module, function, None)):
            raise Refused(f"the rules module {name} has no function {function}")
    return _Module(name, module)
