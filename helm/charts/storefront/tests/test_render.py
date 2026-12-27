"""The storefront chart passes an agent's config through and adds only what the release knows.

Each test renders the umbrella chart, because the storefront subchart takes its
registry, provisioning, and identity coordinates from the umbrella's globals,
and reads the rendered ``storefront.json`` back with ``json``. Standard library
only: values are written as JSON, which is YAML.

Agents are keyed by name, and a test states only what it changes in Bob's
default agent from ``values.yaml``, as an operator's overlay does: Helm merges
the overlay into the agent key by key and replaces lists, and the chart removes a
key or an agent the overlay sets to ``None``. The production example's tests
render the storefront chart alone instead, over ``examples/production-values.yaml``,
which states the globals that render reads, and read its own agent; the seller
quickstart's on-demand and spot TOML is held to that example.

Set ``STOREFRONT_PYTHON`` to the storefront environment's interpreter to also
load rendered documents with the storefront's own configuration loader, run its
startup refusal over them, and publish the production example's clauses, and the
quickstart's read beneath it, through its per-clause publication step.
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
REPO = UMBRELLA.parent
RELEASE = "rt"
REGISTRY_URL = f"http://{RELEASE}-registry:8080"
PROVISIONING_URL = "http://arkhai-node-operator-provisioning:8081"
ACTIVE_REGISTRY = {"scheme": "eip191", "identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}
ACTIVE_PROVISIONING = {"scheme": "eip191", "identifier": "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"}
BOB_PRINCIPAL = {"scheme": "eip191", "identifier": "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc"}
# The release `make -C helm deploy-local` installs, by its Makefile's name.
LOCAL_RELEASE = "arkhai-node-operator"
ANVIL_ADDRESS_BOOK = REPO / "kit" / "alkahest" / "src" / "market_alkahest" / "data" / "alkahest_anvil_addresses.json"


def _agent(**changes) -> dict:
    """An overlay of Bob's agent changing its top-level ``changes``."""
    return dict(changes)


def _without(key: str) -> dict:
    """An overlay removing ``key`` from Bob's agent."""
    return {key: None}


def _with_config(**changes) -> dict:
    """An overlay of Bob's agent changing ``changes`` in its ``config``."""
    return {"config": dict(changes)}


def _render(
    *,
    agent: dict | None = None,
    agents: dict | None = None,
    extra: dict | None = None,
    values: dict | None = None,
    files=(),
    release: str = RELEASE,
) -> subprocess.CompletedProcess[str]:
    """Render values.yaml, then each fixture, then the overlay: ``agent``
    overlays Bob's agent, ``agents`` the agents map, ``extra`` the storefront's
    other values, and ``values`` the release's other charts."""
    storefront: dict = {}
    if agent is not None:
        storefront["agents"] = {"bob": agent}
    if agents is not None:
        storefront["agents"] = agents
    if extra:
        storefront.update(extra)
    overlay = {**(values or {}), "storefront": storefront}
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(overlay, handle)
        handle.flush()
        command = ["helm", "template", release, str(UMBRELLA), "--values", str(UMBRELLA / "values.yaml")]
        for fixture in files:
            command += ["--values", str(UMBRELLA / "fixtures" / fixture)]
        if storefront or values:
            command += ["--values", handle.name]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _render_local(*, overlay: bool = True) -> subprocess.CompletedProcess[str]:
    """The release `make -C helm deploy-local` installs: values.yaml with
    local-values.yaml, or without it for the same release's defaults."""
    command = ["helm", "template", LOCAL_RELEASE, str(UMBRELLA), "--values", str(UMBRELLA / "values.yaml")]
    if overlay:
        command += ["--values", str(UMBRELLA / "local-values.yaml")]
    return subprocess.run(command, check=False, capture_output=True, text=True)


def _ok(rendered: subprocess.CompletedProcess[str]) -> str:
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _documents(manifest: str, path: str, chart: str = "storefront") -> list[str]:
    """Every rendered document whose ``# Source:`` names ``path`` in ``chart``."""
    marker = f"# Source: arkhai-node-operator/charts/{chart}/templates/{path}"
    return [document for document in manifest.split("\n---\n") if marker in document]


def _source(manifest: str, path: str, chart: str = "storefront") -> str:
    """The rendered document whose ``# Source:`` names ``path``."""
    documents = _documents(manifest, path, chart)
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


def _configs(manifest: str) -> dict[str, dict]:
    """Each agent's storefront.json, by the name its ConfigMap carries."""
    rendered = {}
    for document in _documents(manifest, "configmap.yaml"):
        name = re.search(r"^  name: (\S+)$", document, re.MULTILINE).group(1)
        rendered[name] = json.loads(_block(document, "storefront.json"))
    return rendered


def _refused(rendered: subprocess.CompletedProcess[str], *names: str) -> None:
    assert rendered.returncode != 0, "render succeeded"
    for name in names:
        assert name in rendered.stderr, f"{name!r} not named in: {rendered.stderr}"


# --- rendering and mounting ------------------------------------------------


def test_default_release_renders_mounts_and_derives_together() -> None:
    manifest = _ok(_render())
    config = _config(manifest)
    deployment = _source(manifest, "deployment.yaml")

    lines = {line.strip() for line in deployment.splitlines()}
    assert {
        "mountPath: /etc/arkhai/storefront.json",
        "subPath: storefront.json",
        "- key: storefront.json",
        "path: storefront.json",
    } <= lines
    assert "storefront.toml" not in manifest
    assert config["port"] == 8001
    assert config["base_url"] == f"http://{RELEASE}-storefront-bob:8001/"
    assert config["db_path"] == "/var/lib/arkhai/agent.db"
    assert config["registry"] == {
        "urls": [REGISTRY_URL],
        "authorities": {REGISTRY_URL: {"authority": "registry-a", "principals": [ACTIVE_REGISTRY]}},
    }
    assert config["provisioning"]["service_url"] == PROVISIONING_URL
    # The release's widened source-confirmation window passes through, and
    # the chart adds the capacity site beside it.
    assert config["capacity"] == {
        "source_confirmation_seconds": 3600,
        "sites": {"default": PROVISIONING_URL},
    }
    assert config["Settlement"] == {"priority": []}
    assert "provisioning" not in config or "identity" not in config["provisioning"]
    assert "alkahest-address-book" not in deployment


# The release renders with each committed fixture that renders at all; the
# invalid-* fixtures exist to be refused, which test-render.sh asserts.
RENDERING_FIXTURES = tuple(
    sorted(path.name for path in (UMBRELLA / "fixtures").glob("*.yaml") if not path.name.startswith("invalid-"))
)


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


def test_no_release_waits_on_a_dependency_and_every_agent_has_a_startup_probe() -> None:
    """Spec scenario "A storefront chart renders". The storefront starts while
    its registry, chain, or site is unreachable and reports them degraded, so no
    init container waits on one; its one init container is its own migration,
    from the application's image, without the ZeroTier entrypoint, with the
    application's environment, configuration mounts and data volume, ahead of
    the application. The startup probe holds the liveness and readiness probes
    off a slow start."""
    manifests = {"defaults": _ok(_render()), "local release": _ok(_render_local())}
    for fixture in RENDERING_FIXTURES:
        manifests[fixture] = _ok(_render(files=(fixture,), release=LOCAL_RELEASE))
    manifests["a second agent"] = _ok(_render(agents={"carol": CAROL}))
    for label, manifest in manifests.items():
        deployments = _documents(manifest, "deployment.yaml")
        assert deployments, label
        for deployment in deployments:
            assert "wait-for-" not in deployment, label
            init, main = _pod_containers(deployment)
            assert len(re.findall(r"^        - name: ", init, re.M)) == 1, label
            assert "        - name: migrate" in init, label
            assert _container_field(init, "command") == [
                "          command:",
                "            - market-storefront-migrate",
            ], label
            assert "entrypoint.sh" not in init, label
            assert "tun-device" not in init and "capabilities" not in init, label
            assert _container_field(init, "image") == _container_field(main, "image"), label
            assert _container_field(init, "env") == _container_field(main, "env"), label
            mounts = _container_field(init, "volumeMounts")
            assert set(mounts) <= set(_container_field(main, "volumeMounts")), label
            assert "            - name: arkhai-data" in mounts, label
            assert '              mountPath: "/var/lib/arkhai"' in mounts, label
            assert any("storefront.json" in line for line in mounts), label
            probe = re.search(r"\n( +)startupProbe:\n\1  httpGet:\n\1    path: /health\n\1    port: http\n", main)
            assert probe, f"{label}: no startupProbe on /health"
            assert "initialDelaySeconds" not in deployment, label


def test_the_pod_environment_carries_no_service_links() -> None:
    """Service-link variables named for a Service beginning `storefront` would
    land in the storefront's STOREFRONT_ override layer."""
    deployment = _source(_ok(_render()), "deployment.yaml")

    assert "enableServiceLinks: false" in {line.strip() for line in deployment.splitlines()}


def test_a_section_the_chart_has_never_heard_of_passes_through_intact() -> None:
    section = {"sinks": {"ops": {"kind": "file", "path": "/var/log/x", "retries": 3, "tags": ["a", "b"]}}, "enabled": True}
    config = _config(_ok(_render(agent=_with_config(Futuristic=section))))

    assert config["Futuristic"] == section


def test_numbers_keep_their_types_and_addresses_stay_strings() -> None:
    address = "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc"
    config = _config(
        _ok(
            _render(
                agent=_with_config(
                    retention_seconds=2592000,
                    huge=10000000,
                    ratio=2.5,
                    timeout=10.0,
                    amount="123456789012345678901234567890",
                    Wallet={"address": address},
                )
            )
        )
    )

    for key, value in (("retention_seconds", 2592000), ("huge", 10000000), ("timeout", 10)):
        assert config[key] == value and isinstance(config[key], int), key
    assert config["ratio"] == 2.5
    assert config["amount"] == "123456789012345678901234567890"
    assert config["Wallet"]["address"] == address


def test_stated_values_are_rendered_as_stated() -> None:
    external = "http://registry.example:8080"
    agent = _with_config(
        base_url="https://bob.example/",
        db_path="/var/lib/arkhai/custom.db",
        registry={"urls": [external], "authorities": {external: {"authority": "registry-x", "principals": [ACTIVE_REGISTRY]}}},
        provisioning={"service_url": "http://provisioning.example:8081"},
        capacity={"sites": {"west": "http://provisioning.example:8081"}},
    )
    agent["internalRegistryTrust"] = None
    manifest = _ok(_render(agent=agent))
    config = _config(manifest)

    assert config["base_url"] == "https://bob.example/"
    assert config["db_path"] == "/var/lib/arkhai/custom.db"
    assert config["registry"] == agent["config"]["registry"]
    assert config["provisioning"] == {"service_url": "http://provisioning.example:8081"}
    assert config["capacity"] == {
        "source_confirmation_seconds": 3600,
        "sites": {"west": "http://provisioning.example:8081"},
    }


def test_a_stated_provisioning_mode_renders_beside_the_derived_service_url() -> None:
    """The storefront reads no provisioning mode, and the schema does not
    refuse one: an overlay stating it renders, the mode inert."""
    config = _config(_ok(_render(agent=_with_config(provisioning={"mode": "real"}))))
    assert config["provisioning"]["mode"] == "real"
    assert config["provisioning"]["service_url"]


def test_a_stated_port_equal_to_the_agents_is_accepted() -> None:
    assert _config(_ok(_render(agent=_with_config(port=8001))))["port"] == 8001


def test_a_differently_spelled_section_is_read_for_release_checks() -> None:
    agent = _with_config(
        Identity=None,
        identity={
            "principal": BOB_PRINCIPAL,
            "service_peers": {
                "provisioning_default": {
                    "role": "service",
                    "site_id": "default",
                    "principals": [ACTIVE_PROVISIONING],
                }
            },
        },
    )
    manifest = _ok(_render(agent=agent))

    assert _config(manifest)["identity"]["service_peers"]
    # The same peer without the release's provisioning principal is refused,
    # so the differently spelled section is the one the check read.
    agent["config"]["identity"]["service_peers"]["provisioning_default"]["principals"] = [ACTIVE_REGISTRY]
    _refused(_render(agent=agent), "Identity.service_peers")


# --- release checks --------------------------------------------------------


def test_release_disagreements_are_refused_naming_them() -> None:
    cases = {
        "port": (_with_config(port=9000), "differs from the agent's port"),
        "trust missing": (_without("internalRegistryTrust"), "requires internalRegistryTrust"),
        "trust authority": (
            _agent(internalRegistryTrust={"authority": "registry-z", "principals": [ACTIVE_REGISTRY]}),
            "internalRegistryTrust.authority",
        ),
        "trust principal": (
            _agent(internalRegistryTrust={"authority": "registry-a", "principals": [ACTIVE_PROVISIONING]}),
            "internalRegistryTrust.principals",
        ),
        "trust with urls": (
            _with_config(registry={"urls": ["http://registry.example:8080"]}),
            "internalRegistryTrust applies only to the internal registry",
        ),
        "two trust statements": (
            _with_config(registry={"authorities": {REGISTRY_URL: {"authority": "registry-a", "principals": [ACTIVE_REGISTRY]}}}),
            "state one",
        ),
        "service peer": (
            _with_config(Identity={"service_peers": {"provisioning_default": None}}),
            "Identity.service_peers",
        ),
        "service peer principal": (
            _with_config(
                Identity={"service_peers": {"provisioning_default": {"principals": [ACTIVE_REGISTRY]}}}
            ),
            "includes the release's provisioning principal",
        ),
    }
    for label, (agent, message) in cases.items():
        rendered = _render(agent=agent)
        assert rendered.returncode != 0, label
        assert message in rendered.stderr, f"{label}: {rendered.stderr}"


def test_two_spellings_of_one_key_are_refused_at_any_depth() -> None:
    _refused(_render(agent=_with_config(settlement={"priority": []})), '"Settlement"', '"settlement"')
    _refused(
        _render(agent=_with_config(provisioning={"service_url": "http://a", "SERVICE_URL": "http://b"})),
        "config.provisioning",
        '"SERVICE_URL"',
    )
    domains = [
        {
            "contribution": "vms",
            "Contribution": "vms",
            "offering_mode": "vm",
            "domain_identity": "compute.v1",
            "contract_version": "1.0",
        }
    ]
    _refused(_render(agent=_with_config(storefront_domains=domains)), "config.storefront_domains[0]")


def test_release_owned_keys_are_matched_in_any_spelling() -> None:
    """The loader reads keys case-insensitively; so does every chart check."""
    _refused(_render(agent=_with_config(Port=9000)), "config.Port 9000 differs")
    config = _config(_ok(_render(agent=_with_config(Port=8001, Base_URL="https://bob.example/", DB_Path="/data/x.db"))))
    assert config["Port"] == 8001 and "port" not in config
    assert config["Base_URL"] == "https://bob.example/" and "base_url" not in config
    assert config["DB_Path"] == "/data/x.db" and "db_path" not in config

    external = "http://registry.example:8080"
    agent = _with_config(Registry={"URLS": [external], "authorities": {external: {"authority": "registry-x", "principals": [ACTIVE_REGISTRY]}}})
    agent["internalRegistryTrust"] = None
    manifest = _ok(_render(agent=agent))
    assert _config(manifest)["Registry"]["URLS"] == [external]
    assert "urls" not in _config(manifest)["Registry"]


def test_typed_fields_are_accepted_in_any_spelling() -> None:
    """The values schema accepts what the loader reads; the release checks
    still find principals and peers however their fields are spelled."""
    peer = {
        "Role": "service",
        "SITE_ID": "default",
        "Principals": [{"Scheme": p["scheme"], "Identifier": p["identifier"]} for p in [ACTIVE_PROVISIONING]],
    }
    agent = _with_config(
        Identity={
            "principal": None,
            "Principal": BOB_PRINCIPAL,
            "service_peers": None,
            "Service_Peers": {"provisioning_default": peer},
        },
        Settlement={"priority": None, "Priority": [], "Arkhai_Payments": {"Enabled": False}},
    )
    config = _config(_ok(_render(agent=agent)))

    assert config["Identity"]["Principal"] == BOB_PRINCIPAL
    assert "principal" not in config["Identity"] and "service_peers" not in config["Identity"]
    assert config["Settlement"] == {"Priority": [], "Arkhai_Payments": {"Enabled": False}}

    wrong = {**peer, "Principals": [{"Scheme": "eip191", "Identifier": ACTIVE_REGISTRY["identifier"]}]}
    agent["config"]["Identity"]["Service_Peers"] = {"provisioning_default": wrong}
    _refused(_render(agent=agent), "Identity.service_peers")


def test_retired_and_secret_keys_are_refused_in_any_spelling() -> None:
    for key in ("Seller", "RegistryUrl", "STOREFRONTDOMAINS", "Chain"):
        _refused(_render(agent=_with_config(**{key: {}})), key)
    _refused(_render(agent=_with_config(Wallet={"Private_Key": "0xabc"})), "Private_Key")
    _refused(_render(agent=_with_config(registry={"AUTH": {"http://x": "t"}})), "AUTH")


def test_an_operators_administrator_credential_is_refused_in_any_spelling() -> None:
    """``[Administrator]`` references an operator's own credential, on the
    operator's machine, which no deployment's configuration states."""
    section = {"credential": {"provider": "secret_file.v1", "locator": "/srv/operator/administrator.key"}}
    for key in ("Administrator", "administrator", "ADMINISTRATOR"):
        _refused(_render(agent=_with_config(**{key: section})), key)


def test_retired_inventory_settings_are_refused_in_any_spelling() -> None:
    """Inventory is declared at provisioning; the storefront has no CSV
    seeding, escrow templates, or local-table listing switch."""
    for key in ("Resources_CSV_Path", "RESOURCES_CSV_INLINE", "Escrow_Templates"):
        _refused(_render(agent=_with_config(**{key: {}})), key)
    flag = "Use_Site_Projection_For_Listings"
    _refused(_render(agent=_with_config(Capacity={flag: False})), flag)
    _ok(_render(agent=_with_config(capacity={"sites": {}})))


def test_the_renamed_servicing_interval_is_refused_in_any_spelling() -> None:
    """The storefront refuses to start on its old servicing-interval key; the
    schema refuses it first, and its replacement passes through."""
    for key in ("claims_sweep_interval", "Claims_Sweep_Interval"):
        _refused(_render(agent=_with_config(**{key: 30})), key)
    config = _config(_ok(_render(agent=_with_config(settlement_servicing_interval_seconds=30))))
    assert config["settlement_servicing_interval_seconds"] == 30


def test_the_renamed_seller_checkpoint_is_refused_in_any_spelling() -> None:
    """The storefront refuses to start on the checkpoint's old key; the schema
    refuses it first, and its replacement passes through."""
    for key in ("seller_model_path", "Seller_Model_Path"):
        _refused(_render(agent=_with_config(negotiation={key: "/models/seller.pt"})), key)
    rl = {"seller_model_path": "/models/seller.pt"}
    config = _config(_ok(_render(agent=_with_config(negotiation={"rl": rl}))))
    assert config["negotiation"]["rl"] == rl


def test_the_removed_registry_switch_is_refused_in_any_spelling() -> None:
    """The storefront refuses to start on the switch it no longer honours,
    whatever its value; the schema refuses it first."""
    for key, value in (("enable_registry_discovery", False), ("ENABLE_REGISTRY_DISCOVERY", True)):
        _refused(_render(agent=_with_config(**{key: value})), key)


def test_the_removed_provisioning_trust_set_is_refused_in_any_spelling() -> None:
    """Each site's responses verify against its own service peer, which the
    chart checks; the storefront refuses to start on the trust set it no longer
    reads, and the schema refuses it first."""
    principals = {"principals": [ACTIVE_PROVISIONING]}
    for provisioning in ({"identity": principals}, {"IDENTITY": principals}):
        _refused(_render(agent=_with_config(provisioning=provisioning)), next(iter(provisioning)))


def test_a_stated_port_must_be_a_number_equal_to_the_agents() -> None:
    _refused(_render(agent=_with_config(port="8001")), "must be a number")
    _refused(_render(agent=_with_config(port=8001.5)), "differs from the agent's port")


# --- values schema ---------------------------------------------------------


def test_retired_values_are_refused_naming_the_key() -> None:
    cases = {
        "seller": _with_config(seller={"agentId": "bob"}),
        "storefrontDomains": _with_config(storefrontDomains=[]),
        "registryAuthority": _with_config(registryAuthority={}),
        "registryUrl": _with_config(registryUrl="http://x"),
        "configMapName": _with_config(configMapName="x"),
        "agentId": _agent(agentId="bob"),
        "autoRegister": _agent(autoRegister=True),
        "rootPath": _agent(rootPath="/x"),
        "principal": _agent(identity={"principal": {}}),
        "resourcesCsvInline": _agent(secret={"resourcesCsvInline": "resource_id\n"}),
    }
    for key, agent in cases.items():
        _refused(_render(agent=agent), key)
    _refused(_render(extra={"image": {"settlementConfigSchemaVersion": 1}}), "settlementConfigSchemaVersion")


def test_generated_schema_refuses_secret_and_unknown_typed_fields() -> None:
    cases = {
        "secret wallet key": (_with_config(Wallet={"private_key": "0xabc"}), "private_key"),
        "any spelling": (_with_config(wallet={"PRIVATE_KEY": "0xabc"}), "PRIVATE_KEY"),
        "registry token": (_with_config(registry={"auth": {"http://x": "t"}}), "auth"),
        "unregistered mechanism": (_with_config(Settlement={"priority": [], "teleport": {}}), "teleport"),
        "typed field type": (_with_config(Settlement={"priority": [], "schema_version": "one"}), "schema_version"),
    }
    for label, (agent, name) in cases.items():
        rendered = _render(agent=agent)
        assert rendered.returncode != 0, label
        assert name in rendered.stderr, f"{label}: {rendered.stderr}"


def test_identity_admits_only_its_public_keys() -> None:
    """Private identity material arrives through the credential Secret; any key
    Identity does not declare is refused at every level, whatever its name."""

    def with_identity(identity: dict) -> dict:
        return _with_config(Identity=identity)

    cases = {
        "root": (with_identity({"private_key": "x"}), "private_key"),
        "root, other name": (with_identity({"request_credential": "x"}), "request_credential"),
        "principal": (with_identity({"principal": {"credential": "x"}}), "credential"),
        "administrator": (
            with_identity({"administrators": {"operator": {"principals": [], "seed": "x"}}}),
            "seed",
        ),
        "service peer": (
            with_identity({"service_peers": {"provisioning_default": {"token": "x"}}}),
            "token",
        ),
    }
    for label, (agent, name) in cases.items():
        rendered = _render(agent=agent)
        assert rendered.returncode != 0, label
        assert name in rendered.stderr, f"{label}: {rendered.stderr}"


# --- committed fixtures ----------------------------------------------------


def test_contact_exchange_fixture_passes_contact_and_delivery_through() -> None:
    manifest = _ok(_render(files=("contact-exchange-values.yaml",)))
    config = _config(manifest)

    contact = config["Settlement"]["contact"]
    assert contact["origins"]["default"]["contact_payload"] == {
        "email": "bob-sales@seller.invalid"
    }
    assert config["Delivery"]["seller-mail"]["sink"] == "smtp"
    assert config["Delivery"]["seller-mail"]["port"] == 1025
    assert "# Source: arkhai-node-operator/charts/dev-env/templates/mailpit.yaml" in manifest


def test_mailpit_is_absent_unless_enabled() -> None:
    assert "dev-env/templates/mailpit.yaml" not in _ok(_render())


def test_generated_schema_refuses_secret_delivery_settings() -> None:
    def delivery(**instances) -> dict:
        return _with_config(Delivery={"enabled": list(instances), **instances})

    smtp = {"sink": "smtp", "host": "mail", "sender": "s@x.invalid", "recipients": ["r@x.invalid"]}
    cases = {
        "webhook url": (delivery(hook={"sink": "webhook", "url": "https://x.invalid"}), "url"),
        "smtp password": (delivery(mail={**smtp, "password": "p"}), "password"),
        "apprise urls": (delivery(note={"sink": "apprise", "urls": ["mailto://x"]}), "urls"),
        "misnamed table": (delivery(webhook={"sink": "file", "path": "/x"}), "sink"),
    }
    for label, (agent, name) in cases.items():
        rendered = _render(agent=agent)
        assert rendered.returncode != 0, label
        assert name in rendered.stderr, f"{label}: {rendered.stderr}"
    _ok(_render(agent=delivery(mail=smtp)))


def test_evm_fixture_passes_its_chain_through_and_mounts_its_address_book() -> None:
    # The fixture names the dev-env chart's Services and ConfigMap by the
    # release name the Makefile installs.
    manifest = _ok(_render(files=("eip191-evm-values.yaml",), release=LOCAL_RELEASE))

    assert _config(manifest)["Chains"]["anvil"]["chain_id"] == 31337
    _mounted_address_book(manifest)


# --- agents keyed by name --------------------------------------------------

CAROL = {
    "port": 8002,
    "identity": {"credentialSecret": {"name": "arkhai-carol-identity", "key": "credential"}},
    "internalRegistryTrust": {"authority": "registry-a", "principals": [ACTIVE_REGISTRY]},
    "config": {
        "agent_id": "carol",
        "Identity": {
            "principal": BOB_PRINCIPAL,
            "service_peers": {
                "provisioning_default": {
                    "role": "service",
                    "site_id": "default",
                    "principals": [ACTIVE_PROVISIONING],
                }
            },
        },
        "Settlement": {"priority": []},
    },
}


def test_an_overlay_changes_one_agent_by_name_and_adds_another() -> None:
    manifest = _ok(_render(agents={"bob": {"config": {"log_file_path": "./logs/x.log"}}, "carol": CAROL}))
    configs = _configs(manifest)

    assert set(configs) == {f"{RELEASE}-storefront-bob-config", f"{RELEASE}-storefront-carol-config"}
    bob = configs[f"{RELEASE}-storefront-bob-config"]
    assert bob["log_file_path"] == "./logs/x.log"
    # Every key the overlay leaves alone keeps values.yaml's value.
    assert bob["agent_id"] == "bob"
    assert bob["capacity"]["source_confirmation_seconds"] == 3600
    assert bob["Identity"]["administrators"]
    carol = configs[f"{RELEASE}-storefront-carol-config"]
    assert carol["port"] == 8002
    assert carol["base_url"] == f"http://{RELEASE}-storefront-carol:8002/"
    assert f"name: {RELEASE}-storefront-carol" in manifest


def test_a_null_removes_an_agent() -> None:
    manifest = _ok(
        _render(
            agents={"bob": None, "carol": CAROL},
            values={"provisioning": {"storefront": {"agentName": "carol", "port": 8002}}},
        )
    )

    assert set(_configs(manifest)) == {f"{RELEASE}-storefront-carol-config"}
    assert "storefront-bob" not in manifest


def test_a_list_of_agents_is_refused_naming_the_map() -> None:
    _refused(
        _render(agents=[{"name": "bob", **CAROL}]),
        "agents is a map keyed by agent name",
    )


def _names_path(stderr: str, dotted: str) -> bool:
    """Whether a refusal names the value at ``dotted``, as a dotted path or as the
    JSON pointer Helm's schema validator writes, however Helm words the rest."""
    return dotted in stderr or "/" + dotted.replace(".", "/") in stderr


def test_an_agent_is_named_by_its_key_alone() -> None:
    for name in ("carol", None):
        rendered = _render(agent=_agent(name=name))
        assert rendered.returncode != 0, f"{name!r}: render succeeded"
        assert _names_path(rendered.stderr, "agents.bob.name"), rendered.stderr


def test_a_retired_value_stays_refused_as_null() -> None:
    for agent, dotted in (
        (_agent(agentId=None), "agents.bob.agentId"),
        (_with_config(seller=None), "agents.bob.config.seller"),
    ):
        rendered = _render(agent=agent)
        assert rendered.returncode != 0, f"{agent}: render succeeded"
        assert _names_path(rendered.stderr, dotted), rendered.stderr


# --- a null removes what it names ------------------------------------------


CHART_GLOBALS = {
    "imageRepository": "",
    "registryIdentity": {"authority": "registry-a", "principal": ACTIVE_REGISTRY},
    "provisioningIdentity": ACTIVE_PROVISIONING,
    "rpc": {"enabled": True, "host": "dev-env", "port": 8545},
    "registry": {"host": "", "port": 8080},
    "provisioning": {"host": "arkhai-node-operator-provisioning", "port": 8081},
}


def _render_chart(*layers: dict) -> subprocess.CompletedProcess[str]:
    """Render the storefront chart alone, with the globals the umbrella would
    supply and then each of ``layers`` as its own values file, in order."""
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", RELEASE, str(CHART)]
        for index, layer in enumerate(({"global": CHART_GLOBALS}, *layers)):
            path = Path(directory) / f"layer-{index}.json"
            path.write_text(json.dumps(layer))
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _render_layers(*layers: dict, files: tuple[Path, ...] = (), release: str = RELEASE) -> subprocess.CompletedProcess[str]:
    """Render values.yaml, then each of ``files``, then each overlay of
    ``layers`` from its own values file, in order: a later layer can remove what
    an earlier one states, as an operator's overlay removes what the release's
    values state."""
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", release, str(UMBRELLA), "--values", str(UMBRELLA / "values.yaml")]
        for path in files:
            command += ["--values", str(path)]
        for index, layer in enumerate(layers):
            path = Path(directory) / f"layer-{index}.json"
            path.write_text(json.dumps(layer))
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _bob(**changes) -> dict:
    """A values layer changing ``changes`` in Bob's agent."""
    return {"storefront": {"agents": {"bob": dict(changes)}}}


def test_removing_an_agent_beside_another_renders_the_release_as_if_never_stated() -> None:
    """The storefront chart alone, since only there can a release leave Bob
    unstated: with Bob stated and removed by a later values file, the manifest is
    the one Carol renders alone, rollout checksums included."""
    bob = {**CAROL, "port": 8001, "config": {**CAROL["config"], "agent_id": "bob"}}
    assert f"{RELEASE}-storefront-bob" in _ok(_render_chart({"agents": {"bob": bob, "carol": CAROL}}))
    alone = _ok(_render_chart({"agents": {"carol": CAROL}}))
    removed = _ok(_render_chart({"agents": {"bob": bob, "carol": CAROL}}, {"agents": {"bob": None}}))

    assert "checksum/config" in alone
    assert removed == alone


def test_removing_the_only_agent_is_refused_naming_agents() -> None:
    """Through the umbrella both the storefront chart and the umbrella's smoke-test
    profile refuse it, naming the agent map; whichever Helm renders first is the
    refusal reported."""
    _refused(_render(agents={"bob": None}), "agents names no agent")


def test_removing_the_only_agent_of_the_storefront_chart_alone_is_refused() -> None:
    """Rendered without the umbrella, a later values file's null reaches the
    chart's values as a parent's does through the umbrella, and the chart refuses
    an empty agent map."""
    agent = {"bob": {"port": 8001, "identity": {"credentialSecret": {"name": "x", "key": "y"}}}}
    with tempfile.TemporaryDirectory() as directory:
        defined = Path(directory) / "agents.json"
        removed = Path(directory) / "removed.json"
        defined.write_text(json.dumps({"agents": agent}))
        removed.write_text(json.dumps({"agents": {"bob": None}}))
        rendered = subprocess.run(
            ["helm", "template", RELEASE, str(CHART), "--values", str(defined), "--values", str(removed)],
            check=False,
            capture_output=True,
            text=True,
        )
    _refused(rendered, "agents names no agent")


def test_a_removed_setting_is_absent_and_no_null_is_rendered() -> None:
    """A defaulted setting removed at depth is absent from storefront.json, and no
    null the values stated reaches it, even inside a list element."""
    domains = [{"contribution": "vms", "offering_mode": "vm", "domain_identity": "compute.v1",
                "contract_version": "1.0", "label": None}]
    manifest = _ok(
        _render(
            agent=_with_config(
                log_file_path=None,
                capacity={"source_confirmation_seconds": None},
                negotiation={"policies": None},
                storefront_domains=domains,
                Futuristic={"inner": {"gone": None, "kept": 1}},
            )
        )
    )
    document = _block(_source(manifest, "configmap.yaml"), "storefront.json")
    config = json.loads(document)

    assert "log_file_path" not in config
    assert config["capacity"] == {"sites": {"default": PROVISIONING_URL}}
    assert config["negotiation"] == {}
    assert config["storefront_domains"][0] == {key: value for key, value in domains[0].items() if key != "label"}
    assert config["Futuristic"] == {"inner": {"kept": 1}}
    assert "null" not in document


def test_a_removed_value_the_release_knows_carries_the_releases_value() -> None:
    """Each value is stated by one layer and removed by the next, so the release's
    value replaces a stated one."""
    external = "http://registry.example:8080"
    stated = _bob(
        internalRegistryTrust=None,
        config={
            "db_path": "/data/custom.db",
            "port": 8001,
            "registry": {"urls": [external], "authorities": {external: {"authority": "registry-x", "principals": [ACTIVE_REGISTRY]}}},
        },
    )
    assert _config(_ok(_render_layers(stated)))["db_path"] == "/data/custom.db"
    removed = _bob(
        internalRegistryTrust={"authority": "registry-a", "principals": [ACTIVE_REGISTRY]},
        config={"db_path": None, "port": None, "registry": {"urls": None, "authorities": None}},
    )
    config = _config(_ok(_render_layers(stated, removed)))

    assert config["db_path"] == "/var/lib/arkhai/agent.db"
    assert config["port"] == 8001
    assert config["registry"]["urls"] == [REGISTRY_URL]
    assert list(config["registry"]["authorities"]) == [REGISTRY_URL]


def test_a_removed_required_setting_renders_absent_and_the_storefront_refuses_it() -> None:
    """The local release starts on its Settlement (its own test shows it); with
    that Settlement removed, the document holds none and the storefront refuses
    it naming the section. The CA bundle goes with it, since the chart derives
    its path into that Settlement's payments section and refuses a bundle with
    none."""
    removed = _render_layers(
        _bob(config={"Settlement": None}, caBundle=None),
        files=(UMBRELLA / "local-values.yaml",),
        release=LOCAL_RELEASE,
    )
    config = _config(_ok(removed))

    assert "Settlement" not in config and "settlement" not in config
    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the storefront startup check did not run")
        return
    refused = _storefront_starts(config, python)
    assert "[Settlement]" in (refused["refusal"] or ""), refused


def test_removed_internal_registry_trust_is_refused_naming_the_missing_trust() -> None:
    _refused(_render(agent=_without("internalRegistryTrust")), "requires internalRegistryTrust")


def test_removed_agent_values_render_as_if_never_stated() -> None:
    """Each value is stated by values.yaml or the first layer and removed by the
    next: the component falls back to the agent's name, the ConfigMap to its
    generated name, the address book and the runtime overlay to none, and a key
    inside either to its default."""
    stated = _bob(
        configMapName="bob-settings",
        alkahestAddressBook={"configMapName": "books", "key": "book.json", "mountPath": "/books"},
        secret={"configKey": "runtime.toml"},
    )
    manifest = _ok(_render_layers(stated))
    deployment = _source(manifest, "deployment.yaml")
    assert 'app.kubernetes.io/component: "seller"' in deployment
    assert "name: bob-settings" in deployment and "mountPath: \"/books\"" in deployment
    assert "subPath: runtime.toml" in deployment and "arkhai-secrets" in deployment

    removed = _ok(
        _render_layers(
            stated,
            _bob(component=None, configMapName=None, alkahestAddressBook=None, secret={"configKey": None}),
        )
    )
    deployment = _source(removed, "deployment.yaml")
    assert 'app.kubernetes.io/component: "bob"' in deployment and 'component: "seller"' not in deployment
    assert f"{RELEASE}-storefront-bob-config" in _configs(removed)
    assert "bob-settings" not in removed
    assert "alkahest-address-book" not in deployment
    assert "subPath: storefront.secrets.toml" in deployment

    nested = _source(_ok(_render_layers(stated, _bob(alkahestAddressBook={"key": None, "mountPath": None}))), "deployment.yaml")
    assert 'mountPath: "/etc/arkhai/alkahest"' in nested
    assert 'name: "books"' in nested and 'key: "alkahest_addresses.json"' in nested

    without_book = _source(_ok(_render_layers(stated, _bob(alkahestAddressBook={"configMapName": None}))), "deployment.yaml")
    assert "alkahest-address-book" not in without_book

    for removal in ({"secretName": None}, None):
        without_overlay = _source(_ok(_render_layers(_bob(secret=removal))), "deployment.yaml")
        assert "arkhai-secrets" not in without_overlay and "arkhai-bob-runtime" not in without_overlay, removal


def test_a_removed_port_or_identity_is_refused_naming_it() -> None:
    """An agent cannot run without either, and the chart has neither to default to:
    refused through the umbrella and by the storefront chart rendered alone. The
    umbrella's own refusal words it the same, so which of the two Helm reports
    through the umbrella is not asserted."""
    for key in ("port", "identity"):
        _refused(_render(agent=_without(key)), f"storefront agent bob states no {key}")
        _refused(
            _render_chart({"agents": {"carol": CAROL}}, {"agents": {"carol": _without(key)}}),
            f"storefront agent carol states no {key}",
        )


def test_a_refused_key_stays_refused_as_null() -> None:
    rendered = _render(agent=_with_config(Wallet={"private_key": None}))
    assert rendered.returncode != 0, "render succeeded"
    assert _names_path(rendered.stderr, "config.Wallet.private_key"), rendered.stderr


# --- Alkahest address books ------------------------------------------------


def _address_paths(config: dict) -> list[str]:
    """Every Alkahest address-book path ``config`` names, which only
    ``[Settlement.alkahest.address_books]`` does."""
    alkahest = (config.get("Settlement") or {}).get("alkahest") or {}
    return [path for path in (alkahest.get("address_books") or {}).values() if path]


def _mounted_address_book(manifest: str) -> tuple[str, dict]:
    """The one address-book file the storefront mounts, and its content.

    Every address path the agent's configuration names must be that file: the
    Deployment mounts a ConfigMap's key at ``<mountPath>/<key>``, and the
    release renders that ConfigMap.
    """
    deployment = _source(manifest, "deployment.yaml")
    mount = re.search(
        r'- name: alkahest-address-book\n\s+mountPath: "?([^"\n]+)"?\n\s+readOnly: true', deployment
    )
    volume = re.search(
        r'- name: alkahest-address-book\n\s+configMap:\n\s+name: "?([^"\n]+)"?\n'
        r'\s+items:\n\s+- key: "?([^"\n]+)"?\n\s+path: "?([^"\n]+)"?',
        deployment,
    )
    assert mount and volume, "no address book is mounted"
    configmap, key, item_path = volume.groups()
    assert item_path == key
    mounted = f"{mount.group(1).rstrip('/')}/{key}"
    paths = _address_paths(_config(manifest))
    assert paths, "the configuration names no address book"
    assert set(paths) == {mounted}, f"{paths} not all {mounted}"
    (document,) = [
        document
        for document in manifest.split("\n---\n")
        if "\nkind: ConfigMap\n" in f"\n{document}" and re.search(rf"^  name: {re.escape(configmap)}$", document, re.MULTILINE)
    ]
    return mounted, json.loads(_block(document, key))


def test_an_agent_mounts_its_named_address_book_read_only() -> None:
    deployment = _source(
        _ok(_render(agent=_agent(alkahestAddressBook={"configMapName": "books"}))), "deployment.yaml"
    )

    assert re.search(
        r'- name: alkahest-address-book\n\s+mountPath: "/etc/arkhai/alkahest"\n\s+readOnly: true', deployment
    )
    assert re.search(
        r'configMap:\n\s+name: "books"\n\s+items:\n\s+- key: "alkahest_addresses.json"\n'
        r'\s+path: "alkahest_addresses.json"',
        deployment,
    )


def test_the_local_release_names_only_the_dev_chains_mounted_address_book() -> None:
    """Both address paths name the file the agent mounts from the dev-env
    chart's ConfigMap, and that file is kit/alkahest's Anvil address book."""
    _path, book = _mounted_address_book(_ok(_render_local()))

    assert book == json.loads(ANVIL_ADDRESS_BOOK.read_text())


def test_the_local_release_enables_alkahest_contact_exchange_and_payments_and_the_defaults_nothing() -> None:
    defaults = _config(_ok(_render_local(overlay=False)))
    local = _config(_ok(_render_local()))

    assert defaults["Settlement"] == {"priority": []}
    assert local["Settlement"]["priority"] == ["alkahest.v1", "contact-exchange.v1", "arkhai.payments.v1"]
    assert local["Settlement"]["alkahest"]["enabled"] is True
    # Payments through the values a deployment supplies: trust through the CA
    # bundle's derived path, the key in the Secret overlay, never development
    # authentication (helm/tests/test_release_topology.py holds the values to the
    # payments lane double's fixtures).
    payments = local["Settlement"]["arkhai_payments"]
    assert payments["enabled"] is True and payments["livemode"] is False
    assert payments["ca_bundle_path"] == CA_FILE
    assert not {"api_key", "api_key_env", "development_auth"} & set(payments)
    assert local["Settlement"]["contact"]["enabled"] is True
    assert local["Settlement"]["contact"]["origins"]["default"]["contact_payload"] == {
        "email": "bob-sales@seller.invalid"
    }
    assert local["Chains"]["anvil"]["rpc_url"] == "http://arkhai-node-operator-dev-env:8545"
    assert local["Wallet"]["address"] == local["Identity"]["principal"]["identifier"]
    assert local["capacity"]["sites"] == {"default": PROVISIONING_URL}
    # The overlay changes only what it states; the rest is Bob's default agent.
    differing = {key for key in set(defaults) | set(local) if defaults.get(key) != local.get(key)}
    assert differing == {"Wallet", "Chains", "pricing", "Settlement"}, differing


# --- payments access: the CA bundle, the payments key, the check ------------

CA_FILE = "/etc/arkhai/ca/ca-bundle.pem"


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
    mount and the `ca_bundle_path` derived into the agent's rendered `config`,
    all present or all absent; no environment variable names it either way."""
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


def _with_payments(**agent) -> dict:
    """An overlay of Bob's agent giving him a `[Settlement.arkhai_payments]`
    section, beside ``agent``'s other changes."""
    overlay = _with_config(Settlement={"arkhai_payments": {"enabled": False}})
    return {**overlay, **agent}


def test_a_ca_bundle_mounts_from_a_configmap_or_a_secret_and_its_path_is_derived_into_the_configuration() -> None:
    """The deployment-state scenarios "The option names a ConfigMap key" and
    "The option names a Secret key"."""
    for kind, stated in (("configMap", "configMapName"), ("secret", "secretName")):
        manifest = _ok(_render(agent=_with_payments(caBundle={stated: "deployment-ca", "key": "bundle.pem"})))
        assert _ca_bundle(_source(manifest, "deployment.yaml"), _config(manifest)) == (kind, "deployment-ca", "bundle.pem"), kind


def test_no_ca_bundle_is_mounted_or_derived_unless_one_is_named() -> None:
    """The deployment-state scenario "The option is unset"."""
    for agent in (
        None,
        _with_payments(),
        _with_payments(caBundle={"configMapName": "", "secretName": "", "key": "ca-bundle.pem"}),
    ):
        manifest = _ok(_render(agent=agent))
        assert _ca_bundle(_source(manifest, "deployment.yaml"), _config(manifest)) is None, agent


def test_a_configuration_stating_the_mounted_path_keeps_it_and_another_is_refused_naming_both() -> None:
    """The deployment-state scenario "The configuration states another bundle
    path"; the key is matched in any spelling, as the loader matches it."""
    bundle = {"configMapName": "deployment-ca", "key": "bundle.pem"}
    same = _with_config(Settlement={"Arkhai_Payments": {"CA_BUNDLE_PATH": CA_FILE}})
    config = _config(_ok(_render(agent={**same, "caBundle": bundle})))
    assert config["Settlement"]["Arkhai_Payments"] == {"CA_BUNDLE_PATH": CA_FILE}
    other = _with_config(Settlement={"arkhai_payments": {"ca_bundle_path": "/etc/ssl/other.pem"}})
    _refused(_render(agent={**other, "caBundle": bundle}), '"/etc/ssl/other.pem" differs from "/etc/arkhai/ca/ca-bundle.pem"')


CREDENTIAL_FILE = "/var/run/secrets/arkhai/storefront-identity/credential"
_CREDENTIAL_MOUNT = re.compile(
    r'- name: storefront-identity\n\s+mountPath: "/var/run/secrets/arkhai/storefront-identity"\n\s+readOnly: true'
)


def _credential_volume(deployment: str) -> tuple[str, str] | None:
    """The Secret and key the credential volume mounts, with the file it names."""
    volume = re.search(
        r'- name: storefront-identity\n\s+secret:\n\s+secretName: "([^"]+)"\n'
        r'\s+items:\n\s+- key: "([^"]+)"\n\s+path: "credential"',
        deployment,
    )
    return volume.groups() if volume else None


def test_a_release_from_existing_values_mounts_the_credential_secret_and_names_its_path() -> None:
    """The marketplace-identity scenario "A chart deploys a storefront from its
    existing values": over the defaults, the local release, and every rendering
    fixture, each agent's `identity.credentialSecret` key is mounted read-only into
    its migration and its storefront, the rendered configuration's
    `Identity.credential_file` names the mounted file, and no rendered manifest
    carries the retired variable."""
    manifests = [_ok(_render()), _ok(_render_local())]
    manifests += [_ok(_render(files=(fixture,))) for fixture in RENDERING_FIXTURES]
    for manifest in manifests:
        assert "ARKHAI_IDENTITY_CREDENTIAL" not in manifest
        for document in _documents(manifest, "deployment.yaml"):
            init, main = _pod_containers(document)
            assert _CREDENTIAL_MOUNT.search(init) and _CREDENTIAL_MOUNT.search(main), document
            assert _credential_volume(document), document
        for config in _configs(manifest).values():
            assert config["Identity"]["credential_file"] == CREDENTIAL_FILE
    deployment = _source(_ok(_render()), "deployment.yaml")
    assert _credential_volume(deployment) == ("arkhai-bob-identity", "credential")


def test_a_configuration_stating_the_mounted_credential_path_keeps_it_and_another_is_refused_naming_both() -> None:
    """The path is derived from the mount; a stated one is matched in any
    spelling, as the loader matches it."""
    same = _with_config(Identity={"Credential_File": CREDENTIAL_FILE})
    config = _config(_ok(_render(agent=same)))
    assert config["Identity"]["Credential_File"] == CREDENTIAL_FILE
    assert "credential_file" not in config["Identity"]
    other = _with_config(Identity={"credential_file": "/etc/arkhai/credential"})
    _refused(
        _render(agent=other),
        '"/etc/arkhai/credential" differs from "/var/run/secrets/arkhai/storefront-identity/credential"',
    )


def test_a_ca_bundle_without_a_payments_section_is_refused() -> None:
    """Only the payments client reads the bundle, so the chart gives it no
    section of its own, whether `config` states none or an empty one."""
    bundle = {"configMapName": "deployment-ca", "key": "bundle.pem"}
    for agent in (_agent(caBundle=bundle), {**_with_config(Settlement={"arkhai_payments": {}}), "caBundle": bundle}):
        _refused(
            _render(agent=agent),
            "names caBundle, which only its payments client reads, but its config states no Settlement.arkhai_payments section",
        )


def test_a_ca_bundle_naming_both_sources_or_no_key_is_refused() -> None:
    _refused(
        _render(agent=_with_payments(caBundle={"configMapName": "a", "secretName": "b", "key": "ca.pem"})),
        "caBundle names both configMapName",
    )
    _refused(_render(agent=_with_payments(caBundle={"configMapName": "a"})), "caBundle.key is required")


def test_no_payments_key_option_or_public_payments_key_is_accepted() -> None:
    """The deployment-state scenario "The public configuration states a payments
    key": the key belongs in the Secret overlay, so the values schema refuses it
    in `config`, and the chart offers no option exposing it as a variable."""
    key = {"secretName": "payments-key", "key": "api-key"}
    for rendered, dotted in (
        (_render(agent=_with_config(Settlement={"arkhai_payments": {"api_key": "x"}})), "agents.bob.config.Settlement.arkhai_payments.api_key"),
        (_render(agent=_agent(paymentsKey=key)), "agents.bob.paymentsKey"),
        # The chart alone, so its own schema refuses the option, not only the
        # umbrella's copy of the agent definition.
        (_render_chart({"agents": {"carol": {**CAROL, "paymentsKey": key}}}), "agents.carol.paymentsKey"),
    ):
        assert rendered.returncode != 0, dotted
        assert _names_path(rendered.stderr, dotted), rendered.stderr


# A development dispute authority's public binding, on a reserved domain.
DISPUTE_CREDENTIAL = {
    "interface": "arkhai.mediation.v1",
    "origin": "https://dispute.example",
    "account": "acct_example",
    "record_key": "ed25519:example",
}


def test_a_payments_key_named_by_variable_is_refused() -> None:
    """The deployment-state scenario "The public configuration names a payments
    key's variable": the key reaches the storefront only through its Secret
    overlay, and no variable the chart sets holds it. Refused by
    the umbrella's copy of the definition and the chart's own."""
    named = {"api_key_env": "ARKHAI_PAYMENTS_API_KEY"}
    carol_settlement = {**CAROL["config"].get("Settlement", {}), "arkhai_payments": named}
    for rendered, dotted in (
        (_render(agent=_with_config(Settlement={"arkhai_payments": named})), "agents.bob.config.Settlement.arkhai_payments.api_key_env"),
        (
            _render_chart({"agents": {"carol": {**CAROL, "config": {**CAROL["config"], "Settlement": carol_settlement}}}}),
            "agents.carol.config.Settlement.arkhai_payments.api_key_env",
        ),
    ):
        assert rendered.returncode != 0, dotted
        assert _names_path(rendered.stderr, dotted), rendered.stderr


def test_the_time_source_is_admitted_as_wall_or_injected_and_refused_otherwise() -> None:
    """An agent's `[Time] source` is one of the storefront's two sources; the
    generated definition refuses any other, naming the key."""
    for source in ("wall", "injected"):
        rendered = _render(agent=_with_config(Time={"source": source}))
        assert rendered.returncode == 0, rendered.stderr
    refused = _render(agent=_with_config(Time={"source": "injectd"}))
    assert refused.returncode != 0
    assert _names_path(refused.stderr, "agents.bob.config.Time.source"), refused.stderr


def test_a_dispute_credential_is_refused_in_public_configuration() -> None:
    """The deployment-state scenario "The public configuration states a dispute
    credential": the whole entry belongs in the Secret overlay, so `config`
    refuses one whether it states its token or names a variable for it, by the
    umbrella's copy of the definition and the chart's own."""
    for credential in ({"api_key": "x"}, {"api_key_env": "DISPUTE_API_KEY"}):
        entries = [{**DISPUTE_CREDENTIAL, **credential}]
        for rendered, dotted in (
            (_render(agent=_with_config(DisputeCredential=entries)), "agents.bob.config.DisputeCredential"),
            (
                _render_chart({"agents": {"carol": {**CAROL, "config": {**CAROL["config"], "DisputeCredential": entries}}}}),
                "agents.carol.config.DisputeCredential",
            ),
        ):
            assert rendered.returncode != 0, (credential, dotted)
            assert _names_path(rendered.stderr, dotted), rendered.stderr


def _payments_only() -> subprocess.CompletedProcess[str]:
    """The local release with Bob selling through payments alone: Wallet, Chains,
    and Alkahest removed, with the Alkahest clause and address book that need
    them, contact exchange off, and the release's chain RPC off."""
    removed = _bob(
        alkahestAddressBook=None,
        config={
            "Wallet": None,
            "Chains": None,
            "pricing": {"settlements": None},
            "Settlement": {"priority": ["arkhai.payments.v1"], "alkahest": None, "contact": None},
        },
    )
    removed["global"] = {"rpc": {"enabled": False}}
    return _render_layers(removed, files=(UMBRELLA / "local-values.yaml",), release=LOCAL_RELEASE)


def test_a_storefront_offering_only_payments_renders_its_payments_access_and_nothing_removed() -> None:
    manifest = _ok(_payments_only())
    config = _config(manifest)
    deployment = _source(manifest, "deployment.yaml")

    assert "Wallet" not in config and "Chains" not in config
    assert "settlements" not in config.get("pricing", {})
    assert sorted(config["Settlement"]) == ["arkhai_payments", "priority", "schema_version"]
    assert config["Settlement"]["priority"] == ["arkhai.payments.v1"]
    assert config["Settlement"]["arkhai_payments"]["service_url"] == "https://payments-double:8443"
    # The CA bundle and its derived path; the pod's environment carries no
    # payments variable, the key being in the Secret overlay the pod mounts.
    assert _ca_bundle(deployment, config) == ("configMap", "payments-ca-bundle", "ca-bundle.pem")
    assert "arkhai-secrets" in _items(_yaml_block(deployment, "volumeMounts"))
    assert "alkahest-address-book" not in deployment
    rpc = re.search(r"RPC_URL|CHAIN_ID|rpc_url|chain_id", deployment + json.dumps(config))
    assert not rpc, rpc
    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the storefront startup check did not run")
        return
    refusal = _startup_refusal(config, python)
    assert refusal is None, refusal


_REFUSAL_PROBE = """
import json, warnings; warnings.simplefilter('ignore')
from market_storefront.startup_refusal import StorefrontStartupError, require_publishable_storefront
try:
    require_publishable_storefront()
except StorefrontStartupError as exc:
    print(json.dumps(str(exc)))
else:
    print(json.dumps(None))
"""


def _startup_refusal(config: dict, python: str, *, operator_toml: str | None = None) -> str | None:
    """What the storefront's own startup refusal reports for one rendered
    document, or None when it would start. ``operator_toml`` is an operator's own
    ``storefront.toml``, which the loader merges beneath the rendered document."""
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        if operator_toml is not None:
            (directory / "storefront.toml").write_text(operator_toml)
        loaded = subprocess.run(
            [python, "-c", _REFUSAL_PROBE],
            env={**os.environ, "XDG_CONFIG_HOME": home},
            check=True,
            capture_output=True,
            text=True,
        )
    return json.loads(loaded.stdout.strip().splitlines()[-1])


def _payments_check_pods(manifest: str) -> list[str]:
    return _documents(manifest, "tests/payments-check-test.yaml")


def test_the_payments_check_pod_runs_the_command_with_the_deployments_payments_access() -> None:
    """The pod's environment, configuration mounts, and their volumes are the
    Deployment's application container's, less the data volume and the ZeroTier
    device; it runs the CLI directly, with no probes or capabilities, and
    carries no workload selector."""
    manifest = _ok(_render_local())
    deployment = _source(manifest, "deployment.yaml")
    application = _pod_containers(deployment)[1]
    (pod,) = _payments_check_pods(manifest)
    lines = {line.strip() for line in pod.splitlines()}

    assert f"name: {LOCAL_RELEASE}-storefront-bob-payments-check" in lines
    assert _yaml_block(pod, "command").splitlines() == [
        "- market-storefront", "- check-payments", "- --account", '- "00000000-0000-4000-8000-0000000000b2"'
    ]
    assert re.search(r"^ +image: (\S+)$", pod, re.MULTILINE).group(1) == re.search(
        r"^ +image: (\S+)$", application, re.MULTILINE
    ).group(1)
    assert _yaml_block(pod, "env") == _yaml_block(application, "env")
    unshared = {"tun-device", "arkhai-data"}
    deployment_mounts = _items(_yaml_block(application, "volumeMounts"))
    deployment_volumes = _items(_yaml_block(deployment, "volumes"))
    assert unshared <= set(deployment_mounts) and unshared <= set(deployment_volumes)
    assert _items(_yaml_block(pod, "volumeMounts")) == {
        name: item for name, item in deployment_mounts.items() if name not in unshared
    }
    assert _items(_yaml_block(pod, "volumes")) == {
        name: item for name, item in deployment_volumes.items() if name not in unshared
    }
    # Persistence is on in the local release: the Deployment mounts its claim,
    # which the pod must not, and the pod has no probe or ZeroTier addition.
    assert "persistentVolumeClaim" in deployment and "persistentVolumeClaim" not in pod
    assert "/var/lib/arkhai" not in pod
    for absent in ("Probe", "NET_ADMIN", "SYS_MODULE", "/dev/net/tun", "entrypoint.sh", "securityContext"):
        assert absent not in pod, absent
    assert {'"helm.sh/hook": test', "app.kubernetes.io/component: test", "enableServiceLinks: false"} <= lines
    assert not any(line.startswith("app.kubernetes.io/name:") for line in lines)
    # Every payments-deciding piece is present, so the comparison above is not
    # between two empty lists: the CA bundle with its derived path in the
    # configuration both mount, the Secret overlay holding the key, and the
    # signing credential's file; and no payments variable.
    assert _ca_bundle(pod, _config(manifest)) == ("configMap", "payments-ca-bundle", "ca-bundle.pem")
    assert {"arkhai-config", "arkhai-secrets", "alkahest-address-book", "storefront-identity"} <= set(
        _items(_yaml_block(pod, "volumes"))
    )


def test_the_payments_check_pod_renders_only_with_payments_and_an_account() -> None:
    assert not _payments_check_pods(_ok(_render()))
    assert not _payments_check_pods(_ok(_render(agent=_agent(tests={"paymentsAccount": "acct"}))))
    configured = _with_config(Settlement={"arkhai_payments": {"enabled": True}})
    assert not _payments_check_pods(_ok(_render(agent=configured)))
    configured["tests"] = {"paymentsAccount": "acct"}
    (pod,) = _payments_check_pods(_ok(_render(agent=configured)))
    assert '- "acct"' in pod
    removed = _render_layers(_bob(tests={"paymentsAccount": None}), files=(UMBRELLA / "local-values.yaml",), release=LOCAL_RELEASE)
    assert not _payments_check_pods(_ok(removed))


def _mediation_check_pods(manifest: str) -> list[str]:
    return _documents(manifest, "tests/mediation-check-test.yaml")


def test_the_mediation_check_pod_runs_the_command_with_the_deployments_mediation_access() -> None:
    """The pod's environment, configuration mounts, and their volumes are the
    Deployment's application container's, less the data volume and the ZeroTier
    device; it runs the CLI directly with the local release's origin, with no
    probes or capabilities, and carries no workload selector. That the origin is
    the mediation double's Service is the umbrella's topology test."""
    manifest = _ok(_render_local())
    deployment = _source(manifest, "deployment.yaml")
    application = _pod_containers(deployment)[1]
    (pod,) = _mediation_check_pods(manifest)
    lines = {line.strip() for line in pod.splitlines()}

    assert f"name: {LOCAL_RELEASE}-storefront-bob-mediation-check" in lines
    assert _yaml_block(pod, "command").splitlines() == [
        "- market-storefront", "- check-mediation", "- --origin", '- "https://mediation-double:8443"'
    ]
    assert re.search(r"^ +image: (\S+)$", pod, re.MULTILINE).group(1) == re.search(
        r"^ +image: (\S+)$", application, re.MULTILINE
    ).group(1)
    assert _yaml_block(pod, "env") == _yaml_block(application, "env")
    unshared = {"tun-device", "arkhai-data"}
    deployment_mounts = _items(_yaml_block(application, "volumeMounts"))
    deployment_volumes = _items(_yaml_block(deployment, "volumes"))
    assert unshared <= set(deployment_mounts) and unshared <= set(deployment_volumes)
    assert _items(_yaml_block(pod, "volumeMounts")) == {
        name: item for name, item in deployment_mounts.items() if name not in unshared
    }
    assert _items(_yaml_block(pod, "volumes")) == {
        name: item for name, item in deployment_volumes.items() if name not in unshared
    }
    assert "persistentVolumeClaim" in deployment and "persistentVolumeClaim" not in pod
    assert "/var/lib/arkhai" not in pod
    for absent in ("Probe", "NET_ADMIN", "SYS_MODULE", "/dev/net/tun", "entrypoint.sh", "securityContext"):
        assert absent not in pod, absent
    assert {'"helm.sh/hook": test', "app.kubernetes.io/component: test", "enableServiceLinks: false"} <= lines
    assert not any(line.startswith("app.kubernetes.io/name:") for line in lines)
    # Every piece the check reads is present, so the comparison above is not
    # between two empty lists: the CA bundle mount at the chart's CA file, which
    # topology-secrets writes as the copied dispute credential's ca_bundle_path,
    # the Secret overlay holding that credential, and the configuration.
    assert _ca_bundle(pod, _config(manifest)) == ("configMap", "payments-ca-bundle", "ca-bundle.pem")
    assert {"arkhai-config", "arkhai-secrets"} <= set(_items(_yaml_block(pod, "volumes")))


def test_the_mediation_check_pod_renders_only_with_an_origin() -> None:
    assert not _mediation_check_pods(_ok(_render()))
    (pod,) = _mediation_check_pods(
        _ok(_render(agent=_agent(tests={"mediationOrigin": "https://mediation.example"})))
    )
    assert '- "https://mediation.example"' in pod
    removed = _render_layers(_bob(tests={"mediationOrigin": None}), files=(UMBRELLA / "local-values.yaml",), release=LOCAL_RELEASE)
    assert not _mediation_check_pods(_ok(removed))


_PROBE = """
import json, warnings; warnings.simplefilter('ignore')
from market_storefront.startup_refusal import StorefrontStartupError, require_publishable_storefront
try:
    require_publishable_storefront()
except StorefrontStartupError as exc:
    print(json.dumps({"refusal": str(exc)}))
    raise SystemExit(0)
from market_alkahest import escrow_release_conditions
from market_settlement_runtime import MechanismReadiness
from market_storefront.services.publication_terms import configured_alkahest_section
from market_storefront.utils.config import CHAINS, get_evm_wallet_address, settlement_publication_defaults
# Readiness turns on what the render does not carry -- a reachable chain and the
# Secret overlay's wallet key -- so the probe derives as a ready Alkahest would.
ready = MechanismReadiness(mechanism="alkahest.v1", configured=True, enabled=True, ready=True)
# Each configured Alkahest clause publishes an escrow on its chain.
escrows = [
    {"chain_name": clause.mechanism_input["chain"]}
    for clause in settlement_publication_defaults()
    if clause.mechanism == "alkahest.v1"
]
demands = escrow_release_conditions(
    configured_alkahest_section(),
    escrows,
    readiness=(ready,),
    chains=CHAINS,
    wallet_address=get_evm_wallet_address(),
)
print(json.dumps({"refusal": None, "demands": demands}))
"""


def _storefront_starts(config: dict, python: str, *, files: dict[str, str] | None = None) -> dict:
    """What the storefront's own startup refusal reports for one rendered
    document and, when it starts, the release conditions it derives for its
    configured clauses.

    ``files`` maps each absolute path the document names to the content the
    release mounts there; the paths are re-rooted under a temporary directory,
    since the probe runs outside the pod.
    """
    with tempfile.TemporaryDirectory() as home:
        document = json.dumps(config)
        for index, (mounted, content) in enumerate((files or {}).items()):
            local = Path(home) / f"mounted-{index}.json"
            local.write_text(content)
            document = document.replace(json.dumps(mounted), json.dumps(str(local)))
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(document)
        loaded = subprocess.run(
            [python, "-c", _PROBE],
            env={**os.environ, "XDG_CONFIG_HOME": home},
            check=True,
            capture_output=True,
            text=True,
        )
    return json.loads(loaded.stdout.strip().splitlines()[-1])


def test_the_local_release_starts_and_derives_its_alkahest_release_conditions() -> None:
    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the storefront startup check did not run")
        return
    manifest = _ok(_render_local())
    mounted, book = _mounted_address_book(manifest)
    config = _config(manifest)
    started = _storefront_starts(config, python, files={mounted: json.dumps(book)})

    assert started["refusal"] is None, started["refusal"]
    # The configured Alkahest clause advertises the recipient arbiter of the
    # mounted address book, paying Bob's wallet on the release's chain.
    assert started["demands"] == [
        {
            "chain_name": "anvil",
            "arbiter": book["arbiters_addresses"]["recipient_arbiter"].lower(),
            "demand_data": {"recipient": config["Wallet"]["address"].lower()},
        }
    ]
    # The chart defaults enable no mechanism, so the same check refuses them.
    refused = _storefront_starts(_config(_ok(_render())), python)
    assert "no settlement mechanism is enabled under [Settlement]" in refused["refusal"], refused


def test_rendered_document_loads_with_the_storefront_loader() -> None:
    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the storefront loader check did not run")
        return
    config = _config(_ok(_render(files=("eip191-evm-values.yaml",))))
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        probe = (
            "import json, warnings; warnings.simplefilter('ignore')\n"
            "from market_storefront.utils import config as c\n"
            "print(json.dumps([c.settings.port, c.settings.get('identity.principal.identifier'),"
            " c.get_evm_wallet_address(), sorted(c.get_registry_authorities())]))"
        )
        loaded = subprocess.run(
            [python, "-c", probe],
            env={**os.environ, "XDG_CONFIG_HOME": home},
            check=True,
            capture_output=True,
            text=True,
        )
    port, identifier, wallet, registries = json.loads(loaded.stdout.strip().splitlines()[-1])
    assert port == config["port"]
    assert identifier == config["Identity"]["principal"]["identifier"]
    assert wallet == config["Wallet"]["address"]
    assert registries == config["registry"]["urls"]


# --- the production example ----------------------------------------------


EXAMPLE = CHART / "examples" / "production-values.yaml"
#: The agent the production example declares.
EXAMPLE_AGENT = "seller"
#: The minimum filing window a representative dispute authority advertises: the
#: fourteen days of the Arkhai mediation contract's default authority description.
AUTHORITY_MINIMUM_WINDOW = 14 * 86400


def _render_example(*layers: dict) -> subprocess.CompletedProcess[str]:
    """Render the storefront chart alone with its production example, which
    states the globals the chart reads, then each of ``layers`` in order."""
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", RELEASE, str(CHART), "--values", str(EXAMPLE)]
        for index, layer in enumerate(layers):
            path = Path(directory) / f"layer-{index}.json"
            path.write_text(json.dumps(layer))
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _example_config(manifest: str) -> dict:
    """The example agent's storefront.json, from the chart rendered alone."""
    marker = "# Source: storefront/templates/configmap.yaml"
    (document,) = [item for item in manifest.split("\n---\n") if marker in item]
    return json.loads(_block(document, "storefront.json"))


def _without_rate_servicing() -> dict:
    """An overlay removing the example agent's rate servicing declaration."""
    return {"agents": {EXAMPLE_AGENT: {"config": {"Settlement": {"rate_servicing": None}}}}}


def test_the_production_example_offers_on_demand_and_spot_through_live_payments() -> None:
    """The example renders one agent settling in arkhai.payments.v1 alone, in live
    mode, declaring rate servicing for `charged` and `returned` with no setup
    charge, and publishing two recurring clauses — on-demand, and spot with the
    seller's notice — whose payments clause sets a delivery deadline and a
    dispute window covering it plus a fourteen-day minimum filing window. It
    sets no time source, so the release runs on wall time; the chart derives the
    release's provisioning URL and default site, and states no secret."""
    manifest = _ok(_render_example())
    config = _example_config(manifest)

    settlement = config["Settlement"]
    assert settlement["priority"] == ["arkhai.payments.v1"]
    assert settlement["arkhai_payments"]["enabled"] is True
    assert settlement["arkhai_payments"]["livemode"] is True
    assert settlement["rate_servicing"] == {
        "arkhai_payments": {"treatments": ["charged", "returned"], "setup": False}
    }
    clauses = config["pricing"]["settlements"]
    assert [clause["recurring"].get("payee_notice_seconds") for clause in clauses] == [None, 120]
    for clause in clauses:
        assert clause["mechanism"] == "arkhai.payments.v1"
        terms = clause["mechanism_input"]
        assert terms["dispute_window_seconds"] >= (
            terms["delivery_deadline_seconds"] + AUTHORITY_MINIMUM_WINDOW
        ), terms
    assert not any(key.lower() == "time" for key in config), sorted(config)
    assert config["provisioning"]["service_url"] == "http://vm-provisioning:8081"
    assert config["capacity"]["sites"] == {"default": "http://vm-provisioning:8081"}
    assert "api_key" not in json.dumps(config) and "DisputeCredential" not in json.dumps(config)


def test_the_production_example_passes_the_storefront_startup_check() -> None:
    """`deployment-state`'s "The production example is rendered": the rendered
    document loads with the storefront's own loader, and its startup refusal
    finds nothing, which shows it publishable, not that the storefront starts on
    it, since the runtime also needs the credential and the overlay's keys."""
    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the storefront startup check did not run")
        return
    config = _example_config(_ok(_render_example()))

    refusal = _startup_refusal(config, python)
    assert refusal is None, refusal
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        probe = (
            "import json, warnings; warnings.simplefilter('ignore')\n"
            "from market_storefront.utils import config as c\n"
            "print(json.dumps([c.settings.port, c.settings.get('identity.principal.identifier'),"
            " sorted(c.get_registry_authorities())]))"
        )
        loaded = subprocess.run(
            [python, "-c", probe],
            env={**os.environ, "XDG_CONFIG_HOME": home},
            check=True,
            capture_output=True,
            text=True,
        )
    port, identifier, registries = json.loads(loaded.stdout.strip().splitlines()[-1])
    assert port == config["port"]
    assert identifier == config["Identity"]["principal"]["identifier"]
    assert registries == config["registry"]["urls"]
    # The loader reads every setting as stated: it reports one it would read
    # another way, such as a base_url with no port, and keeps the raw value.
    assert "[CONFIG]" not in loaded.stderr, loaded.stderr[-2000:]


# Publishes the loaded configuration's clauses through the per-clause step the
# storefront's publication composes, wired as its composition wires it, against a
# representative dispute authority advertising a fourteen-day minimum filing
# window, the configuration's own default listing bounds — the horizon a pool
# with no override of its own publishes under — and no pool deadline, as the VM
# composition supplies none, so each clause's own deadline publishes; at a fixed
# instant. Prints each option's terms and every refusal.
_PUBLICATION_PROBE = """
import json, warnings; warnings.simplefilter('ignore')
from datetime import datetime, timezone
from market_arkhai_payments.presets import payments_rate_wiring
from market_core.schemas import SettlementOption
from market_deal_lifecycle.configuration import DisputeEntry
from market_settlement_runtime import MechanismReadiness
from market_settlement_runtime.rate_publication import ClausePublication
from market_settlement_runtime.rate_servicing import option_treatments
from market_storefront.settlement_registry import build_storefront_settlement_registry
from market_storefront.utils.config import (
    default_premature_stop_penalty_periods, settings, settlement_config_mapping,
    settlement_publication_defaults,
)
authority = DisputeEntry.model_validate({
    "interface": "arkhai.mediation.v1", "origin": "https://mediation.example.com",
    "account": "00000000-0000-4000-8000-0000000000dd",
    "record_key": "ed25519:" + "R" * 42 + "A", "params": {},
    "advertisement": {"mechanisms": ["arkhai.payments.v1"],
                      "minimum_dispute_window_seconds": MINIMUM_WINDOW,
                      "minimum_case_hold_seconds": None},
})
registry = build_storefront_settlement_registry()
config = registry.resolve(settlement_config_mapping(settings), role="seller")
helpers, _ = payments_rate_wiring(lambda: (authority,))
step = ClausePublication(
    registry=registry, config=config, servicing=config.rate_servicing, helpers=helpers,
    authorities=(authority,), dispute_interfaces=frozenset({"arkhai.mediation.v1"}),
    compute=True, default_penalty_periods=default_premature_stop_penalty_periods(),
    clock=lambda: datetime(2027, 1, 1, tzinfo=timezone.utc),
)
ready = MechanismReadiness(mechanism="arkhai.payments.v1", configured=True, enabled=True, ready=True)
pricing = getattr(settings, "pricing", None)
refusals, options = [], []
for clause in settlement_publication_defaults():
    artifacts = step.publish(
        ready, clause, resources={}, delivery_deadline=lambda: None,
        max_duration_seconds=getattr(pricing, "default_max_duration_seconds", None),
        available_until_utc=getattr(pricing, "default_available_until_utc", None),
        diagnose=refusals.append,
    )
    for item in artifacts.settlement_options:
        option = SettlementOption.model_validate(item)
        lifecycle = option.lifecycle
        options.append({
            "entitlements": sorted(lifecycle["early_termination"]["entitlements"]),
            "delivery_deadline_seconds": lifecycle.get("delivery_deadline_seconds"),
            "dispute_window_seconds": lifecycle["adjudication"]["dispute_window_seconds"],
            "treatments": sorted(option_treatments(option)),
        })
print(json.dumps({"options": options, "refusals": refusals}))
""".replace("MINIMUM_WINDOW", str(AUTHORITY_MINIMUM_WINDOW))


def _published(config: dict, python: str, *, operator_toml: str | None = None) -> dict:
    """The options and refusals ``_PUBLICATION_PROBE`` reports for one rendered
    document, read with the storefront's own loader, beneath which it merges
    ``operator_toml`` as an operator's own ``storefront.toml``."""
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        if operator_toml is not None:
            (directory / "storefront.toml").write_text(operator_toml)
        loaded = subprocess.run(
            [python, "-c", _PUBLICATION_PROBE],
            env={**os.environ, "XDG_CONFIG_HOME": home},
            check=False,
            capture_output=True,
            text=True,
        )
    assert loaded.returncode == 0, loaded.stderr[-3000:]
    return json.loads(loaded.stdout.strip().splitlines()[-1])


def test_the_production_example_publishes_both_recurring_options() -> None:
    """`deployment-state`'s "The production example publishes both recurring
    options": an on-demand option, entitling the payer alone, and a spot one,
    entitling the seller too, each promising the clause's delivery deadline,
    covering it plus the authority's minimum filing window for disputes, and
    naming only the `charged` and `returned` treatments, with nothing refused —
    the default buyer's refusals included. With the example's rate servicing
    removed, "… withdraws rate servicing": no recurring option publishes, each
    clause refused for want of the declaration. That deals already held stay
    serviced is "Rate servicing is a composition capability"'s own scenario."""
    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the storefront publication check did not run")
        return
    config = _example_config(_ok(_render_example()))
    published = _published(config, python)

    assert published["refusals"] == [], published["refusals"]
    deadline = config["pricing"]["settlements"][0]["mechanism_input"]["delivery_deadline_seconds"]
    assert published["options"] == [
        {"entitlements": entitlements, "delivery_deadline_seconds": deadline,
         "dispute_window_seconds": 1296000, "treatments": ["charged", "returned"]}
        for entitlements in (["payer"], ["payee", "payer"])
    ], published["options"]
    assert 1296000 >= deadline + AUTHORITY_MINIMUM_WINDOW

    withdrawn = _published(_example_config(_ok(_render_example(_without_rate_servicing()))), python)
    assert withdrawn["options"] == [], withdrawn["options"]
    assert [refusal["code"] for refusal in withdrawn["refusals"]] == [
        "rate_servicing_undeclared", "rate_servicing_undeclared",
    ], withdrawn["refusals"]


#: The seller quickstart, whose "Offering on-demand and spot" shows a seller the
#: declaration and clauses the production example deploys, as TOML.
SELLER_QUICKSTART = REPO / "docs" / "seller-quickstart.md"
QUICKSTART_SECTION = "## Offering on-demand and spot"
QUICKSTART_PAYEE_PLACEHOLDER = "<YOUR_PAYEE_ACCOUNT>"


def _quickstart_rate_servicing_toml(payee_account: str) -> str:
    """The one TOML block of the quickstart's "Offering on-demand and spot", its
    payee account placeholder given ``payee_account``."""
    text = SELLER_QUICKSTART.read_text()
    section = text.split(f"\n{QUICKSTART_SECTION}\n", 1)[1].split("\n## ", 1)[0]
    (block,) = re.findall(r"```toml\n(.*?)```", section, flags=re.DOTALL)
    assert QUICKSTART_PAYEE_PLACEHOLDER in block, block
    return block.replace(QUICKSTART_PAYEE_PLACEHOLDER, payee_account)


def test_the_seller_quickstart_shows_the_production_examples_rate_servicing() -> None:
    """The TOML the seller quickstart shows for offering on-demand and spot, its
    payee account given the example's, is the example's declaration and its whole
    `pricing` — the default horizon and both clauses — so the two cannot drift
    apart. The storefront's own loader reads it as an operator's
    `storefront.toml`, beneath the rendered example stripped of those tables: its
    startup refusal finds nothing, and its publication step publishes an
    on-demand and a spot option, with nothing refused, under the horizon the
    TOML states."""
    config = _example_config(_ok(_render_example()))
    payee_account = config["pricing"]["settlements"][0]["mechanism_input"]["payee_account"]
    operator_toml = _quickstart_rate_servicing_toml(payee_account)
    shown = tomllib.loads(operator_toml)

    assert sorted(shown) == ["Settlement", "pricing"], sorted(shown)
    assert shown["Settlement"] == {"rate_servicing": config["Settlement"]["rate_servicing"]}, shown
    assert shown["pricing"] == config["pricing"], shown

    python = os.environ.get("STOREFRONT_PYTHON")
    if not python:
        print("skip: STOREFRONT_PYTHON unset; the quickstart's storefront checks did not run")
        return
    settlement = {key: value for key, value in config["Settlement"].items() if key != "rate_servicing"}
    rendered = {**{key: value for key, value in config.items() if key != "pricing"}, "Settlement": settlement}
    refusal = _startup_refusal(rendered, python, operator_toml=operator_toml)
    assert refusal is None, refusal
    published = _published(rendered, python, operator_toml=operator_toml)
    assert published["refusals"] == [], published["refusals"]
    assert [option["entitlements"] for option in published["options"]] == [
        ["payer"], ["payee", "payer"],
    ], published["options"]
    # Without the TOML, the stripped document declares no rate servicing and
    # states no clause of its own, so the options above are the TOML's.
    assert _published(rendered, python)["options"] == []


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
