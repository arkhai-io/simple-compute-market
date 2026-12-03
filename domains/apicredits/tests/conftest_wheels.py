from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[3]
APICREDITS = REPO / "domains" / "apicredits"


@pytest.fixture(scope="module")
def wheels(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    output = tmp_path_factory.mktemp("apicredits-wheels")
    projects = {
        "api": (REPO / "domains" / "api", "arkhai_api-*.whl"),
        "api_contracts": (REPO / "domains" / "api" / "contracts", "arkhai_api_contracts-*.whl"),
        "api_client": (REPO / "domains" / "api" / "client", "arkhai_api_client-*.whl"),
        "api_authority": (REPO / "domains" / "api" / "authority", "arkhai_api_authority-*.whl"),
        "api_selling": (REPO / "domains" / "api" / "selling", "arkhai_api_selling-*.whl"),
        "api_selling_alkahest": (
            REPO / "domains" / "api" / "selling-alkahest",
            "arkhai_api_selling_alkahest-*.whl",
        ),
        "api_selling_arkhai_payments": (
            REPO / "domains" / "api" / "selling-arkhai-payments",
            "arkhai_api_selling_arkhai_payments-*.whl",
        ),
        "domain": (
            APICREDITS,
            "arkhai_apicredits_domain-*.whl",
        ),
        "buyer": (
            APICREDITS / "buyer",
            "arkhai_apicredits_buyer-*.whl",
        ),
        "storefront": (
            APICREDITS / "storefront",
            "arkhai_apicredits_storefront-*.whl",
        ),
        "vms_storefront": (
            REPO / "domains" / "vms" / "storefront",
            "arkhai_vms_storefront-*.whl",
        ),
        "bare_metal_storefront": (
            REPO / "domains" / "bare_metal" / "storefront",
            "arkhai_bare_metal_storefront-*.whl",
        ),
        "service": (
            APICREDITS / "service",
            "arkhai_apicredits_service-*.whl",
        ),
        "core": (REPO / "core", "arkhai_core-*.whl"),
        "core_storefront": (
            REPO / "core" / "storefront",
            "arkhai_core_storefront-*.whl",
        ),
        "core_storefront_client": (
            REPO / "core" / "storefront-client",
            "arkhai_core_storefront_client-*.whl",
        ),
        "core_registry_client": (
            REPO / "core" / "registry-client",
            "arkhai_core_registry_client-*.whl",
        ),
        "policy": (REPO / "kit" / "policy", "arkhai_kit_policy-*.whl"),
        "alkahest": (REPO / "kit" / "alkahest", "arkhai_kit_alkahest-*.whl"),
        "identity": (REPO / "kit" / "identity", "arkhai_kit_identity-*.whl"),
        "capacity_publication": (
            REPO / "kit" / "capacity-publication",
            "arkhai_kit_capacity_publication-*.whl",
        ),
        "storefront_kit": (
            REPO / "kit" / "storefront",
            "arkhai_kit_storefront-*.whl",
        ),
        "config": (REPO / "kit" / "config", "arkhai_kit_config-*.whl"),
        "site": (REPO / "kit" / "site", "arkhai_kit_site-*.whl"),
        "site_client": (REPO / "kit" / "site-client", "arkhai_kit_site_client-*.whl"),
        "settlement_runtime": (
            REPO / "kit" / "settlement-runtime",
            "arkhai_kit_settlement_runtime-*.whl",
        ),
        "deal_lifecycle": (
            REPO / "kit" / "deal-lifecycle",
            "arkhai_kit_deal_lifecycle-*.whl",
        ),
        "deal_lifecycle_contracts": (
            REPO / "kit" / "deal-lifecycle-contracts",
            "arkhai_kit_deal_lifecycle_contracts-*.whl",
        ),
        "arkhai_mediation": (
            REPO / "kit" / "arkhai-mediation",
            "arkhai_kit_arkhai_mediation-*.whl",
        ),
        "arkhai_payments": (
            REPO / "kit" / "arkhai-payments",
            "arkhai_kit_arkhai_payments-*.whl",
        ),
        "resource_pools": (
            REPO / "kit" / "resource-pools",
            "arkhai_kit_resource_pools-*.whl",
        ),
        # The pool authority's wire models and declaration hints, which the
        # service, the pool kit, and the site kit import.
        "resource_pools_contracts": (
            REPO / "kit" / "resource-pools-contracts",
            "arkhai_kit_resource_pools_contracts-*.whl",
        ),
        # The pool kit validates listing-shape hints and their inline constraints
        # through the admissibility kit, which depends on the shape kit.
        "capability_shape": (
            REPO / "kit" / "capability-shape",
            "arkhai_kit_capability_shape-*.whl",
        ),
        "capability_admissibility": (
            REPO / "kit" / "capability-admissibility",
            "arkhai_kit_capability_admissibility-*.whl",
        ),
        "negotiation_runtime": (
            REPO / "kit" / "negotiation-runtime",
            "arkhai_kit_negotiation_runtime-*.whl",
        ),
        # The migration engine, whose baselines core storefront, the settlement
        # runtime, and the site kit export.
        "schema_migrations": (
            REPO / "kit" / "schema-migrations",
            "arkhai_kit_schema_migrations-*.whl",
        ),
        # The process time source, which the identity kit and every package
        # stamping or comparing an instant import.
        "injected_time": (
            REPO / "tools" / "injected-time",
            "arkhai_injected_time-*.whl",
        ),
        # The admission core the service authenticates through, and the replay
        # component its store is built on.
        "authenticated_requests": (
            REPO / "kit" / "authenticated-requests",
            "arkhai_kit_authenticated_requests-*.whl",
        ),
        "request_replay": (
            REPO / "tools" / "request-replay",
            "arkhai_request_replay-*.whl",
        ),
        # The event store the site kit records its transitions' events in.
        "eventing": (
            REPO / "tools" / "eventing",
            "arkhai_eventing-*.whl",
        ),
    }
    built: dict[str, Path] = {}
    for name, (project, pattern) in projects.items():
        subprocess.run(
            ["uv", "build", "--wheel", "--out-dir", str(output)],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        )
        matches = sorted(output.glob(pattern))
        assert len(matches) == 1
        built[name] = matches[0]
    # Separately released dependencies stay out of this repository-owned wheel set.
    # Installation tests resolve them from the package index, like runtime installs do.
    return built


def _members(wheel: Path) -> set[str]:
    with zipfile.ZipFile(wheel) as archive:
        return set(archive.namelist())


def _metadata(wheel: Path) -> str:
    with zipfile.ZipFile(wheel) as archive:
        metadata_name = next(
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        )
        return archive.read(metadata_name).decode()




_REQUIRES_DIST = re.compile(r"^Requires-Dist: ([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?([^;]*)$")


def _requirements(wheel: Path) -> dict[str, str]:
    """A wheel's unconditional requirements, as normalized name -> specifier.

    Requirements guarded by an environment or extra marker are excluded: the
    edges these tests care about are the ones every installation receives.
    An unbounded requirement maps to the empty string.
    """
    requirements: dict[str, str] = {}
    for line in _metadata(wheel).splitlines():
        match = _REQUIRES_DIST.match(line)
        if match is None:
            continue
        name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        requirements[name] = match.group(2).strip()
    return requirements
