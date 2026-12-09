"""The registry chart's migration init container.

The registry refuses a database `registry-migrate` has not brought to its
script head, so the command runs as the pod's one init container: from the
application's image, with the application's resolver variables and profile
files, which name the database, over the same data volume at the same path,
before the application container, which runs the application alone. Both
instances of the chart render it — the `registry` instance and its
`api-credits-registry` alias — and a disabled instance renders nothing. The
admission core's retention and sweep interval render into the registry's profile
only where a release states them, and the values schema refuses anything but a
positive integer. The account issuers, keyed by issuer so an overlay changes one,
always render into the profile, the ConfigMap, as public configuration: an empty
list by default, and in no other document. RFQs render on by default, with
introduction custody's keyset mounted read-only into the application container
alone from the Secret key ``rfqs.keysetSecret`` names; on with no Secret name is
refused at render, by the chart's schema alone and by the umbrella's, and off
renders no mount. Standard library only: values are written as JSON, which is YAML.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
UMBRELLA = CHART.parents[1]


def _helm_template(release: str, chart: Path, values: dict, *files: Path) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(values, handle)
        handle.flush()
        command = ["helm", "template", release, str(chart)]
        for path in (*files, Path(handle.name)):
            command += ["--values", str(path)]
        rendered = subprocess.run(command, check=False, capture_output=True, text=True)
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _source(document: str) -> list[str]:
    """The path parts of a rendered document's ``# Source:`` line."""
    for line in document.splitlines():
        if line.startswith("# Source: "):
            return line.removeprefix("# Source: ").split("/")
    return []


def _deployment(manifest: str, chart: str) -> str:
    deployments = [
        document
        for document in manifest.split("\n---")
        if _source(document)[-3:] == [chart, "templates", "deployment.yaml"]
    ]
    assert len(deployments) == 1, f"{len(deployments)} {chart} Deployments rendered"
    return deployments[0]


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
        line for line in container.splitlines() if line.startswith(f"          {name}:")
    ]
    return line.split(":", 1)[1].strip()


def _block(container: str, name: str) -> str:
    """The text of the container's ``name:`` list, without its key line."""
    following = container.split(f"\n          {name}:\n", 1)
    assert len(following) == 2, f"the container renders no {name}"
    lines = []
    for line in following[1].splitlines():
        if not line.startswith("            "):
            break
        lines.append(line)
    return "\n".join(lines)


def _mounts(container: str) -> list[str]:
    return [
        "- " + entry.strip()
        for entry in _block(container, "volumeMounts").split("- ")[1:]
    ]


def _data_mount(mount_path: str) -> str:
    return f'- name: arkhai-data\n              mountPath: "{mount_path}"'


def _assert_migration_first(deployment: str, mount_path: str) -> None:
    assert deployment.index("\n      initContainers:\n") < deployment.index(
        "\n      containers:\n"
    )
    (migration,) = _containers(deployment, "initContainers")
    (application,) = _containers(deployment, "containers")
    assert migration.startswith("migrate\n"), migration
    assert _field(migration, "command") == '["registry-migrate"]'
    assert _field(migration, "image") == _field(application, "image")
    assert _field(migration, "imagePullPolicy") == _field(application, "imagePullPolicy")
    assert _block(migration, "env") == _block(application, "env")
    # The data volume at the application's path, and every profile file the
    # application reads; the signer credential and custody's keyset the
    # migration does not read.
    data = _data_mount(mount_path)
    assert data in migration and data in application
    migration_mounts = _mounts(migration)
    application_mounts = _mounts(application)
    assert set(migration_mounts) < set(application_mounts)
    assert {
        m for m in application_mounts
        if "registry-identity" not in m and "introduction-custody-keyset" not in m
    } == set(migration_mounts)
    assert any("config-production.env" in m for m in migration_mounts)
    # The application container runs the application alone.
    command = _block(application, "command")
    assert "core_registry.main:app" in command and "registry-migrate" not in command


def test_the_migration_runs_first_from_the_application_image_over_its_database() -> None:
    for values in (
        {},
        {"persistence": {"enabled": False}},
        {"persistence": {"mountPath": "/data/registry"}},
    ):
        deployment = _deployment(
            _helm_template("registry-test", CHART, values), "registry"
        )
        mount = values.get("persistence", {}).get("mountPath", "/var/lib/arkhai-registry")
        _assert_migration_first(deployment, mount)


def test_the_migration_reads_the_secret_profile_the_application_reads() -> None:
    """A secret profile may state the database URL, so the migration mounts it
    and lists it in its profiles exactly as the application does."""
    values = {"secretProfile": {"secretName": "registry-keys", "profile": "keys"}}
    deployment = _deployment(_helm_template("registry-test", CHART, values), "registry")
    _assert_migration_first(deployment, "/var/lib/arkhai-registry")
    (migration,) = _containers(deployment, "initContainers")
    assert '"/app/config/config-keys.env"' in migration
    assert '"production,keys"' in _block(migration, "env")


def test_each_instance_renders_its_migration_and_a_disabled_one_renders_nothing() -> None:
    values = UMBRELLA / "values.yaml"
    enabled = _helm_template(
        "umbrella", UMBRELLA, {"api-credits-registry": {"enabled": True}}, values
    )
    for chart in ("registry", "api-credits-registry"):
        _assert_migration_first(
            _deployment(enabled, chart), "/var/lib/arkhai-registry"
        )
    disabled = _helm_template(
        "umbrella", UMBRELLA, {"api-credits-registry": {"enabled": False}}, values
    )
    assert not [
        document
        for document in disabled.split("\n---")
        if "api-credits-registry" in _source(document)
    ]
    _assert_migration_first(_deployment(disabled, "registry"), "/var/lib/arkhai-registry")


def _profile(manifest: str) -> str:
    """The ``config-production.env`` the chart's ConfigMap renders."""
    (configmap,) = [
        document
        for document in manifest.split("\n---")
        if _source(document)[-2:] == ["templates", "configmap.yaml"]
    ]
    return configmap.split("config-production.env: |", 1)[1]


_RETENTION = "AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS"
_SWEEP = "AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS"


def test_the_retention_and_sweep_interval_render_only_where_stated() -> None:
    stated = _profile(
        _helm_template(
            "registry-test",
            CHART,
            {"config": {"authenticatedRequests": {
                "recordedOutcomeRetentionSeconds": 3600, "replayPruneIntervalSeconds": 600,
            }}},
        )
    )
    unstated = _profile(_helm_template("registry-test", CHART, {}))

    assert f"{_RETENTION}='3600'" in stated and f"{_SWEEP}='600'" in stated
    assert _RETENTION not in unstated and _SWEEP not in unstated


def test_a_stated_zero_renders_for_the_registry_to_refuse() -> None:
    """The chart's own schema types only what the chart mounts, so a stated zero
    reaches the profile, where the registry's settings refuse it, rather than
    vanishing into the default."""
    stated = _profile(
        _helm_template("registry-test", CHART, {"config": {"authenticatedRequests": {"replayPruneIntervalSeconds": 0}}})
    )

    assert f"{_SWEEP}='0'" in stated


def test_a_setting_that_is_not_a_positive_integer_is_refused_by_the_schema() -> None:
    values = UMBRELLA / "values.yaml"
    for key in ("recordedOutcomeRetentionSeconds", "replayPruneIntervalSeconds"):
        for value in (0, "a-day"):
            with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
                json.dump({"registry": {"config": {"authenticatedRequests": {key: value}}}}, handle)
                handle.flush()
                refused = subprocess.run(
                    ["helm", "template", "umbrella", str(UMBRELLA), "--values", str(values), "--values", handle.name],
                    check=False, capture_output=True, text=True,
                )
            assert refused.returncode != 0
            assert key in refused.stderr, refused.stderr


# The identity kit's development account issuer, a public development fixture,
# never for a public network.
_ISSUER = {
    "issuer": "https://accounts.example.net",
    "audience": "urn:arkhai:market",
    "keys": [
        {"kty": "OKP", "crv": "Ed25519", "kid": "development-2026-12-a",
         "x": "KC3b4dm2N575QvchJOvTJlCX_RAwpMGXVXGsfKjsMcg"},
    ],
    "max_lifetime_seconds": 2100,
}


def _issuers_line(profile: str) -> str:
    (line,) = [line.strip() for line in profile.splitlines() if line.strip().startswith("REGISTRY_ACCOUNT_ISSUERS=")]
    return line


def test_no_account_issuer_renders_an_empty_list_by_default() -> None:
    assert _issuers_line(_profile(_helm_template("registry-test", CHART, {}))) == "REGISTRY_ACCOUNT_ISSUERS='[]'"


def _keyed(*entries: dict) -> dict:
    """Issuer entries as the chart takes them, keyed by issuer."""
    return {entry["issuer"]: {key: value for key, value in entry.items() if key != "issuer"} for entry in entries}


def test_account_issuers_render_as_given_in_the_registry_configmap_alone() -> None:
    """The issuers are public configuration: rendered as given into the registry's
    profile, and in plain text into no other document of the release; the chart
    renders no Secret. The registry's own loader reads a rendered list in the
    umbrella's ``test_the_rendered_registry_profile_loads_with_the_registry_loader``."""
    manifest = _helm_template(
        "umbrella", UMBRELLA, {"registry": {"config": {"accountIssuers": _keyed(_ISSUER)}}}, UMBRELLA / "values.yaml"
    )

    carrying = [document for document in manifest.split("\n---") if _ISSUER["keys"][0]["x"] in document]
    assert [_source(document)[-4:] for document in carrying] == [["charts", "registry", "templates", "configmap.yaml"]]
    assert "\nkind: ConfigMap\n" in carrying[0]
    line = _issuers_line(carrying[0].split("config-production.env: |", 1)[1])
    assert json.loads(line.removeprefix("REGISTRY_ACCOUNT_ISSUERS='").removesuffix("'")) == [_ISSUER]


def test_an_overlay_changes_one_issuer_and_null_removes_one() -> None:
    other = {**_ISSUER, "issuer": "https://accounts.example.org"}
    rotated = {"kty": "OKP", "crv": "Ed25519", "kid": "development-2026-12-b",
               "x": "WLCcBaRaK8ot8aADIn5XjdGwIE8CHQW2EnSb28-zWQ8"}
    with tempfile.NamedTemporaryFile("w", suffix=".json") as base:
        json.dump({"config": {"accountIssuers": _keyed(_ISSUER, other)}}, base)
        base.flush()
        overlay = {"config": {"accountIssuers": {
            _ISSUER["issuer"]: {"keys": [*_ISSUER["keys"], rotated]},
            other["issuer"]: None,
        }}}
        line = _issuers_line(_profile(_helm_template("registry-test", CHART, overlay, Path(base.name))))

    assert json.loads(line.removeprefix("REGISTRY_ACCOUNT_ISSUERS='").removesuffix("'")) == [
        {**_ISSUER, "keys": [*_ISSUER["keys"], rotated]}
    ]


_KEYSET_FILE = "/var/run/secrets/arkhai/introduction-custody/keyset"
_KEYSET_MOUNT = (
    '- name: introduction-custody-keyset\n'
    '              mountPath: /var/run/secrets/arkhai/introduction-custody\n'
    '              readOnly: true'
)


def _volume(deployment: str, name: str) -> str | None:
    """The rendered text of the pod's volume ``name``, or ``None``."""
    volumes = deployment.split("\n      volumes:\n", 1)[1]
    for entry in volumes.split("\n        - name: ")[1:]:
        if entry.split("\n", 1)[0] == name:
            return entry
    return None


def test_rfqs_render_on_by_default_with_the_keyset_mounted_into_the_application_alone() -> None:
    manifest = _helm_template("registry-test", CHART, {})
    profile = _profile(manifest)
    deployment = _deployment(manifest, "registry")
    (migration,) = _containers(deployment, "initContainers")
    (application,) = _containers(deployment, "containers")

    assert "REGISTRY_RFQS_ENABLED='true'" in profile
    assert f"REGISTRY_INTRODUCTION_CUSTODY_KEYSET_FILE='{_KEYSET_FILE}'" in profile
    assert _KEYSET_MOUNT in _mounts(application)
    assert not any("introduction-custody" in m for m in _mounts(migration))
    volume = _volume(deployment, "introduction-custody-keyset")
    assert volume is not None
    assert 'secretName: "arkhai-registry-introduction-custody"' in volume
    assert '- key: "keyset"\n                path: keyset' in volume


def test_a_named_keyset_secret_is_the_one_mounted() -> None:
    deployment = _deployment(
        _helm_template("registry-test", CHART, {"rfqs": {"keysetSecret": {"name": "operator-keyset", "key": "tink.json"}}}),
        "registry",
    )
    volume = _volume(deployment, "introduction-custody-keyset")
    assert 'secretName: "operator-keyset"' in volume
    assert '- key: "tink.json"\n                path: keyset' in volume


def test_rfqs_off_render_no_keyset_setting_and_no_mount() -> None:
    for values in ({"rfqs": {"enabled": False}}, {"rfqs": {"enabled": False, "keysetSecret": None}}):
        manifest = _helm_template("registry-test", CHART, values)
        profile = _profile(manifest)
        deployment = _deployment(manifest, "registry")

        assert "REGISTRY_RFQS_ENABLED='false'" in profile
        assert "REGISTRY_INTRODUCTION_CUSTODY_KEYSET_FILE" not in profile
        assert "introduction-custody" not in deployment


def _refusal(chart: Path, values: dict, *files: Path) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(values, handle)
        handle.flush()
        command = ["helm", "template", "refused", str(chart)]
        for path in (*files, Path(handle.name)):
            command += ["--values", str(path)]
        refused = subprocess.run(command, check=False, capture_output=True, text=True)
    assert refused.returncode != 0, "rendered RFQs on with no keyset Secret"
    return refused.stderr


def test_rfqs_on_without_a_keyset_secret_are_refused_naming_the_value() -> None:
    for rfqs in ({"keysetSecret": {"name": ""}}, {"keysetSecret": {"name": None}}, {"keysetSecret": None}):
        assert "keysetSecret" in _refusal(CHART, {"rfqs": rfqs})
        for instance in ("registry", "api-credits-registry"):
            refusal = _refusal(
                UMBRELLA, {instance: {"enabled": True, "rfqs": rfqs}}, UMBRELLA / "values.yaml"
            )
            # The umbrella's own schema names the instance's path; the
            # subchart's, refusing too, names only ``/rfqs``.
            assert f"/{instance}/rfqs" in refusal and "keysetSecret" in refusal, refusal


if __name__ == "__main__":
    test_the_migration_runs_first_from_the_application_image_over_its_database()
    test_the_migration_reads_the_secret_profile_the_application_reads()
    test_each_instance_renders_its_migration_and_a_disabled_one_renders_nothing()
    test_the_retention_and_sweep_interval_render_only_where_stated()
    test_a_stated_zero_renders_for_the_registry_to_refuse()
    test_a_setting_that_is_not_a_positive_integer_is_refused_by_the_schema()
    test_no_account_issuer_renders_an_empty_list_by_default()
    test_account_issuers_render_as_given_in_the_registry_configmap_alone()
    test_an_overlay_changes_one_issuer_and_null_removes_one()
    test_rfqs_render_on_by_default_with_the_keyset_mounted_into_the_application_alone()
    test_a_named_keyset_secret_is_the_one_mounted()
    test_rfqs_off_render_no_keyset_setting_and_no_mount()
    test_rfqs_on_without_a_keyset_secret_are_refused_naming_the_value()
    print("registry chart render checks passed")
