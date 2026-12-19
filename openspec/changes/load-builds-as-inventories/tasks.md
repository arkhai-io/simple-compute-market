# Tasks

## Readiness

Planned 2026-12-19 against `design.md` (D1–D17), as design review 24's triage left it
and as the owner settled planning's two questions without another design review: the
exit contract `make` can deliver, and the first real load as the load section's last
task (D11, D15). The owner also took up the refusal of a chart version spanning both
layouts (D11).

- **External inputs, ready.** The packing image is published, and the deployer supplies
  it as `HELM_PACK_IMAGE`. The wheels repository and the inventory bucket exist.
- **Gate.** A load into a real environment is an external mutation. It runs only under a
  session mode the owner grants, never into pre-production or production. Its parameters
  (the destination and `HELM_PACK_IMAGE`) are supplied in the running session's
  environment by the coordinator, and are never written into this change's files, tasks,
  evidence or commits (D15).
- **Protected paths.** None of these tasks writes a protected path.

## 1. Every chart takes a pod-labels value

Delivers R6: `podLabels` on every chart and `global.podLabels` through every parent, with
the collision refusal (D13; "Every chart takes a pod-labels value"), in this change's
first slice (D7).

Files:

- each chart's `templates/_helpers.tpl`, `values.yaml`, its `values.schema.json` where
  it has one, and its `Chart.yaml`, under `helm/charts/`;
- the umbrella's `helm/templates/_helpers.tpl`, `helm/values.yaml`,
  `helm/values.schema.json` and `helm/Chart.yaml`;
- the workload templates:
  - `helm/charts/{bare-metal-storefront,mediation-lane-double,payments-lane-double,provisioning,registry,storefront}/templates/deployment.yaml`;
  - `helm/charts/dev-env/templates/{deployment,mailpit}.yaml`;
- `helm/tests/`, `helm/fixtures/` and `helm/scripts/test-render.sh`;
- `docs/guidance/repository/helm-charts.md` and `chart-render-tests.md`.

- [x] 1.1 Each chart's helpers gain a pod-labels helper. It renders `global.podLabels`
  merged with the chart's own `podLabels`, the chart's own winning, after the chart's
  selector labels. It reads `global.podLabels` with an empty default, and fails
  rendering, naming the key, when a key collides with a selector label (D13). The
  umbrella's `helm/templates/_helpers.tpl` gains the same helper. Its own templates
  render only Helm test pods today, which take none.
  - Every workload pod template listed above includes the helper.
  - No Helm test pod under any `templates/tests/` does.
  - Verified by 1.4.

  Done: `<chart>.podLabels` in every chart's `_helpers.tpl` and the umbrella's, called
  with the root context and the pod's selector labels as a map. It merges the chart's
  own `podLabels` over `global.podLabels` (`merge`, the first source winning), turns
  each value into a string, fails naming the key when the selector map holds it, and
  renders `toYaml` of the result, or nothing. Each workload template wraps it in
  `with`, so a render with no pod labels adds no line. Three renders were diffed
  against a `git archive ae39da1ca` copy of `helm/`: the umbrella's defaults, release
  one with `api-credits-registry` and mailpit enabled, and release two. They differ
  only in the `helm.sh/chart` labels, which carry 1.3's versions, and the checksum
  annotations hashing those labels. The VM storefront passes its selector with the
  per-agent `app.kubernetes.io/component`, which its selector also uses; mailpit
  passes its own `$selector`. The `e2e-tests` and `validate-contracts` charts render
  only Helm test pods, so nothing includes their helper.

  Two corrections to the plan's premise:
  - The umbrella's own templates render no pod at all, test pod or other. They are
    the Helm tests' shared ConfigMap, Secret and ExternalSecret. So nothing includes
    its helper either, and its comment says so.
  - Outside the plan, fixed: the umbrella chart's root, outside `templates/`, held a
    second `_helpers.tpl`. It was a copy of the first 78 lines of the base's
    `helm/templates/_helpers.tpl`. Helm never rendered it, but it was packaged, and
    nothing referenced it. It is removed with `git rm`. The removal falls under the
    umbrella's bump in 1.3.
- [x] 1.2 Each chart's values and schema take the value (D13):
  - every chart's `values.yaml` gains `podLabels: {}`;
  - every `values.schema.json` admits `podLabels` as D13's JSON gives it, and admits
    `global.podLabels` as a map of strings;
  - no chart's values set `global.podLabels`.

  Helm validates the values against each schema on every render, so 1.4's renders prove
  them. The charts with no schema (`dev-env`, `registry`, `validate-contracts`) take the
  value and admit any global, as Helm does.

  Done: `podLabels: {}` in all nine charts' and the umbrella's `values.yaml`, with a
  comment. `podLabels` is D13's JSON, and `global.podLabels` is
  `{"type": "object", "additionalProperties": {"type": "string"}}` with no default.
  Both are in every schema: the umbrella's, `bare-metal-storefront`'s,
  `e2e-tests`', `mediation-lane-double`'s, `payments-lane-double`'s, `provisioning`'s
  and `storefront`'s. The `provisioning`, `e2e-tests` and `storefront` schemas gain an
  open `global` property for it. The storefront schema still matches its generator:
  `make helm-values-schema` rewrote it unchanged. 1.4's renders validate the values.
  `test_a_pod_label_value_that_is_not_a_string_is_refused` renders each of the six
  subchart schemas alone with a number under its own `podLabels` and under
  `global.podLabels`. For each, it asserts that Helm's refusal names the chart and
  `at '/podLabels/team'` (or `'/global/podLabels/team'`) `got number, want string`. In
  release one, it asserts that the umbrella's schema and each enabled subchart's
  schema refuse the global.
- [x] 1.3 Each chart whose packaged files change takes one version bump, and the
  umbrella's `helm/Chart.yaml` dependency entries follow. The umbrella takes one bump of
  its own (D13, "The charts bump once"; `package-versions.md`, "A version changes when
  its contents change"). `helm/tests/test_subchart_pins.py` passes.

  Done: each chart takes a minor bump, as earlier chart features did.
  - `bare-metal-storefront` 0.7.0, `dev-env` 0.2.0, `e2e-tests` 0.3.0.
  - `mediation-lane-double` and `payments-lane-double` 0.2.0.
  - `provisioning` 0.4.0, `registry` 0.5.0, `storefront` 0.7.0, `validate-contracts`
    0.2.0.
  - The umbrella 0.10.0, its ten dependency entries following.

  `test_subchart_pins.py` passes, a static configuration test.
- [x] 1.4 Render tests, in `helm/tests/test_pod_labels.py`, run from `test-render.sh`:
  - the umbrella rendered with `global.podLabels` setting `arkhai.io/source-revision`,
    and every enabled subchart enabled, puts the label on every workload pod and on no
    Helm test pod ("The umbrella is installed with a source revision");
  - the provisioning and bare-metal storefront charts, each rendered alone with
    `podLabels`, carry it ("A subchart is installed alone");
  - a chart's own `podLabels` overrides a global key;
  - a stand-in parent chart, under `helm/fixtures/stand-in-parent/` (which `.helmignore`
    already keeps out of the package), takes a subchart as a `file://` dependency, sets
    `global.podLabels`, and its subchart's pods carry the label ("A subchart is
    installed under another parent");
  - a `podLabels` key equal to a selector label's key fails rendering and names it ("A
    pod label collides with a selector label");
  - the default render carries no label beyond today's.

  Done: eight static configuration tests (chart renders), run by `test-render.sh`'s
  existing `helm/tests/test_*.py` loop. The script needed no edit. Each test that
  renders pods reads every Deployment's selector and pod-template labels and every
  Helm test pod's labels, and fails on any other kind that runs a pod. The collision
  and not-a-string tests assert only Helm's refusal.
  - The two topology releases, release one with `api-credits-registry` and mailpit
    enabled, render all eight workload templates between them, the registry's under
    its alias too. The test holds that set exactly. Each workload pod's labels are its
    selector plus the label, and no test pod carries it.
  - Rendered alone, provisioning and the bare-metal storefront (with its production
    example) each carry their own `podLabels`.
  - Where both set a key, `provisioning.podLabels` wins over the global for
    provisioning's pods alone, in the umbrella and alone.
  - The stand-in parent (`Chart.yaml` with a `>=0.0.0` `file://../../charts/provisioning`
    dependency, and `values.yaml` setting the global) is copied with the provisioning
    chart into a scratch directory at the same relative paths. The test runs
    `helm dependency build` there under scratch `HELM_*_HOME`s, then renders it.
  - Collisions fail naming the key, for `app.kubernetes.io/name` and `instance` set as a
    chart's own key and as a global one, and for `app.kubernetes.io/component` on the VM
    and bare-metal storefronts. A component key on provisioning, which no selector of
    it uses, renders.
  - The defaults and both releases render every pod with exactly its selector labels.

  `change-workflow run test-before … --test helm/tests/test_pod_labels.py` at
  `ae39da1ca`: 7 failed, 1 passed. The one passing is the default-render test, which
  holds on the base by design. Six failures are assertion failures: labels missing, a
  render that should be refused rendering, and the subchart's `podLabels` refused by the
  bare-metal schema. The stand-in parent test fails on the missing fixture
  (`FileNotFoundError`), since only the test file is carried to the base, which shows
  less.
- [x] 1.5 Documentation, beside the behaviour (D13):
  - `helm-charts.md` gains "Every chart takes pod labels": the two values, the merge
    order, the collision refusal, and that Helm test pods take none;
  - `chart-render-tests.md`, "Where they live and how they run", names
    `test_pod_labels.py` and the stand-in parent fixture.

  Done: `helm-charts.md` has "Every chart takes pod labels". In `chart-render-tests.md`,
  "Where they live and how they run", the `helm/tests/` bullet names `test_pod_labels.py`,
  what it renders, and the stand-in parent fixture.
- [x] 1.6 Verification. These are static configuration tests
  (`static-configuration-tests.md`), run where unit tests run:
  - `make -C helm test-render` passes, with `test_pod_labels.py`,
    `test_subchart_pins.py` and every chart's `tests/test_render.py`;
  - `make test-deployment-packaging` passes.

  End-to-end: no pipeline scenario sets pod labels, and none is owed: the lanes deploy
  no chart. The `helm` kind's release renders the charts with `podLabels` empty and
  serves `HELM_SCENARIOS`, which is regression evidence for the templates only.

  Done: `make -C helm test-render` passes: 263 `ok` lines, `test_pod_labels.py`'s eight
  among them. Its only skip is the provisioning host-definitions parser, since the
  provisioning service's environment is not initialised in this checkout.
  `make test-deployment-packaging` passes: 1545 passed, then the same render run. These
  are static configuration tests, run where unit tests run. The end-to-end statement
  above is confirmed: no pipeline scenario exercises pod labels. The `helm` kind's
  release, rendered with `podLabels` empty, is regression evidence for the templates
  only. Nothing is owed by validation. `change-workflow run pre-commit` passes, its
  `make test` included.

  An earlier pre-commit run failed the not-a-string test for the storefront chart
  rendered alone. Helm lists a chart's schema refusals in no fixed order, and that
  render also has a refusal for its empty `agents`. The test now looks for the
  refusal anywhere in the chart's list, rather than only in its first line.

  Handoff for section 2:
  - A chart change here takes a minor bump of the chart and of the umbrella, and its
    entry in `helm/Chart.yaml`. `test_subchart_pins.py` holds the entries.
  - The stand-in parent's version range means a later provisioning bump needs no
    fixture edit.
  - `helm/tests/` scripts are plain `python3` with a `main()` runner. `test-before`
    runs them under pytest, which collects the same `test_*` functions.

## 2. The release record's layout 2 and the offline release checks

Delivers R4, layout 2's reading, and R5's declared `SOURCE_DATE_EPOCH`. It implements:

- D11's checks over layouts 1 and 2, `check-release-bom`'s declaration rule, and the exit
  contract;
- D6's `file` kind;
- D3's record transform, stated for an outside producer;
- D5;
- D16's checks of a package, judged by its member paths.

Requirements: "A release check is an offline command with one exit contract", "A version
changes when its contents change", "A marketplace release is recorded by a tagged commit
on its release branch", "The release bill of materials holds content identities only",
and "Wheels build with a pinned backend".

Files:

- `scripts/release_bom.py`, `check_release_versions.py`, `check_release_record.py`,
  `check_build_requirements.py`, `load_candidate.py`;
- new `check_release_bom.py` and `chart_content_digest.py`;
- `scripts/tests/` (`release_bom_fixtures.py`, `test_release_bom.py`,
  `test_check_release_versions.py`, `test_check_release_record.py`,
  `test_check_build_requirements.py`, `test_load_candidate.py`, and new
  `test_check_release_bom.py` and `test_chart_content_digest.py`);
- the root `Makefile`, and every Makefile that runs `uv build`;
- `docs/guidance/repository/published-packages.md`, `package-versions.md`,
  `python-version.md` and `packaging-checks.md`.

- [x] 2.1 `release_bom.py` reads layout 2 as `design.md`'s "Layout 2" states it (D6,
  D11):
  - the subject's `arkhai:bom-layout`, `arkhai:source-revision` and
    `arkhai:uncommitted`;
  - a record told from an inventory by its subject's version;
  - `arkhai:inventory`'s `sha256:<64 hex>`;
  - the `dev-image` and `file` kinds with their keys;
  - an image's revision-name purl tag;
  - the chart's package SHA-256 in `hashes`.

  Layout 1 reads as it does today, and any other layout is refused. Unit tests in
  `test_release_bom.py`, over fixtures in `release_bom_fixtures.py`:
  - the normative example parses as an inventory;
  - its record transform parses as a record;
  - each key a kind does not admit, a registry URL, and a malformed digest are refused,
    each named.

  Done: `release_bom.parse` reads both layouts through one `_Reader` whose refusals
  name the document's layout. `Bom` gained `layout`, `uncommitted`, `inventory` and a
  `version` that is None for an inventory (`is_inventory`). A layout-2 subject with no
  version is read as an inventory: its properties are exactly `arkhai:bom-layout`,
  `arkhai:source-revision` and `arkhai:uncommitted`, and an `arkhai:inventory` on it is
  refused. A subject with a version is a record and must carry `arkhai:inventory`
  (`sha256:<64 hex>`), so a missing or malformed one is the reader's refusal, which the
  record checks pass on. `arkhai:uncommitted` is the string `true` or `false`. An
  uncommitted build's image purl tag must end `-dirty`, and its chart's version must be
  `<x.y.z>-dirty.g<rev9>`, and a committed build's chart may not carry that suffix. The
  reader parses an uncommitted record or a `dev-image` without refusing: those are
  release rules, held by the record checks (2.5, 2.6). Any other layout is refused
  ("only layouts 1 and 2").

  The layout-2 builders live in `release_bom_fixtures.py`: `inventory`, `chart_2`,
  `file`, `image(kind="dev-image", uncommitted=)`, `record_transform` (the transform as
  published, for the tests), `layout_2_record`, `normative_inventory` (`design.md`'s
  example with its placeholders filled), and `Repository.cut(layout="2")`.
  `test_release_bom.py` has 17 new layout-2 test functions (more cases once
  parametrized), unit tests: an inventory the fixtures build after the example
  `published-packages.md` gives, parsed as an inventory (the documented JSON itself, with
  its placeholders, is not parsed); its transform as a record; a committed build's dirty
  chart version refused; dirty names, and their absence refused;
  `file`; each key a kind does not admit, named; a layout-1 document holding `file`; a
  registry URL; malformed digests; a malformed and a missing `arkhai:inventory`; an
  inventory naming one; `arkhai:uncommitted`'s values; layout 1's header kept. The
  unknown-layout case now uses `3`.
- [x] 2.2 The checks of a chart package read its members (D16, "The chart is packed only
  by the declared packing build"):
  - `git check-ignore -z --stdin` runs over the package's member paths, mapped under
    `helm/`, replacing `git_ignored_files`' `git ls-files --others --ignored`;
  - the refusal of a path stored twice stays;
  - the package's SHA-256 and its content digest are computed from the package file
    alone.

  Unit tests in `test_release_bom.py` over tarballs the tests write, with no Helm:
  - a member path Git ignores is refused and named ("A package stores a file Git
    ignores");
  - an ignored file on disk that the package does not store is not refused;
  - a duplicated path is refused;
  - the content digest of a fixed package is stable.

  Done: `release_bom.read_chart_package(package, chart_dir, ignored=)` returns
  `ChartPackage(name, version, sha256, content_digest)` from the package file alone.
  Name and version come from the package's own `<top>/Chart.yaml`. It refuses:
  - a path stored twice (`archive_files`, which `archive_digest` now uses too);
  - members outside one top-level directory;
  - a `Chart.yaml` with no name or version;
  - a file that is not a gzipped tar;
  - any member path `git_ignored_members` reports.

  `git_ignored_members(chart_dir, paths)` runs `git check-ignore -z --stdin` with
  `cwd=chart_dir` over the chart-relative member paths. That is the plan's mapping under
  `helm/`, and it also serves a chart directory outside the checkout. Exit 1 (nothing
  ignored) is a pass, and 128 is refused. A tracked file an ignore rule matches is not
  ignored. `git_ignored_files` is removed.

  `package_chart` stays for section 3 to remove. It now ends in `read_chart_package`,
  and its `ignored` seam takes `(chart_dir, paths)`. The real-Helm cases' stubs changed
  to that signature. Those cases now compare `content_digest`, not the whole
  `ChartPackage`, which carries the package SHA-256 that `.helm-version`'s Helm does
  not reproduce. Section 3.4 re-aims them. Tests in `test_release_bom.py` over tarballs
  the tests write, with no Helm. The cases about the archive alone are unit tests through
  the `ignored` seam. The ignore cases ask real Git in a scratch repository, which makes
  them external-process integration with a tool every runner has:
  - a member path Git ignores is refused and named;
  - an ignored file on disk that the package does not store passes;
  - a tracked file an ignore rule matches passes;
  - a duplicated path, a package with no `Chart.yaml` or two top directories, and a
    file that is not a package are each refused;
  - the content digest of a fixed package is pinned by value
    (`ed1afd50…`), shared by archives differing in order and metadata;
  - `git_ignored_members` judges by name, and is refused outside a repository.
- [x] 2.3 `check_release_versions.py` takes its subject as `PACKAGE=`, the chart package,
  with the wheelhouse in `.dist`, or as `TAG=`, that tag's record. It never packs (D11).
  - It reads every other `marketplace-v*` record in layout 1 or 2.
  - It judges the chart against each record in that record's identity: layout 1's
    content digest, computed from the package, or layout 2's package SHA-256.
  - It names every tag it compared.
  - The root `Makefile`'s `check-release-versions` passes `PACKAGE` and `TAG`, and its
    description says so.

  Unit tests in `test_check_release_versions.py`:
  - "The chart changed without a version bump", once per layout;
  - a layout-2 record whose SHA-256 matches passes;
  - each existing wheel scenario passes over a layout-2 record too;
  - "The check runs at the cut" passes over a layout-2 tag;
  - "A chart version spans both layouts": with `TAG=` naming a layout-2 record, a
    layout-1 record of the same chart version is refused, naming the chart, the version
    and the record, and saying to bump the chart (D11);
  - a bare run, naming no subject, is refused (2.8).

  Done: `check(root, tag=, package=, dist_dir=)` takes one subject. Naming neither is
  refused, saying what it needs, and so is naming both. `Identity` carries `sha256` and
  `content_digest`. A package subject has both. A layout-1 record's chart has the
  content digest, and a layout-2 record's chart the package SHA-256. `violations`
  compares in the earlier record's identity. Where the subject lacks that identity, it
  refuses the pair, naming the chart, the version and the record, and saying to bump
  the chart's version. Outside the plan, the refusal is symmetric: a layout-1 `TAG=`
  subject against a layout-2 record of the same chart version is refused too, since it
  is equally uncomputable, and otherwise it would pass unguarded. A package of another
  chart than the declared one is refused. So is a package failing 2.2's member checks.
  The summary names every tag compared. The Makefile target guards a bare run and
  passes `--package`/`--tag`, and its description says so.

  Tests in `test_check_release_versions.py`, against real git in a scratch repository
  (external-process integration, as every existing case there is) and package tarballs
  the tests write:
  - the chart changed without a bump, layout 1 and layout 2;
  - a layout-2 SHA-256 match passes;
  - a package held to a layout-1 and a layout-2 record at once;
  - each wheel scenario over either layout;
  - a layout-2 tag at the cut, against an earlier record of either layout;
  - "A chart version spans both layouts", both directions;
  - a bare check and one naming both subjects;
  - a package of another chart;
  - a package storing a file Git ignores;
  - a missing package.

  The existing cases now pass a package, at version 0.2.0 where the record's chart is
  not their subject.
- [x] 2.4 Until section 4 removes it, `load_candidate.py` keeps the load working on the
  check's new subject. It runs `make dist-helm` before the version check and passes that
  package as `PACKAGE=`, since every record a checkout holds today is layout 1. Its unit
  tests in `test_load_candidate.py` assert the order and the parameter.

  Done: the load runs `make dist`, then `make dist-helm`, then
  `make check-release-versions IMAGE_SUFFIX= PACKAGE=<.dist/<chart>-<version>.tgz>`.
  The path is `publish_artifacts.chart_package`'s. `build-candidate` still runs
  `dist-helm` again, so the stored package is a second packing. Under layout 1, whose
  identity is the content digest, the two packings agree. Section 4 retires both. Unit
  tests in `test_load_candidate.py` assert the order and the parameter, and that the
  failing check's command is named.
- [x] 2.5 `check_release_record.py` accepts a layout-2 record ("A marketplace release is
  recorded by a tagged commit on its release branch"). It refuses:
  - an inventory;
  - `arkhai:uncommitted` = `true`, saying an uncommitted build is never released;
  - a `dev-image` component;
  - a missing or malformed `arkhai:inventory`.

  It holds the components to the declaration at the branch point, as for layout 1. Unit
  tests in `test_check_release_record.py`:
  - "The record comes from an uncommitted build";
  - an inventory offered as a record;
  - a dev image;
  - a malformed inventory digest;
  - a well-formed layout-2 record passes;
  - every existing layout-1 case still passes.

  Done: rule 3 accepts layout 1 or 2, then `not_a_release` refuses an inventory
  ("it is an inventory, not a record …") or an uncommitted record ("… an uncommitted
  build is never released"). A missing or malformed `arkhai:inventory` is the reader's
  refusal. Rule 5 is `component_problems`, shared with 2.6. It refuses a `dev-image/`
  bom-ref, and a declared development image under either kind. `_declared_refs` takes
  the commit and the words naming it. Tests in `test_check_release_record.py`, against
  real git in a scratch repository as its existing cases are, cover:
  - a well-formed layout-2 record, whose chart moved to 0.2.0, since the spanning-pair
    refusal holds a shared chart version;
  - an inventory offered as a record;
  - an uncommitted record;
  - a `dev-image`, added after the transform, which drops one;
  - a missing and a malformed inventory digest;
  - a layout-2 record reusing a layout-1 wheel version and chart version.

  Every layout-1 case passes unchanged.
- [x] 2.6 `check_release_bom.py` and `make check-release-bom BOM=` (D11, R4):
  - it reads layouts 1 and 2;
  - it holds the record's components to `manifests/release-components.json` at the
    record's own `arkhai:source-revision`, read with `git show`, with development images
    excluded;
  - when the checkout lacks that commit, it refuses offline, naming the commit and the
    fetch that brings it;
  - it refuses an inventory, an uncommitted record, a dev image, and a missing or
    malformed `arkhai:inventory`;
  - it reads no store and needs no credential.

  Unit tests in `test_check_release_bom.py`, over the fixtures, in a temporary Git
  repository:
  - "An inventory is offered as a record";
  - "A record's source revision is not in the checkout";
  - a record held to its own revision's declaration passes where the checkout's own
    declaration differs.

  Done: `scripts/check_release_bom.py` and `make check-release-bom BOM=`. It reads the
  file, parses either layout, refuses `not_a_release`, and refuses a revision
  `git cat-file -e <rev>^{commit}` lacks. The refusal names the commit and
  `git fetch <remote> <commit>`, since no remote name is common to every checkout. Then
  it applies `component_problems` at that revision. It runs git alone, which is how the
  code is built; no test asserts the absence of a store read. Tests in
  `test_check_release_bom.py`, against real git in a scratch repository:
  - the three named scenarios;
  - a layout-1 record held to its declaration;
  - an undeclared component at the record's revision;
  - an uncommitted record and a dev image;
  - a missing and a malformed inventory digest;
  - an unreadable file;
  - the one `OK:` line.
- [x] 2.7 `chart_content_digest.py` and `make chart-content-digest PACKAGE=`
  print a package's layout-1 content digest on one `OK:` line, for the layout-1 records
  already cut (D11). Unit tests in `test_chart_content_digest.py` cover a fixed package's
  digest and a refused package.

  Done: `scripts/chart_content_digest.py` prints
  `OK: <name> <version> content digest <hex>`. It judges the package by 2.2's checks
  against the declared chart's directory. Tests in `test_chart_content_digest.py`, run
  through `main` against a scratch repository's declaration and real git:
  - a fixed package's digest by value (`8062bbda…`);
  - a path stored twice;
  - a missing package.

  On `helm package helm/` of this tree it printed one `OK:` line.
- [x] 2.8 The exit contract of `check-release-bom`, `check-release-versions`,
  `check-release-record` and `chart-content-digest` (D11). Each exits 0 with exactly one
  `OK:` line on stdout, or non-zero with every refusal on stderr. Run bare, each refuses,
  saying what it needs, and changes nothing. `make inventory`'s is section 4's. A test in
  `scripts/tests/` runs each `make` target and asserts:
  - on success, exit 0 and one stdout line beginning `OK:`;
  - on a refusal, a non-zero exit, nothing on stdout, and the refusal on stderr;
  - on a bare run, a non-zero exit, stderr naming the missing parameter, and no file
    changed ("A check is run bare").

  Done: `scripts/tests/test_release_check_commands.py`, external-process integration
  with `make`, `python3` and `git`, which every runner has. It runs each real target from
  this checkout's Makefile with `MAKEFLAGS`/`MAKELEVEL` stripped, as a consumer runs it at
  the top level, and once more with `make -C` from elsewhere and under `MAKELEVEL=1`. The targets reading releases read a
  scratch repository named to git by `GIT_DIR`/`GIT_WORK_TREE`, git's own interface.
  `chart-content-digest` reads this checkout's `helm/`. For each target it asserts:
  - success: exit 0 and one `OK:` stdout line;
  - a refusal: non-zero, empty stdout, the refusal on stderr;
  - a bare run of each, `check-release-versions` checked for both `PACKAGE=` and
    `TAG=`: non-zero, `<target>: name the …` naming the parameter, and this checkout's
    `git status --porcelain --untracked-files=all` and `git diff HEAD` unchanged.

  Each target's bare guard is a `test -n` in its recipe. `check-release-versions`'
  script refuses a bare run as well. Through `make`, `check-release-versions` is run with
  `TAG=` only. Its `PACKAGE=` recipe was run by hand over `helm package helm/` of this
  tree and the full wheelhouse: one `OK:` line naming `marketplace-v0.4.0` and
  `marketplace-v0.5.0`.

  Outside the plan: GNU make prints its directory on stdout under `-C` or a parent make,
  which would add lines beside the `OK:` line. The root Makefile now adds
  `--no-print-directory` when a release check is a goal. The block sits at the top of
  the Makefile, since a `$(shell)` evaluated before it prints the directory first.
  `published-packages.md` says so, and that a relative `BOM=`/`PACKAGE=` is read from
  the checkout's root.
- [x] 2.9 Every Makefile that runs `uv build` exports `SOURCE_DATE_EPOCH=1580601600`
  (D5). `check_build_requirements.py` refuses a Makefile running `uv build` without it,
  or with another value, naming the Makefile ("A Makefile builds a wheel without the
  timestamp"). Its unit tests are in `test_check_build_requirements.py`.

  Done: all 51 Makefiles the check finds running `uv build` export
  `SOURCE_DATE_EPOCH := 1580601600` after `UV_BUILD_CONSTRAINT`, each with a one-line
  comment. The root's comment is two lines. `check_build_requirements.py` refuses a
  Makefile running `uv build` with no uncommented export, or exporting another or an
  empty value, naming the Makefile. The value is the script's `SOURCE_DATE_EPOCH`. Unit
  tests in `test_check_build_requirements.py`: the export absent (or commented out),
  and three other values. The existing fixtures carry the export. `make
  check-build-requirements` passes over the tree.

  Found on the way: the root Makefile's export reaches every recipe it runs. Its
  `docker build`s and `helm package` see the variable, and buildx passes it to builds
  as a build argument. Nothing reads an image's or package's member times, and
  `python-version.md` says so. A reviewer may judge whether the export should be
  scoped to the wheel targets instead. Under layout 2 the chart's package SHA-256 does
  see member times, but the packing build sets its own `SOURCE_DATE_EPOCH` (D1).
- [x] 2.10 A release-tooling test builds `tools/injected-time`'s wheel through its
  target, once with `SOURCE_DATE_EPOCH=0` in the outer environment and once without the
  variable, and asserts one SHA-256 ("The environment sets another timestamp", D5). It
  needs only `make` and `uv`, which every runner has.

  Done: `scripts/tests/test_wheel_timestamp.py` builds `arkhai-injected-time` through
  `make dist-injected-time DIST_DIR=<tmp>` with `SOURCE_DATE_EPOCH=0` and with the
  variable removed, and asserts the two SHA-256s are equal. It is external-process
  integration, a real build with uv and the pinned Hatchling, run in
  `test-release-tooling`. Its build environment comes from uv's cache or index, as
  `dist-identity`, that target's prerequisite, already does. Observed, not asserted: the
  SHA-256 is `cb110a97…`, the one `marketplace-v0.5.0` records. `test-before` at `ae39da1ca`: it
  fails, with `37ef5479…` under `SOURCE_DATE_EPOCH=0`, the bytes the design measured.
- [x] 2.11 Documentation, beside the behaviour:
  - `published-packages.md`, "The bill of materials" and "The release record":
    - layout 2 in full, with D6's `file` kind;
    - that this repository owns the layout;
    - the record transform, stated exactly for an outside producer (D3);
    - `check-release-bom`'s declaration rule.
  - `package-versions.md`, "The version check": the subject as `PACKAGE=` or `TAG=`, the
    identity per layout, the refusal of a chart version spanning both layouts, and that
    the check never packs.
  - `published-packages.md`, "The release record": the checks' exit contract (D11).
  - `python-version.md`, "Build requirements": the declared `SOURCE_DATE_EPOCH` beside
    the backend pin, and why its value is Hatchling's own default (D5).
  - `packaging-checks.md`, "Checks": `check-build-requirements`' timestamp rule.

  Done:
  - `published-packages.md`, "The release record", gives rule 3 for both layouts with
    the inventory, uncommitted and `arkhai:inventory` refusals, and a development image
    under either kind in rule 5. It states `check-release-bom`'s declaration rule and
    its offline refusal, and the exit contract, citing `operational-commands.md`. "The
    bill of materials" says this repository owns the layouts and the deployer produces
    and checks each record. Its new "Layout 2" gives the differences, the kinds' table
    with `file`, the normative inventory, and the record transform as three exact steps
    for an outside producer, with no command applying it (D3).
  - `package-versions.md`, "The version check", gives the identity per layout, the
    `PACKAGE=`/`TAG=` subject, the never-packing, the spanning pair's refusal in both
    directions, `chart-content-digest`, and the package judged by its member paths
    through `git check-ignore`.
  - `python-version.md`, "Build requirements", gives the declared `SOURCE_DATE_EPOCH`
    beside the pin, why its value is Hatchling's default, its test, and the root
    export's reach.
  - `packaging-checks.md`'s `check-build-requirements` row gives the timestamp rule.

  Outside the plan, and small:
  - `docs/release-handbook.md`'s load step 1 now names `make dist-helm` and `PACKAGE=`,
    so it stays true until section 4 rewrites the section.
  - `chart-render-tests.md`, "The supported Helm", said the content digest enforces the
    Helm pin. Since the version check no longer packs, it now says what holds the pin
    and how a package packed by another Helm is refused. Section 3.7 rewrites that
    section for the packing build.

  Left for section 4.7: the handbook's "The deployment's part" still says the deployment
  owns the bill of materials, and its cut steps do not name `check-release-bom`.

  The new exit-contract requirement is not linked from `published-packages.md`: its
  anchor exists only once the archive merges the delta. Closeout's promotion may add
  the link.
- [x] 2.12 Verification. These are unit tests, with the static configuration tests
  among them:
  - `make test-release-tooling` passes;
  - `make check-packaging` passes, `check-build-requirements` among its checks;
  - against the checkout's `marketplace-v0.5.0` tag, `make check-release-record
    TAG=marketplace-v0.5.0` and `make check-release-versions TAG=marketplace-v0.5.0`
    pass over its layout-1 record.

  End-to-end: none exercises the checks, and none is owed. They read records, packages
  and git, and the pipeline runs no release check.

  Done, with one correction to the plan's wording. The section's suites are unit tests
  and external-process integration with tools every runner has (git, make, uv), as
  2.2–2.10's notes label each. None is a static configuration test:
  - `make test-release-tooling` passes: 1634 passed, no skips, the `HELM_REQUIRED`
    cases among them under `.helm-version`'s Helm v4.3.0.
  - `make check-packaging` passes, `check-build-requirements` among its checks.
  - `make check-release-record TAG=marketplace-v0.5.0` passes over its layout-1 record,
    and so does `make check-release-versions TAG=marketplace-v0.5.0`, comparing it with
    `marketplace-v0.4.0`. The same two pass for `marketplace-v0.4.0`. `make
    check-release-bom BOM=` passes over `marketplace-v0.5.0`'s record written to a file.
  - `change-workflow run pre-commit` passes, its `make test` included.

  `change-workflow run test-before` at `ae39da1ca`:
  - `test_wheel_timestamp.py` and `test_check_build_requirements.py` (4 failed) fail on
    their assertions;
  - `test_check_release_versions.py` fails 27 of 28;
  - `test_load_candidate.py` fails 2;
  - `test_release_bom.py`, `test_check_release_record.py`,
    `test_release_check_commands.py`, `test_check_release_bom.py` and
    `test_chart_content_digest.py` fail at collection on names only this section adds,
    which shows less.

  End-to-end: confirmed, none exercises the checks, and nothing is owed by validation.

  The fresh-context check's findings were fixed: two docstrings citing `design.md`,
  `chart-render-tests.md`'s false pin claim, `python-version.md`'s wording, the
  Makefile comment's split path, the test level labels and counts in these notes, the
  `-C` directory lines, the committed build's dirty chart version, and the package
  tests now taking the `ignored` seam where Git is not under test. None was declined.

  Handoff for section 3:
  - `release_bom.read_chart_package(package, chart_dir)` is the member check 3.2 holds
    the emitted package to. Its `ignored` seam is `(chart_dir, paths) -> set`.
  - `package_chart`, `pinned_helm`'s refusal and `run_helm` remain only for the
    real-Helm cases in `test_release_bom.py`. 3.3 removes them, and 3.4 re-aims those
    cases (they now compare `content_digest` alone).
  - The root Makefile exports `SOURCE_DATE_EPOCH=1580601600` to every recipe. The
    packing `docker run` must pass `-e SOURCE_DATE_EPOCH=0` itself, as D1 has it.
  - `load_candidate.py` packs twice: `dist-helm` before the check, and again in
    `build-candidate`. That is harmless under layout 1. `load-build` (3.5) should pass
    the package it packs, and store that one.
  - The release checks' `RELEASE_CHECKS` block at the top of the root Makefile is where
    `inventory` and `load` join for section 4's single stdout line (4.3, 4.6).

  Returned to design by round 1's triage (`reviews/35-implementation.triage.md`), on the
  owner's word: the layout reader, the record transform, the content digest and the
  package member checks become a tool wheel in this change, published alongside the
  other tool wheels, public but no part of the marketplace inventory, and shareable
  locally across repositories before it is published, so that the other adopters of the
  layout import one reader rather than reimplement it. Planned as it stood, sections 3
  and 4 would change `release_bom.py` and the wheel would then move and test it again.
  Owed by the redesigned plan, with what the design settles for the wheel:
  - 79.1 / 80 / 81: a committed document's chart version carrying `-dirty` at all is
    refused, and tests refuse a committed document naming a dirty image tag or a dirty
    chart version, as an inventory and through `check-release-record`;
    `published-packages.md`'s "Layout 2" states the rule once the reader holds it (D11,
    "Layout 2");
  - 35 F1: `fullmatch` in the reader's field validator and its purl check, with refusals
    of a trailing newline on `arkhai:inventory`, a hash and a purl;
  - 35 F2: a refused `check-release-versions` names, on one more stderr line, every tag
    it compared, tested over one matching and one conflicting record;
  - O1: the timestamp read from one root file, as `.python-version` is, by every
    Makefile that runs `uv build` and by `check-build-requirements` (a D5 amendment);
  - O3: layout 2 stated whole in the documents; layout 1 described on this branch only by
    a pointer to `published-packages.md` at `marketplace-v0.5.0`; the layout-1 reader kept
    in this repository, out of the wheel, for the version check.

## 3. The chart packed by the declared build, and the build a load records

Delivers R5's packing and R2's dirty marking. It implements:

- D1: the packing build, `HELM_PACK_IMAGE`, `helm/helm-build.json` and the build check;
- D4's `load-build`, and the build record with its destination;
- D9, D10 and D12;
- D16: the unit tests of the `docker run` contract, the real-Helm cases re-aimed, and the
  stand-in packing image.

Requirements: "The chart is packed only by the declared packing build", and "An
uncommitted build is loadable and marked" (its naming).

Files:

- new `helm/helm-build.json`, and `helm/.helmignore`;
- new `pack_chart.py` and `load.py` (its `build` step);
- `scripts/release_bom.py`;
- `scripts/tests/` (new `test_pack_chart.py` and `test_load_build.py`,
  `test_release_bom.py`, and new `helm_pack_stand_in.Dockerfile`);
- the root `Makefile` (`pack-chart`, `load-build`, `dist-helm`);
- `.github/workflows/tests.yml`;
- `docs/guidance/repository/package-versions.md`, `chart-render-tests.md` and
  `static-configuration-tests.md`.

- [ ] 3.1 `helm/helm-build.json` holds exactly D1's four fields. `helm/.helmignore` names
  it, so no package stores it. A unit test in `test_pack_chart.py` reads the file and
  refuses any other key.
- [ ] 3.2 `pack_chart.py` packs through the runner seam the load's tests use
  (D1).
  - Before anything is built, it refuses a `HELM_PACK_IMAGE` that is absent or carries
    no `@sha256:<64 hex>` ("The packing image is named by a tag").
  - It runs `docker run --rm $(HELM_PACK_IMAGE) version`. It compares the report's
    `Version`, `GitCommit`, `GitTreeState` and `GoVersion` with `helm-build.json`,
    ignoring `KubeClientVersion`. It refuses, naming the field, on a difference or on a
    report it cannot parse ("The packing image reports another build").
  - It then runs D1's `docker run` exactly: `--user` the caller's uid and gid,
    `HOME=/tmp`, `SOURCE_DATE_EPOCH=0`, `helm/` mounted read-only at `/chart`, a fresh
    output directory at `/out`, `package /chart -d /out`, and `--version
    <x.y.z>-dirty.g<rev9>` for an uncommitted build.
  - It holds the emitted package to 2.2's member checks, and prints its path and
    SHA-256.

  Unit tests in `test_pack_chart.py`, with no Docker:
  - the exact argument lists, the image reference followed by no `helm`;
  - the report string `version.BuildInfo{…}`, and one variant differing in each field;
  - an unparsable report;
  - each refusal.
- [ ] 3.3 `make pack-chart HELM_PACK_IMAGE=` runs 3.2 alone, for a developer (D1).
  `make dist-helm`'s host `helm package` is retired: the target is removed, or runs
  `pack-chart`. `release_bom.package_chart` and `pinned_helm`'s refusal of another host
  Helm are removed with their callers. `.helm-version` stays for every other Helm
  command (D16). A Makefile dry-run test in `test_pack_chart.py` holds `pack-chart` to
  the script, with no host `helm package` left in a root target.
- [ ] 3.4 The real-Helm cases in `test_release_bom.py` (under `HELM_REQUIRED=1`, with
  `.helm-version`'s Helm) are re-aimed at the checks of a package, none depending on
  member order (D16):
  - the ignored-file check over member paths;
  - a path stored twice;
  - `.helmignore`'s coverage;
  - the content digest.

  Cases that compared two host packings' bytes are removed. `.helm-version`'s test
  against `tests.yml`'s `azure/setup-helm` stays.
- [ ] 3.5 `load.py`'s `build` step and `make load-build` (D4, D9, D10, D12):
  - It takes `AR_PROJECT` and `AR_LOCATION` (required), `AR_PREFIX` (default
    `$(AR_PROJECT)`, D8), `INVENTORY_BUCKET` (default `$(AR_PROJECT)-inventories`) and
    `HELM_PACK_IMAGE`. It refuses a missing destination parameter or packing image
    before building.
  - It reads the tree's dirty state from `git status --porcelain --untracked-files=all`.
  - It runs `make dist`, then the version check over the wheelhouse and over the chart
    it packs (3.2) as `PACKAGE=`, on clean and dirty builds alike (D12).
  - It builds the binary and every declared image and development image from that
    wheelhouse, naming them `<name>-<rev9>[-dirty]`.
  - It refuses an image whose `org.arkhai.wheelhouse-digest` label is not the
    wheelhouse's digest (D10).
  - It writes D4's build record under `.dist/`, with the destination resolved and
    defaults applied, and an empty `pushed`.

  It reads the components only from the declaration ("One declaration of release
  components"). Unit tests in `test_load_build.py`, through the runner seam:
  - "An untracked file is in the tree", with each kind of dirty state D9 names;
  - the record's exact shape, clean and dirty;
  - the dirty chart version passed to 3.2;
  - a wheelhouse label mismatch, named;
  - a refused wheel version stops the build;
  - every refusal uploads nothing, since `build` writes nothing remote.
- [ ] 3.6 The stand-in packing image is `scripts/tests/helm_pack_stand_in.Dockerfile`
  (D16):
  - the public Helm `.helm-version` pins, downloaded and checked against its published
    checksum;
  - on a base pinned by digest;
  - `helm` as its entrypoint, and no shell;
  - runnable as any user, writing only `/tmp` and `/out`.

  A test in `test_pack_chart.py` builds it and pushes it to a registry container it
  starts on the runner, so it is named `<ref>@sha256:<digest>`. It then runs 3.2's real
  path end to end:
  - against a declared build matching the stand-in's report, the package is emitted
    through the mount, owned by the caller, under `HOME=/tmp`, and a dirty build's
    package carries `--version`'s version;
  - against one that does not match, the build check refuses.

  It skips without Docker, except under its own gate variable, which `tests.yml`'s
  `test-deployment-packaging` job sets beside `HELM_REQUIRED`
  (`static-configuration-tests.md`, "How they run"). CI builds no patched Helm and
  checks no determinism (D16).
- [ ] 3.7 Documentation, beside the behaviour:
  - `package-versions.md`, "The version check": the chart packed only by the declared
    packing build through `HELM_PACK_IMAGE`, `helm-build.json`, the build check, and
    `.helm-version`'s role beside it (D1, D16), with the subject in a load being the
    package the load packed (D12);
  - `chart-render-tests.md`, "The supported Helm", and `static-configuration-tests.md`,
    "How they run": which checks need the packing build (only the packing), how CI tests
    the packing with the stand-in, and the new gate (D16).
- [ ] 3.8 Verification:
  - unit tests: `make test-release-tooling` passes, with `test_pack_chart.py`,
    `test_load_build.py` and the re-aimed `test_release_bom.py`;
  - library integration (real Docker): 3.6's stand-in test passes locally where Docker
    runs;
  - with the deployer's image, `make pack-chart HELM_PACK_IMAGE=<supplied>` run twice on
    an unchanged tree gives one SHA-256 ("An unchanged chart is packed twice"). The
    section's notes record the SHA-256 and the image's digest, never its reference (D1);
  - `make check-packaging` passes.

  End-to-end: none exercises the packing or `load-build`, and none is owed. The lanes
  build their images by `build-dev`, not by the load. Owed by validation (ci tests.yml):
  job `test · test-deployment-packaging` — the stand-in packing test ran under its gate
  and passed, not skipped, and the `HELM_REQUIRED` cases of `test_release_bom.py` passed.

## 4. The load's stages, the inventory, and the retirement of `load-candidate`

Delivers R1, R3, R2's naming in the stores, and R7. It implements:

- D2's inventory write;
- D4's stages and `make load`;
- D8;
- D14's removals;
- D17's bare tags;
- the handbook's and terms' text.

Requirements: "A load stores a build and its inventory", "An uncommitted build is
loadable and marked", "One declaration of release components", and the removal of "A
release candidate is stored under its revision".

Files:

- `load.py` (its stages and `inventory`), and `scripts/release_bom.py` (the
  inventory's writer);
- the removal of `scripts/load_candidate.py` and of `publish_artifacts.py`'s push
  subcommands;
- `scripts/check_release_components.py`;
- `scripts/tests/` (new `test_load_stages.py` and `test_inventory.py`;
  `test_load_candidate.py`, `test_publish_artifacts.py`,
  `test_image_publication_contract.py`, `test_check_release_components.py`);
- the root `Makefile`;
- `docs/release-handbook.md`, `docs/development/ARCHITECTURE.md`,
  `docs/development/VALIDATION_RUNBOOK.md`, `tools/README.md`, and
  `openspec/specs/market-change-workflow/README.md`;
- under `docs/guidance/repository/`: `published-packages.md`, `images.md`,
  `packaging-checks.md` and `static-configuration-tests.md`.

- [ ] 4.1 The stages `load-wheels`, `load-images`, `load-charts` and `load-cli`, each a
  `load.py` step and a root target (D4, D17). Each pushes only what the record
  names to its one store:
  - each wheel to `<prefix>-wheels` as package `<distribution>`, version
    `<rev9>[-dirty]`;
  - each image and development image to `<prefix>-docker` as
    `arkhai:<name>-<rev9>[-dirty]`, and its bare `arkhai:<name>` on every load;
  - the chart to `<prefix>-helm` by `helm push` at its version, or at its dirty
    version;
  - the binary to `<prefix>-cli` as package `market`, version `<rev9>[-dirty]`.

  Before uploading, each deletes its own revision's version of each generic package it
  writes, and no other. Each adds what it pushed to `pushed`: the images' manifest
  digests, the chart's digest, and the wheels' and binary's SHA-256s. Each refuses,
  uploading nothing:
  - with no record;
  - when HEAD or the dirty state differs from the record;
  - when a local artifact no longer has its recorded identity;
  - when a destination parameter is missing, or differs from the record's, naming the
    parameter and both values.

  Unit tests in `test_load_stages.py`, through the runner seam:
  - each store's exact commands, clean and dirty;
  - "A stage runs after the build moved";
  - "A stage runs against another destination", exiting non-zero;
  - the bare tags moved on a dirty load;
  - "An uncommitted build of a commit whose clean build is loaded": the clean names and
    chart version untouched;
  - "A clean revision is loaded twice": only the binary, and an uncommitted build's
    changed wheels, are deleted and replaced;
  - a stage run alone resuming a recorded load;
  - each `<rev9>[-dirty]` the stages write taken from the build record's source revision
    and dirty state, clean and dirty (79.1 / 80 / 81, D4).
- [ ] 4.2 `make inventory` (D2, R3):
  - it takes `INVENTORY_BUCKET`, and refuses one differing from the record's;
  - it writes the layout-2 inventory from the record alone, using 2.1's writer, and
    refuses, naming the artifact, unless every recorded artifact has a pushed digest
    ("The inventory is written before every push");
  - it hashes the exact file it uploads, as `inventories/simple-compute-market/sha256-<hex>.cdx.json`;
  - it reads `principal` from `gcloud config get-value account` at run time, and writes
    it nowhere in the repository;
  - it refuses a metadata value holding a comma before the write;
  - it writes with `gcloud storage cp --if-generation-match=0`, content type
    `application/vnd.cyclonedx+json`, and the metadata `arrived-by=load`, `principal`
    and `tool-revision` (the full HEAD commit);
  - when the precondition fails, it reads the object back, and succeeds only when the
    object hashes to its name ("The same bytes are loaded again"), never judging from
    gcloud's text;
  - it never amends an object.

  Unit tests in `test_inventory.py`:
  - the inventory's exact bytes for a fixed record, clean and dirty
    (`arkhai:uncommitted`, the purls' revision names, no bare tag);
  - the exact `gcloud` arguments;
  - the comma refusal;
  - the read-back passing and failing;
  - a re-serialization never happening between hashing and upload.
- [ ] 4.3 `make load` runs `load-build`, `load-wheels`, `load-images`, `load-charts`,
  `load-cli` and `inventory` in order, taking D4's parameters (D2, D4).
  - Its stdout is exactly `OK: simple-compute-market inventory sha256:<hex>`.
  - Every recipe echo, step name, and Docker, Helm and gcloud progress goes to stderr.
  - It stops non-zero at the first step that refuses.

  A test in `test_load_stages.py` runs the target with the steps stubbed through the
  runner seam, and asserts stdout is one line and the steps' output is on stderr ("The
  load's output is read by a script"). A Makefile dry-run test holds the order.
- [ ] 4.4 The removals, with no compatibility path (D4, D14):
  - `make load-candidate` and `scripts/load_candidate.py` with its test;
  - `AR_GENERIC`, and `build-candidate`;
  - the generic `wheelhouse` and `chart` packages;
  - `push-images`, `push-dev-images`, `push-charts`, `push-cli`,
    `push-runtime-artifacts`, and `publish_artifacts.py`'s push subcommands with their
    tests.

  `test_image_publication_contract.py`'s `build-candidate` cases are re-aimed at
  `load-build`'s builds. Then `rg -n
  'load-candidate|build-candidate|AR_GENERIC|push-(images|dev-images|charts|cli|runtime-artifacts)'`
  finds none outside `openspec/changes/`.
- [ ] 4.5 `check_release_components.py`'s enumeration rule names `load`, its stages and
  `inventory`, where it named the push targets and `load-candidate` (D14). Its unit tests
  in `test_check_release_components.py` cover a stage that lists a component itself,
  which is refused and named ("A publish target names its own list").
- [ ] 4.6 `make inventory`'s exit contract (D11): exit 0 with exactly one `OK:` line on
  stdout, or non-zero with every refusal on stderr, a bare run refusing and changing
  nothing. 2.8's test covers it, for success, a refusal and a bare run.
- [ ] 4.7 Documentation, beside the behaviour (R7):
  - `docs/release-handbook.md`, in "The release", "Loading a release candidate", "The
    deployment's part", and "Running the lanes on a release candidate's images":
    - `make load`, its parameters (with `AR_PREFIX`'s default, D8), its stages, its
      build record and its stores;
    - the inventory's name and write;
    - what a later load of the same revision leaves, by kind (D4);
    - the bare tags' meaning (D17);
    - that the packing image is the deployer's parameter (D1);
    - a deployer deriving the record by the transform and checking it with
      `check-release-bom` (D3);
    - a deployment selecting an image by digest setting no `pullPolicy: Always` (D13).

    The deployer is named generically, and a release is stated by this repository's own
    record.
  - `docs/development/ARCHITECTURE.md`:
    - Terms: the rows *build*, *inventory*, *load*, *promotion*, *environment* and *bare
      tag* (D17), each citing `releasing.md`, and the *release candidate* and *candidate
      store* rows rewritten against them (D9);
    - "Build, packaging, and initialization": a release stated by its
      `releases/<semver>` branch, its tag and its bill of materials; that release facts
      come only from this repository and need no cloud state (D11).
  - `published-packages.md`:
    - its definitions, by this repository's record;
    - that a deployer derives the wheels' and the binary's `<rev9>[-dirty]` store
      versions from the inventory's `arkhai:source-revision` and `arkhai:uncommitted`,
      and holds their bytes to each component's SHA-256 (79.1 / 80 / 81, D11);
    - that the packing image's digest is the deployer's and never committed (D1);
    - "What a release comprises": the load in place of `build-candidate`.
  - `images.md`: the wheelhouse label's check in `load-build` (D10).
  - `packaging-checks.md`: the enumeration rule (D14).
  - The commands that name the removed targets, re-pointed at the load or removed:
    - `static-configuration-tests.md`'s `build-candidate` example;
    - `VALIDATION_RUNBOOK.md`'s push commands;
    - `tools/README.md`'s `push-images`;
    - `openspec/specs/market-change-workflow/README.md`'s revision tag sentence.
- [ ] 4.8 Verification. These are unit tests, with the static configuration tests among
  them:
  - `make test-release-tooling` passes, with `test_load_stages.py` and
    `test_inventory.py`;
  - `make check-packaging` passes, with `check-release-components`;
  - `make -n load AR_PROJECT=p AR_LOCATION=l HELM_PACK_IMAGE=r@sha256:<64 hex>` prints
    the six steps in order.

  End-to-end: no pipeline scenario runs `make load`, and none can be owed: a load is an
  external mutation. The pipeline's lanes, which build through `build-dev`, are
  regression evidence for the removals.
- [ ] 4.9 The first real load into dev (D15), after 4.8 passes, under the gate in
  "Readiness":
  - If the session has not been granted the mode, or its environment lacks the
    parameters, it stops and says so; it never asks for the values in a file.
  - It runs `make load` on a clean tree at the section's commit, its parameters read
    from the environment alone.
  - It records in this task's notes only:
    - the `OK:` line;
    - the inventory read back by its object name, hashing to the digest the line names;
    - the packing image's digest beside the chart package's SHA-256 (D1).

  The notes name no project, location, prefix, bucket, image reference or principal.
  The load is accepted on its own run's effects (`operational-commands.md`, "An
  operational command is accepted on its own run's effects"), and the round's review and
  validation read what it recorded. A failed load is diagnosed like any failure, and
  stops the section.

## 5. Closeout

The workflow's parts, in order, with this repository's own after "Campaign index
currency". Closeout changes documentation only. A part needing a code edit returns the
change to implementation.

- [ ] 5.1 **Comment hygiene — confirm.**
  - Run `make check-comment-hygiene`, `change-workflow check change-names
    load-builds-as-inventories` and `change-workflow check task-references
    load-builds-as-inventories`.
  - Read the comments and docstrings sections 1–4 added, among them `load.py`,
    `pack_chart.py`, `check_release_bom.py`, `chart_content_digest.py`, the charts'
    helpers and the stand-in Dockerfile, for wording that narrates the change or names
    `load-candidate`'s retirement.

  Anything to rewrite returns the change to implementation.
- [ ] 5.2 **Import placement — confirm.** Check the imports added in the scripts and
  tests the sections created or edited. One that should move returns the change to
  implementation.
- [ ] 5.3 **Documentation compliance.**
  - Re-check D1–D17 against `openspec/README.md`'s placement table.
  - Confirm that each document sections 1–4 wrote states the current system,
    declaratively.
  - Search `docs/`, `openspec/specs/`, `AGENTS.md` and each `README.md` for
    `load-candidate`, `build-candidate`, `AR_GENERIC`, the push targets, "candidate
    store", and a release defined as what a deployment promoted, and resolve each.
- [ ] 5.4 **Narrative compression.** Compress the completed notes of sections 1–4 to
  final behaviour, material evidence (the packing image's digest and the package
  SHA-256, the first real load's `OK:` line), deferred work, and destinations. Move any
  rationale not yet in `design.md` there first.
- [ ] 5.5 **Roadmap currency.** Expected disposition: `docs/development/ROADMAP.md` owes
  nothing. The Package and release readiness campaign is not a roadmap goal, and no
  market behaviour changes. Record the disposition in the promotion record.
- [ ] 5.6 **Campaign index currency.**
  - Set this change's row in `openspec/changes/README.md`.
  - Remove "Unowned: the candidate store is named for the binary", which R1 resolves
    (D14).
  - Correct the campaign's sentence that the bill of materials' format is defined with
    the deployment outside this repository: layout 2 is this repository's.
  - Run `make check-change-index`.
- [ ] 5.7 **Packaging.** Run `make check-packaging` and resolve every failure. Run `make
  check-architecture-change CHANGE=load-builds-as-inventories`. `make
  check-agent-skills` is owed only if a section touched `.agents/`, `.claude/` or
  `.codex/`.
- [ ] 5.8 **End-to-end pipeline.** Record, from the latest passing validation's record:
  - the pipeline run, with each lane's result, as regression evidence: no scenario runs
    the load;
  - the `helm` kind's release of the bumped charts;
  - `tests.yml`'s job `test · test-deployment-packaging`, owed by section 3;
  - 4.9's first real load: its `OK:` line, and the packing image's digest beside the
    chart package's SHA-256.

  Or record an explicit blocker naming its cause.
- [ ] 5.9 **Promotion.** Confirm each destination the proposal's "Knowledge to promote"
  names is written as sections 1–4 wrote it, and write any not yet written:
  - D1: `published-packages.md` (the digest is the deployer's); `package-versions.md`,
    "The version check"; the release handbook, "Loading a release candidate".
  - D2 and D4: the release handbook, "Loading a release candidate".
  - D3: `published-packages.md`, "The bill of materials"; the handbook, "The
    deployment's part".
  - D5: `python-version.md`, "Build requirements"; `packaging-checks.md`, "Checks".
  - D6: `published-packages.md`, "The bill of materials".
  - D8: the handbook.
  - D9 and D17: `ARCHITECTURE.md`, "Terms".
  - D10: `images.md`, "Images".
  - D11: `published-packages.md`, "The release record"; `ARCHITECTURE.md`, "Build,
    packaging, and initialization".
  - D12: `package-versions.md`, "The version check".
  - D13: `helm-charts.md`, `chart-render-tests.md`, and the handbook's `pullPolicy`
    statement.
  - D14: the handbook, and `packaging-checks.md`.
  - D16: `chart-render-tests.md`, "The supported Helm"; `static-configuration-tests.md`,
    "How they run"; `package-versions.md`.
  - D7 and D15 have no permanent destination.

  `openspec/specs/deployment-state/spec.md` is written by the archive (5.11).
  `deployment-state` has no `index.md` and no capability is new, so
  `openspec/specs/README.md` is unchanged. Run `make check-spec-index
  CHANGE=load-builds-as-inventories`, and complete the design promotion record below.
- [ ] 5.10 **Guidance placement.** Read each guidance section sections 1–4 wrote against
  the layer test. Among them, `helm-charts.md`'s "Every chart takes pod labels": its
  neutral rule moves to a new section of `docs/guidance/engineering/helm.md`, and the
  repository's instance — the value names, the colliding selector key,
  `test_pod_labels.py` — stays in `helm-charts.md`, citing it (O2 of round 1's triage).
  Run `make check-guidance`.
- [ ] 5.11 **Documentation citations.** Run `make check-doc-citations
  CHANGE=load-builds-as-inventories` and resolve every match. Then run `change-workflow
  openspec validate load-builds-as-inventories --strict`.
- [ ] 5.12 **Archival.** Last, run `change-workflow openspec archive
  load-builds-as-inventories -y`, merging the deltas:
  - five requirements added;
  - five modified;
  - "A release candidate is stored under its revision" removed.

  Then read `openspec/specs/deployment-state/spec.md` against the shipped code, and fix
  any text behind it there.

## Design promotion record

Completed at 5.9.
