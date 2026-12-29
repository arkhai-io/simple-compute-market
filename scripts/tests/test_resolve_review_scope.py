from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RESOLVER = REPO_ROOT / "scripts" / "resolve-review-scope.py"
_SPEC = importlib.util.spec_from_file_location("resolve_review_scope", RESOLVER)
assert _SPEC is not None and _SPEC.loader is not None
resolver = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = resolver
_SPEC.loader.exec_module(resolver)


def test_core_parser_diff_selects_distribution_and_role_consumers(
    monkeypatch, capsys
) -> None:
    monkeypatch.setattr(
        resolver,
        "_changed_files",
        lambda root, base_ref: ["core/src/market_core/query_dsl.py"],
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [str(RESOLVER), "--root", str(REPO_ROOT)],
    )

    assert resolver.main() == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["direct_projects"] == ["core"]
    assert payload["validation_projects"] == [
        "core",
        "core/buyer",
        "core/registry-client",
        "domains/apicredits/buyer",
        "domains/vms/buyer",
        "domains/vms/storefront",
        "kit/settlement-runtime",
    ]
    assert payload["dist_targets"] == [
        "dist",
        "dist-arkhai-core-buyer",
        "dist-core",
        "dist-kits",
        "dist-registry-client",
    ]
    assert payload["reasons"] == {
        project: "impact expansion from core"
        for project in payload["validation_projects"]
        if project != "core"
    }


def test_identity_change_expands_to_every_runtime_and_deployment_consumer() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(RESOLVER),
            "--root",
            str(REPO_ROOT),
            "--projects",
            "kit/identity",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(result.stdout)

    assert set(payload["validation_projects"]) >= {
        "kit/identity",
        "kit/settlement-runtime",
        "kit/config",
        "kit/policy",
        "kit/site-client",
        "core/registry-client",
        "core/registry",
        "core/buyer",
        "core/storefront",
        "core/storefront-client",
        "domains/vms/domain",
        "domains/vms/buyer",
        "domains/vms/storefront",
        "domains/vms/provisioning/adapter",
        "domains/apicredits",
        "domains/apicredits/buyer",
        "domains/apicredits/service",
        "domains/apicredits/service-client",
        "domains/apicredits/storefront-client",
        "domains/apicredits/storefront",
        "domains/bare_metal",
        "domains/bare_metal/storefront",
        "domains/bare_metal/provisioning/adapter",
        "provisioning/compute/service",
        "e2e-tests",
    }
    assert "dist-identity" in payload["dist_targets"]
    assert "dist-kits" in payload["dist_targets"]
    assert "dist-storefront-client" in payload["dist_targets"]
    assert "dist-arkhai-core-registry" in payload["dist_targets"]


def test_settlement_deployment_change_selects_full_wheelhouse_scope() -> None:
    selected = resolver._projects_for_files(["helm/charts/storefront/values.yaml"])

    assert selected >= {
        "kit/config",
        "kit/settlement-runtime",
        "kit/alkahest",
        "core/buyer",
        "domains/vms/buyer",
        "domains/vms/storefront",
    }


def test_every_project_and_test_root_the_resolver_names_exists() -> None:
    """A moved project or test directory must move in the manifest too.

    The resolver reports these paths to the review environment, which runs
    each test root; a stale one silently skips that project's tests.
    """
    missing = [
        path
        for project in resolver.PROJECTS.values()
        for path in (project.path, *project.tests)
        if not (REPO_ROOT / path).is_dir()
    ]

    assert missing == []


def test_the_api_credits_service_is_reviewed_across_both_test_tiers() -> None:
    project = resolver.PROJECTS["domains/apicredits/service"]

    assert project.tests == ("domains/apicredits/service/tests",)
