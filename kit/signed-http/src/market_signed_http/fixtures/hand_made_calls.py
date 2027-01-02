"""What a package holds of a request made by hand, which a service's client should make.

For the test of a package that reaches a service only through its generated client.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

#: What signs a request. A package that reaches a service through its client names neither:
#: the client's ``signed_client`` does.
_SIGNS = frozenset({"sign_market_request", "SigningTransport"})


def hand_made_calls(package: ModuleType, document: Mapping[str, Any]) -> list[str]:
    """Each place in ``package``'s modules that names a path of ``document``, a service's
    specification, in a string, or names what signs a request, as ``file:line: what``.

    A path with parameters is named by a string holding what comes before the first of them.
    """

    assert package.__file__ is not None
    root = Path(package.__file__).parent
    paths = sorted({path.partition("{")[0].rstrip("/") for path in document["paths"]} - {""}, key=len, reverse=True)
    return [
        f"{source.relative_to(root)}:{line}: {name}"
        for source in sorted(root.rglob("*.py"))
        for line, name in _named(ast.parse(source.read_text(encoding="utf-8")), paths)
    ]


def _named(module: ast.Module, paths: list[str]) -> Iterator[tuple[int, str]]:
    for node in ast.walk(module):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            path = next((path for path in paths if path in node.value), None)
            if path is not None:
                yield node.lineno, path
        elif isinstance(node, ast.Name) and node.id in _SIGNS:
            yield node.lineno, node.id
        elif isinstance(node, ast.Attribute) and node.attr in _SIGNS:
            yield node.lineno, node.attr
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in _SIGNS:
                    yield node.lineno, alias.name
