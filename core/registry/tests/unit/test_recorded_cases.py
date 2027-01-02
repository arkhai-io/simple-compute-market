"""The reading that names a recorded case whose operation a specification does not declare.

Unit: over the packaged cases files and an altered copy of the packaged specification.
"""

from __future__ import annotations

import copy

from market_authenticated_requests import load_specification

from tests.recorded_cases import cases_files, undeclared_operations

DOCUMENT = load_specification("core_registry").document
CASES = cases_files()


def test_a_case_whose_operation_was_removed_is_named() -> None:
    altered = copy.deepcopy(DOCUMENT)
    del altered["paths"]["/admin/api-keys/issuances/{issuance_id}"]["delete"]

    undeclared = undeclared_operations(altered, CASES["api-key-issuance.v1"]["cases"])

    assert undeclared
    assert all("declares no operation for DELETE /admin/api-keys/issuances/" in each for each in undeclared)
