"""The bare-metal chart passes its config through and adds only what its release knows.

Each test renders the chart with ``examples/production-values.yaml``, the
Alkahest example, and an overlay, or, under "the payments example", with
``examples/payments-values.yaml``, and reads the rendered ``storefront.json``
back with ``json``.
Standard library only: overlays are written as JSON, which is YAML, and Helm
merges an overlay into the values key by key and replaces lists; a key the
overlay sets to ``None`` is removed, by the chart where Helm's merge keeps it.

Set ``BARE_METAL_STOREFRONT_PYTHON`` to the bare-metal storefront environment's
interpreter to also load a rendered document with the storefront's own
configuration loader and the checks that it could publish under it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import tomllib
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
UMBRELLA = CHART.parents[1]
REPO = CHART.parents[2]
VALUES = CHART / "examples" / "production-values.yaml"
RELEASE = "rt"
FULLNAME = f"{RELEASE}-bare-metal-storefront"
# The development configuration the bare-metal end-to-end lane runs on.
DEV_CONFIGURATION = REPO / "domains" / "bare_metal" / "storefront" / "storefront.dev.toml"


def _render(overlay: dict | None = None, *, values: Path | None = VALUES) -> subprocess.CompletedProcess[str]:
    """Render the chart over ``values`` (its defaults alone when ``None``), then ``overlay``."""
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(overlay or {}, handle)
        handle.flush()
        command = ["helm", "template", RELEASE, str(CHART)]
        if values is not None:
            command += ["--values", str(values)]
        command += ["--values", handle.name]
        return subprocess.run(command, check=False, capture_output=True, text=True)


#: The bare-metal storefront's principal in the umbrella renders: Anvil account
#: 8, a well-known development address, never for a public network.
UMBRELLA_STOREFRONT_PRINCIPAL = {"scheme": "eip191", "identifier": "0x23618e81e3f5cdf7f54c3d65f7fbc0abf5b21e8f"}


def _render_umbrella(overlay: dict | None = None, *, stated: dict | None = None) -> subprocess.CompletedProcess[str]:
    """Render the umbrella as a release of the bare-metal storefront and its
    own provisioning service, over its values.yaml, then ``overlay`` of the
    storefront's values. ``stated`` is configuration the release's own values
    file states, which ``overlay`` may remove.

    The VM storefront is disabled: the release's provisioning service trusts
    and calls back one storefront, so a release running both is refused. The
    provisioning service trusts the storefront's principal, as the smoke-test
    profile requires.
    """
    release = {
        "storefront": {"enabled": False},
        "provisioning": {"storefrontIdentity": {"principals": [UMBRELLA_STOREFRONT_PRINCIPAL]}},
        "bare-metal-storefront": {
            "enabled": True,
            "config": {**(stated or {}), "Identity": {"principal": UMBRELLA_STOREFRONT_PRINCIPAL, **((stated or {}).get("Identity") or {})}},
        },
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json") as base, tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(release, base)
        base.flush()
        json.dump({"bare-metal-storefront": overlay or {}}, handle)
        handle.flush()
        command = [
            "helm", "template", RELEASE, str(UMBRELLA),
            "--values", str(UMBRELLA / "values.yaml"), "--values", base.name, "--values", handle.name,
        ]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _with_config(**changes) -> dict:
    """An overlay changing ``changes`` in the example's ``config``."""
    return {"config": dict(changes)}


def _ok(rendered: subprocess.CompletedProcess[str]) -> str:
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _refused(rendered: subprocess.CompletedProcess[str], *names: str) -> None:
    assert rendered.returncode != 0, "render succeeded"
    for name in names:
        assert name in rendered.stderr, f"{name!r} not named in: {rendered.stderr}"


def _refused_at(rendered: subprocess.CompletedProcess[str], dotted: str) -> None:
    """Refused, naming the value at ``dotted`` as a dotted path or as the JSON
    pointer Helm's schema validator writes, however Helm words the rest."""
    assert rendered.returncode != 0, "render succeeded"
    pointer = "/" + dotted.replace(".", "/")
    assert dotted in rendered.stderr or pointer in rendered.stderr, f"{dotted!r} not named in: {rendered.stderr}"


def _source(manifest: str, path: str) -> str:
    """The rendered document whose ``# Source:`` names ``path``."""
    # Installed alone or as the umbrella's subchart, whose sources it prefixes.
    marker = f"bare-metal-storefront/templates/{path}\n"
    documents = [
        document
        for document in manifest.split("\n---\n")
        if any(line.startswith("# Source: ") and line.endswith(marker.strip()) for line in document.splitlines())
    ]
    if not documents:
        raise AssertionError(f"{path} not rendered")
    return documents[0]


def _block(document: str, key: str) -> str:
    """The text of the block scalar ``key: |`` that ``document``'s data holds."""
    marker = f"  {key}: |\n"
    assert marker in document, f"{key} not rendered"
    lines = []
    for line in document.split(marker, 1)[1].splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


def _config(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "configmap.yaml"), "storefront.json"))


def _lines(document: str) -> set[str]:
    return {line.strip() for line in document.splitlines()}


def _environment(deployment: str) -> list[str]:
    """The names of the storefront container's environment variables."""
    application = _pod_containers(deployment)[1]
    section = application.split("          env:\n", 1)[1].split("          ports:\n", 1)[0]
    return [line.strip().removeprefix("- name: ") for line in section.splitlines() if line.strip().startswith("- name: ")]


def _assert_configuration_files(manifest: str, *, overlay: str | None) -> dict:
    """The public document, the overlay, and their mounts, asserted together.

    ``storefront.json`` renders into the chart's ConfigMap and mounts from it at
    /etc/arkhai/; the overlay mounts from ``overlay``, the existing Secret
    ``secret`` names, at the same directory, or with no Secret named neither its
    volume nor its mount renders. Returns the rendered document.
    """
    config = _config(manifest)
    deployment = _source(manifest, "deployment.yaml")
    lines = _lines(deployment)
    assert {
        "- name: config",
        "mountPath: /etc/arkhai/storefront.json",
        "subPath: storefront.json",
        f'name: "{FULLNAME}-config"',
        "- key: storefront.json",
        "path: storefront.json",
    } <= lines
    assert f"name: {FULLNAME}-config" in _lines(_source(manifest, "configmap.yaml"))
    overlay_lines = {
        "- name: secrets",
        "mountPath: /etc/arkhai/storefront.secrets.toml",
        "subPath: storefront.secrets.toml",
        "path: storefront.secrets.toml",
    }
    if overlay is None:
        assert not overlay_lines & lines
        # The signing credential's is then the only Secret the pod mounts.
        assert [line for line in lines if line.startswith("secretName:")] == [
            'secretName: "bare-metal-storefront-identity"'
        ]
    else:
        assert overlay_lines <= lines
        assert f'secretName: "{overlay}"' in lines
    assert "XDG_CONFIG_HOME" in _environment(deployment)
    assert "value: /etc" in lines
    return config


# --- rendering and mounting ------------------------------------------------


def test_production_values_render_mount_and_derive_together() -> None:
    manifest = _ok(_render())
    config = _assert_configuration_files(manifest, overlay="bare-metal-storefront-runtime")

    # The release knows the port, and the database path under its mount; the
    # example states its own public URL, which renders as stated.
    assert config["port"] == 8000
    assert config["db_path"] == "/var/lib/arkhai/bare-metal-storefront.db"
    assert config["base_url"] == "https://bare-metal.example.com"
    # Everything else is the example's config, unchanged: keys as spelled,
    # numbers as numbers, and an EVM address and a rate as strings.
    assert sorted(config) == [
        "Chains", "Identity", "Settlement", "Wallet", "base_url", "capacity", "db_path",
        "introduction_custody", "port", "pricing", "registry",
    ]
    assert config["introduction_custody"] == {"rekey_interval_seconds": 3600}
    assert config["Settlement"] == {"schema_version": 1, "priority": ["alkahest.v1"], "alkahest": {"enabled": True}}
    assert config["capacity"]["sites"] == {"site-a": "https://site-a.example.com"}
    assert config["Wallet"] == {"address": "0x00000000000000000000000000000000000000aa"}
    assert config["pricing"]["default_max_duration_seconds"] == 86400
    assert config["pricing"]["settlements"][0]["rate"] == "10"
    assert "image: \"registry.example.com/arkhai/arkhai@sha256:" in manifest
    for kind in ("Deployment", "Service", "PersistentVolumeClaim", "ConfigMap"):
        assert f"kind: {kind}" in manifest
    assert "kind: Secret" not in manifest
    assert "path: /health" in manifest
    assert "wait-for-" not in manifest


def _pod_containers(deployment: str) -> tuple[str, str]:
    """The Deployment's rendered init containers and containers, each block whole."""
    init = re.search(r"\n      initContainers:\n(.*?)\n      containers:\n", deployment, re.S)
    assert init, "no initContainers precede the containers"
    main = re.search(r"\n      containers:\n(.*?)\n      volumes:\n", deployment, re.S)
    assert main, "no containers"
    return init.group(1), main.group(1)


def _container_field(container: str, key: str) -> list[str]:
    """The lines of one of a container's fields, its key line and everything under it."""
    lines = container.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"          {key}:"))
    end = next(
        (i for i in range(start + 1, len(lines)) if not lines[i].startswith("           ")),
        len(lines),
    )
    return lines[start:end]


def test_no_release_waits_on_a_dependency_and_the_pod_has_a_startup_probe() -> None:
    """Spec scenario "A storefront chart renders". The storefront starts while
    its registry, chain, or sites are unreachable and reports them degraded, so
    no init container waits on one; its one init container is its own
    migration, from the application's image, with the application's
    environment, configuration mounts and data volume, ahead of the
    application. The startup probe holds the liveness and readiness probes off
    a slow start."""
    for label, rendered in (
        ("example", _render()),
        ("defaults", _render(values=None)),
        ("umbrella release", _render_umbrella()),
    ):
        deployment = _source(_ok(rendered), "deployment.yaml")
        assert "wait-for-" not in deployment, label
        init, main = _pod_containers(deployment)
        assert len(re.findall(r"^        - name: ", init, re.M)) == 1, label
        assert "        - name: migrate" in init, label
        assert _container_field(init, "command") == [
            "          command:",
            "            - bare-metal-storefront-migrate",
        ], label
        assert _container_field(init, "image") == _container_field(main, "image"), label
        assert _container_field(init, "env") == _container_field(main, "env"), label
        mounts = _container_field(init, "volumeMounts")
        assert mounts == _container_field(main, "volumeMounts"), label
        assert "            - name: data" in mounts, label
        assert '              mountPath: "/var/lib/arkhai"' in mounts, label
        assert any("storefront.json" in line for line in mounts), label
        probe = re.search(r"\n( +)startupProbe:\n\1  httpGet:\n\1    path: /health\n\1    port: http\n", main)
        assert probe, f"{label}: no startupProbe on /health"
        assert "initialDelaySeconds" not in deployment, label


def test_the_health_test_pod_is_replaced_on_each_run_and_selected_by_no_workload() -> None:
    """The pod is annotated so each `helm test` deletes the last run's pod
    before creating its own, as every chart's test pod is, and it carries no
    `app.kubernetes.io/name`, which the Deployment's selector requires, so
    selecting the storefront's pods never returns it."""
    manifest = _ok(_render())
    pod = _lines(_source(manifest, "tests/health-test.yaml"))
    deployment = _source(manifest, "deployment.yaml")

    assert {'"helm.sh/hook": test', '"helm.sh/hook-delete-policy": before-hook-creation'} <= pod
    assert {"app.kubernetes.io/component: test", f"app.kubernetes.io/instance: {RELEASE}"} <= pod
    assert not any(line.startswith("app.kubernetes.io/name:") for line in pod)
    selector = deployment.split("    matchLabels:\n", 1)[1].split("  template:\n", 1)[0]
    assert "app.kubernetes.io/name:" in selector


def test_a_release_naming_no_overlay_mounts_none() -> None:
    _assert_configuration_files(_ok(_render({"secret": {"secretName": ""}})), overlay=None)


def test_the_chart_defaults_derive_the_service_url_port_and_database_path() -> None:
    config = _config(_ok(_render(values=None)))

    assert config == {
        "port": 8000,
        "base_url": f"http://{FULLNAME}:8000",
        "db_path": "/var/lib/arkhai/bare-metal-storefront.db",
        "Identity": {"credential_file": CREDENTIAL_FILE},
    }


def test_the_port_the_container_probes_and_service_share_is_rendered() -> None:
    manifest = _ok(_render({"port": 9100}, values=None))
    config = _config(manifest)

    assert config["port"] == 9100
    assert config["base_url"] == f"http://{FULLNAME}:9100"
    assert "containerPort: 9100" in _lines(_source(manifest, "deployment.yaml"))
    assert "port: 9100" in _lines(_source(manifest, "service.yaml"))
    assert f"http://{FULLNAME}:9100/health" in _source(manifest, "tests/health-test.yaml")


def test_stated_values_are_rendered_as_stated() -> None:
    config = _config(_ok(_render(_with_config(db_path="/var/lib/arkhai/seller.db", port=8000))))

    assert config["db_path"] == "/var/lib/arkhai/seller.db"
    assert config["port"] == 8000


def test_the_pod_environment_carries_only_the_configuration_directory() -> None:
    deployment = _source(_ok(_render()), "deployment.yaml")
    lines = _lines(deployment)

    assert _environment(deployment) == ["XDG_CONFIG_HOME"]
    # Kubernetes injects no Service variables, which the loader's override
    # layer would read for a Service named storefront-anything.
    assert "enableServiceLinks: false" in lines
    # The port reaches the storefront through its configuration, not its command.
    application = _pod_containers(deployment)[1]
    command = application.split("          command:\n", 1)[1].split("          env:\n", 1)[0]
    assert [line.strip() for line in command.splitlines()] == ["- bare-metal-storefront", "- serve"]
    assert "BARE_METAL_STOREFRONT" not in deployment


def test_a_missing_credential_secret_fails_closed() -> None:
    _refused(_render({"identity": {"credentialSecret": {"name": ""}}}), "credentialSecret")


CREDENTIAL_FILE = "/var/run/secrets/arkhai/storefront-identity/credential"
_CREDENTIAL_MOUNT = re.compile(
    r'- name: storefront-identity\n\s+mountPath: "/var/run/secrets/arkhai/storefront-identity"\n\s+readOnly: true'
)
_CREDENTIAL_VOLUME = re.compile(
    r'- name: storefront-identity\n\s+secret:\n\s+secretName: "bare-metal-storefront-identity"\n'
    r'\s+items:\n\s+- key: "credential"\n\s+path: "credential"'
)


def test_a_release_from_existing_values_mounts_the_credential_secret_and_names_its_path() -> None:
    """The marketplace-identity scenario "A chart deploys a storefront from its
    existing values": over the production example and the chart's defaults,
    `identity.credentialSecret`'s key is mounted read-only into the migration and
    the storefront, the rendered configuration's `Identity.credential_file` names
    the mounted file, and no rendered manifest carries the retired variable."""
    for rendered in (_render(), _render(values=None)):
        manifest = _ok(rendered)
        deployment = _source(manifest, "deployment.yaml")
        init, main = _pod_containers(deployment)
        assert _CREDENTIAL_MOUNT.search(init) and _CREDENTIAL_MOUNT.search(main)
        assert _CREDENTIAL_VOLUME.search(deployment)
        assert _config(manifest)["Identity"]["credential_file"] == CREDENTIAL_FILE
        assert "ARKHAI_IDENTITY_CREDENTIAL" not in manifest


def test_a_configuration_stating_the_mounted_credential_path_keeps_it_and_another_is_refused_naming_both() -> None:
    """The path is derived from the mount; a stated one is matched in any
    spelling, as the loader matches it."""
    config = _config(_ok(_render(_with_config(Identity={"Credential_File": CREDENTIAL_FILE}))))
    assert config["Identity"]["Credential_File"] == CREDENTIAL_FILE
    assert "credential_file" not in config["Identity"]
    _refused(
        _render(_with_config(Identity={"credential_file": "/etc/arkhai/credential"})),
        '"/etc/arkhai/credential" differs from "/var/run/secrets/arkhai/storefront-identity/credential"',
    )


def test_an_alkahest_address_book_mounts_read_only_when_named() -> None:
    assert "alkahest-address-book" not in _ok(_render())
    manifest = _ok(_render({"alkahestAddressBook": {"configMapName": "alkahest-addresses"}}))
    deployment = _source(manifest, "deployment.yaml")
    mount = deployment.split("- name: alkahest-address-book\n", 1)[1]

    assert "mountPath: \"/etc/arkhai/alkahest\"" in mount.splitlines()[0]
    assert "readOnly: true" in mount.splitlines()[1]
    assert {'name: "alkahest-addresses"', 'path: "alkahest_addresses.json"'} <= _lines(deployment)


# --- the umbrella release ---------------------------------------------------

UMBRELLA_REGISTRY = f"http://{RELEASE}-registry:8080"
UMBRELLA_PROVISIONING = "http://arkhai-node-operator-provisioning:8081"
# The umbrella's development principals (helm/values.yaml): its registry's and its
# provisioning service's, never for a public network.
UMBRELLA_REGISTRY_PRINCIPAL = {"scheme": "eip191", "identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}
UMBRELLA_PROVISIONING_PRINCIPAL = {"scheme": "eip191", "identifier": "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"}


def test_an_umbrella_release_derives_its_registry_and_provisioning_site() -> None:
    manifest = _ok(_render_umbrella())
    config = _assert_configuration_files(manifest, overlay=None)

    assert config["registry"] == {
        "urls": [UMBRELLA_REGISTRY],
        "authorities": {
            UMBRELLA_REGISTRY: {"authority": "registry-a", "principals": [UMBRELLA_REGISTRY_PRINCIPAL]}
        },
    }
    assert config["capacity"] == {"sites": {"default": UMBRELLA_PROVISIONING}}
    peer = config["Identity"]["service_peers"]["provisioning_default"]
    assert peer == {"role": "service", "site_id": "default", "principals": [UMBRELLA_PROVISIONING_PRINCIPAL]}
    assert config["base_url"] == f"http://{FULLNAME}:8000"
    assert config["db_path"] == "/var/lib/arkhai/bare-metal-storefront.db"


def test_an_umbrella_release_keeps_a_registry_and_sites_the_config_states() -> None:
    config = _config(_ok(_render_umbrella({
        "internalRegistryTrust": None,
        "config": {
            "registry": {"urls": ["https://registry.example.com"]},
            "capacity": {"sites": {"site-a": "https://site-a.example.com"}},
        },
    })))

    assert config["registry"] == {"urls": ["https://registry.example.com"]}
    assert config["capacity"] == {"sites": {"site-a": "https://site-a.example.com"}}


def test_an_umbrella_releases_parts_that_disagree_are_refused() -> None:
    other = {"scheme": "eip191", "identifier": "0x" + "ab" * 20}
    cases = {
        "requires internalRegistryTrust": {"internalRegistryTrust": None},
        "differs from the release's registry authority": {
            "internalRegistryTrust": {"authority": "registry-b"}
        },
        "must include the release's registry principal": {
            "internalRegistryTrust": {"principals": [other]}
        },
        "applies only to the release's internal registry": {
            "config": {"registry": {"urls": ["https://registry.example.com"]}}
        },
        "includes the release's provisioning principal": {
            "config": {"Identity": {"service_peers": {"provisioning_default": {"principals": [other]}}}}
        },
    }
    for message, overlay in cases.items():
        _refused(_render_umbrella(overlay), message)


def test_an_umbrella_release_removes_a_configuration_key_at_depth() -> None:
    """A null removes the key it names whatever Helm's merge did, so the document
    renders as if it were never stated and holds no null."""
    administrators = {"operator": {"principals": [UMBRELLA_STOREFRONT_PRINCIPAL]}}
    stated = {
        "capacity": {"poll_interval": 2, "publication_interval_seconds": 60},
        "Identity": {"administrators": administrators},
    }
    assert _config(_ok(_render_umbrella(stated=stated)))["Identity"]["administrators"] == administrators
    manifest = _ok(_render_umbrella(
        _with_config(capacity={"publication_interval_seconds": None}, Identity={"administrators": None}),
        stated=stated,
    ))
    document = _block(_source(manifest, "configmap.yaml"), "storefront.json")
    config = json.loads(document)

    assert config["capacity"]["poll_interval"] == 2
    assert "publication_interval_seconds" not in config["capacity"]
    assert "administrators" not in config["Identity"]
    assert "null" not in document


def test_an_umbrella_release_refuses_removed_internal_registry_trust() -> None:
    _refused(_render_umbrella({"internalRegistryTrust": None}), "requires internalRegistryTrust")


def test_a_chart_installed_alone_has_no_internal_registry_to_trust() -> None:
    trust = {"authority": "registry-a", "principals": [UMBRELLA_REGISTRY_PRINCIPAL]}
    _refused(
        _render({"internalRegistryTrust": trust}, values=None),
        "the release has no internal registry",
    )


# --- release checks --------------------------------------------------------


def test_a_stated_port_must_be_a_number_equal_to_the_charts() -> None:
    _refused(_render(_with_config(port=9000)), "differs from the chart's port")
    _refused(_render(_with_config(Port=9000)), "config.Port", "differs from the chart's port")
    # The values schema types the port, so a string is refused before render.
    _refused_at(_render(_with_config(port="8000")), "config.port")


def test_two_spellings_of_one_key_are_refused_at_any_depth() -> None:
    _refused(_render(_with_config(settlement={"priority": []})), "config", "Settlement", "settlement")
    _refused(
        _render(_with_config(capacity={"POLL_INTERVAL": 2, "poll_interval": 2})),
        "config.capacity", "POLL_INTERVAL", "poll_interval",
    )


# --- values schema ---------------------------------------------------------


def test_a_key_the_storefront_does_not_read_is_refused_naming_it() -> None:
    cases = {
        "root": _with_config(negotiation_timeout=60),
        "typed section": _with_config(capacity={"poll_intervall": 2}),
        "service peer": _with_config(Identity={"service_peers": {"site_a_authority": {"token": "x"}}}),
        "chain": _with_config(Chains={"base_sepolia": {"rpc_url": "https://x.invalid", "private_key": "x"}}),
        "registry write token": _with_config(registry={"auth": {"https://registry.example.com": "t"}}),
        "unregistered mechanism": _with_config(Settlement={"teleport": {}}),
    }
    names = {
        "root": "negotiation_timeout",
        "typed section": "poll_intervall",
        "service peer": "token",
        "chain": "private_key",
        "registry write token": "auth",
        "unregistered mechanism": "teleport",
    }
    for label, overlay in cases.items():
        rendered = _render(overlay)
        assert rendered.returncode != 0, label
        assert names[label] in rendered.stderr, f"{label}: {rendered.stderr}"


def test_a_secret_setting_is_refused_in_any_spelling() -> None:
    _refused(_render(_with_config(Wallet={"private_key": "0xabc"})), "private_key")
    _refused(_render(_with_config(Wallet={"PRIVATE_KEY": "0xabc"})), "PRIVATE_KEY")
    hook = {"enabled": ["hook"], "hook": {"sink": "webhook", "url": "https://hook.invalid"}}
    _refused(_render(_with_config(Delivery=hook)), "url")


def test_an_operators_administrator_credential_is_refused_in_any_spelling() -> None:
    """``[Administrator]`` references an operator's own credential, on the
    operator's machine, which no deployment's configuration states."""
    section = {"credential": {"provider": "secret_file.v1", "locator": "/srv/operator/administrator.key"}}
    for key in ("Administrator", "administrator", "ADMINISTRATOR"):
        _refused(_render(_with_config(**{key: section})), key)


def test_a_typed_setting_is_accepted_in_any_spelling() -> None:
    stated = {"Poll_Interval": 2, "SITES": {"site-a": "https://site-a.example.com"}}
    config = _config(_ok(_render(_with_config(CAPACITY=stated), values=None)))

    assert config["CAPACITY"] == stated


def test_a_duration_outside_the_shared_bounds_is_refused() -> None:
    _refused(_render(_with_config(capacity={"poll_interval": 0})), "poll_interval")
    _refused(_render(_with_config(negotiation_watchdog_interval=-1)), "negotiation_watchdog_interval")


def test_the_retired_values_shape_is_refused_naming_each_key() -> None:
    cases = {
        "siteBindingsSecret": {"siteBindingsSecret": {"name": "sites", "key": "sites.json"}},
        "settlementConfigSecret": {"settlementConfigSecret": {"name": "s", "key": "settlement.json"}},
        "sellerEvmAddress": {"sellerEvmAddress": ""},
        "chains": {"chains": {}},
        "walletKeySecret": {"walletKeySecret": {"name": "", "key": "private-key"}},
        "adminPrincipals": {"adminPrincipals": []},
        "publicUrl": {"publicUrl": "https://x.invalid"},
        "databasePath": {"databasePath": "/var/lib/arkhai/x.db"},
        "sitePlacement": {"sitePlacement": "fill_first"},
        "principal": {"identity": {"principal": {"scheme": "ed25519"}}},
        "service.port": {"service": {"port": 8000}},
    }
    # The schema refuses each as a property its parent does not allow; the
    # assertion names the property and its parent, not the words a Helm release
    # refuses it in.
    for name, overlay in cases.items():
        parent, _, key = name.rpartition(".")
        rendered = _render(overlay)
        assert rendered.returncode != 0, f"{name}: render succeeded"
        named = f"'{key}'" in rendered.stderr or f"property {key} is not allowed" in rendered.stderr
        assert named and ("/" + parent.replace(".", "/") in rendered.stderr if parent else True), rendered.stderr


def test_the_development_configuration_passes_the_schema() -> None:
    """The configuration the end-to-end lane's storefront runs on is one the
    chart accepts as written, with its credential file at the chart's mount."""
    with DEV_CONFIGURATION.open("rb") as handle:
        development = tomllib.load(handle)
    config = _config(_ok(_render({"config": development}, values=None)))

    development["Identity"] = {**development["Identity"], "credential_file": CREDENTIAL_FILE}
    assert {key: value for key, value in config.items() if key != "db_path"} == development


# --- payments access: the CA bundle, the payments key, the check ------------

CA_FILE = "/etc/arkhai/ca/ca-bundle.pem"
# A payments section on a placeholder origin and identity, which name nothing real.
PAYMENTS = {
    "enabled": True,
    "service_url": "https://payments.example.com",
    "service_identity": {"scheme": "ed25519", "identifier": "Q" * 43},
    "fee_bps": 250,
    "livemode": False,
}
SELLER_ACCOUNT = "00000000-0000-4000-8000-0000000000aa"  # a placeholder account


def _yaml_block(document: str, key: str) -> str:
    """The lines nested under the first ``<key>:`` line of ``document``, dedented,
    without the template's comment lines."""
    match = re.search(rf"^( *){re.escape(key)}:$", document, re.MULTILINE)
    assert match, f"{key} not rendered"
    indent = len(match.group(1))
    lines = []
    for line in document[match.end() + 1 :].splitlines():
        if line.lstrip().startswith("#"):
            continue
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines)).strip("\n")


def _items(block: str) -> dict[str, str]:
    """Each ``- name: <name>`` list item of ``block``, by its name."""
    items: dict[str, str] = {}
    for item in re.split(r"^(?=- )", block, flags=re.MULTILINE):
        if item.strip():
            name = re.match(r"- name: \"?([^\"\n]+)\"?", item)
            assert name, item
            items[name.group(1)] = item.strip("\n")
    return items


def _env_names(document: str) -> list[str]:
    """The names of a rendered container's environment variables, in order."""
    return list(_items(_yaml_block(document, "env")))


def _ca_bundle(document: str, config: dict) -> tuple[str, str, str] | None:
    """The CA bundle's source kind, name, and key, asserted together with its
    mount and the `ca_bundle_path` derived into the rendered `config`, all
    present or all absent; the environment carries only the configuration
    directory either way."""
    mounts = _items(_yaml_block(document, "volumeMounts"))
    volumes = _items(_yaml_block(document, "volumes"))
    payments = config.get("Settlement", {}).get("arkhai_payments", {})
    assert _env_names(document) == ["XDG_CONFIG_HOME"]
    if "ca-bundle" not in volumes:
        assert "ca-bundle" not in mounts and "ca_bundle_path" not in payments
        return None
    assert mounts["ca-bundle"] == '- name: ca-bundle\n  mountPath: "/etc/arkhai/ca"\n  readOnly: true'
    assert payments["ca_bundle_path"] == CA_FILE
    source = re.fullmatch(
        r'- name: ca-bundle\n  (configMap|secret):\n    (?:name|secretName): "([^"]+)"\n'
        r'    items:\n      - key: "([^"]+)"\n        path: ca-bundle.pem',
        volumes["ca-bundle"],
    )
    assert source, volumes["ca-bundle"]
    return source.groups()


def test_a_ca_bundle_mounts_from_a_configmap_or_a_secret_and_its_path_is_derived_into_the_configuration() -> None:
    """The deployment-state scenarios "The option names a ConfigMap key" and
    "The option names a Secret key"."""
    payments = _with_config(Settlement={"arkhai_payments": PAYMENTS})
    for kind, stated in (("configMap", "configMapName"), ("secret", "secretName")):
        manifest = _ok(_render({"caBundle": {stated: "deployment-ca", "key": "bundle.pem"}, **payments}))
        assert _ca_bundle(_source(manifest, "deployment.yaml"), _config(manifest)) == (kind, "deployment-ca", "bundle.pem"), kind


def test_no_ca_bundle_is_mounted_or_derived_unless_one_is_named() -> None:
    """The deployment-state scenario "The option is unset"."""
    payments = _with_config(Settlement={"arkhai_payments": PAYMENTS})
    for rendered in (_render(), _render(values=None), _render(payments)):
        manifest = _ok(rendered)
        assert _ca_bundle(_source(manifest, "deployment.yaml"), _config(manifest)) is None


def test_the_pod_environment_holds_only_the_configuration_directory() -> None:
    """The deployment-state scenario "The chart renders a storefront's
    environment", with and without the CA bundle option: the payments key and
    the bundle's path are in mounted files."""
    assert _env_names(_source(_ok(_render()), "deployment.yaml")) == ["XDG_CONFIG_HOME"]
    manifest = _ok(_render(_payments_access()))
    for path in ("deployment.yaml", "tests/payments-check-test.yaml"):
        assert _env_names(_source(manifest, path)) == ["XDG_CONFIG_HOME"], path


def test_a_configuration_stating_the_mounted_path_keeps_it_and_another_is_refused_naming_both() -> None:
    """The deployment-state scenario "The configuration states another bundle
    path"; the key is matched in any spelling, as the loader matches it."""
    bundle = {"caBundle": {"configMapName": "deployment-ca", "key": "bundle.pem"}}
    same = _with_config(Settlement={"arkhai_payments": {**PAYMENTS, "CA_BUNDLE_PATH": CA_FILE}})
    config = _config(_ok(_render({**bundle, **same})))
    assert config["Settlement"]["arkhai_payments"] == {**PAYMENTS, "CA_BUNDLE_PATH": CA_FILE}
    other = _with_config(Settlement={"arkhai_payments": {**PAYMENTS, "ca_bundle_path": "/etc/ssl/other.pem"}})
    _refused(_render({**bundle, **other}), '"/etc/ssl/other.pem" differs from "/etc/arkhai/ca/ca-bundle.pem"')


def test_a_ca_bundle_without_a_payments_section_is_refused() -> None:
    """Only the payments client reads the bundle, so the chart gives it no
    section of its own, whether `config` states none or an empty one."""
    bundle = {"caBundle": {"configMapName": "deployment-ca", "key": "bundle.pem"}}
    for overlay in (bundle, {**bundle, **_with_config(Settlement={"arkhai_payments": {}})}):
        _refused(
            _render(overlay),
            "names caBundle, which only its payments client reads, but its config states no Settlement.arkhai_payments section",
        )


def test_a_ca_bundle_naming_both_sources_or_no_key_is_refused() -> None:
    _refused(
        _render({"caBundle": {"configMapName": "a", "secretName": "b", "key": "ca.pem"}}),
        "caBundle names both configMapName",
    )
    # The chart defaults the key, so an empty one is refused by the values schema.
    _refused_at(_render({"caBundle": {"configMapName": "a", "key": ""}}), "caBundle.key")


def test_no_payments_key_option_or_public_payments_key_is_accepted() -> None:
    """The deployment-state scenario "The public configuration states a payments
    key": the key belongs in the Secret overlay, so the values schema refuses it
    in `config`, and the chart offers no option exposing it as a variable."""
    _refused_at(_render(_with_config(Settlement={"arkhai_payments": {**PAYMENTS, "api_key": "x"}})), "config.Settlement.arkhai_payments.api_key")
    _refused_at(_render({"paymentsKey": {"secretName": "payments-key", "key": "api-key"}}), "paymentsKey")


def test_a_payments_key_named_by_variable_is_refused() -> None:
    """The deployment-state scenario "The public configuration names a payments
    key's variable": the key reaches the storefront only through its Secret
    overlay, and no variable the chart sets holds it."""
    _refused_at(
        _render(_with_config(Settlement={"arkhai_payments": {**PAYMENTS, "api_key_env": "ARKHAI_PAYMENTS_API_KEY"}})),
        "config.Settlement.arkhai_payments.api_key_env",
    )


def test_the_time_source_is_admitted_as_wall_or_injected_and_refused_otherwise() -> None:
    """`[Time] source` is one of the storefront's two sources; the generated
    definition refuses any other, naming the key."""
    for source in ("wall", "injected"):
        _ok(_render(_with_config(Time={"source": source})))
    _refused_at(_render(_with_config(Time={"source": "injectd"})), "config.Time.source")


# A development dispute authority's public binding, on a reserved domain.
DISPUTE_CREDENTIAL = {
    "interface": "arkhai.mediation.v1",
    "origin": "https://dispute.example",
    "account": "acct_example",
    "record_key": "ed25519:example",
}


def test_a_dispute_credential_is_refused_in_public_configuration() -> None:
    """The deployment-state scenario "The public configuration states a dispute
    credential": the whole entry belongs in the Secret overlay, so `config`
    refuses one whether it states its token or names a variable for it."""
    for credential in ({"api_key": "x"}, {"api_key_env": "DISPUTE_API_KEY"}):
        _refused_at(
            _render(_with_config(DisputeCredential=[{**DISPUTE_CREDENTIAL, **credential}])),
            "config.DisputeCredential",
        )


def _payments_access(**changes) -> dict:
    """An overlay of the example selling through payments, with its CA bundle
    and check account, and ``changes`` to its config."""
    return {
        "caBundle": {"configMapName": "payments-ca-bundle", "key": "ca-bundle.pem"},
        "tests": {"paymentsAccount": SELLER_ACCOUNT},
        "config": {"Settlement": {"priority": ["alkahest.v1", "arkhai.payments.v1"], "arkhai_payments": PAYMENTS}, **changes},
    }


def _payments_only() -> dict:
    """The example selling through payments alone: Wallet, Chains, and Alkahest
    removed, with the Alkahest clause that needs them."""
    overlay = _payments_access(Wallet=None, Chains=None, pricing={"settlements": None})
    overlay["config"]["Settlement"] = {"priority": ["arkhai.payments.v1"], "alkahest": None, "arkhai_payments": PAYMENTS}
    return overlay


def test_a_storefront_offering_only_payments_renders_its_payments_access_and_nothing_removed() -> None:
    manifest = _ok(_render(_payments_only()))
    config = _config(manifest)
    deployment = _source(manifest, "deployment.yaml")

    assert "Wallet" not in config and "Chains" not in config
    assert config["Settlement"] == {
        "schema_version": 1,
        "priority": ["arkhai.payments.v1"],
        "arkhai_payments": {**PAYMENTS, "ca_bundle_path": CA_FILE},
    }
    assert "settlements" not in config["pricing"]
    # The CA bundle and its derived path; the key is in the Secret overlay the
    # pod mounts, and no payments variable is set.
    assert _ca_bundle(deployment, config) == ("configMap", "payments-ca-bundle", "ca-bundle.pem")
    assert "secrets" in _items(_yaml_block(deployment, "volumeMounts"))
    assert not re.search(r"rpc_url|chain_id|RPC_URL|CHAIN_ID", deployment + json.dumps(config))
    python = os.environ.get("BARE_METAL_STOREFRONT_PYTHON")
    if not python:
        print("skip: BARE_METAL_STOREFRONT_PYTHON unset; the storefront loader check did not run")
        return
    assert _loaded(config, python)["problems"] == []


def test_the_payments_check_pod_runs_the_command_with_the_deployments_payments_access() -> None:
    """The pod's environment, configuration mounts, and their volumes are the
    Deployment's application container's, less the data volume; it runs the
    CLI with no probes, and carries no workload selector."""
    manifest = _ok(_render(_payments_access()))
    deployment = _source(manifest, "deployment.yaml")
    application = _pod_containers(deployment)[1]
    pod = _source(manifest, "tests/payments-check-test.yaml")
    lines = _lines(pod)

    assert f"name: {FULLNAME}-payments-check" in lines
    assert _yaml_block(pod, "command").splitlines() == [
        "- bare-metal-storefront", "- check-payments", "- --account", f'- "{SELLER_ACCOUNT}"'
    ]
    assert re.search(r"^ +image: (\S+)$", pod, re.MULTILINE).group(1) == re.search(
        r"^ +image: (\S+)$", application, re.MULTILINE
    ).group(1)
    assert _yaml_block(pod, "env") == _yaml_block(application, "env")
    deployment_mounts = _items(_yaml_block(application, "volumeMounts"))
    deployment_volumes = _items(_yaml_block(deployment, "volumes"))
    assert "data" in deployment_mounts and "data" in deployment_volumes
    assert _items(_yaml_block(pod, "volumeMounts")) == {name: item for name, item in deployment_mounts.items() if name != "data"}
    assert _items(_yaml_block(pod, "volumes")) == {name: item for name, item in deployment_volumes.items() if name != "data"}
    # The example's persistence is on: the Deployment mounts its claim, which the
    # pod must not, and the pod has no probe.
    assert "persistentVolumeClaim" in deployment and "persistentVolumeClaim" not in pod
    assert "/var/lib/arkhai" not in pod and "Probe" not in pod
    assert {'"helm.sh/hook": test', "app.kubernetes.io/component: test", "enableServiceLinks: false"} <= lines
    assert not any(line.startswith("app.kubernetes.io/name:") for line in lines)
    # Every payments-deciding piece is present, so the comparison above is not
    # between two empty lists: the CA bundle with its derived path in the
    # configuration both mount, the Secret overlay holding the key, and the
    # signing credential's file; and no payments variable.
    assert _ca_bundle(pod, _config(manifest)) == ("configMap", "payments-ca-bundle", "ca-bundle.pem")
    assert {"config", "secrets", "storefront-identity"} <= set(_items(_yaml_block(pod, "volumes")))


def test_the_payments_check_pod_renders_only_with_payments_and_an_account() -> None:
    def pods(overlay: dict | None, **kwargs) -> int:
        return _ok(_render(overlay, **kwargs)).count("tests/payments-check-test.yaml")

    assert pods(None) == 0 and pods(None, values=None) == 0
    assert pods({"tests": {"paymentsAccount": SELLER_ACCOUNT}}) == 0
    without_account = _payments_access()
    without_account["tests"] = {"paymentsAccount": ""}
    assert pods(without_account) == 0
    assert pods(_payments_access()) == 1


# --- the storefront's own loader -----------------------------------------


_PROBE = """
import json, warnings; warnings.simplefilter('ignore')
from arkhai_bare_metal_storefront.config import load_storefront_settings
from arkhai_bare_metal_storefront.pool_overrides import compile_publication_clauses
from arkhai_bare_metal_storefront.site_clients import parse_site_bindings
from arkhai_bare_metal_storefront.startup_refusal import publication_startup_problems
settings = load_storefront_settings()
problems = publication_startup_problems(settings)
report = {
    "port": settings.port,
    "base_url": settings.base_url,
    "db_path": settings.db_path,
    "principal": settings.identity.principal.model_dump(mode="json") if settings.identity.principal else None,
    "registries": sorted(settings.registry_authorities()) if settings.registry.urls else [],
    "problems": problems,
}
if not problems:
    report["clauses"] = len(compile_publication_clauses(settings.pricing.settlements))
    report["sites"] = [
        [binding.site_id, binding.service_peer]
        for binding in parse_site_bindings(settings.capacity.sites, settings.service_peer_configs())
    ]
print(json.dumps(report))
"""


def _loaded(config: dict, python: str) -> dict:
    """What the storefront's own loader and startup checks make of one rendered
    document, read where the pod reads it."""
    # The probe reads only the rendered document: the loader's override layer
    # would also read any STOREFRONT_ variable this process carries.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("STOREFRONT_")}
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        loaded = subprocess.run(
            [python, "-c", _PROBE],
            env={**environment, "XDG_CONFIG_HOME": home},
            check=True,
            capture_output=True,
            text=True,
        )
    return json.loads(loaded.stdout.strip().splitlines()[-1])


def test_the_rendered_document_loads_with_the_storefront_loader() -> None:
    """The rendered example is one the storefront could publish under. It shows
    publishable, not startable: composing the runtime also needs the credential
    owning the configured principal, the overlay's wallet key, a writable
    database, and chain clients."""
    python = os.environ.get("BARE_METAL_STOREFRONT_PYTHON")
    if not python:
        print("skip: BARE_METAL_STOREFRONT_PYTHON unset; the storefront loader check did not run")
        return
    config = _config(_ok(_render()))
    loaded = _loaded(config, python)

    assert loaded["problems"] == [], loaded["problems"]
    assert loaded["port"] == config["port"]
    assert loaded["base_url"] == config["base_url"]
    assert loaded["db_path"] == config["db_path"]
    assert loaded["principal"] == config["Identity"]["principal"]
    assert loaded["registries"] == config["registry"]["urls"]
    assert loaded["clauses"] == 1
    assert loaded["sites"] == [["site-a", "site_a_authority"]]
    # The chart defaults state none of what publication needs, so the same
    # checks refuse them, naming each.
    refused = _loaded(_config(_ok(_render(values=None))), python)
    assert [problem.split(":")[0] for problem in refused["problems"]] == [
        "no registry to publish to",
        "no settlement mechanism is enabled under [Settlement]",
        "no site to publish from",
    ], refused["problems"]


# --- the payments example ---------------------------------------------------


PAYMENTS_EXAMPLE = CHART / "examples" / "payments-values.yaml"
#: The minimum filing window a representative dispute authority advertises: the
#: fourteen days of the Arkhai mediation contract's default authority description.
AUTHORITY_MINIMUM_WINDOW = 14 * 86400


def test_the_payments_example_offers_on_demand_and_spot_with_a_setup_charge() -> None:
    """The example settles in arkhai.payments.v1 alone, in live mode, declaring
    rate servicing for `charged` and `returned` with a setup charge, under a
    finite default listing horizon, and states two recurring clauses —
    on-demand, and spot with the seller's notice — each pricing a setup amount,
    whose payments clause sets a delivery deadline and a dispute window covering
    it plus a fourteen-day minimum filing window. It sets no time source, so the
    release runs on wall time, and states no secret and nothing of Alkahest."""
    manifest = _ok(_render(values=PAYMENTS_EXAMPLE))
    config = _assert_configuration_files(manifest, overlay="bare-metal-storefront-runtime")

    settlement = config["Settlement"]
    assert settlement["priority"] == ["arkhai.payments.v1"]
    assert sorted(settlement) == ["arkhai_payments", "priority", "rate_servicing", "schema_version"]
    assert settlement["arkhai_payments"]["enabled"] is True
    assert settlement["arkhai_payments"]["livemode"] is True
    assert settlement["rate_servicing"] == {
        "arkhai_payments": {"treatments": ["charged", "returned"], "setup": True}
    }
    assert config["pricing"]["default_max_duration_seconds"] == 86400
    clauses = config["pricing"]["settlements"]
    assert [clause["recurring"].get("payee_notice_seconds") for clause in clauses] == [None, 120]
    for clause in clauses:
        assert clause["mechanism"] == "arkhai.payments.v1"
        assert int(clause["recurring"]["setup_amount"]) > 0, clause
        terms = clause["mechanism_input"]
        assert terms["dispute_window_seconds"] >= (
            terms["delivery_deadline_seconds"] + AUTHORITY_MINIMUM_WINDOW
        ), terms
    assert not any(key.lower() == "time" for key in config), sorted(config)
    assert "Wallet" not in config and "Chains" not in config
    assert "api_key" not in json.dumps(config) and "DisputeCredential" not in json.dumps(config)
    assert "tests/payments-check-test.yaml" in manifest


def test_the_payments_example_passes_the_storefront_startup_check() -> None:
    """`deployment-state`'s "The payments example is rendered": the rendered
    document loads with the storefront's own loader, its startup refusal finds
    nothing, and both clauses compile, which shows it publishable, not that the
    storefront starts on it, since the runtime also needs the credential and the
    overlay's payments key."""
    python = os.environ.get("BARE_METAL_STOREFRONT_PYTHON")
    if not python:
        print("skip: BARE_METAL_STOREFRONT_PYTHON unset; the storefront startup check did not run")
        return
    config = _config(_ok(_render(values=PAYMENTS_EXAMPLE)))
    loaded = _loaded(config, python)

    assert loaded["problems"] == [], loaded["problems"]
    assert loaded["principal"] == config["Identity"]["principal"]
    assert loaded["registries"] == config["registry"]["urls"]
    assert loaded["clauses"] == 2
    assert loaded["sites"] == [["site-a", "site_a_authority"]]


# Publishes the loaded configuration's clauses through the per-clause step the
# bare-metal storefront's settlement composition runs for each listing, wired as
# that composition wires it: its settlement registry and the declaration it
# resolves, the payments kit's rate helpers, the configured default
# premature-stop penalty, against a representative dispute authority advertising
# a fourteen-day minimum filing window, under the configuration's own default
# listing bounds — the horizon a pool with no override of its own publishes
# under — and no pool deadline, so each clause's own deadline publishes; at a
# fixed instant. Prints each option's terms and every refusal.
_PUBLICATION_PROBE = """
import json, warnings; warnings.simplefilter('ignore')
from datetime import datetime, timezone
from market_arkhai_payments.presets import payments_rate_wiring
from market_core.schemas import SettlementOption
from market_deal_lifecycle.configuration import DisputeEntry
from market_settlement_runtime import MechanismReadiness
from market_settlement_runtime.rate_publication import ClausePublication
from market_settlement_runtime.rate_servicing import option_treatments
from arkhai_bare_metal_storefront.config import load_storefront_settings
from arkhai_bare_metal_storefront.pool_overrides import compile_publication_clauses
from arkhai_bare_metal_storefront.settlement_composition import build_bare_metal_settlement_registry
authority = DisputeEntry.model_validate({
    "interface": "arkhai.mediation.v1", "origin": "https://mediation.example.com",
    "account": "00000000-0000-4000-8000-0000000000dd",
    "record_key": "ed25519:" + "R" * 42 + "A", "params": {},
    "advertisement": {"mechanisms": ["arkhai.payments.v1"],
                      "minimum_dispute_window_seconds": MINIMUM_WINDOW,
                      "minimum_case_hold_seconds": None},
})
settings = load_storefront_settings()
registry = build_bare_metal_settlement_registry()
config = registry.resolve(settings.settlement, role="seller")
helpers, _ = payments_rate_wiring(lambda: (authority,))
step = ClausePublication(
    registry=registry, config=config, servicing=config.rate_servicing, helpers=helpers,
    authorities=(authority,), dispute_interfaces=frozenset({"arkhai.mediation.v1"}),
    compute=True, default_penalty_periods=settings.pricing.default_premature_stop_penalty_periods,
    clock=lambda: datetime(2027, 1, 1, tzinfo=timezone.utc),
)
ready = MechanismReadiness(mechanism="arkhai.payments.v1", configured=True, enabled=True, ready=True)
refusals, options = [], []
for clause in compile_publication_clauses(settings.pricing.settlements):
    artifacts = step.publish(
        ready, clause, resources={}, delivery_deadline=lambda: None,
        max_duration_seconds=settings.pricing.default_max_duration_seconds,
        available_until_utc=settings.pricing.default_available_until_utc,
        diagnose=refusals.append,
    )
    for item in artifacts.settlement_options:
        option = SettlementOption.model_validate(item)
        lifecycle = option.lifecycle
        options.append({
            "entitlements": sorted(lifecycle["early_termination"]["entitlements"]),
            "setup_amount": option.settlement.get("setup_amount"),
            "delivery_deadline_seconds": lifecycle.get("delivery_deadline_seconds"),
            "dispute_window_seconds": lifecycle["adjudication"]["dispute_window_seconds"],
            "treatments": sorted(option_treatments(option)),
        })
print(json.dumps({"options": options, "refusals": refusals}))
""".replace("MINIMUM_WINDOW", str(AUTHORITY_MINIMUM_WINDOW))


def _published(config: dict, python: str) -> dict:
    """The options and refusals ``_PUBLICATION_PROBE`` reports for one rendered
    document, read with the storefront's own loader where the pod reads it."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("STOREFRONT_")}
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        loaded = subprocess.run(
            [python, "-c", _PUBLICATION_PROBE],
            env={**environment, "XDG_CONFIG_HOME": home},
            check=False,
            capture_output=True,
            text=True,
        )
    assert loaded.returncode == 0, loaded.stderr[-3000:]
    return json.loads(loaded.stdout.strip().splitlines()[-1])


def test_the_payments_example_publishes_both_recurring_options_with_a_setup_charge() -> None:
    """`deployment-state`'s "The payments example publishes both recurring
    options with a setup charge": an on-demand option, entitling the payer
    alone, and a spot one, entitling the seller too, each carrying the clause's
    setup amount, promising its delivery deadline, covering it plus the
    authority's minimum filing window for disputes, and naming only the
    `charged` and `returned` treatments, with nothing refused."""
    python = os.environ.get("BARE_METAL_STOREFRONT_PYTHON")
    if not python:
        print("skip: BARE_METAL_STOREFRONT_PYTHON unset; the storefront publication check did not run")
        return
    config = _config(_ok(_render(values=PAYMENTS_EXAMPLE)))
    published = _published(config, python)

    assert published["refusals"] == [], published["refusals"]
    clauses = config["pricing"]["settlements"]
    assert published["options"] == [
        {
            "entitlements": entitlements,
            "setup_amount": clause["recurring"]["setup_amount"],
            "delivery_deadline_seconds": clause["mechanism_input"]["delivery_deadline_seconds"],
            "dispute_window_seconds": clause["mechanism_input"]["dispute_window_seconds"],
            "treatments": ["charged", "returned"],
        }
        for entitlements, clause in zip((["payer"], ["payee", "payer"]), clauses, strict=True)
    ], published["options"]
    for option in published["options"]:
        assert option["dispute_window_seconds"] >= option["delivery_deadline_seconds"] + AUTHORITY_MINIMUM_WINDOW


def main() -> int:
    failures = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print(f"ok    {name}")
            except Exception as exc:  # noqa: BLE001 - every error is a failed test
                failures += 1
                print(f"FAIL  {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
