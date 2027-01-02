"""Render the bare-metal stack, its base file alone and as the lane layers it."""

from __future__ import annotations

import pytest
import yaml

from compose_stacks import REPO_ROOT, STACKS, mounts, render_files


@pytest.mark.parametrize("mode", ["mock", "real"])
@pytest.mark.parametrize("development", [False, True])
def test_bare_metal_compose_merges_bindings_and_preserves_mount_paths(
    development: bool, mode: str
) -> None:
    _, lane_files = STACKS["bare-metal"]
    files = lane_files if development else ("compose.bare-metal.yml",)
    model = render_files("bare-metal-render", files, mode)
    services = model["services"]
    expected = {
        "bare-metal-registry", "bare-metal-redis", "bare-metal-provisioning",
        "bare-metal-storefront",
    }
    assert set(services) == expected | (
        {"anvil", "mailpit", "payments-double", "mediation-double", "bare-metal-buyer"}
        if development else set()
    )
    provisioning = services["bare-metal-provisioning"]
    # The base file runs real provisioning; the development overlay appends the
    # site's profile, the lanes' injected time and the run's mode.
    assert provisioning["environment"]["ACTIVE_PROFILES"] == (
        f"docker,bare-metal-site,lane-time,{mode}" if development else "docker"
    )
    site_mounts = mounts(provisioning)
    # Bare metal's stack needs nothing from another domain's tree.
    assert "/opt/domains/vms/provisioning/iac" not in site_mounts
    assert site_mounts["/opt/domains/bare_metal/provisioning/iac"] == str(
        REPO_ROOT / "domains/bare_metal/provisioning/iac"
    )
    definitions = {
        "/run/config/host-definitions.yaml": "dev-env/bare-metal/hosts.yaml",
        "/run/config/resource-pools.yaml": "dev-env/bare-metal/resource-pools.yaml",
        "/app/config/config-bare-metal-site.yml": "dev-env/provisioning/config-bare-metal-site.yml",
    }
    for target, source in definitions.items():
        # Only the deployment's overlay names a definition document or profile.
        assert site_mounts.get(target) == (str(REPO_ROOT / source) if development else None)
    # The site's profile names each document at the path the overlay mounts it.
    site = yaml.safe_load(
        (REPO_ROOT / "dev-env/provisioning/config-bare-metal-site.yml").read_text(encoding="utf-8")
    )
    assert definitions[site["host_definitions_path"]] == "dev-env/bare-metal/hosts.yaml"
    assert definitions[site["pool_definitions_path"]] == "dev-env/bare-metal/resource-pools.yaml"
    # Its database is in the volume the service keeps between runs.
    assert site["database_url"].startswith("sqlite:////app/data/")
    assert "/app/data" in site_mounts
    assert site["storefront_url"] == "http://bare-metal-storefront:8000"
    registry = services["bare-metal-registry"]
    environment = registry["environment"]
    assert environment["DATABASE_URL"] == "sqlite:////app/data/indexer.db"
    assert environment.get("ACTIVE_PROFILES") == (
        "bare-metal-registry,introduction-custody,payments-lane" if development else None
    )
    assert not {key for key in environment if key.startswith("REGISTRY_")}
    registry_mounts = mounts(registry)
    assert registry_mounts["/app/shared-env"] == str(REPO_ROOT / "shared-env")
    assert registry_mounts.get("/run/secrets/arkhai/registry-identity/credential") == (
        str(REPO_ROOT / "dev-env/identities/registry-a.eip191") if development else None
    )
    for service in services.values():
        for volume in service.get("volumes", []):
            if volume["type"] == "volume":
                assert volume["source"] in model["volumes"]
    storefront = services["bare-metal-storefront"]
    # The overlay mounts the signer credential where the development
    # configuration's Identity.credential_file names it.
    storefront_mounts = mounts(storefront)
    assert storefront_mounts.get("/var/run/secrets/arkhai/storefront-identity/credential") == (
        str(REPO_ROOT / "dev-env/identities/bob.eip191") if development else None
    )
    if development:
        assert storefront_mounts["/etc/arkhai/storefront.toml"] == str(
            REPO_ROOT / "domains/bare_metal/storefront/storefront.dev.toml"
        )
        assert storefront_mounts["/etc/arkhai/storefront.secrets.toml"] == str(
            REPO_ROOT / "dev-env/identities/bare-metal.storefront.secrets.toml"
        )
        assert storefront["depends_on"]["anvil"]["condition"] == "service_healthy"
        # The mail sink the development storefront.toml's seller delivery names.
        assert storefront["depends_on"]["mailpit"]["condition"] == "service_healthy"
        # The payments double the development storefront.toml settles against.
        assert storefront["depends_on"]["payments-double"]["condition"] == "service_healthy"
        # The address book the development storefront.toml names.
        assert storefront_mounts["/app/alkahest_anvil_addresses.json"] == str(
            REPO_ROOT / "kit/alkahest/src/market_alkahest/data/alkahest_anvil_addresses.json"
        )
    else:
        assert set(storefront_mounts) == {"/var/lib/arkhai"}
