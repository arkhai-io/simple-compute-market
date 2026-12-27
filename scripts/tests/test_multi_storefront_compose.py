"""The development storefronts bind independent provisioning authorities."""

import tomllib
from pathlib import Path

import yaml

from compose_stacks import REPO_ROOT, render


def _site_profile(service: dict) -> dict:
    """The site profile a provisioning service loads: the second of its
    ACTIVE_PROFILES, bound into its CONFIG_DIRECTORY."""
    environment = service["environment"]
    site = environment["ACTIVE_PROFILES"].split(",")[1]
    target = f"{environment['CONFIG_DIRECTORY']}/config-{site}.yml"
    (source,) = [v["source"] for v in service["volumes"] if v["target"] == target]
    return yaml.safe_load(Path(source).read_text(encoding="utf-8"))


def test_storefront_authorities_are_isolated():
    services = render("vm-local")["services"]
    authority_ids = set()
    for seller, authority, port in (
        ("bob", "provisioning", 8001),
        ("alice", "alice-provisioning", 8002),
    ):
        profile = tomllib.loads(
            (REPO_ROOT / f"domains/vms/storefront/storefront.{seller}.toml").read_text()
        )
        service = services[authority]
        site = _site_profile(service)
        principal = profile["Identity"]["principal"]
        assert site["storefront_identity"] == principal
        assert site["storefront_url"] == f"http://{seller}-storefront:{port}"
        # The site's principal, without the path of the file it signs from.
        expected = {key: site["identity"][key] for key in ("scheme", "identifier")}
        authority_ids.add(tuple(expected.values()))
        # The site's responses verify against its service peer alone.
        assert "identity" not in profile["provisioning"]
        peer = profile["Identity"]["service_peers"]["provisioning_default"]
        assert peer["principals"] == [expected]
        assert peer["site_id"] == site["storefront_site_id"]
        assert profile["capacity"]["sites"]["default"] == f"http://{authority}:8081"
        assert profile["provisioning"]["service_url"] == f"http://{authority}:8081"
        assert "use_site_projection_for_listings" not in profile["capacity"]
        assert authority in services[f"{seller}-storefront"]["depends_on"]
        # Database paths are container-local; a shared mount would defeat that.
        assert site["database_url"] == "sqlite:////app/data/provisioning.db"
        assert all(v["target"] != "/app/data" for v in service.get("volumes", []))
    assert len(authority_ids) == 2
