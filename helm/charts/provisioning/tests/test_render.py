"""The provisioning chart's rendered configuration and the values it refuses.

Definition documents render, mount, and set their path together, or not at all.

The chart derives each definition document's path from the document's
presence. A document that renders and mounts while its path is unset is a
silent no-op, and a path set without the document points the service at
nothing, so each document's three parts are asserted together. An operator
file renders and mounts with no meaning the chart knows, under any name the
chart and the service do not read themselves. The schema also refuses every
definition document's path and the retired VM playbook and inventory settings
the service refuses at startup, and the smoke hook selects the smoke checks
that write nothing. The service's migration is the pod's one init container,
over the application's image, data volume, and profile. The SSH key mounts,
from the Secret `sshKey.secretName` names, only when provisioning is real, which
then refuses a missing name; mock provisioning opens no connection, so it mounts
no key and needs no name. The admission core's retention and sweep interval
render into the profile only where a release states them, and both the chart's
schema and the umbrella's refuse anything but a positive integer.
Standard library only: values are written as JSON, which is YAML.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import textwrap
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
UMBRELLA = CHART.parents[1]

_POOLS = {
    "pools": [
        {
            "id": "default",
            "label": "Default Pool",
            "provider": "vm.ansible",
            "provider_config": {"playbook_path": "playbooks/vm-operations.yaml"},
        }
    ]
}
_HOSTS = {
    "hosts": [
        {
            "host_id": "kvm1",
            "pool_id": "default",
            "connection": {
                "kind": "ssh",
                "version": 3,
                "public": {"ssh_host": "10.0.0.5", "key_path": "/home/appuser/.ssh/id_ed25519"},
            },
        }
    ]
}
_CAPACITY = {
    "resources": [
        {
            "resource_id": "compute-kvm1",
            "pool_id": "default",
            "resource_type": "compute.gpu",
            "host_id": "kvm1",
            "capacity": {"gpu_count": 8},
        }
    ]
}

# (definitions key, rendered file, config setting)
_DOCUMENTS = {
    "pools": ("pool-definitions.yaml", "pool_definitions_path"),
    "hosts": ("host-definitions.yaml", "host_definitions_path"),
    "capacity": ("capacity-definitions.yaml", "capacity_definitions_path"),
}
_EXAMPLES = {"pools": _POOLS, "hosts": _HOSTS, "capacity": _CAPACITY}


def _render(values: dict) -> subprocess.CompletedProcess[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as handle:
        json.dump(values, handle)
        handle.flush()
        return subprocess.run(
            ["helm", "template", "provisioning-test", str(CHART), "--values", handle.name],
            check=False,
            capture_output=True,
            text=True,
        )


def _assert_document(manifest: str, key: str, *, present: bool) -> None:
    filename, setting = _DOCUMENTS[key]
    parts = {
        "document": f"  {filename}: |",
        "mount": f"mountPath: /app/config/{filename}",
        "path": f'"{setting}": "/app/config/{filename}"',
    }
    for part, text in parts.items():
        assert (text in manifest) is present, (
            f"{key}: {part} {'missing' if present else 'rendered'}"
        )


def test_empty_definitions_render_no_document_mount_or_path() -> None:
    rendered = _render({})
    assert rendered.returncode == 0, rendered.stderr
    for key in _DOCUMENTS:
        _assert_document(rendered.stdout, key, present=False)


def test_each_definition_renders_its_document_mount_and_path_alone() -> None:
    for key, document in _EXAMPLES.items():
        rendered = _render({"definitions": {key: document}})
        assert rendered.returncode == 0, rendered.stderr
        for other in _DOCUMENTS:
            _assert_document(rendered.stdout, other, present=other == key)


def test_every_definition_renders_together() -> None:
    rendered = _render({"definitions": dict(_EXAMPLES)})
    assert rendered.returncode == 0, rendered.stderr
    for key in _DOCUMENTS:
        _assert_document(rendered.stdout, key, present=True)
    assert "resource_id: compute-kvm1" in rendered.stdout


def test_a_host_definitions_document_renders_verbatim_and_read_only() -> None:
    """The document reaches the service as given, and the mount is read-only."""
    rendered = _render({"definitions": {"hosts": _HOSTS}})
    assert rendered.returncode == 0, rendered.stderr
    document = rendered.stdout.split("  host-definitions.yaml: |\n", 1)
    assert len(document) == 2, "the host document did not render"
    # The ConfigMap ends at the next manifest; the document is its last key here.
    body = document[1].split("\n---", 1)[0]
    assert body.startswith("    hosts:\n")
    for text in ("host_id: kvm1", "pool_id: default", "kind: ssh", "version: 3",
                 "ssh_host: 10.0.0.5", "key_path: /home/appuser/.ssh/id_ed25519"):
        assert text in body, f"{text} missing from the rendered host document"
    assert (
        "mountPath: /app/config/host-definitions.yaml\n"
        "              subPath: host-definitions.yaml\n"
        "              readOnly: true\n"
    ) in rendered.stdout


    python = os.environ.get("PROVISIONING_PYTHON")
    if not python:
        print("skip: PROVISIONING_PYTHON unset; the host definitions parser did not run")
        return
    consume = """
import sys
from compute_provisioning.hosts.definitions import parse_host_definitions
from compute_provisioning_ansible import SSH_CONNECTION_VERSION, SshConnectionCodec

definitions, problems = parse_host_definitions(sys.stdin.read())
assert not problems, problems
(host,) = definitions
assert host.host_id == "kvm1"
assert host.connection.kind == "ssh" and host.connection.version == SSH_CONNECTION_VERSION
connection = SshConnectionCodec().build(host.connection.public, {})
assert connection.public["ssh_host"] == "10.0.0.5"
"""
    loaded = subprocess.run(
        [python, "-c", consume], input=textwrap.dedent(body),
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert loaded.returncode == 0, loaded.stderr


def _config_checksum(manifest: str) -> str:
    (line,) = [line for line in manifest.splitlines() if "checksum/config:" in line]
    return line.split("checksum/config:", 1)[1].strip()


def test_editing_the_host_definitions_changes_the_config_checksum() -> None:
    """A release that edits its host document rolls the pod."""
    before = _render({"definitions": {"hosts": _HOSTS}})
    edited_hosts = json.loads(json.dumps(_HOSTS))
    edited_hosts["hosts"][0]["enabled"] = False
    after = _render({"definitions": {"hosts": edited_hosts}})
    assert before.returncode == 0, before.stderr
    assert after.returncode == 0, after.stderr
    assert _config_checksum(before.stdout) != _config_checksum(after.stdout)


def test_a_configured_definitions_path_is_refused() -> None:
    """The relay path among them: the chart derives it from `definitions.relays`."""
    settings = [setting for _, setting in _DOCUMENTS.values()] + ["relay_definitions_path"]
    for setting in settings:
        rendered = _render({"config": {setting: "/app/config/elsewhere.yaml"}})
        assert rendered.returncode != 0, f"{setting} was accepted"
        assert setting in rendered.stderr


def test_the_retired_inventory_settings_are_refused_and_not_stated() -> None:
    """The service refuses either at startup, whatever its value; the schema
    refuses both before anything renders, and the chart states neither."""
    for setting, value in (
        ("inventory_path", "/opt/inventory/provisioning-hosts.ini"),
        ("inventory_ini", ""),
    ):
        rendered = _render({"config": {setting: value}})
        assert rendered.returncode != 0, f"config.{setting} was accepted"
        assert setting in rendered.stderr
    rendered = _render({})
    assert rendered.returncode == 0, rendered.stderr
    assert "inventory_path" not in rendered.stdout
    assert "inventory_ini" not in rendered.stdout


def test_an_operator_file_renders_verbatim_and_mounts_beside_the_profile() -> None:
    """The chart gives an operator file no meaning: it renders and mounts it,
    and the setting naming it is the operator's own."""
    seed = "pools:\n  - id: gpu-h200\n    label: H200 nodes\n"
    rendered = _render({
        "configFiles": {"pool-seed.yaml": seed},
        "config": {"pool_seed_path": "/app/config/pool-seed.yaml"},
    })
    assert rendered.returncode == 0, rendered.stderr
    assert "  pool-seed.yaml: |\n    pools:\n      - id: gpu-h200\n" in rendered.stdout
    assert 'mountPath: "/app/config/pool-seed.yaml"' in rendered.stdout
    assert '"pool_seed_path": "/app/config/pool-seed.yaml"' in rendered.stdout

    rendered = _render({})
    assert rendered.returncode == 0, rendered.stderr
    assert "pool-seed.yaml" not in rendered.stdout


def test_an_operator_file_keeps_its_exact_content_and_name() -> None:
    """Content with an indented first line and no final newline, and a name
    YAML would otherwise read as a boolean, render as given: Helm parses every
    rendered manifest, so a broken block scalar fails the render."""
    rendered = _render({"configFiles": {"yes": "  indented: 1\nflush: 2"}})
    assert rendered.returncode == 0, rendered.stderr
    assert "  \"yes\": |2-\n      indented: 1\n    flush: 2\n" in rendered.stdout
    assert 'subPath: "yes"' in rendered.stdout


def test_an_operator_file_may_not_take_a_name_the_service_or_chart_reads() -> None:
    """Names the chart mounts itself, and profiles the service would load
    around `config`, are refused; so is a name that is no single file."""
    for name in (
        "pool-definitions.yaml", "host-definitions.yaml", "config-production.yml", "config.yml",
        "config-local.yaml", "../pool-seed.yaml", ".", "..", "..data",
    ):
        rendered = _render({"configFiles": {name: "x: 1\n"}})
        assert rendered.returncode != 0, f"{name} was accepted"
        assert f"invalid propertyName '{name}'" in rendered.stderr, rendered.stderr


def test_the_profile_carries_the_vm_playbook_under_its_domain_name() -> None:
    rendered = _render({})
    assert rendered.returncode == 0, rendered.stderr
    assert (
        '"vm_playbook_path": "/opt/domains/vms/provisioning/iac/ansible/playbooks/'
        'single-tenant/vm-operations.yaml"'
    ) in rendered.stdout
    assert '"playbook_path"' not in rendered.stdout


def test_the_smoke_hook_selects_the_read_only_and_security_checks() -> None:
    """The hook runs every smoke check that writes nothing: the read-only ones
    and the unauthenticated-request refusal."""
    rendered = _render({})
    assert rendered.returncode == 0, rendered.stderr
    hook = rendered.stdout.split("# Source: provisioning/templates/tests/provisioning-smoke-test.yaml", 1)
    assert len(hook) == 2, "the smoke-test hook did not render"
    assert '"helm.sh/hook": test' in hook[1].split("\n---", 1)[0]
    assert (
        "- -m\n        - provisioning_readonly or provisioning_security\n"
        in hook[1].split("\n---", 1)[0]
    )


def _deployment(manifest: str) -> str:
    (deployment,) = [
        document
        for document in manifest.split("\n---")
        if "# Source: provisioning/templates/deployment.yaml" in document
    ]
    return deployment


def _containers(deployment: str, key: str) -> list[str]:
    """Each container under the pod spec's ``key``, as its rendered text."""
    following = deployment.split(f"\n      {key}:\n", 1)
    assert len(following) == 2, f"the Deployment renders no {key}"
    lines = []
    for line in following[1].splitlines():
        if line.strip() and not line.startswith("        "):
            break
        lines.append(line)
    return ("\n" + "\n".join(lines)).split("\n        - name: ")[1:]


def _field(container: str, name: str) -> str:
    (line,) = [
        line for line in container.splitlines() if line.strip().startswith(f"{name}:")
    ]
    return line.split(":", 1)[1].strip()


def test_the_migration_runs_first_from_the_application_image_over_its_database() -> None:
    """The service refuses a database its migration has not brought to its
    chain, so the migration runs as the pod's one init container, from the
    application's image, on the same data volume and configuration profile,
    which is where the database URL is set."""
    for values in ({}, {"mockMode": True, "persistence": {"enabled": True}}):
        rendered = _render(values)
        assert rendered.returncode == 0, rendered.stderr
        deployment = _deployment(rendered.stdout)
        assert deployment.index("\n      initContainers:\n") < deployment.index(
            "\n      containers:\n"
        )
        (migration,) = _containers(deployment, "initContainers")
        (application,) = _containers(deployment, "containers")
        assert migration.startswith("provisioning-migrate\n")
        assert _field(migration, "command") == '["compute-provisioning-migrate"]'
        assert _field(migration, "image") == _field(application, "image")
        data_mount = "- name: data\n              mountPath: /app/data\n"
        profile_mount = (
            "- name: config\n"
            "              mountPath: /app/config/config-production.yml\n"
            "              subPath: config-production.yml\n"
        )
        for container in (migration, application):
            assert data_mount in container
            assert profile_mount in container
        assert '"database_url": "sqlite:////app/data/provisioning.db"' in rendered.stdout


def test_the_pod_takes_no_service_link_variables() -> None:
    """Kubernetes' variables for a Service named `provisioning…` would land in the
    service's `PROVISIONING_` override layer: a release of that name would hand the
    service its own Service's `PROVISIONING_PORT`, a URL, as its port."""
    deployment = _deployment(_render({}).stdout)
    assert "      enableServiceLinks: false" in deployment.splitlines(), deployment


def test_the_pod_environment_only_selects_the_profiles_it_loads() -> None:
    """Every setting is in a mounted profile, so each container's environment holds
    the resolver variables alone."""
    for values in ({}, {"mockMode": True}):
        rendered = _render(values)
        assert rendered.returncode == 0, rendered.stderr
        deployment = _deployment(rendered.stdout)
        assert "envFrom:" not in deployment
        containers = [
            *_containers(deployment, "initContainers"), *_containers(deployment, "containers"),
        ]
        assert len(containers) == 2
        for container in containers:
            environment = container.split("\n          env:\n", 1)[1].split("\n          volumeMounts:")[0]
            names = [
                line.strip().removeprefix("- name: ")
                for line in environment.splitlines() if line.strip().startswith("- name: ")
            ]
            assert names == ["ACTIVE_PROFILES", "CONFIG_DIRECTORY"], container


def test_the_retired_playbook_setting_is_refused() -> None:
    """The service refuses ``playbook_path`` at startup; the schema refuses it
    before anything renders, so a stale values file never reaches a pod."""
    rendered = _render({"config": {"playbook_path": "/opt/vm-operations.yaml"}})
    assert rendered.returncode != 0, "config.playbook_path was accepted"
    assert "playbook_path" in rendered.stderr
    assert "vm_playbook_path" not in rendered.stderr


_SSH_KEY_MOUNT = (
    "- name: ssh-key\n"
    "              mountPath: /home/appuser/.ssh/id_ed25519\n"
    "              subPath: id_ed25519\n"
    "              readOnly: true\n"
)


def _ssh_key_volume(secret_name: str) -> str:
    return (
        "- name: ssh-key\n"
        "          secret:\n"
        f"            secretName: {secret_name}\n"
        "            defaultMode: 0400"
    )


def test_mock_provisioning_mounts_no_ssh_key_and_needs_no_secret_name() -> None:
    """The mock runner opens no connection, so a release running it mounts no
    key and names no Secret for one, whether its name is the default, empty, or
    absent."""
    for ssh_key in ({}, {"secretName": ""}, {"secretName": None}):
        rendered = _render({"mockMode": True, "sshKey": ssh_key})
        assert rendered.returncode == 0, (ssh_key, rendered.stderr)
        deployment = _deployment(rendered.stdout)
        for text in ("ssh-key", "id_ed25519", "arkhai-provisioning-ssh"):
            assert text not in deployment, (ssh_key, text)


def test_real_provisioning_mounts_the_ssh_key_from_its_secret() -> None:
    """Without mockMode the application container mounts `id_ed25519` from the
    Secret `sshKey.secretName` names, read-only and owner-readable; the
    migration connects to no host and mounts none."""
    for values, secret_name in (
        ({}, "arkhai-provisioning-ssh"),
        ({"mockMode": False, "sshKey": {"secretName": "site-ssh"}}, "site-ssh"),
    ):
        rendered = _render(values)
        assert rendered.returncode == 0, rendered.stderr
        deployment = _deployment(rendered.stdout)
        (migration,) = _containers(deployment, "initContainers")
        (application,) = _containers(deployment, "containers")
        assert _SSH_KEY_MOUNT in application, values
        assert "ssh-key" not in migration, values
        assert _ssh_key_volume(secret_name) in deployment, values


def test_real_provisioning_refuses_a_missing_ssh_key_secret_name() -> None:
    """An empty or absent name is refused by the schema before anything
    renders, naming the value, rather than rendering a volume no Secret backs."""
    for ssh_key, refusal in (
        ({"secretName": ""}, "at '/sshKey/secretName': minLength"),
        ({"secretName": None}, "at '/sshKey': missing property 'secretName'"),
    ):
        for values in ({"sshKey": ssh_key}, {"mockMode": False, "sshKey": ssh_key}):
            rendered = _render(values)
            assert rendered.returncode != 0, f"{values} was accepted"
            assert refusal in rendered.stderr, (values, rendered.stderr)


_ADMISSION_KEYS = ("recorded_outcome_retention_seconds", "replay_prune_interval_seconds")
_REFUSED_ADMISSION_VALUES = (0, -1, "a-day", 1.5)


_CREDENTIAL_FILE = "/var/run/secrets/arkhai/provisioning-identity/credential"
_CREDENTIAL_MOUNT = (
    "- name: provisioning-identity\n"
    '              mountPath: "/var/run/secrets/arkhai/provisioning-identity"\n'
    "              readOnly: true\n"
)


def _credential_volume(secret_name: str, key: str) -> str:
    return (
        "- name: provisioning-identity\n"
        "          secret:\n"
        f'            secretName: "{secret_name}"\n'
        "            items:\n"
        f'              - key: "{key}"\n'
        '                path: "credential"\n'
    )


def test_the_credential_secret_mounts_read_only_and_its_path_is_rendered() -> None:
    """The marketplace-identity requirement that a deployment mounting the
    credential from a Secret renders the path from the mount: from the existing
    `identity.credentialSecret`, the application container mounts its key
    read-only, the profile's `identity` is the principal and the mounted file,
    and no container's environment carries the retired variable. The migration
    reads only the database settings and mounts none."""
    for values, (secret_name, key) in (
        ({}, ("arkhai-provisioning-identity", "credential")),
        ({"identity": {"credentialSecret": {"name": "site-identity", "key": "signer"}}}, ("site-identity", "signer")),
    ):
        rendered = _render(values)
        assert rendered.returncode == 0, rendered.stderr
        deployment = _deployment(rendered.stdout)
        (migration,) = _containers(deployment, "initContainers")
        (application,) = _containers(deployment, "containers")
        assert _CREDENTIAL_MOUNT in application, values
        assert "provisioning-identity" not in migration, values
        assert _credential_volume(secret_name, key) in deployment, values
        assert "ARKHAI_IDENTITY_CREDENTIAL" not in rendered.stdout, values
        assert _profile(rendered.stdout)["identity"] == {
            "scheme": "eip191",
            "identifier": "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
            "credential_file": _CREDENTIAL_FILE,
        }


def test_a_stated_credential_path_is_refused() -> None:
    """The chart derives the path from its mount, so a values file stating one
    beside it is refused before anything renders rather than silently replaced."""
    rendered = _render({"config": {"identity": {"credential_file": "/etc/other"}}})
    assert rendered.returncode != 0, "config.identity.credential_file was accepted"
    assert "/config/identity/credential_file" in rendered.stderr


def _profile(manifest: str) -> dict:
    """The ``config-production.yml`` document the chart's ConfigMap renders."""
    body = manifest.split("  config-production.yml: |\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return json.loads("\n".join(lines))


def test_the_admission_settings_render_into_the_profile_only_where_stated() -> None:
    stated = _render({"config": {"authenticated_requests": {
        "recorded_outcome_retention_seconds": 3600, "replay_prune_interval_seconds": 600,
    }}})
    one = _render({"config": {"authenticated_requests": {"replay_prune_interval_seconds": 600}}})
    unstated = _render({})
    for rendered in (stated, one, unstated):
        assert rendered.returncode == 0, rendered.stderr

    assert _profile(stated.stdout)["authenticated_requests"] == {
        "recorded_outcome_retention_seconds": 3600, "replay_prune_interval_seconds": 600,
    }
    assert _profile(one.stdout)["authenticated_requests"] == {"replay_prune_interval_seconds": 600}
    assert "authenticated_requests" not in _profile(unstated.stdout)


def test_an_admission_setting_that_is_not_a_positive_integer_is_refused_by_the_schema() -> None:
    for key in _ADMISSION_KEYS:
        for value in _REFUSED_ADMISSION_VALUES:
            rendered = _render({"config": {"authenticated_requests": {key: value}}})
            assert rendered.returncode != 0, f"{key}={value!r} was accepted"
            assert key in rendered.stderr, rendered.stderr
    rendered = _render({"config": {"authenticated_requests": {"retention_seconds": 3600}}})
    assert rendered.returncode != 0, "an unknown admission key was accepted"
    assert "retention_seconds" in rendered.stderr, rendered.stderr


def test_the_umbrella_schema_refuses_an_admission_setting_that_is_not_a_positive_integer() -> None:
    values = UMBRELLA / "values.yaml"
    for key in _ADMISSION_KEYS:
        for value in _REFUSED_ADMISSION_VALUES:
            with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
                json.dump({"provisioning": {"config": {"authenticated_requests": {key: value}}}}, handle)
                handle.flush()
                refused = subprocess.run(
                    ["helm", "template", "umbrella", str(UMBRELLA), "--values", str(values),
                     "--values", handle.name],
                    check=False, capture_output=True, text=True,
                )
            assert refused.returncode != 0, f"{key}={value!r} was accepted"
            assert f"at '/provisioning/config/authenticated_requests/{key}'" in refused.stderr, (
                refused.stderr
            )


if __name__ == "__main__":
    test_empty_definitions_render_no_document_mount_or_path()
    test_each_definition_renders_its_document_mount_and_path_alone()
    test_every_definition_renders_together()
    test_a_host_definitions_document_renders_verbatim_and_read_only()
    test_editing_the_host_definitions_changes_the_config_checksum()
    test_a_configured_definitions_path_is_refused()
    test_the_retired_inventory_settings_are_refused_and_not_stated()
    test_an_operator_file_renders_verbatim_and_mounts_beside_the_profile()
    test_an_operator_file_keeps_its_exact_content_and_name()
    test_an_operator_file_may_not_take_a_name_the_service_or_chart_reads()
    test_the_profile_carries_the_vm_playbook_under_its_domain_name()
    test_the_smoke_hook_selects_the_read_only_and_security_checks()
    test_the_migration_runs_first_from_the_application_image_over_its_database()
    test_the_pod_takes_no_service_link_variables()
    test_the_pod_environment_only_selects_the_profiles_it_loads()
    test_the_retired_playbook_setting_is_refused()
    test_mock_provisioning_mounts_no_ssh_key_and_needs_no_secret_name()
    test_real_provisioning_mounts_the_ssh_key_from_its_secret()
    test_real_provisioning_refuses_a_missing_ssh_key_secret_name()
    test_the_credential_secret_mounts_read_only_and_its_path_is_rendered()
    test_a_stated_credential_path_is_refused()
    test_the_admission_settings_render_into_the_profile_only_where_stated()
    test_an_admission_setting_that_is_not_a_positive_integer_is_refused_by_the_schema()
    test_the_umbrella_schema_refuses_an_admission_setting_that_is_not_a_positive_integer()
    print("provisioning chart render checks passed")
