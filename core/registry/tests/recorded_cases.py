"""The recorded cases the registry package carries, one file for each contract version."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from importlib.resources import files
from typing import Any

import httpx
from market_signed_http.operations import Operations, UnknownOperation

CONTRACT_DATA = files("core_registry") / "contract_data"
CASES_SUFFIX = ".cases.json"


def cases_files() -> dict[str, dict[str, Any]]:
    """Every cases file the package carries, by its name without the suffix."""

    return {
        carried.name.removesuffix(CASES_SUFFIX): json.loads(carried.read_text(encoding="utf-8"))
        for carried in sorted(CONTRACT_DATA.iterdir(), key=lambda carried: carried.name)
        if carried.name.endswith(CASES_SUFFIX)
    }


def undeclared_operations(document: Mapping[str, Any], cases: list[dict[str, Any]]) -> list[str]:
    """Each request of ``cases`` that the specification ``document`` declares no operation
    for, naming its case, method and path."""

    operations = Operations(document, "")

    def found() -> Iterator[str]:
        for case in cases:
            for step in case["steps"]:
                request = step["request"]
                try:
                    operations.of(httpx.Request(request["method"], f"http://registry{request['path']}"))
                except UnknownOperation as unknown:
                    yield f"{case['name']}: {unknown}"

    return list(found())
