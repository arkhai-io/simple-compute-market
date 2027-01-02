"""Every chart's workload pods carry the release's pod labels; its Helm test pods do not.

The deployment-state requirement "Every chart takes a pod-labels value", rendered:
the umbrella's two topology releases with ``global.podLabels``, every workload
template rendered among them, label every workload pod and no Helm test pod; the
provisioning and bare-metal storefront charts rendered alone take ``podLabels``; a
chart's own ``podLabels`` wins over a global key; a parent chart other than the
umbrella, ``helm/fixtures/stand-in-parent/``, reaches its subchart's pods with
``global.podLabels``; a key naming a selector label fails the render, naming the
key; and the default renders carry no label beyond their selector labels. Values
are written as JSON, which is YAML, and the rendered text is read back line by
line. Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

UMBRELLA = Path(__file__).resolve().parents[1]
CHARTS = UMBRELLA / "charts"
STAND_IN_PARENT = UMBRELLA / "fixtures" / "stand-in-parent"

REVISION_KEY = "arkhai.io/source-revision"
REVISION = "0123456789abcdef0123456789abcdef01234567"

# The umbrella's two topology releases: release one with every chart it can
# enable beside the VM storefront, and release two, the bare-metal storefront
# beside its own provisioning service.
RELEASE_ONE = (
    ("release-one", (UMBRELLA / "values.yaml", UMBRELLA / "local-values.yaml")),
    {"api-credits-registry": {"enabled": True}, "dev-env": {"mailpit": {"enabled": True}}},
)
RELEASE_TWO = (
    ("release-two", (UMBRELLA / "values.yaml", UMBRELLA / "bare-metal-release-values.yaml")),
    {},
)

#: Every template that renders a workload pod, by its path under the umbrella's
#: charts. The two releases together render each, so a workload template that
#: stops rendering, or a new one, fails here rather than going unchecked.
WORKLOAD_TEMPLATES = {
    "bare-metal-storefront/templates/deployment.yaml",
    "dev-env/templates/deployment.yaml",
    "dev-env/templates/mailpit.yaml",
    "mediation-lane-double/templates/deployment.yaml",
    "payments-lane-double/templates/deployment.yaml",
    "provisioning/templates/deployment.yaml",
    "registry/templates/deployment.yaml",
    # The registry chart again, under the alias of release one's second registry.
    "api-credits-registry/templates/deployment.yaml",
    "storefront/templates/deployment.yaml",
}

_TEST_HOOK = re.compile(r'^\s+"?helm\.sh/hook"?: "?test"?$', re.MULTILINE)
_POD_KINDS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob"}


def _helm(*arguments: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["helm", *arguments], check=False, capture_output=True, text=True, env=env)


def _render(chart: Path, release: str, values: tuple[Path, ...] = (), overlay: dict | None = None,
            env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(overlay or {}, handle)
        handle.flush()
        command = ["template", release, str(chart)]
        for path in (*values, Path(handle.name)):
            command += ["--values", str(path)]
        return _helm(*command, env=env)


def _release(release: tuple, overlay: dict | None = None) -> subprocess.CompletedProcess[str]:
    (name, values), base = release
    return _render(UMBRELLA, name, values, _merged(base, overlay or {}))


def _merged(base: dict, overlay: dict) -> dict:
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merged(merged[key], value)
        else:
            merged[key] = value
    return merged


def _ok(rendered: subprocess.CompletedProcess[str]) -> str:
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _documents(manifest: str) -> list[list[str]]:
    return [document.splitlines() for document in manifest.split("\n---\n")]


def _scalar(lines: list[str], key: str) -> str | None:
    """The value of the top-level ``key: value`` line in a document."""
    return next((line.split(": ", 1)[1].strip('"') for line in lines if line.startswith(f"{key}: ")), None)


def _mapping_under(lines: list[str], path: tuple[str, ...]) -> dict[str, str]:
    """The ``key: value`` lines nested under the block ``path`` names, each element
    one level deeper than the last, with any quotes around a key or value removed."""
    index = -1
    for depth, header in enumerate(path):
        wanted = " " * (2 * depth) + header + ":"
        index = next(position for position in range(index + 1, len(lines)) if lines[position] == wanted)
    indent = " " * (2 * len(path))
    mapping = {}
    for line in lines[index + 1 :]:
        if not line.startswith(indent) or line.startswith(indent + " "):
            break
        key, value = line.strip().split(": ", 1)
        mapping[key.strip('"')] = value.strip('"')
    return mapping


def _source(lines: list[str]) -> str:
    source = next(line for line in lines if line.startswith("# Source: "))
    return source.split("/charts/", 1)[1] if "/charts/" in source else source.removeprefix("# Source: ")


def _pods(manifest: str) -> tuple[dict[str, tuple[str, dict[str, str], dict[str, str]]], dict[str, dict[str, str]]]:
    """Every workload pod a manifest renders — each Deployment's pod template, by
    the Deployment's name, as its template's path, its selector, and its pod's
    labels — and every Helm test pod's labels, by the pod's name. Any other kind
    that runs a pod fails, so none escapes the checks."""
    workloads, tests = {}, {}
    for lines in _documents(manifest):
        kind = _scalar(lines, "kind")
        if kind not in _POD_KINDS:
            continue
        name = next(line.split(": ", 1)[1].strip('"') for line in lines if line.startswith("  name: "))
        if kind == "Deployment":
            workloads[name] = (
                _source(lines),
                _mapping_under(lines, ("spec", "selector", "matchLabels")),
                _mapping_under(lines, ("spec", "template", "metadata", "labels")),
            )
        elif kind == "Pod" and _TEST_HOOK.search("\n".join(lines)):
            tests[name] = _mapping_under(lines, ("metadata", "labels"))
        else:
            raise AssertionError(f"{kind}/{name} runs a pod these tests do not read")
    return workloads, tests


def _global(labels: dict[str, str]) -> dict:
    return {"global": {"podLabels": labels}}


def test_the_umbrella_labels_every_workload_pod_and_no_test_pod() -> None:
    """"The umbrella is installed with a source revision": every workload pod of
    every enabled subchart carries the label, after its selector labels, and no
    Helm test pod does."""
    rendered = set()
    for release in (RELEASE_ONE, RELEASE_TWO):
        manifest = _ok(_release(release, _global({REVISION_KEY: REVISION})))
        workloads, tests = _pods(manifest)
        assert workloads and tests, (release[0][0], sorted(workloads), sorted(tests))
        for name, (template, selector, labels) in workloads.items():
            rendered.add(template)
            assert labels == {**selector, REVISION_KEY: REVISION}, (name, labels)
        for name, labels in tests.items():
            assert REVISION_KEY not in labels, (name, labels)
    assert rendered == WORKLOAD_TEMPLATES, sorted(rendered ^ WORKLOAD_TEMPLATES)


def _chart_alone(chart: str, values: tuple[Path, ...] = ()) -> None:
    manifest = _ok(_render(CHARTS / chart, f"{chart}-alone", values, {"podLabels": {REVISION_KEY: REVISION}}))
    workloads, tests = _pods(manifest)
    assert workloads and tests, chart
    for name, (_, selector, labels) in workloads.items():
        assert labels == {**selector, REVISION_KEY: REVISION}, (chart, name, labels)
    for name, labels in tests.items():
        assert REVISION_KEY not in labels, (chart, name, labels)


def test_the_provisioning_chart_alone_takes_its_pod_labels() -> None:
    """"A subchart is installed alone", for the provisioning chart."""
    _chart_alone("provisioning")


def test_the_bare_metal_storefront_chart_alone_takes_its_pod_labels() -> None:
    """"A subchart is installed alone", for the bare-metal storefront chart, with
    its production example."""
    chart = CHARTS / "bare-metal-storefront"
    _chart_alone("bare-metal-storefront", (chart / "examples" / "production-values.yaml",))


def test_a_charts_own_pod_labels_win_over_a_global_key() -> None:
    """A chart's own ``podLabels`` wins over ``global.podLabels`` on a key both
    set, and only for its own pods; a global key it does not set still reaches
    them."""
    overlay = _merged(
        _global({REVISION_KEY: REVISION, "example.org/team": "global"}),
        {"provisioning": {"podLabels": {"example.org/team": "provisioning"}}},
    )
    workloads, _ = _pods(_ok(_release(RELEASE_ONE, overlay)))
    for name, (template, _, labels) in workloads.items():
        team = "provisioning" if template.startswith("provisioning/") else "global"
        assert labels.get("example.org/team") == team, (name, labels)
        assert labels.get(REVISION_KEY) == REVISION, (name, labels)

    alone = _render(CHARTS / "provisioning", "provisioning-alone", (), {
        **_global({"example.org/team": "global"}),
        "podLabels": {"example.org/team": "provisioning"},
    })
    for name, (_, _, labels) in _pods(_ok(alone))[0].items():
        assert labels.get("example.org/team") == "provisioning", (name, labels)


def test_a_subchart_under_another_parent_takes_its_global_pod_labels() -> None:
    """"A subchart is installed under another parent": the stand-in parent takes
    the provisioning chart as a ``file://`` dependency, which Helm builds into it
    as it would for a deployer's chart, and sets ``global.podLabels``. The
    fixture and the chart it depends on are copied, at the same relative paths,
    into a scratch directory, so the build writes nothing beside the sources."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        parent = root / "fixtures" / STAND_IN_PARENT.name
        shutil.copytree(STAND_IN_PARENT, parent)
        shutil.copytree(CHARTS / "provisioning", root / "charts" / "provisioning",
                        ignore=shutil.ignore_patterns("__pycache__"))
        env = {
            **os.environ,
            "HELM_CACHE_HOME": str(root / "helm" / "cache"),
            "HELM_CONFIG_HOME": str(root / "helm" / "config"),
            "HELM_DATA_HOME": str(root / "helm" / "data"),
        }
        built = _helm("dependency", "build", str(parent), env=env)
        assert built.returncode == 0, built.stderr
        manifest = _ok(_render(parent, "stand-in", env=env))
    workloads, tests = _pods(manifest)
    assert {template for template, _, _ in workloads.values()} == {"provisioning/templates/deployment.yaml"}
    for name, (_, selector, labels) in workloads.items():
        assert labels == {**selector, REVISION_KEY: REVISION}, (name, labels)
    assert tests
    for name, labels in tests.items():
        assert REVISION_KEY not in labels, (name, labels)


def _refused_naming(rendered: subprocess.CompletedProcess[str], key: str) -> None:
    assert rendered.returncode != 0, f"{key} rendered"
    assert f"podLabels: {key} is a selector label" in rendered.stderr, rendered.stderr


def test_a_pod_label_naming_a_selector_label_fails_the_render() -> None:
    """"A pod label collides with a selector label": rendering fails and names the
    key — a chart's own key, a global one, and the VM storefront's per-agent
    component, which its selector also uses."""
    for key in ("app.kubernetes.io/name", "app.kubernetes.io/instance"):
        _refused_naming(_render(CHARTS / "provisioning", "provisioning-alone", (), {"podLabels": {key: "x"}}), key)
        _refused_naming(_release(RELEASE_ONE, _global({key: "x"})), key)
    component = "app.kubernetes.io/component"
    _refused_naming(_release(RELEASE_ONE, {"storefront": {"podLabels": {component: "x"}}}), component)
    _refused_naming(_release(RELEASE_TWO, {"bare-metal-storefront": {"podLabels": {component: "x"}}}), component)
    # A component label is no selector label of the provisioning chart's pods.
    _ok(_render(CHARTS / "provisioning", "provisioning-alone", (), {"podLabels": {component: "x"}}))


#: The charts with a values schema, each of which admits ``podLabels`` and
#: ``global.podLabels`` as maps of strings only.
SCHEMA_CHARTS = (
    "bare-metal-storefront",
    "e2e-tests",
    "mediation-lane-double",
    "payments-lane-double",
    "provisioning",
    "storefront",
)


def _refused_as_not_a_string(rendered: subprocess.CompletedProcess[str], chart: str, pointer: str) -> None:
    """Helm's schema refusal lists, under the chart's name, the value's path as
    not a string, so nothing else failing the render counts. Helm lists a chart's
    refusals in no fixed order."""
    assert rendered.returncode != 0, f"{chart} rendered {pointer}"
    section = rendered.stderr.split(f"\n{chart}:\n", 1)
    assert len(section) == 2, (chart, rendered.stderr)
    refusals = []
    for line in section[1].splitlines():
        if not line.startswith("- "):
            break
        refusals.append(line)
    assert f"- at '{pointer}': got number, want string" in refusals, (chart, rendered.stderr)


def test_a_pod_label_value_that_is_not_a_string_is_refused() -> None:
    """Every values schema refuses a value that is not a string, the chart's own
    key and a global one alike, each chart rendered alone; in the umbrella its
    schema and every enabled subchart's refuse a global one."""
    for chart in SCHEMA_CHARTS:
        own = _render(CHARTS / chart, f"{chart}-alone", (), {"podLabels": {"team": 1}})
        _refused_as_not_a_string(own, chart, "/podLabels/team")
        shared = _render(CHARTS / chart, f"{chart}-alone", (), _global({"team": 1}))
        _refused_as_not_a_string(shared, chart, "/global/podLabels/team")
    umbrella = _release(RELEASE_ONE, _global({"team": 1}))
    for chart in ("arkhai-node-operator", "storefront", "provisioning", "e2e-tests",
                  "payments-lane-double", "mediation-lane-double"):
        _refused_as_not_a_string(umbrella, chart, "/global/podLabels/team")


def test_the_default_renders_carry_no_label_beyond_their_selector_labels() -> None:
    """Without pod labels, every workload pod carries exactly its selector labels,
    in the umbrella's defaults and both topology releases."""
    defaults = (("defaults", (UMBRELLA / "values.yaml",)), {})
    for release in (defaults, RELEASE_ONE, RELEASE_TWO):
        workloads, _ = _pods(_ok(_release(release)))
        assert workloads, release[0][0]
        for name, (_, selector, labels) in workloads.items():
            assert labels == selector, (release[0][0], name, labels)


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
