# Tasks

## Readiness

Planned 2026-12-19 against `design.md` (D1–D17), as design review 24's triage left it
and as the owner settled planning's two questions without another design review: the
exit contract `make` can deliver, and the first real load as the load section's last
task (D11, D15). The owner also took up the refusal of a chart version spanning both
layouts (D11).

Replanned 2026-12-20 against D1–D31. Round 1's triage had returned the change to design
(`reviews/35-implementation.triage.md` and `reviews/37-implementation-owner.triage.md`),
and design review 60's triage advanced it (`reviews/60-design.triage.md`).

- Sections 1 and 2 stand as round 1 implemented them. Correction notes mark where the
  tool wheel moves their code.
- Sections 3 and 4 are replanned, and 3a, 3b and 4a are added, in D30's order:
  - 3, 3a and 3b are the wheel, and this repository onto it;
  - 4 and 4a are the load.
- The closeout keeps section 5 and its task numbers.

- **External inputs, ready.** The packing image is published, and the deployer supplies
  it as `HELM_PACK_IMAGE`. The wheels repository and the inventory bucket exist. The tool
  wheel needs none: it is built here and distributed nowhere (D22).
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

  Correction (replanned against D18, D25, D29): the layout-2 reader moves into the tool
  wheel. Section 3 (3.2) writes it there under a profile, with D28's fixes. 3a.1
  replaces this reader with a dispatch to the wheel's `parse`, keeps the layout-1 reader
  here, and moves the layout-2 cases out of `scripts/tests`.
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

  Correction (replanned against D18, D19, D25): `read_chart_package` and
  `git_ignored_members` move into the wheel, as `read_chart_package(path, ignored=)` and
  `build_inventory.git.ignored_under(chart_dir)` (3.4). 3a.1 re-points their callers.
  The content digest stays here, over the package's `members`.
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

  Correction (D28, 35 F2): a refused run names every tag it compared as well (3a.3).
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

  Correction (D1, D14): 3b.3 makes `dist-helm` pack through the declared build. 4a.3
  removes `load_candidate.py` with `load-candidate`.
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

  Correction (D27, 37 O1): 3a.4 moves the literal to `.source-date-epoch`. Every Makefile,
  and `check-build-requirements`, then reads it from there.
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

  Correction (D23, D28, D31): layout 2's full statement moves to the wheel's README
  (3.7). `published-packages.md` keeps this repository's instance, citing the README,
  and describes layout 1 only by its pointer to `marketplace-v0.5.0` (3a.5).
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

  Correction (replanned 2026-12-20): this handoff names the plan before its redesign. Its
  targets are now:
  - 3.2's packing, 3.3's removals and 3.4's re-aimed cases: 3b;
  - 3.5's `load-build`: 4.1;
  - 4.3's and 4.6's single stdout line: 4a.2 and 4a.5.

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

  Planned on 2026-12-20:
  - 79.1: 3.2 and 3.5, and 3a.2;
  - 35 F1: 3.2, and 3a.1;
  - 35 F2: 3a.3;
  - O1: 3a.4;
  - O3: 3.7 and 3a.5;
  - O2: 5.10.

## 3. The tool wheel's core

Replanned against the reviewed design (D18–D31). This section's earlier plan, the chart's
packing and `load-build`, is now sections 3b and 4.

Delivers R8's core. That is the standalone component `arkhai-build-inventory`, holding:

- the layout-2 reader under a profile, with D28's dirty-name rule and full-string
  matching;
- the deterministic writer, the record transform and `Names`;
- the chart package's member checks and the `git` helper;
- layout 2's vectors and the README.

It implements:

- D18 and D19, except the packing contract, which is 3b's;
- D20, D22, D24 and D26;
- D23's README and vectors;
- D28's 79.1 and 35 F1 in the wheel;
- D29's suite and structure test.

Requirements (`build-inventory`):

- "The tool wheel stands alone, and its core is pure";
- "Layout 2 is read under a repository's profile";
- "The wheel writes an inventory and derives a record";
- "A chart package is judged by its own members";
- "Test vectors hold every reader to the layout", for its layout-2 documents.

Files:

- new `tools/build-inventory/`: `pyproject.toml`, `LICENSE`, `README.md`, `Makefile` and
  `uv.lock`;
- its package `tools/build-inventory/src/build_inventory/`, holding the core's modules
  and `git.py`;
- its vectors under `tools/build-inventory/src/build_inventory/vectors/layout-2/`:
  `manifest.json`, `valid/` and `refused/`;
- its tests, under `tools/build-inventory/tests/`:
  - `unit/`, `test_structure.py` and `test_vectors.py` among them;
  - `integration/`, for the `git` helper;
- the root `Makefile` (`test-build-inventory`, in `make test`), and
  `.github/workflows/tests.yml`'s matrix;
- `tools/README.md` and `docs/guidance/repository/package-layers.md`.

- [x] 3.1 The component's frame (D20, D22, D26). It is laid out as
  `tools/injected-time/` is.
  - `pyproject.toml`:
    - distribution `arkhai-build-inventory`, version `0.1.0`, license MIT;
    - `requires-python = ">=3.10"` and `dependencies = []`;
    - a `dev` group of `mypy` and `pytest` alone;
    - Hatchling, with `packages = ["src/build_inventory"]`.
  - `LICENSE`, MIT.
  - A `Makefile`:
    - its targets are `build` (into `DIST_DIR`, `dist/` by default), `test`, `test-unit`
      and `typecheck` (`mypy src --strict`);
    - it exports `UV_PYTHON`, `UV_BUILD_CONSTRAINT` and `SOURCE_DATE_EPOCH` as every
      Makefile running `uv build` does today, and 3a.4 moves the last to
      `.source-date-epoch`.
  - Its lock, written by `make lock PROJECTS=tools/build-inventory`.
  - The root `test-build-inventory`, which runs its `make test`. It joins `make test`,
    and `tests.yml`'s matrix beside `test-injected-time`.
  - None of these: a root `dist-` target, an entry in `make dist`, in `make
    dist-release` or in `manifests/release-components.json`, or a target pushing it (D20,
    D22).

  `make check-packaging` passes with the new project. Its project-layout, lock and
  build-requirements checks are among the checks it runs.

  Done: `tools/build-inventory/` with `pyproject.toml` as planned, MIT `LICENSE`, the
  `.gitignore` the other tools carry, and a `Makefile` of `build`, `test`, `test-unit`
  and `typecheck`, exporting `UV_PYTHON`, `UV_BUILD_CONSTRAINT` and
  `SOURCE_DATE_EPOCH := 1580601600` as `tools/injected-time/Makefile` does. The lock
  was written by `make lock PROJECTS=tools/build-inventory`: mypy, pytest and their
  dependencies from public PyPI, nothing from the wheelhouse. The root
  `test-build-inventory` runs its `make test`, sits in `make test` after
  `test-injected-time` and in `tests.yml`'s matrix beside it;
  `scripts/tests/test_tests_workflow.py` passes, holding the matrix to `make test`. No
  `dist-` target, no entry in `make dist`, `dist-release` or the declaration, and no
  push target. `make check-packaging` passes: `check-uv-setup`, `check-locks`,
  `check-python-version`, `check-build-requirements`, `check-project-layout` and the
  rest, each `OK:`.
- [x] 3.2 The layout-2 reader, `parse(data, profile, source=)`, under `Profile(subject,
  vcs, oci_namespace, npm_group, platforms)` (D19, "Layout 2 is read under a repository's
  profile"), as `design.md`'s "Layout 2" states it:
  - It returns a `Bom`: its layout, its version (none for an inventory), its source
    revision, whether it is uncommitted, a record's inventory digest, its own digest,
    `revision_name` and `is_inventory`.
  - Each of its `Component`s gives its kind, name, version and identity. It also gives
    an image's `tag` and a wheel's `file_name`, each none for the other kinds.
  - Otherwise it raises `BomRefused`, listing every `Refusal(code, where, message)` at
    once.
  - It matches every field and purl whole (`fullmatch`, 35 F1).
  - The dirty-name rule: a tag and a chart version follow `arkhai:uncommitted` exactly.
    A committed document's chart version carrying `-dirty` at all is refused (79.1, D28).
  - A wheel's `file_name` follows layout 2's grammar, its version the component's own.

  It ports the layout-2 rules round 1 wrote in `scripts/release_bom.py` (2.1) under the
  profile, and imports nothing from `scripts/`. Unit tests over documents the tests
  build, every scenario of the requirement among them:
  - a committed document naming a dirty image tag, or a dirty chart version, refused
    with `dirty-name`;
  - a wheel's file name naming another version;
  - a deployer locating a wheel;
  - a field ending in a newline, on `arkhai:inventory`, a hash and a purl;
  - several problems, refused at once;
  - each key a kind does not admit;
  - a registry URL;
  - a subject, vcs link, namespace, group or platform other than the profile's.

  Done: `build_inventory/reader.py`'s `parse(data, profile, source=)`, `Bom`,
  `Component` (with `tag` and `file_name`, defaulting to None so 3a's layout-1 reader
  can build one), `Refusal`, `BomRefused` and `Code`, the reader's fifteen codes as a
  `str` enum; `profile.py`'s `Profile`. It ports 2.1's layout-2 rules, imports nothing
  from `scripts/`, and matches every field and purl with `fullmatch`. `where` names a
  component by bom-ref (`components[<i>]` where the bom-ref is unreadable), a subject
  property by its name, and otherwise the field's dotted path.

  Beyond 2.1's reader, each a rule the layout states or CycloneDX requires, refused
  rather than left to a check:
  - a bom-ref named twice is refused (`duplicate-component`). CycloneDX holds a bom-ref
    unique, and the deployer's lookup by bom-ref needs one component. Round 1's reader
    kept a repeat for `check-release-record` to name; that stays so for layout 1, and
    `Bom.by_ref()` still lists every component per bom-ref, so 3a's layout-1 reader can
    build the wheel's `Bom`.
  - A component with an unknown key is judged in its other fields too, so several
    problems in one component are listed together.
  - Where the subject's revision or uncommitted flag is refused, the components' names
    are not judged, so the subject's one fault is one refusal.
  - The purl patterns exclude whitespace from each part, so a trailing newline on a
    wheel's purl is `purl`, not `file-name`.

  A wheel's file name, on the coordinator's input (workflow log seq 123) that "its tags"
  left two readers free to disagree: the grammar is the binary distribution format's,
  matched whole: `<distribution>-<version>[-<build tag>]-<python tag>-<abi tag>-<platform
  tag>.whl`, the build tag `[0-9][A-Za-z0-9_.]*`, each tag
  `[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*` (`wheel_file_name_pattern`). It is the coordinator's
  proposal but for one tightening: a member of a compressed set may not be empty, so
  `py3.` and `.py3` are refused, where `[A-Za-z0-9_.]+` would admit them. The README, the
  design's "Layout 2" bullet and the `build-inventory` delta state it, the delta with a
  scenario "A wheel's file name has two tags"; the vectors hold the coordinator's cases.
  This states the format the design already names; no decision moved.

  Unit tests in `tests/unit/test_reader.py`, 81 with parametrization, over documents
  the writer writes, each changed where its case says, and a few raw byte strings:
  every scenario of "Layout 2 is read under
  a repository's profile" (a committed dirty image tag and dirty chart version,
  `dirty-name`; a file name naming another version, `file-name`; a deployer locating a
  wheel; a newline on `arkhai:inventory`, a hash, an image's and a wheel's purl, the
  revision and the flag; several problems at once); each key a kind does not admit or
  requires; a registry URL and a URL elsewhere; the subject, vcs link, namespace, group
  and platform against the profile, and another profile reading its own documents; the
  file-name grammar admitted and refused, 7 and 15 names, through
  `wheel_file_name_pattern` itself; `parse`'s `file-name` refusal is tested for a
  wrong version here, and for two tags and an empty tag by their vectors (3.5). All
  pass.
- [x] 3.3 The writer, the transform and `Names` (D19, D24, "The wheel writes an inventory
  and derives a record"):
  - `write_inventory(profile, source_revision=, uncommitted=, components=)`:
    - it takes `Wheel`, `Image` (with `development=`), `Chart`, `Binary`, `File` and
      `Npm`;
    - it names each image's tag, and an uncommitted chart's version, through `Names`;
    - it writes in D19's form: keys in the normative example's order, components sorted
      by bom-ref, `indent=2`, and a final newline.
  - `record_from_inventory(data, profile, semver=)` refuses a document that is no
    inventory. Otherwise it drops every `dev-image`, sets the subject's version, and
    appends `arkhai:inventory`, in the writer's form.
  - `Names(source_revision, uncommitted)` gives `revision`, `image_tag` and
    `chart_version`.

  Unit tests:
  - the same components in another order give the same bytes ("One build is written
    twice");
  - what the writer writes parses, clean and dirty;
  - for its components, the writer writes the fields and values of `design.md`'s
    normative inventory, its placeholders filled;
  - a record derived from an inventory holding a `dev-image` ("A record is derived from
    an inventory");
  - a record offered to the transform ("A record is offered to the transform");
  - `Names`, clean and dirty, a `<rev9>` of digits among them.

  Done: `writer.py`'s `write_inventory`, `record_from_inventory`, `serialize`,
  `NOT_AN_INVENTORY` and the artifacts `Wheel`, `Image`, `Chart`, `Binary`, `File` and
  `Npm` (`Artifact`); `names.py`'s `Names`, with `rev9` beside `revision`, `image_tag`
  and `chart_version`, refusing a revision that is not 40 lowercase hex. The writer reads
  what it wrote back under the profile and refuses (`BomRefused`) an artifact the layout
  does not admit rather than write it. The transform writes the writer's form whatever
  form its inventory came in (D19, D24): every object's keys in the writer's order,
  components sorted, the subject's properties in their own order with
  `arkhai:inventory` last; and it reads its result back, so a semver the layout does
  not admit is the reader's `value` refusal at `metadata.component.version`; a document
  that is no inventory is `not-an-inventory`, a code apart from the reader's.

  Unit tests in `tests/unit/test_writer.py`, 21: the normative inventory's fields,
  values and key order for its components; the one form; `file` and `npm` keys in the
  table's order; "One build is written twice"; what it writes parses, clean and dirty;
  the dirty names written; a malformed artifact refused; "A record is derived from an
  inventory", nothing else changing, key for key; another producer's inventory, every
  key and the components reversed and compact, giving the writer's record but for its
  digest; "A record is offered to the transform"; a semver refused;
  `Names` clean, dirty, a `<rev9>` of digits, and four revisions refused. All pass.
- [x] 3.4 The chart package's member checks, and the `git` helper (D18, D19, "A chart
  package is judged by its own members"):
  - `read_chart_package(path, ignored=)` returns the package's name, version, SHA-256 and
    members, from the file alone. As 2.2's checks do, it refuses:
    - a path stored twice;
    - members outside one top-level directory;
    - a `Chart.yaml` with no name or version;
    - a file that is not a gzipped tar;
    - a member path `ignored` names.
  - `build_inventory.git.ignored_under(chart_dir)` returns the `ignored` callable. It
    runs `git check-ignore -z --stdin` in the chart's directory over the member paths.
    Exit 1 is a pass, and any other failure is refused.

  Unit tests over package tarballs the tests write, through the `ignored` seam:
  - each refusal;
  - the members and the SHA-256, by value.

  External-process integration tests with `git`, in a scratch repository:
  - a member path Git ignores is refused and named ("A package stores a path Git
    ignores");
  - an ignored file the package does not store passes ("A file is ignored on disk but not
    packaged");
  - a tracked file an ignore rule matches passes;
  - a chart directory outside any repository is refused.

  Done: `package.py`'s `read_chart_package(path, *, ignored)`, `ChartPackage(name,
  version, sha256, members)`, `members` a read-only mapping of archive path to bytes, and
  `PackageRefused`; `ignored` is required, so no caller skips the check. `Chart.yaml`'s
  name and version are read by pattern, as `chart_field` in
  `scripts/release_components.py` does, since the standard library has no YAML parser. A truncated package
  (`EOFError`, `zlib.error`) is refused as unreadable, beside 2.2's refusals.
  `git.py`'s `ignored_under(chart_dir)` is 2.2's `git_ignored_members` as a callable.

  Unit tests in `tests/unit/test_package.py`, 14, over packages the tests write, through
  the seam: each refusal, the member paths the answer is asked about, and the members
  and SHA-256 of a fixed package by value (`4242b540…`, its bytes embedded as base64,
  since a package compressed at run time carries the time and the zlib build).
  External-process integration with `git` in `tests/integration/test_git.py`, 5, in a
  scratch repository: "A package stores a path Git ignores", "A file is ignored on disk
  but not packaged", a tracked file an ignore rule matches, paths judged by name, and a
  directory outside any repository refused (`GIT_CEILING_DIRECTORIES` bounding Git's
  search to the scratch directory). All pass.
- [x] 3.5 Layout 2's vectors (D18, D23, "Test vectors hold every reader to the layout").
  They are package data under
  `tools/build-inventory/src/build_inventory/vectors/layout-2/`:
  - `manifest.json` states the profile, under D19's field names, and every case. Each
    case names its file. A refused case also names its refusals by code and `where`,
    never by message.
  - `valid/` holds an inventory and a record, clean and dirty, with every kind.
  - `refused/` holds a case for every refusal code the reader makes. D28's committed
    dirty image tag, its committed dirty chart version, and the trailing newlines are
    among them.

  `test_vectors.py`, a unit test:
  - reads the manifest through `importlib.resources.files("build_inventory") / "vectors" /
    "layout-2"`;
  - runs every case through `parse`;
  - fails, naming the code, when a refusal code the reader can make has no case ("The
    reader gains a refusal").

  3b.1 adds the packing cases to the set.

  Done: `vectors/layout-2/manifest.json` (`layout`, `profile`, `cases`) and 48 cases: 5
  valid (an inventory and a record, clean and dirty, every kind, and
  `wheel-file-names.cdx.json` with an uppercase distribution, a build tag and the
  compressed sets `py2.py3` and `manylinux_2_17_x86_64.manylinux2014_x86_64`), and 43
  refused, every one of the reader's codes among them. A valid case states its `expect`:
  version, revision, flag, inventory digest, document digest, revision name and each
  component's fields, `tag` and `file_name` included, in document order; a refused case
  its `(code, where)` pairs exactly, each a single fault but the two-fault "several
  problems" and the URL case, whose platform is also not the profile's. The documents
  were written once by the writer and changed in one place by a script outside the
  repository, which asserted each refusal; they are fixed data now. The coordinator's
  refused cases are `wheel-file-name-with-two-tags`, `-with-an-empty-tag` and
  `-naming-another-version`, beside `-with-an-empty-compressed-tag`, a build tag not
  beginning with a digit, the distribution's dots kept, and a source archive.

  `tests/unit/test_vectors.py`, 53 unit tests, reads them through
  `importlib.resources.files("build_inventory") / "vectors" / "layout-2"`: every valid
  case to its `expect`, every refused case to its refusals, the manifest naming every
  file and each case one kind, and every `Code` with a case, `codes_without_a_case`
  naming a planted code ("The reader gains a refusal"). All pass.
- [x] 3.6 The structure test, `tests/unit/test_structure.py` (D29, "The tool wheel stands
  alone, and its core is pure"). It holds:
  - every module imports only the standard library and its own package;
  - no core module imports `subprocess` or `build_inventory.git`, nor
    `build_inventory.packing` once 3b.2 adds it, and a failure names the module ("The
    core gains a subprocess call");
  - the core imported in a fresh interpreter where importing `subprocess` fails still
    parses a vector, so no process can start ("A document is read by a consumer with no
    Git or Docker");
  - the wheel `make build` writes carries every file under `build_inventory/vectors/`,
    each manifest among them, and a missing one is named ("A vector is left out of the
    built wheel");
  - with that wheel alone on `sys.path`, in a fresh interpreter, `importlib.resources`
    reads the manifest and every case it names ("The built wheel is installed with no
    checkout").

  The two built-wheel cases are external-process integration with `uv`, as
  `scripts/tests/test_wheel_timestamp.py` is. The rest are unit tests.

  Done, with a correction to the plan's placement: the structure test is
  `test_structure.py` at two levels. A test starting a process is external-process
  integration (`test-levels.md`, "Integration tests"), which `testing-python.md`'s
  "Test layout" puts under `tests/integration/`.
  - `tests/unit/test_structure.py`, 16 unit tests: the source imports only the
    standard library and itself; no core module (every module but `git`) imports
    `subprocess` or `build_inventory.git`, by any import form, relative imports
    resolved, each with a planted case naming the module ("The core gains a subprocess
    call"); no runtime dependency; the lock resolves nothing from the wheelhouse; and
    `missing_from_wheel` naming a planted missing vector ("A vector is left out of the
    built wheel"). `packing` joins the process modules when 3b.2 adds it.
  - `tests/integration/test_structure.py`, 3 external-process integration tests, with
    the Python, `make` and `uv` every runner has. A fresh `-I -S` interpreter, with a
    finder refusing `subprocess` and an audit hook refusing every event that starts a
    process, imports the core from the source and parses every valid vector ("A
    document is read by a consumer with no Git or Docker"; checked by hand to fail on
    importing `build_inventory.git` and on `os.system`). The component's `make build`,
    run with `MAKEFLAGS` stripped, writes a wheel carrying every file under
    `build_inventory/vectors/` ("A vector is left out of the built wheel", against the
    real wheel). That wheel, installed by `uv pip install --offline --no-deps
    --target` into a scratch directory, is read by a fresh `-I -S` interpreter outside
    the checkout with that directory alone on `sys.path`: it imports `build_inventory`
    from there and reads the manifest and every case through `importlib.resources`
    ("The built wheel is installed with no checkout").

  All pass. The external-process cases do not skip: Git, `make` and `uv` are on every
  runner the suite runs on, as `scripts/tests/test_wheel_timestamp.py` already
  relies on. The build may fetch Hatchling where uv's cache lacks it, as `make dist`
  does.

- [x] 3.7 Documentation, beside the behaviour:
  - The wheel's `README.md`, the component's interface (D23). It states:
    - layout 2 whole: the document; the subject, the inventory and the record; the
      kinds' table; the normative inventory; the dirty-name rule; a wheel's file name;
      and the record transform;
    - the profile, and the operations of D19 with the refusals' codes;
    - the writer's form;
    - the vectors, and how an adopter in another language runs them;
    - the wheel's version, apart from the layout's number (D26).

    The packing contract is 3b's.
  - `tools/README.md`, "Standalone infrastructure components", gains a `build-inventory/`
    entry (D20, D22, D29), saying:
    - what the wheel holds, and that its README is its interface and `build-inventory`
      its specification;
    - that it is built here, by its `make build`;
    - that it is no release component, which this repository distributes nowhere;
    - that the tools are to move to a repository of their own, which publishes them;
    - its tests, and `make test-build-inventory`.
  - `package-layers.md`'s paragraph on standalone components names it with its
    specification.

  Each links `openspec/specs/build-inventory/spec.md`, the file the delta creates, which
  the citation check resolves.

  Done:
  - `tools/build-inventory/README.md`: layout 2 whole (the document and subject, the
    inventory and the record with the transform, the kinds' table, a wheel's file name
    in its exact grammar, the dirty names, the normative inventory with `file` and
    `npm`); the profile; the operations with every refusal's code and `where`; the
    writer's form; the vectors, what passing them means, and how a Python adopter and
    one in another language run them; the wheel's version apart from the layout's.
  - `tools/README.md`, "Standalone infrastructure components", has `build-inventory/`
    with each point the task names.
  - `package-layers.md`'s standalone paragraph names it with its capability.

  Correction to the plan: `tools/README.md` and `package-layers.md` link
  `openspec/specs/build-inventory/spec.md`; the wheel's README does not, as no other
  standalone component's README links this repository's specifications, since it is
  lifted as it stands.
- [x] 3.8 Verification:
  - `make test-build-inventory` passes. That is `mypy --strict`, the unit tests with the
    vectors and the structure test, and the `git` helper's external-process integration
    tests.
  - A test that 3.2–3.6 names covers each scenario of `build-inventory`'s first four
    requirements, and of its vectors requirement except the packing cases.
  - `make check-packaging` passes.
  - `make test-release-tooling` still passes, since nothing in `scripts/` uses the wheel
    yet.

  End-to-end: none exercises the wheel, and none is owed, since the pipeline's lanes write
  no inventory.
  Owed by validation (ci tests.yml): job `test · test-build-inventory` ran the wheel's
  `make test` and passed.

  Done:
  - `make test-build-inventory` passes: `mypy --strict` on 7 source files, then 193
    tests: 185 unit (reader 81, vectors 53, writer 21, structure 16, package 14) and 8
    external-process integration (the `git` helper 5, the structure 3).
  - Each scenario of `build-inventory`'s first four requirements, and of its vectors
    requirement but the packing cases and one other, has a test named in 3.2–3.6. That
    one, "A reader in another language is checked", no test here can run:
    `test_vectors.py` runs the same check over this reader, and the README states how
    another runs it.
  - `make check-packaging` passes.
  - `make test-release-tooling` passes within `change-workflow run pre-commit`'s `make
    test`; nothing in `scripts/` uses the wheel yet.

  `change-workflow run test-before … --test tools/build-inventory/tests/unit/test_reader.py`
  at `46a83f685` fails at collection, `No module named 'build_inventory'`: every test
  of the section is of a project the base does not hold, which shows less.

  End-to-end: confirmed, none exercises the wheel, and none is owed. The `Owed by
  validation` line above stands as planned.

  Handoff for 3a:
  - `release_bom.py`'s dispatch imports `parse`, `Bom`, `Component`, `BomRefused` and
    `read_chart_package` from `build_inventory`. A `BomRefused`'s `str()` is the source
    then one line per refusal, `  <where>: <message> (<code>)`; the checks' stderr can
    print it as it stands. `PackageRefused` replaces `BomError` for packages.
  - `read_chart_package` takes `ignored` as a required keyword, called with the member
    paths alone: `ignored_under(chart_dir)` is 2.2's `git_ignored_members(chart_dir, …)`
    bound. `members` holds archive paths, top directory included, so layout 1's content
    digest is `dirhash(package.members.items())`, as 2.2's `dirhash(files.items())` was.
  - `Bom.by_ref()` lists every component per bom-ref, as `scripts/release_bom.py`'s
    does, so the record checks' repeat refusal reads a layout-1 `Bom` unchanged; the
    layout-2 reader itself refuses a repeat as `duplicate-component`.
  - `Component.tag` and `file_name` default to None; the layout-1 reader may leave them
    so or fill them.
  - The wheel reads `arkhai:uncommitted` as a `bool`; layout 1 has none, so its `Bom`
    says `uncommitted=False`, `inventory=None`.
  - The fixtures' `wheel()` builder writes `dist.replace('-', '_')`, which the grammar
    admits; a fixture whose distribution has dots needs the runs-to-`_` rule.
  - `tools/build-inventory/Makefile` exports the literal `SOURCE_DATE_EPOCH`; 3a.4 moves
    it to `.source-date-epoch` with every other Makefile.

  For the round's review, raised by the fresh-context check and declined here as the
  design's: the vectors' manifest, the README's normative inventory and the tests name
  this marketplace's profile and artifacts (`marketplace`, its vcs link,
  `arkhai-node-operator`, `market`), as D19's example manifest and D23 have them. A
  standalone component names no market concept (`tools/README.md`, "Standalone
  infrastructure components"), and the other components' structure tests hold a list of
  market terms; this one's does not, since its package data would fail it. A neutral
  example profile for the vectors would be a design change of D19, and of every vector.
  Also declined: a skip or gate for the external-process tests, whose Git, `make` and
  `uv` every runner has; and `test-unit` running the integration tests, as its sibling
  components' targets do.

  Fixed in round 2's triage (73 O2, the owner's decision at workflow log seq 130, which
  reverses the market-names item declined above): the vectors, the README and the tests
  are under a neutral example profile, and the structure test holds them to it (D23's
  last paragraph).
  - The profile is subject `example`, vcs link `https://git.example.org/example/product`,
    namespace `example`, group `@example`, platform `linux/amd64`. Its artifacts are
    image `server`, chart `example-chart`, wheels `example-lib`, `example-core` and
    `example.tool_kit`, binary `example-cli` and npm package `example-widget`; the dev
    image `dev-env` and the file `notes.txt` keep their names.
  - A one-off script outside the repository rewrote the manifest and every vector document
    naming the profile or an artifact, 46 of the 56; the packing build and reports,
    `not-json` and `not-an-object` name neither and are unchanged. It replaced the names
    textually, so each document keeps its form and its one planted fault. The new names sort as the old did, so every document stays in
    the writer's form. It then recomputed every document digest the manifest and the
    records state, a record's `arkhai:inventory` included. Every case keeps its codes; a
    `where` changed only where it names a component's bom-ref. `another-subject`'s
    subject is named `other`, its bom-ref the profile's.
  - The README's normative inventory, its profile and its examples are under the same
    profile. Its phrase "registry host" became "registry's hostname"; the reader's and
    packing build's docstrings were reworded where plain English matched a listed term
    (`listing`, `host`).
  - `tests/unit/test_structure.py` gains the siblings' `MARKET_TERMS`.
    `test_the_source_vectors_and_readme_name_no_market_concept` reads every file of the
    package, its modules and its vectors, the README and `pyproject.toml`, whose
    description an index shows. It admits only the layout's five property names
    (`arkhai:bom-layout`, `source-revision`, `uncommitted`, `inventory` and `platform`),
    which only a new layout could rename, and the distribution's name.
    `test_a_planted_market_term_is_found` plants a term in a module, in a vector, as an
    image namespace, as another `arkhai:` property, as a property name extended, in the
    README and in the project.
  - The `build-inventory` delta's scenario examples are unchanged, as the owner agreed:
    the delta is this repository's specification of the component and does not ship with
    it.
  - Evidence:
    - `make test-build-inventory`: `mypy --strict` passes on 9 source files, then 263 pass
      (unit and external-process integration; 255 before, the eight new being the market
      check and its seven planted cases).
    - `change-workflow run test-before … --test
      tools/build-inventory/tests/unit/test_structure.py --at 2a3ef968f` fails at the
      round's head, on `test_the_source_vectors_and_readme_name_no_market_concept` alone,
      naming the README, `packing_build.py`, `reader.py` and the vectors.
    - The fresh-context check of the diff against `2a3ef968f` confirmed every manifest
      digest, every record's `arkhai:inventory` and the writer's order, and found no
      market name left and no real identifier. Fixed from it: the admitted names, first
      any `arkhai:<word>`, narrowed to the layout's five, with planted cases; this note's
      count of documents and `another-subject`'s wording; the structure test's
      docstring, which described where the code came from. Taken from its remark: the
      check reads `pyproject.toml` too.
    - `change-workflow run pre-commit`, over 54 changed paths outside the inert paths:
      `after-functional-change … passed, exit 0`, `pre-commit-functional … passed, exit 0`
      (`make validate-local`, `make check-packaging` and the full `make test` among it),
      `pre-commit … passed, exit 0`.
    - End-to-end: none exercises the wheel's vectors, and none is owed.

## 3a. This repository's release checks on the tool wheel

Delivers this repository onto the wheel. It implements:

- D11's dispatch, D21 and D25;
- D27's `.source-date-epoch`;
- D28's 35 F1 in the layout-1 reader, 35 F2, and 79.1 through the record checks;
- D29's tests kept here;
- D23's and D31's documents.

Requirements (`deployment-state`):

- "A release check is an offline command with one exit contract": the checks run under
  plain `python3`, through the wheel's source;
- "A version changes when its contents change": every tag compared, on a refusal as on a
  pass;
- "Wheels build with a pinned backend": `.source-date-epoch`;
- "The release bill of materials holds content identities only": the profile and the
  dirty names;
- "A marketplace release is recorded by a tagged commit on its release branch".

Files:

- under `scripts/`: `release_bom.py`, `check_release_versions.py`,
  `check_release_record.py`, `check_release_bom.py`, `chart_content_digest.py` and
  `check_build_requirements.py`;
- under `scripts/tests/`: `release_bom_fixtures.py`, `test_release_bom.py`,
  `test_check_release_versions.py`, `test_check_release_record.py`,
  `test_check_release_bom.py`, `test_chart_content_digest.py`,
  `test_release_check_commands.py` and `test_check_build_requirements.py`;
- new `.source-date-epoch`, and every Makefile that runs `uv build`,
  `tools/build-inventory/Makefile` among them;
- under `docs/guidance/repository/`: `published-packages.md`, `package-versions.md`,
  `python-version.md` and `packaging-checks.md`;
- `docs/development/ARCHITECTURE.md`.

- [x] 3a.1 `release_bom.py` reads through the wheel (D11, D21, D25):
  - It puts `tools/build-inventory/src` on `sys.path`, beside its own directory, as the
    scripts already reach each other.
  - It holds this repository's `Profile`, with D19's values.
  - `parse` dispatches on `arkhai:bom-layout`:
    - `2` goes to the wheel's `parse`, under the profile;
    - `1` goes to the layout-1 reader kept here;
    - any other layout is refused.
  - The layout-1 reader:
    - is frozen;
    - builds the wheel's `Bom` and `Component`;
    - copies the field checks it needs rather than importing the wheel's private
      helpers;
    - now matches every field whole (35 F1).
  - The content digest is `dirhash` over `read_chart_package(...).members`, and
    `files_digest` stays.
  - Removed: its layout-2 `_Reader` rules, its `read_chart_package`,
    `git_ignored_members` and the archive helpers the wheel replaces. Their callers use
    the wheel's `read_chart_package` with `ignored_under`.

  Unit tests in `test_release_bom.py`:
  - the layout-1 reader's cases, a trailing newline on a layout-1 field among them;
  - the dispatch: a layout-2 document refused by the wheel's code and `where`, and layout
    `3` refused;
  - the content digest of the fixed package, by value, unchanged (`ed1afd50…`).

  The layout-2 cases and the package-archive cases leave `scripts/tests`, since they are
  the wheel's (D29). The real-Helm cases stay, for 3b.4.

  Done: `release_bom.py` inserts `tools/build-inventory/src` on `sys.path` after its own
  imports, then imports the wheel (`# noqa: E402`, as `scripts/architecture.py` does after
  its own path entry). It holds `PROFILE`, D19's values. `parse(data, source)` reads the
  stated `arkhai:bom-layout` from a plain JSON load. Then:
  - `2` goes to the wheel's `parse` under `PROFILE`, so every layout-2 refusal is the
    wheel's `BomRefused`, a repeated key among them (`repeated-key`);
  - `1` goes to `_parse_layout_1`, which decodes again refusing a repeated key;
  - anything else is `BomError`, "only layouts 1 and 2".

  The layout-1 reader (`_Layout1Reader`) is round 1's with the layout-2 branches gone.
  It matches every field and purl with `fullmatch`. It takes the subject, vcs link,
  namespace, npm group and platform from `PROFILE`, so the two layouts share them. It
  returns the wheel's `Bom(layout="1", uncommitted=False, inventory=None)` and
  `Component`, leaving `tag` and `file_name` None, which no check reads. It keeps a
  bom-ref named twice for the record check. `content_digest(package)` is
  `dirhash(package.members.items())`; `dirhash` and `files_digest` stay.

  Removed: the layout-2 rules, `archive_files`, `archive_digest`, `archive_paths`,
  `git_ignored_members`, and its own `ChartPackage` and `read_chart_package`.

  Outside the plan:
  - `release_bom` re-exports the wheel's names the scripts use (`Bom`, `BomRefused`,
    `ChartPackage`, `Component`, `PackageRefused`, `read_chart_package`,
    `ignored_under`, listed in `__all__`). This makes it the scripts' one way in. A
    script importing `build_inventory` itself would work only if it imported
    `release_bom` first, an order no import sorter keeps.
  - `scripts/tests/conftest.py` puts the wheel's source on the path for the tests,
    beside `scripts/`. The fixtures import the wheel's writer, which no script uses
    yet.
  - `package_chart` (kept until 3b.3) returns the wheel's `ChartPackage`. Its `ignored`
    seam now takes the member paths alone, and None means `ignored_under(chart_dir)`.

  Tests in `test_release_bom.py`, 45, unit but for the real-Helm cases, which are
  external-process integration with Helm:
  - the layout-1 reader's cases, the fixture parsing into the wheel's `Bom`;
  - a trailing newline refused on six layout-1 fields (the revision, a hash, the
    content digest, an image's purl, a wheel's purl, the version);
  - a layout-1 document holding `file`;
  - the dispatch:
    - a layout-2 inventory read under the profile;
    - a committed dirty tag refused with the wheel's `(dirty-name, image/registry)`,
      its text beginning with the source;
    - another vcs link refused as `profile`;
    - a layout-2 repeated key refused as `repeated-key`;
    - a stated layout of `"3"`, of the JSON number `2`, and of none refused;
    - not-JSON refused;
  - the dirhash and the wheelhouse digest;
  - the fixed package's content digest by value (`ed1afd50…`, unchanged), shared by
    two archives differing in order and metadata;
  - the pinned Helm's stub and real-Helm cases, re-pointed at the wheel's
    `read_chart_package` and `content_digest`.

  The real-Helm cases ran here, not skipped, under `.helm-version`'s v4.3.0. All pass.
  The layout-2 and package-archive cases have their counterparts in the wheel's unit
  suites, `test_reader.py`, `test_package.py`, `test_writer.py` and `test_vectors.py`,
  and in its integration `test_git.py`.
- [x] 3a.2 The checks run over the dispatch (D11, D28):
  - `check_release_versions.py`, `check_release_record.py`, `check_release_bom.py` and
    `chart_content_digest.py` read documents through `release_bom.parse`, and packages
    through the wheel's `read_chart_package`.
  - The fixtures build layout-2 documents with the wheel's `write_inventory` and
    `record_from_inventory`, in place of `release_bom_fixtures.py`'s own layout-2 builders
    and its `record_transform`.
  - Each refusal of the wheel's reader reaches stderr naming its `where`.

  Every existing test in the four checks' suites passes. New tests, against real git in a
  scratch repository as the suites' cases are:
  - `check-release-record` and `check-release-bom` refuse a committed record naming a dirty
    image tag, and one naming a dirty chart version, naming each component ("A committed
    record names dirty artifacts", 79.1);
  - `test_release_check_commands.py` runs each check with `PYTHONPATH` unset, so the
    wheel is reached only through its source in the checkout.

  Done: the four checks import from `release_bom` alone:
  - `check_release_versions.package_subject` reads the package with
    `read_chart_package(package, ignored=ignored_under(chart_dir))`, and takes its
    layout-1 identity from `content_digest`;
  - `chart_content_digest.py` does the same;
  - `check_release_record.py` and `check_release_bom.py` catch `BomRefused` beside
    `BomError`, the version check `PackageRefused` too.

  A `BomRefused`'s text is its source, then one line per refusal,
  `  <where>: <message> (<code>)`. Each check prints every line, indented, on stderr.
  Outside the plan:
  - `check_release_record`'s tag pattern is matched with `fullmatch` instead of its own
    `^…$`, whose `$` admitted a trailing newline. A tag ending in a newline is now
    refused, in `test_a_name_that_is_not_a_marketplace_tag_is_refused`.
  - `check-release-bom` prints a `BomRefused`'s refusals under its own line naming the
    record, without the refusal's own source line, which named the record again.

  `release_bom_fixtures.py`:
  - `declared_components(layout="2")` gives the wheel's `Wheel`, `Image`, `Chart` and
    `Binary`;
  - `inventory` is `write_inventory` under `PROFILE`, and `layout_2_record`
    `record_from_inventory` of it, each returning bytes, the latter with an
    `uncommitted` flag;
  - `as_document` loads bytes for a case to edit;
  - removed: `chart_2`, `file`, `record_transform`, `normative_inventory`, and
    `image`'s `uncommitted`.

  Tests, against real git in a scratch repository (external-process integration, as
  each suite's cases are):
  - existing cases re-pointed:
    - an uncommitted record is now written by the writer with every dirty name, so the
      reader admits it and `not_a_release` refuses it;
    - refusals of `arkhai:inventory` are asserted by `where` and code:
      `(arkhai:inventory, missing-field)` and `(…, value)`;
  - new, "A committed record names dirty artifacts":
    - in `test_check_release_record.py`, through `main`: stderr names `chart/chart` and
      `image/registry`, each `(dirty-name)`;
    - in `test_check_release_bom.py`, through `main`: stderr names the record once,
      then the two refusals, indented under it;
    - in `test_release_check_commands.py`, `make check-release-record` refuses a
      committed record with a dirty image, naming `image/registry` and `dirty-name`;
  - new, in `test_check_release_versions.py`, through `main`: an earlier release's
    layout-2 record naming a dirty image refuses the check of a package, and stderr
    names that record, then `image/registry`, `(dirty-name)`;
  - `_make` drops `PYTHONPATH` with the make variables, so every command runs with it
    unset;
  - outside the plan, one more case: with `PYTHONPATH` naming another `build_inventory`
    that fails to import, `make check-release-record` still passes over a layout-2
    record, so the checkout's source precedes a `PYTHONPATH` entry. That it precedes
    every other entry follows from `release_bom` inserting it at index 0, not from a
    test. Under `make test-release-tooling` the targets run the `python3` of uv's
    environment, first on `PATH`, so the tests show the wheel is not reached through
    `PYTHONPATH`. That a host's plain `python3` with nothing installed runs them is
    shown only by 3a.6's runs by hand.

  All pass.
- [x] 3a.3 A refused `check-release-versions` names every tag it compared, on one more
  stderr line (D28, 35 F2). A test in `test_check_release_versions.py` covers a wheel that
  matches one earlier record and conflicts with another ("One earlier record matches and
  another conflicts").

  Done: `check()` returns, on a refusal, the summary `compared <subject> with every
  earlier record (<tags>)`. `main` prints it after the refusals, as one more stderr line
  `check-release-versions: compared ….` and the pass's `OK:` line is unchanged.
  `test_one_earlier_record_matches_and_another_conflicts` releases `arkhai-core` 0.1.0
  in `marketplace-v1.0.0` and 0.2.0 in `v1.1.0`, then checks a package whose wheel is
  0.2.0 with other bytes. It runs through `main` and asserts the whole stderr: one
  refusal naming `marketplace-v1.1.0`, then the line naming both tags, with an empty
  stdout. External-process integration with git, as the suite's cases are. Passes.
- [x] 3a.4 The wheels' timestamp is read from `.source-date-epoch` (D27, O1):
  - The root file `.source-date-epoch` holds `1580601600`.
  - Every Makefile that runs `uv build` exports it with D27's line, by its own relative
    path, in place of 2.9's literal. The wheel's Makefile is among them.
  - `check_build_requirements.py` reads the value from the file. It refuses:
    - a Makefile running `uv build` that does not export it from `.source-date-epoch`, a
      literal included ("A Makefile builds a wheel without the timestamp");
    - a file holding anything but a non-negative integer.

  Unit tests in `test_check_build_requirements.py`: a literal export, a missing export,
  and a file holding `-1`, `abc`, or nothing. `test_wheel_timestamp.py` still passes,
  with the SHA-256 `cb110a97…`, so no wheel's bytes change.

  Done: `.source-date-epoch` holds `1580601600` and a newline. All 52 Makefiles
  exporting the literal now export D27's line by their own relative path (the root's
  `cat .source-date-epoch`), `tools/build-inventory/Makefile` among them, each one-line
  comment saying the times are `.source-date-epoch`'s. The root's comment and
  `check-build-requirements`' help say so too.

  `check_build_requirements.py`:
  - it refuses a missing `.source-date-epoch`, and one not matching `[0-9]+\n?` whole;
  - a Makefile running `uv build` must have at least one uncommented line setting
    `SOURCE_DATE_EPOCH`, and every such line must be D27's form by a path resolving to
    the root file. Such a line is:
    - an `export` or `unexport` of the variable;
    - a make assignment of any flavour;
    - a recipe's own `SOURCE_DATE_EPOCH=…`;
  - any other Makefile setting the variable on such a line otherwise is refused too. A
    sub-make's command-line value holds over the sub-make's own export;
  - otherwise it is refused as running uv build without exporting it "from
    .source-date-epoch alone", quoting each other line that sets it;
  - its `OK:` line reads the value from the file.

  Unit tests in `test_check_build_requirements.py`, 39, and the build-timestamp test:
  - the comment-only export;
  - literal exports of `1580601600`, `0` and nothing;
  - outside the plan, each also refused after the declared export:
    - a literal export;
    - an assignment of each of make's flavours, recursive, simple, both POSIX forms,
      conditional, appending and shell, and an override;
    - an `unexport`;
    - a recipe's own `SOURCE_DATE_EPOCH=0 uv build`;
  - outside the plan, two cases for a Makefile running no `uv build`:
    - handing a sub-make `SOURCE_DATE_EPOCH=0` on its command line is refused;
    - exporting the declared time passes;
  - a path not reaching the file;
  - a file holding `-1`, `abc`, nothing, a trailing space, or two newlines;
  - a missing file;
  - this tree, through `main`.

  `test_wheel_timestamp.py` passes, external-process integration with make and uv: two
  builds, one under `SOURCE_DATE_EPOCH=0`, write the same bytes. By hand, `make
  dist-injected-time` under `SOURCE_DATE_EPOCH=0` still writes `cb110a97…`, the
  SHA-256 `marketplace-v0.5.0` records, so no wheel's bytes changed. `change-workflow run test-before … --test
  scripts/tests/test_check_build_requirements.py --at 1b4a4f456`: 32 failed, 7 passed,
  on their assertions. Section 3's check refuses the declared export and knows no file.
- [x] 3a.5 Documentation, beside the behaviour:
  - `published-packages.md`:
    - Its opening: nothing in the marketplace release components reaches a public channel
      but the bytes a deployment validated (D31).
    - "The bill of materials":
      - layout 2 as the wheel's README and vectors define it, cited (D23);
      - this repository's instance: its profile's values (D19), and that it declares no
        file (D6);
      - layout 1 only by the plain-text pointer `git show
        marketplace-v0.5.0:docs/guidance/repository/published-packages.md`, its full
        description removed (D23, O3);
      - the transform as the wheel's function, and no command here applying it (D3,
        D24);
      - that the layout-1 reader, the content digest and the dispatch stay here (D25).
    - "Layout 2": reduced to this repository's use. It states the dirty-name rule the
      reader now holds (D28).
    - "The release record": the checks run under the host's plain `python3`, importing
      the wheel's source, offline, with nothing built or installed first. It says why
      `packaging.md`'s rule for consuming internal packages as built artifacts does not
      reach `scripts/` (D21).
  - `package-versions.md`, "The version check": a refusal names every tag compared
    (D28), and layout 1's content digest is computed here, over the package's members
    (D25).
  - `python-version.md`, "Build requirements": `.source-date-epoch`, beside the backend
    pin (D27).
  - `packaging-checks.md`, "Checks": the `check-build-requirements` row reads the
    timestamp from the file (D27).
  - `ARCHITECTURE.md`, "Build, packaging, and initialization": the public-channel
    sentence is scoped to the marketplace release components (D31).

  Done:
  - `published-packages.md`:
    - its opening: "nothing in the marketplace release components reaches a public
      channel but those bytes";
    - "The release record": rule 3 also refuses a layout-2 record naming an artifact
      by an uncommitted build's name. A new paragraph says the checks run under plain
      `python3`, offline, with nothing built or installed, reading layout 2 through the
      wheel's source that `release_bom.py` puts on the path. It says they run the
      source, not the built bytes, and why `packaging.md`'s "Internal packages are
      consumed as built artifacts" does not reach `scripts/`, which is no project and
      has no lock;
    - "The bill of materials": layout 2 as the wheel's README and vectors define it,
      citing the README's "Layout 2" and the `build-inventory` specification, and
      layout 1 only by the plain-text `git show` pointer. Layout 1's full description
      is removed. The section gives the dispatch, and says the layout-1 reader, the
      content digest and the dispatch stay here;
    - "Layout 2" is reduced to this repository's use: the profile's values as a table
      (`release_bom.PROFILE`), the components a record holds, that no file is declared
      and a `dev-image` is refused, the dirty-name rule the wheel's reader holds, and
      the transform as `record_from_inventory`, with no command here applying it. The
      kinds' table, the normative inventory and the three-step transform are removed,
      since the README states them.
  - `package-versions.md`, "The version check": a refusal names every tag compared on
    one more stderr line. Layout 1's content digest is `release_bom.content_digest`,
    over the members the wheel's `read_chart_package` reads, and no part of the wheel.
    The package is judged by the wheel's `read_chart_package` with `ignored_under`.
  - `python-version.md`, "Build requirements": `.source-date-epoch` and D27's export
    line, and the check's refusal of a file that is no non-negative integer.
  - `packaging-checks.md`, `check-build-requirements`' row: the export read from
    `.source-date-epoch` by a resolving path, any other export refused, and the file's
    refusal.
  - `ARCHITECTURE.md`, "Build, packaging, and initialization": "Nothing in the
    marketplace release components reaches a public channel …".
  - Outside the plan, `tools/README.md`'s `build-inventory/` entry: no script invokes the
    wheel, and the release checks import its source through `release_bom.py`. Its
    rule that a standalone component "is not invoked through `scripts/`" otherwise
    reads as if the import broke it.
- [x] 3a.6 Verification. These are unit tests, and external-process integration tests
  with `git`, `make` and `uv`:
  - `make test-release-tooling` passes;
  - `make test-build-inventory` passes;
  - `make check-packaging` passes, `check-build-requirements` among its checks;
  - `make check-release-record` and `make check-release-versions` pass with
    `TAG=marketplace-v0.5.0` and with `TAG=marketplace-v0.4.0`, over their layout-1
    records;
  - `make check-release-bom BOM=` passes over `marketplace-v0.5.0`'s record written to a
    file.

  End-to-end: none exercises the checks, and none is owed. They read records, packages
  and git, and the pipeline runs no release check.

  Done. The suites are unit tests and external-process integration with git, make and
  uv, as each task's notes label them:
  - `make test-release-tooling` passes: 1630 passed, no skips, the real-Helm cases
    among them. It was 1634 at section 2. The layout-2 and archive cases left for the
    wheel's suite, and this section's cases joined.
  - `make test-build-inventory` passes: `mypy --strict`, then 193 passed, with the
    wheel's Makefile reading `.source-date-epoch`.
  - `make check-packaging` passes, `check-build-requirements` among its checks: "…
    SOURCE_DATE_EPOCH=1580601600 from .source-date-epoch".
  - `change-workflow run pre-commit` passes: the relock, `make validate-local`'s
    packaging check and `make test`, then the workflow's checks and `make
    check-repository`.
  - `make check-release-record` and `make check-release-versions` pass with
    `TAG=marketplace-v0.5.0` and with `TAG=marketplace-v0.4.0`, each comparing the
    other.
  - `make check-release-bom BOM=` passes over `marketplace-v0.5.0`'s record written to
    a file.
  - `change-workflow run test-before` at `1b4a4f456`:
    - `test_check_build_requirements.py` fails on its assertions (3a.4);
    - `test_check_release_versions.py` fails at collection, importing
      `PackageRefused` from `release_bom`, which shows less. The other suites were not
      run there: each imports a name the base lacks, as this one does.

  End-to-end: confirmed, none exercises the checks, and nothing is owed by validation.

  Fresh-context check. It found no layering or packaging break. It reported seven
  smaller problems and three overstated claims, all fixed:
  - `published-packages.md`:
    - cited the root `make build` for the wheel's built form, which builds no tool
      wheel; it now names the wheel's own `make build` and its suite;
    - said every check runs with `PYTHONPATH` unset, as did
      `test_release_check_commands.py`'s docstring. One case sets it. The document
      drops the test's description, a test's account being no rule. The docstring
      names the case;
    - left an unwrapped line;
  - `tools/README.md` did not reconcile its "not invoked through `scripts/`" rule with
    the import (3a.5);
  - the fixtures named their alias `Component`, the wheel's parsed `Component`'s name.
    It is `Declared` now, written `dict[str, Any] | Artifact`;
  - `check-build-requirements` read only `export` lines, so a later `SOURCE_DATE_EPOCH
    := 0` or a recipe's `SOURCE_DATE_EPOCH=0 uv build` passed. The base check had the
    gap too. It now reads every line setting the variable (3a.4), and
    `packaging-checks.md` and `python-version.md` say so;
  - the evidence for 3a.2:
    - stderr was tested only for `check-release-record`. `check-release-bom`'s
      dirty-name case now runs through `main`, and a `check-release-versions` case
      covers an earlier record the wheel refuses;
    - the `PYTHONPATH` case's reach, and the `fullmatch` reason, are corrected above;
  - 3a.1's counterpart suites are named correctly.

  Second fresh-context check, of the fixes. It found no layering or packaging break,
  and no history in a comment. Fixed:
  - the stale test-before figures, re-recorded above;
  - the stated layouts in 3a.1's list;
  - no test for the tag's `fullmatch`, now one (3a.2);
  - untested assignment flavours, now each one (3a.4);
  - `test_release_check_commands.py`'s comment claiming more than its case shows;
  - `check_build_requirements.py`'s comment above `TIMESTAMP_DECLARATION`, which named
    the time rather than the file;
  - the check's last gaps, a sub-make's command-line value and an `unexport` (3a.4);
  - `check_release_versions.py`'s docstring, saying the summary named the matches;
  - `package-versions.md`'s unconditional "a refusal ends with one more line": only a
    version's refusal does, and an unreadable record or package is refused alone;
  - `check-release-bom` naming the record twice (3a.2);
  - the `archive_digest` helper's docstring, which claimed to compute as the check does.

  Declined, with reasons:
  - The paragraph in `published-packages.md`'s "The release record" is mostly
    description in a rules file. 3a.5, under D21, places it there, and its rule needs
    the how and why beside it.
  - `deployment-state`'s `architecture.md`, "Artifact and package boundary", still says
    checkout-relative imports do not decide what a consumer receives, and does not
    mention the release checks' source import. That is not wrong for consumers: the
    checks are not consumed. The plan places D21 in `published-packages.md` alone, and
    closeout's promotion (5.10) is where the companion is weighed.

  Handoff to 3b:
  - `release_bom.package_chart`, `pinned_helm` and `run_helm` remain for 3b.3 and 3b.4.
    `package_chart` already returns the wheel's `ChartPackage`, judged with
    `ignored_under(chart_dir)` unless a caller passes `ignored`.
  - The real-Helm cases in `test_release_bom.py` pass `ignored=lambda _paths: …` and take
    the layout-1 identity from `content_digest`. They are the cases 3b.4 moves.
  - Scripts reach the wheel only through `release_bom`, and the tests through
    `conftest.py`'s path entry. A new script needing a wheel name adds it to
    `release_bom`'s imports and `__all__`.

## 3b. The packing contract

Delivers R5's packing. It implements:

- D1;
- D16;
- D18's and D19's packing contract;
- D29's packing tests.

Requirements:

- `build-inventory`: "The packing contract is the wheel's", and "Test vectors hold every
  reader to the layout" for its reports and argument lists;
- `deployment-state`: "The chart is packed only by the declared packing build". The
  load's use of the packing is section 4's.

Files:

- in the wheel: the core's packing build check, new
  `packing.py` in `src/build_inventory/`, the packing vectors under
  `vectors/layout-2/`, its tests, and its `README.md`;
- new `helm/helm-build.json`, and `helm/.helmignore`;
- in `scripts/`, new `pack_chart.py`, and `release_bom.py`;
- under `scripts/tests/`: new `test_pack_chart.py`, new `helm_pack_stand_in.Dockerfile`,
  and `test_release_bom.py`;
- the root `Makefile` (`pack-chart` and `dist-helm`), and `.github/workflows/tests.yml`;
- `tools/README.md`;
- under `docs/guidance/repository/`: `package-versions.md`, `chart-render-tests.md`,
  `static-configuration-tests.md` and `published-packages.md`.

- [x] 3b.1 The packing build check, in the core (D1, D19, "The packing contract is the
  wheel's"):
  - `PackingBuild.parse` reads exactly `version`, `commit`, `tree` and `go`, and refuses
    any other key or a missing one.
  - `check_report` compares an image's `helm version` report with the build field by
    field: `Version`, `GitCommit`, `GitTreeState` and `GoVersion`, ignoring
    `KubeClientVersion`. It refuses each differing field, naming it, and a report it
    cannot parse.
  - `pack_arguments` refuses an image with no `@sha256:<64 hex>`. Otherwise it gives D1's
    `docker run` exactly, with `--version` for an uncommitted build.

  The vectors gain report strings and argument lists:
  - report strings: the declared build, one per differing field, and an unparsable one;
  - argument lists: a clean build and a dirty one.

  `test_vectors.py` runs them. Unit tests:
  - "An image reports another commit" (`GitCommit`);
  - "An image is named by a tag";
  - the image reference followed by no `helm`.

  Done: the core's `build_inventory/packing_build.py`, exported from the package:
  `PackingBuild.parse(data, source=)`, `check_report(report, build)` returning
  `Refusal`s, `pack_arguments(image=, chart_dir=, out_dir=, uid=, gid=, version=None)`,
  `PackingRefused` (`str()` as `BomRefused`'s) and `PackingCode`, its twelve codes.
  `Refusal` is the reader's. Beyond the plan, each a rule the contract needs stated
  rather than left to a caller:
  - `check_image(image)`, the digest refusal alone, so `pack_chart.py` refuses an
    image before reading anything else; `pack_arguments` uses it. It also refuses a
    reference beginning with `-`, which `docker run` would read as an option.
  - `PackingBuild.parse` holds each value to its form (`v…`, 40 hex, `clean|dirty`,
    `go…`), and refuses a repeated key, not-JSON and a non-object, as the reader does.
  - `check_report` refuses a compared field the report does not state, as
    `build-differs` naming it, and reads only the one `version.BuildInfo{…}` line,
    its fields joined by `, `, none twice, at most a final newline.
  - `pack_arguments` refuses a relative `chart_dir` or `out_dir`, or one holding `:`,
    which `docker run -v` would read as a named volume or a separator, and a
    `version` that is no `<x.y.z>-dirty.g<rev9>`; `version=None` is a committed
    build, which gets no `--version` (D19's example passes `names.chart_version(…)`,
    which is the plain version when committed: the caller passes None then).

  Vectors, in the layout-2 manifest's new `packing` key, beside `cases`:
  - `build`: `packing/helm-build.json`, D1's build;
  - `reports`: seven files under `packing/reports/`: the declared build, one
    differing only in `KubeClientVersion` (passes), one per differing field, and the
    `--short` form as the unparsable one;
  - `arguments`: `clean` and `dirty`, each a `given` set of parameters and its `argv`,
    and, beyond the plan, `image-named-by-a-tag` with its refusal.

  Unit tests, all passing:
  - `tests/unit/test_packing_build.py`, 36 with parametrization: the build read;
    another key and a missing one named; each malformed value; not-JSON,
    non-object, repeated key; the declared report passing, `KubeClientVersion`
    ignored; "An image reports another commit"; each differing field named; a field
    not reported; seven unreadable reports; six images not named by a digest and two
    named by one; the exact clean `docker run`; the dirty `--version`; "the image
    reference followed by no `helm`"; "An image is named by a tag"; every problem
    of a packing refused at once.
  - `tests/unit/test_vectors.py` gains 11: every report checked to its refusals,
    every argument case to its `argv` or refusals (10, one per case), and the
    packing set holding each verdict and a clean and a dirty packing. The existing
    manifest test is extended to name every packing file.
- [x] 3b.2 `build_inventory.packing.pack`, through a runner seam (D18, D19):
  - it runs `docker run --rm <image> version` and `check_report`;
  - only then does it run `pack_arguments`' command into a fresh output directory;
  - it returns the package's path.

  On a refusal it packs nothing. Unit tests through the seam:
  - the commands, in order;
  - nothing run after a build-check refusal ("An image reports another commit": `pack`
    packs nothing);
  - the path returned.

  The structure test now holds that no core module imports `build_inventory.packing`.

  Done: `build_inventory/packing.py`'s `pack(build, *, image, chart_dir, out_dir,
  version=None, runner=run) -> Path`, with `Runner` and `run`, the default runner.
  It resolves both paths, takes `pack_arguments` first, so an image with no digest
  runs nothing, and refuses an `out_dir` that exists (`path`), at the start and if
  one appears before it is made. Its default runner answers a command that cannot
  start, such as a `docker` not on `PATH`, as one that failed, exit 127, so it is
  refused as `run` rather than raised. It then runs `docker
  run --rm <image> version` and `check_report`, and only then creates `out_dir` and
  runs the packing, as `os.getuid():os.getgid()`. It returns the one `.tgz` emitted.
  A failing command is `run`, naming `docker` with its output, and a run emitting
  other than one package `emitted`. "A fresh output directory" is one `pack`
  creates: the caller names a path that does not exist yet.

  Unit tests in `tests/unit/test_packing.py`, 11, through the runner seam, a double
  answering the report and writing the package into the directory mounted at `/out`:
  the two commands in order and the path returned; the dirty `--version`; "An image
  reports another commit": `pack` runs only `version`, and no `out_dir` is made; an
  image named by a tag runs nothing; an `out_dir` already there runs nothing; a
  failing `version` and `package`; none, two, or a non-`.tgz` emitted; and the
  default runner's answer for a command that cannot start. All pass. `pack` is
  orchestration up to a process; D16 and the plan place its tests at the runner seam,
  and its real path is 3b.5's external-process integration.

  The structure test's `PROCESS_MODULES` is `git` and `packing`. Its planted cases
  gain four imports of `packing`, each found. The fresh interpreter with no process
  also checks every packing report to its refusals and every argument case to its
  `argv` or refusals, so the packing core runs there with no process. All pass.
- [x] 3b.3 This repository's packing (D1):
  - `helm/helm-build.json` holds D1's four fields, and `helm/.helmignore` names it.
  - `pack_chart.py` in `scripts/`, and `make pack-chart HELM_PACK_IMAGE=`:
    - before anything else, it refuses an absent `HELM_PACK_IMAGE`, or one with no
      digest;
    - it reads `helm-build.json` through `PackingBuild`;
    - it packs through `packing.pack` into `.dist/`;
    - it holds the package to `read_chart_package` with `ignored_under`;
    - it prints the package's path and SHA-256.
  - `make dist-helm`'s host `helm package` is retired: the target runs `pack-chart`, so
    its remaining callers pack through the declared build until 4a.3 removes them.
  - `release_bom.package_chart`, `pinned_helm`'s refusal of another host Helm, and
    `run_helm` are removed.
  - `.helm-version` stays for every other Helm command (D16).

  Tests in `test_pack_chart.py`:
  - the script's refusals, through the seam, as unit tests;
  - a Makefile dry-run test, a static configuration test, holding `pack-chart` and
    `dist-helm` to the script, with no host `helm package` left in a root target.

  Done:
  - `helm/helm-build.json` holds D1's four fields, on one line, and `helm/.helmignore`
    names `/helm-build.json`, its comments naming the wheel's `read_chart_package`
    and the packing build. `.helmignore` is a packaged file; the chart is already at
    an unreleased 0.10.0, so no bump.
  - `scripts/pack_chart.py`'s `main(argv, root=, runner=, ignored=)`:
    - it refuses an absent or digestless `--image` through `check_image`, before the
      declaration is read;
    - it takes the chart's directory from the release declaration, as
      `chart_content_digest.py` does;
    - it refuses a missing `helm-build.json`, and reads it through `PackingBuild`;
    - an `OSError` moving or making the directories is refused, as the rest are;
    - it packs through `pack` into a scratch directory inside `--dist-dir`;
    - it holds the package to `read_chart_package` with `ignored_under(chart_dir)`
      (the `ignored` seam), and only then moves it to `<dist>/<name>-<version>.tgz`,
      replacing an earlier one, so a refused package never reaches `.dist/`;
    - its one stdout line is `OK: packed <name> <version> to <path>, SHA-256 <hex>`;
      each refusal goes to stderr, exit 1.
  - The root `Makefile`'s `pack-chart` runs `python3 scripts/pack_chart.py --image
    "$(HELM_PACK_IMAGE)" --dist-dir "$(DIST_DIR)"`. `dist-helm` has `pack-chart` as
    its prerequisite and no recipe of its own, so `push-charts`, `build-candidate`
    and `load-candidate` pack through the declared build. Both are in `.PHONY`.
  - `release_bom.package_chart`, `pinned_helm`, `run_helm` and `HELM_VERSION_FILE`
    are removed, with their now unused imports. `release_bom` re-exports the
    wheel's `Ignored`, `PackingBuild`, `PackingRefused`, `check_image`, `Runner`,
    `pack` and `packing.run` (as `run_command`), the scripts' one way in. No script
    reads `.helm-version` now; the tests do, `test_release_bom.py`'s pinned-Helm
    fixture and `test_pack_chart.py`'s stand-in, built from it.
  - `.helm-version` stays.

  Outside the plan:
  - `docs/release-handbook.md`: `make load-candidate` gains `HELM_PACK_IMAGE=`, and
    `push-charts` is said to pack under it. Without it, both now refuse.
  - `helm/tests/test_subchart_pins.py`'s docstring says the packing runs `helm
    package`, not `make dist-helm`.
  - `docs/development/VALIDATION_RUNBOOK.md`'s artifact push runs
    `push-runtime-artifacts` with `HELM_PACK_IMAGE`, and says why.
  - `publish_artifacts.py`'s `chart_package` docstring names the packing,
    not `helm package`, as what leaves the package in `.dist/`.
  - `python-version.md`'s "Build requirements" said the root's `SOURCE_DATE_EPOCH`
    export reaches `helm package`. No root recipe runs it now: the packing passes its
    own, `SOURCE_DATE_EPOCH=0`.

  `scripts/tests/test_pack_chart.py`:
  - unit tests, through the `runner` and `ignored` seams, over a scratch root holding
    the declaration and `helm/helm-build.json`:
    - an absent image and a tagged one refused, from a root holding nothing, with no
      command run and no directory made;
    - a missing packing build;
    - one with another key, the whole stderr asserted;
    - "An image reports another commit": only `version` runs, and `.dist/` holds no
      package;
    - a package storing a path the `ignored` answer names never reaches `.dist/`;
    - the package replacing an earlier one of its name, the stdout line with its
      SHA-256, and the chart mounted read-only from the declared directory;
  - static configuration tests by `make -n`:
    - `pack-chart` and `dist-helm` each run exactly the script's command;
    - `pack-chart`, `dist-helm`, `push-charts` and `build-candidate` each run the
      script and no `helm package`;
  - a scan of the root `Makefile`'s recipe lines' text, which no expansion hides a
    `helm package` from but a variable could: none names it.

  17 tests, all passing: 7 unit, 7 static configuration, 3 stand-in (3b.5). `scripts/tests/test_image_publication_contract.py` still holds
  `dist-helm`'s commands inside `build-candidate`'s.
- [x] 3b.4 The real-Helm cases in `test_release_bom.py` are re-aimed (D16, D29). They run
  under `HELM_REQUIRED=1`, with `.helm-version`'s Helm, over a test-only `helm package`
  of this repository's chart. They check it through the wheel's `read_chart_package` with
  `ignored_under`:
  - the ignored-file check over member paths;
  - a path stored twice;
  - `.helmignore`'s coverage, with `helm-build.json` not stored;
  - the content digest.

  None depends on member order. The cases that compared two host packings' bytes are
  removed. `.helm-version`'s test against `tests.yml`'s `azure/setup-helm` stays.

  Done. Each case packs a copy of `helm/`'s tracked files with a test-only `helm
  package` under the pinned Helm, and judges it by `read_chart_package` with
  `ignored_under(REPO_ROOT / "helm")`. Git judges each member path by name, so a copy
  is judged by the chart's own ignore rules:
  - the ignored-file check: the copy's `.helmignore` loses `.port-forward.pids`, the
    file is written, and the package is refused naming it;
  - a path stored twice: after `helm dependency update`, the copy's `.helmignore`
    loses `charts/*.tgz`, and the package, holding each subchart from its directory
    and its archive, is refused as storing a subchart's path more than once. This
    was checked by hand first: Helm 4.3.0 does store both;
  - `.helmignore`'s coverage: the tracked copy holds `helm-build.json`, the package
    stores neither it nor the tooling, tests and release values, and Git's answer
    passes it;
  - the content digest: local state (a dependency update, caches, the pids file)
    leaves the package's content digest the clean copy's, with Git's real answer
    in place of 3a's stub.

  These are external-process integration with Helm and Git. Removed:
  - "packaged twice gives one content digest", two host packings of one tree;
  - the `_StubHelm` cases of `package_chart`: no pin, another Helm, the pinned
    packing, a stub-ignored file;
  - the stub-ignored `notes.local` case, replaced by the real ignored-file check.

  The pinned-Helm fixture and `.helm-version`'s test read the pin through a local
  helper; `.helm-version`'s test holds it to `v<x>.<y>.<z>`. 41 pass, with no skips, under
  `.helm-version`'s v4.3.0. `change-workflow run test-before … --test
  scripts/tests/test_release_bom.py --at HEAD` (`de9bb36ec`): 1 failed, 40 passed.
  The coverage case fails, as no `helm-build.json` is there; the rest re-aim
  behaviour that was already held.
- [x] 3b.5 The stand-in packing image, `scripts/tests/helm_pack_stand_in.Dockerfile`
  (D16):
  - it holds the public Helm `.helm-version` pins, downloaded and checked against its
    published checksum;
  - its base is pinned by digest;
  - `helm` is its entrypoint, and it has no shell;
  - it runs as any user, writing only `/tmp` and `/out`.

  A test in `test_pack_chart.py` builds the image and pushes it to a registry container
  it starts on the runner, so it is named `<ref>@sha256:<digest>`. It then runs
  `packing.pack`'s real path end to end:
  - against a declared build matching the stand-in's report, the package is emitted
    through the mount, owned by the caller, under `HOME=/tmp`, and a dirty build's
    package carries `--version`'s version;
  - against one that does not match, the build check refuses.

  It skips without Docker, except under its own gate variable, which `tests.yml`'s
  `test-deployment-packaging` job sets beside `HELM_REQUIRED`. CI builds no patched Helm
  and checks no determinism (D16).

  Done:
  - The Dockerfile's `fetch` stage is `alpine` pinned by digest. It downloads
    `helm-${HELM_VERSION}-linux-${TARGETARCH}.tar.gz` and its `.sha256sum` from
    `get.helm.sh`, and checks it with `sha256sum -c`. Its final stage is `scratch`,
    holding only `helm`, an empty `/out` and a `1777` `/tmp`, with `USER 65532:65532`
    and `ENTRYPOINT ["/usr/local/bin/helm"]`. The final stage has no base to pin;
    every image it is built from is pinned. Built by hand, it reports v4.3.0's
    `version.BuildInfo`, and `--entrypoint /bin/sh` cannot run.
  - The gate is `HELM_PACK_REQUIRED=1`, set in `tests.yml`'s packaging job beside
    `HELM_REQUIRED` and `COMPOSE_REQUIRED`, whose comment names it.
  - `test_pack_chart.py`'s module fixture:
    - it starts `registry` pinned by digest, on a free port published as the same
      port it listens on, so its `127.0.0.1` address is one wherever the daemon runs;
    - it waits on the registry's `listening on` log line, within a bound, not on a
      sleep;
    - it builds the stand-in with `HELM_VERSION` from `.helm-version`, from an empty
      context, pushes it, and names it by the `RepoDigests` entry;
    - it removes the tag and stops the registry afterwards.

  Three external-process integration tests with Docker, through `pack`'s real
  runner, over a scratch chart:
  - against the build the stand-in reports, the package is emitted through the mount
    as `stand-in-chart-0.1.0.tgz`, owned by the caller's uid and gid, and read back.
    The test reads that build from the report with its own regex, not the check under
    test, and holds `Version` to `.helm-version`;
  - a dirty build's package is `stand-in-chart-0.1.0-dirty.g97f39de5e.tgz`, its
    `Chart.yaml` that version;
  - against a build naming another commit, `pack` refuses `(build-differs,
    GitCommit)` and makes no `out_dir`.

  `HOME=/tmp` is held by the argument list's unit tests and vectors only. The
  stand-in run passes it, but a `helm package` of a chart with no dependencies may
  write nothing under `HOME`, so no test would fail without it. All three pass locally under `HELM_PACK_REQUIRED=1`, with Docker
  Desktop. A first version published the registry on a random host port, which the
  daemon, in Docker Desktop's VM, could not reach; the fixture's comment says why the
  ports match.
- [x] 3b.6 Documentation, beside the behaviour:
  - The wheel's `README.md`: the packing contract (D18, D19, D23), that is:
    - the declared build's format;
    - the build check over the report;
    - the digest refusal;
    - the exact `docker run`;
    - `pack`.
  - `tools/README.md`'s `build-inventory/` entry: its packing tests (D29).
  - `package-versions.md`, "The version check" (D1, D16):
    - the chart is packed only by the declared packing build, through `HELM_PACK_IMAGE`,
      `helm-build.json` and the build check;
    - `.helm-version`'s role beside it.
  - `chart-render-tests.md`, "The supported Helm" (D16, D29):
    - only the packing needs the packing build;
    - the real-Helm cases stay here;
    - the stand-in tests the wheel's packing.
  - `static-configuration-tests.md`, "How they run": the stand-in's gate (D16).
  - `published-packages.md`, "The bill of materials": the packing image's digest is the
    deployer's, and is never committed (D1).

  Done:
  - The wheel's `README.md` has "The packing contract": the image's properties and
    why no image is recorded, the API, the declared build's format, the build check
    over the report, the digest refusal, the exact `docker run`, `pack`, and the
    codes' table. "Test vectors" describes the manifest's `packing` key and what
    passing it means. The opening, "Operations" (the core excludes `packing` too)
    and "Development" are updated. `pyproject.toml`'s description names the packing
    contract.
  - `tools/README.md`'s `build-inventory/` entry:
    - it names the packing contract and module;
    - "No script invokes it" is now "as a command", naming the two importers,
      `release_bom.py` and `pack_chart.py`;
    - its tests are the packing cases and the seam, and the stand-in test in
      `scripts/tests`.
  - `package-versions.md`, "The version check": two paragraphs.
    - The first says the chart is packed only by the declared packing build,
      through `make pack-chart HELM_PACK_IMAGE=` and `dist-helm`, the wheel's
      contract, `helm-build.json` and the build check. It gives the refusals, the
      package judged before it reaches `.dist/`, and its SHA-256 as the layout-2
      identity.
    - The second gives `.helm-version`'s role for every other Helm command, and the
      Helm bump.
    - The `.helmignore` list names the packing build.
  - `chart-render-tests.md`, "The supported Helm": only the packing needs the packing
    build; the real-Helm cases stay in `test_release_bom.py`, and what each judges;
    the stand-in and its test, and that CI builds no packing build and checks no
    determinism.
  - `static-configuration-tests.md`, "How they run": `HELM_PACK_REQUIRED=1`, as an
    external-process test in the same suite with its own gate.
  - `published-packages.md`, "The bill of materials": the chart's identity is packed
    by the deployer's image, whose digest is the deployer's and is never committed,
    neither beside `helm-build.json` nor in a record.
- [x] 3b.7 Verification:
  - Unit tests: `make test-build-inventory` passes, with the packing cases and vectors.
    `make test-release-tooling` passes, with `test_pack_chart.py` and the re-aimed
    `test_release_bom.py`.
  - External-process integration, with real Docker: 3b.5's stand-in test passes locally,
    under its gate, where Docker runs.
  - With the deployer's packing image, `make pack-chart HELM_PACK_IMAGE=` run twice on an
    unchanged tree gives one SHA-256 ("An unchanged chart is packed twice").
    - The image's reference is read from the session's environment, which the coordinator
      supplies. Without it, the session stops and says so.
    - The notes record the SHA-256 and the build the image reports, never its reference
      or its digest (D1).
  - `make check-packaging` passes.

  End-to-end: none exercises the packing, and none is owed: the lanes build their images
  by `build-dev`.
  Owed by validation (ci tests.yml): job `test · test-deployment-packaging` ran the
  stand-in packing test under its gate, and it passed rather than skipped; the
  `HELM_REQUIRED` cases of `test_release_bom.py` passed too.

  Done:
  - `make test-build-inventory` passes: `mypy --strict` on 9 source files, then 255
    tests, 62 more than section 3's 193. They are unit tests (packing build 36, the
    `pack` seam 11, vectors 11 more, structure 4 more) and the external-process
    integration tests, whose no-process interpreter now also checks the packing
    vectors.
  - `make test-release-tooling`, run with `HELM_REQUIRED=1 HELM_PACK_REQUIRED=1`:
    1643 passed, no skips. That is 3a's 1630, less the six removed real-Helm and
    stub cases, plus the two new real-Helm cases and `test_pack_chart.py`'s 17.
  - External-process integration with real Docker: `test_pack_chart.py`'s three
    stand-in cases pass locally under `HELM_PACK_REQUIRED=1`, against Docker
    Desktop.
  - "An unchanged chart is packed twice": with the deployer's packing image, which
    the coordinator supplied in the session's environment, `make pack-chart`, run
    twice on one tree, printed `OK: packed arkhai-node-operator 0.10.0 to …, SHA-256
    0795148fae011b1696dd0830abbb03aba2cadd11016e72f1cbdc3550a84d6bb5` both times. The
    image reported `v4.3.3-pr32670`, `7dd2eb88…`, `clean`, `go1.27.5`, `helm-build.json`'s
    build. The tree was this section's worktree before its commit; the package
    stores no file the commit changes but `.helmignore`, packed as the commit holds
    it.
  - `make check-packaging` passes.
  - `change-workflow run test-before`:
    - `test_pack_chart.py` fails at collection at the round's base and at
      `de9bb36ec`, with no `pack_chart`, which shows less;
    - `test_release_bom.py` at `de9bb36ec`: the coverage case fails, the rest pass,
      as 3b.4 says;
    - the wheel's `tests/unit/test_structure.py` at `de9bb36ec`:
      `test_the_core_starts_no_process` fails, with no `packing.py`.

  End-to-end: confirmed, none exercises the packing, and none is owed. The `Owed by
  validation` line stands: the stand-in cases and the real-Helm cases are in
  `test-release-tooling`, which `test-deployment-packaging` runs, under the job's
  `HELM_PACK_REQUIRED` and `HELM_REQUIRED`.

  Fresh-context check. It found no layering, packaging or public-content break.
  Fixed:
  - `VALIDATION_RUNBOOK.md`'s `push-runtime-artifacts`, which now refuses without
    `HELM_PACK_IMAGE` (3b.3);
  - `git.py`'s docstring, which called it the one module starting a process;
  - a missing `docker` raised a traceback through `pack` and `make pack-chart`: the
    default runner now answers 127, and the script refuses an `OSError` (3b.2, 3b.3);
  - `pack`'s `mkdir` raising when an `out_dir` appears after its check;
  - `\d` in the dirty-version pattern, now `[0-9]`;
  - overstated notes, now corrected above:
    - the pin helper's format check;
    - `.helm-version`'s readers;
    - the `helm package` check, now also four `make -n` dry runs, the text scan
      described as one;
    - the no-process interpreter, which now asserts the packing cases' results;
    - `HOME=/tmp`, which no end-to-end test shows;
    - the vectors' count;
  - `chart-render-tests.md`'s paragraph, which described the tests and the system
    relative to a change, reduced to the rule and where the cases are;
  - `published-packages.md`'s "never committed", scoped to the repository naming no
    image, beside a validation's evidence recording the digest (later narrowed by
    round 2's triage, 73 O3: no evidence names the image's digest; D1);
  - `publish_artifacts.chart_package`'s docstring;
  - `pack-chart` and `dist-helm` on a `.PHONY` line of their own.

  Declined:
  - Unit tests of `pack` and `pack_chart.main`, which are orchestration up to a
    process: D16 and the plan put them at the runner seam, and the real path is the
    stand-in's external-process integration. It is the round's review's to weigh.
  - The gate's sentence in `static-configuration-tests.md`, which the plan (3b.6)
    places there.

  Handoff to 4:
  - `load-build` packs through `release_bom.pack`, re-exported with `PackingBuild`,
    `PackingRefused`, `check_image`, `Runner` and `run_command`. It passes
    `version=Names(...).chart_version(v)` only for an uncommitted build, and None
    for a committed one: `pack_arguments` refuses any version that is not
    `<x.y.z>-dirty.g<rev9>`.
  - `pack` creates `out_dir` itself and refuses one that exists, so a caller names
    a fresh path inside a scratch directory, as `pack_chart.py` does, then moves the
    package where it belongs. `pack_chart.py` never passes `version`: `make
    pack-chart` packs under the committed version, as the host `dist-helm` did.
  - `make dist-helm` is `pack-chart`, so `load-candidate`, `build-candidate` and
    `push-charts` need `HELM_PACK_IMAGE` until 4a.3 removes them.
  - The stand-in fixture publishes the registry on the port it listens on, since
    Docker Desktop's daemon cannot reach a remapped host port; keep that in any other
    registry fixture.

## 4. The load's build and its stages

Replanned against the reviewed design (D18–D31). This section's earlier plan, the
inventory and the retirement of `load-candidate`, is now section 4a.

Delivers R1's stages and R2's names. It implements:

- D4's `load-build`, its build record and its destination binding, and the four stages
  with their retention by kind;
- D8, D9, D10, D12 and D17.

Requirements (`deployment-state`):

- "A load stores a build and its inventory": `load-build` and the stages;
- "An uncommitted build is loadable and marked";
- "One declaration of release components";
- "The chart is packed only by the declared packing build": the load's packing.

Files:

- in `scripts/`, new `load.py`, with its `build`, `wheels`, `images`, `charts` and `cli`
  steps;
- the root `Makefile` (`load-build`, `load-wheels`, `load-images`, `load-charts` and
  `load-cli`);
- `scripts/check_release_components.py`;
- under `scripts/tests/`: new `test_load_build.py` and `test_load_stages.py`, and
  `test_check_release_components.py`;
- under `docs/guidance/repository/`: `images.md` and `package-versions.md`.

- [x] 4.1 `load.py`'s `build` step, and `make load-build` (D4, D9, D10, D12):
  - It takes `AR_PROJECT` and `AR_LOCATION` (both required), `AR_PREFIX` (default
    `$(AR_PROJECT)`, D8), `INVENTORY_BUCKET` (default `$(AR_PROJECT)-inventories`) and
    `HELM_PACK_IMAGE`.
  - Before building, it refuses a missing destination parameter or packing image.
  - It reads the tree's dirty state from `git status --porcelain --untracked-files=all`,
    and names everything through the wheel's `Names`.
  - It runs `make dist`.
  - It packs the chart through `packing.pack`, at `Names.chart_version` when the build is
    dirty, and holds the package to `read_chart_package` with `ignored_under`.
  - It runs the version check over the wheelhouse, and over that package as `PACKAGE=`,
    on clean and dirty builds alike (D12).
  - From that wheelhouse it builds the binary and every declared image and development
    image, named `<name>-<rev9>[-dirty]` by `Names.image_tag`.
  - It refuses an image whose `org.arkhai.wheelhouse-digest` label is not the
    wheelhouse's digest (D10).
  - It writes D4's build record under `.dist/`: the destination resolved with defaults
    applied, the package it packed, and an empty `pushed`.
  - It reads the components only from the declaration ("One declaration of release
    components").

  Unit tests in `test_load_build.py`, through the runner seam:
  - "An untracked file is in the tree", with each kind of dirty state D9 names;
  - the record's exact shape, clean and dirty;
  - the dirty chart version passed to `pack`;
  - "The packing image is named by a tag", refused before anything builds;
  - a build-check refusal stopping the build ("The packing image reports another
    build");
  - "A package stores a file Git ignores";
  - a wheelhouse label mismatch, named;
  - a refused wheel version stopping the build;
  - that `build` runs no command writing anything remote.

  Done. `scripts/load.py build` (`make load-build`):
  - It refuses a missing `AR_PROJECT`, `AR_LOCATION`, `AR_PREFIX` or
    `INVENTORY_BUCKET`, and an absent `HELM_PACK_IMAGE` or one with no digest, before
    any command runs.
  - It reads `helm/helm-build.json` through `PackingBuild` and the tree through
    `tree_state` (`git rev-parse HEAD`, and `git status --porcelain
    --untracked-files=all`, any output meaning uncommitted), and removes any earlier
    record before building, so a failed build leaves the stages nothing to push.
  - It runs `make dist`, then `release_bom.pack`, at `Names.chart_version` only when
    uncommitted, into a scratch directory under `.dist/`. It holds the package to
    `read_chart_package` with `ignored_under(chart_dir)`, then moves it into `.dist/`.
  - It runs `make check-release-versions PACKAGE=<that package>`, clean or dirty.
  - It removes each image's local `arkhai:<local>-<rev9>[-dirty]`, then runs `make
    build-candidate IMAGE_SUFFIX=-<rev9>[-dirty]`. Every image target then writes that
    one tag, `local_tag` = `arkhai:` + `Names.image_tag(local)`, and leaves the local
    bare tags alone.
  - It refuses, writing no record, an image not built, an image whose
    `org.arkhai.wheelhouse-digest` is not the wheelhouse's, a wheelhouse whose digest
    moved during the build, and a binary not built.
  - It writes `.dist/build-record.json` (`RECORD`) with D4's keys and one difference:
    the development images are a map of their own, `development-images`, beside
    `images`. 4a.1 writes the inventory from the record alone, and must mark those
    components `dev-image` without reading the declaration. `pushed` is `{}`. The
    destination is as the Makefile resolved it.
  - The Makefile's `load-build` recipe is silent (`@`), and the step reports on stderr
    alone, so stdout stays the caller's (4a.2).

  `make build-candidate` no longer runs `dist-helm`. This is outside the plan's files,
  and small. A load's build packs the chart itself, at its build's version, and a
  second packing inside `build-candidate` would replace that package in `.dist/`.
  `load_candidate.py` already packs before `build-candidate`, so it is unchanged but
  for its docstring. Its handbook step 2 is corrected to match. Follow-on test edits:
  - `test_image_publication_contract.py`'s binary case drops `dist-helm`.
  - It gains `test_the_candidate_build_packs_no_chart`, which fails at `13c69ba84`
    (`change-workflow run test-before`).
  - It gains a suffixed-build case per declared image, which also passes at the base:
    it guards the tag the load records.
  - `test_pack_chart.py`'s host-Helm case no longer lists `build-candidate`.
  - `test_load_candidate.py`'s stub writes the chart's package at `dist-helm`, where
    the real target now does, not at `build-candidate`.

  Tests:
  - `test_load_build.py`, 32 tests:
    - Through the runner seam, every process doubled at the one boundary the script
      wraps (`load_fixtures.Processes`, a new shared stub over a synthetic tree, whose
      packing writes a real, deterministic `.tgz`). The plan calls these unit tests.
      By `test-levels.md` they drive the script's orchestration with a double only at
      the external boundary, which is integration's ground; no application runs.
      They cover:
      - the record's exact shape and bytes, clean and dirty;
      - the steps' order and names, clean and dirty;
      - the packing's `--version` pair on a dirty build, its absence on a clean one,
        and the clean run's arguments from the image on (the mounts, `--user` and
        environment are the wheel's tests, D16);
      - a tag-named or absent packing image, each missing destination parameter, and
        a missing `helm-build.json`, refused with no command run;
      - another build's `GitCommit` stopping the build before packing, and removing
        an earlier record;
      - a `Chart.yaml` with no version, refused before packing;
      - a package storing an ignored `Chart.lock`, named, reaching no `.dist/`;
      - a wheelhouse label mismatch, naming both digests;
      - an image or the binary not built, a wheelhouse changed during the image
        build, and an earlier tag that cannot be removed;
      - a refused version check stopping the build before any image;
      - no `docker push`, `docker tag`, `helm push` or `gcloud` write, clean or dirty;
      - the report on stderr alone.
    - External-process integration with Git: `tree_state` over a real repository,
      uncommitted for a staged change, an unstaged change, an untracked file and a
      submodule at another commit, and committed for a tree holding only what Git
      ignores.
    - Static configuration tests (Makefile dry runs, with any exported destination
      stripped from the environment): `load-build` resolves `AR_PREFIX` and
      `INVENTORY_BUCKET`'s defaults, and every stage passes the destination it is
      given.
  - `change-workflow run test-before` for `test_load_build.py` and
    `test_load_stages.py` fails at collection, since `load` is new, which shows less.
- [x] 4.2 The stages `load-wheels`, `load-images`, `load-charts` and `load-cli`. Each is
  a `load.py` step and a root target (D4, D17). Each pushes only what the record names, to
  its one store, every `<rev9>[-dirty]` it writes being the record's, through `Names`:
  - each wheel to `<prefix>-wheels`, as package `<distribution>`, version
    `<rev9>[-dirty]`;
  - each image and development image to `<prefix>-docker`, as
    `arkhai:<name>-<rev9>[-dirty]`, and its bare `arkhai:<name>` on every load;
  - the chart to `<prefix>-helm`, by `helm push`, at its version or its dirty version;
  - the binary to `<prefix>-cli`, as package `market`, version `<rev9>[-dirty]`.

  Before uploading, each deletes its own revision's version of each generic package it
  writes, and no other. Each adds what it pushed to `pushed`: the images' manifest
  digests, the chart's digest, and the wheels' and the binary's SHA-256s. Each refuses,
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
    chart version are untouched;
  - "A clean revision is loaded twice": only the binary, and an uncommitted build's
    changed wheels, are deleted and replaced;
  - a stage run alone, resuming a recorded load;
  - each `<rev9>[-dirty]`, taken from the record's source revision and dirty state.

  Done. `load_wheels`, `load_images`, `load_charts` and `load_cli` in `load.py`, and
  `make load-wheels`, `load-images`, `load-charts` and `load-cli`:
  - Each reads the record through `bound_record`. It refuses, running no write, with
    no record, HEAD or the dirty state not the record's, and a destination parameter
    missing or not the record's. A refusal names the Make variable and both values. A
    stage compares all four parameters, `INVENTORY_BUCKET` included, since the record
    binds the whole load to one destination.
  - Each names every revision from `Names(record's source-revision, uncommitted)`.
  - Wheels, chart and binary are refused when a file's SHA-256 is no longer the
    record's. An image is refused when its local `arkhai:<local>-<rev9>[-dirty]` no
    longer resolves to the recorded id, which is how "rebuilt since" shows. The
    stages read the declaration only for images' local names and binaries' paths.
  - Before writing, a stage drops its own entries from `pushed` and saves the record,
    so a stage failing part-way leaves nothing of its own recorded as pushed. It sets
    them again once every push has passed.
  - `pushed` holds hex: `wheels` and `binaries` as their SHA-256s, `images` and
    `development-images` as each image's manifest digest, and `chart` as the
    package's SHA-256, which is its layer digest in `<prefix>-helm`.
  - Images are tagged from the recorded id as `<registry>/arkhai:<name>-<rev>` and
    the bare `<registry>/arkhai:<name>`, and both are pushed. The manifest digest is
    the image's one repo digest in `<registry>/arkhai` after the push, refused
    unless there is exactly one. Helm's and Docker's push output are not parsed.
  - The wheels and binary stages delete, after listing, their own revision's version
    of each package they write, every delete before any upload, then upload. The
    listing-based delete is ported from `load_candidate.py`, which 4a.3 removes.

  Tests: `test_load_stages.py`, 54 tests through the runner seam, at the level 4.1's
  note gives:
  - each store's exact commands, clean and dirty;
  - the `pushed` contents after every stage, with the rest of the record unchanged;
  - a stage run alone, resuming, and `pushed` accumulating;
  - a stage failing part-way leaving its own entry out;
  - an image rebuilt since, named, with nothing written;
  - a changed wheel, chart package and binary, each refused, and a wheel no longer on
    disk;
  - per stage, a record that is not JSON;
  - per stage: another value of each destination parameter, both values named; a
    missing parameter; no record; HEAD moved; the dirty state changed;
  - the bare tags moved by a dirty load;
  - an uncommitted build after a clean one, which tags, pushes, deletes and uploads
    none of the clean build's names, so the store keeps both versions;
  - a clean revision loaded twice:
    - the only deletes are the revision's wheel and `market` versions, each store's
      before its uploads;
    - the binary's SHA-256 differs;
    - the wheels' and the chart's SHA-256s are unchanged, because the stub rebuilds
      them to their bytes, as the real wheels (D5) and packing (D1) do, so this shows
      the stages, not reproducibility;
    - the only store writes among `docker push`, `helm push` and `gcloud` are pushes,
      uploads and those deletes;
  - two repo digests refused;
  - each stage's report on stderr alone.

  A stage refuses a tree other than the record's. So whenever a stage writes, the
  record's names and the tree's agree, and no test can tell their source apart; the
  exact-command tests hold the names to the record's revision and dirty state.
- [x] 4.3 `check_release_components.py`'s enumeration rule names `load-build` and the four
  stages beside the targets it names today (D14). 4a.4 removes the push targets and
  `load-candidate` from it. Unit tests in `test_check_release_components.py` cover a stage
  that lists a component itself, refused and named ("A publish target names its own
  list").

  Done. `_PUBLISH_TARGET` names `load-build`, `load-wheels`, `load-images`,
  `load-charts` and `load-cli`, and `_UPLOADER` names `scripts/load.py`, so any target
  running the load is a publish target. The module docstring says so. Unit tests in
  `test_check_release_components.py`:
  - the five targets join the publish-target names;
  - a `load-images` and a `load-wheels` naming an image and a distribution are refused,
    each named;
  - a target running `load.py` is a publish target;
  - the load's targets reading the declaration pass.

  Seven of them fail at `13c69ba84`. `make check-release-components` passes over the
  tree, whose load targets name no component.
- [x] 4.4 Documentation, beside the behaviour:
  - `images.md`, "Images": the wheelhouse label's check in `load-build` (D10);
  - `package-versions.md`, "The version check": in a load, the check's subject is the
    package the load packed, clean or dirty (D12).

  Done:
  - `images.md`'s wheelhouse paragraph now states `make load-build`'s refusal and that
    it writes no record then. It also states that the record and the wheels' stage
    tie the stored wheels to the ones the images installed.
  - `package-versions.md`'s `PACKAGE=` subject now states that `make load-build` runs
    the check on every build, committed or not, and what it refuses and passes.
- [x] 4.5 Verification. These are unit tests, with the static configuration tests among
  them:
  - `make test-release-tooling` passes, with `test_load_build.py`, `test_load_stages.py`
    and `test_check_release_components.py`;
  - `make check-packaging` passes, `check-release-components` among its checks.

  End-to-end: no pipeline scenario runs the load, and none can be owed, since a load is
  an external mutation. Nothing here writes to a real store; the first real load is
  4a.8.

  Done:
  - `make test-release-tooling` passes.
  - `make check-packaging` passes, `check-release-components` among its checks.
  - `change-workflow run pre-commit`: every hook passed, `make test` among them, but
    the history-wording check, which refused a docstring's "no longer". After the
    rewording, `make check-repository` passes, and so do the load's suites.

  These are unit tests, the Git cases' external-process integration, and the
  Makefile dry runs, as 4.1–4.3 label each. End-to-end: confirmed, no scenario
  exercises the load, and nothing is owed by validation.

  Handoff to 4a:
  - The record is `load.RECORD`, read and written through `write_record` and
    `bound_record`. The inventory reads:
    - `source-revision` and `uncommitted`;
    - `wheels` (`file`, `sha256`) and `chart` (`name`, `version`, `sha256`);
    - `images` and `development-images`, whose identities are `pushed`'s manifest
      digests, not the local ids;
    - `binaries`, whose platform is `PROFILE.platforms`' one.
    Each artifact counts as pushed when its key in `pushed` holds it. `make inventory`
    binds to the record through `bound_record`, which already compares
    `INVENTORY_BUCKET`.
  - `load.main` already sends every command's output and each step's report to
    stderr, and each recipe is `@`-silent. 4a.2 still owes `RELEASE_CHECKS`'
    directory line for `load` and `inventory`, and `make load`'s one `OK:` line, from
    the inventory step alone.
  - `load.py`'s build runs `make build-candidate IMAGE_SUFFIX=-<rev9>[-dirty]`. When
    4a.3 removes `build-candidate`, the load's builds need a home that
    `check-release-components` does not judge as a publish target: its image target
    names would read as images in a `load-*` recipe only where written as
    `arkhai:<name>`. `test_image_publication_contract.py`'s `build-candidate` cases,
    the new suffixed-build one among them, follow it there.
  - `publish_artifacts.Destination` is not used by `load.py`, which has its own, so
    4a.3 may remove the push subcommands freely.
  - `images.md`'s new sentences on `make load-build` cite the handbook's "Loading a
    release candidate", which still describes `load-candidate` until 4a.6 rewrites it.
  - Two departures from the design's text for the round's review:
    - D4's example record has one `images` map, and the record has `images` and
      `development-images` (4.1's note);
    - D10 says a stage refuses once the wheelhouse moved. The wheels' stage holds
      each wheel to its recorded SHA-256 instead, which refuses the same moves; no
      stage reads the record's `wheelhouse`.
  - The fresh-context check's findings were fixed: the stub's packing, now
    deterministic; the dry runs' environment; untested refusals, now tested; the
    order of deletes and uploads; the stale `test_load_candidate.py` stub; the test
    level labels and overstated claims in these notes; and `main` repeating
    `PARAMETERS`. Declined: a named refusal for a record missing a key, which is the
    script's own file and would be guard code no case needs; and `_repo_digest`'s
    refusal after the pushes, since the digest is known only once an image is pushed.

## 4a. The inventory, `make load`, and the retirement of `load-candidate`

Delivers R1, R3 and R7. It implements:

- D2's inventory write, through the wheel's writer;
- D4's `make load`;
- D11's exit contract for `make inventory`, and its release description;
- D14's removals;
- D15's first real load;
- the handbook's and the terms' text (D3, D8, D9, D13, D17).

Requirements (`deployment-state`):

- "A load stores a build and its inventory";
- "A release check is an offline command with one exit contract", for `make inventory`;
- "One declaration of release components";
- the removal of "A release candidate is stored under its revision".

Files:

- `load.py` in `scripts/`, its `inventory` step;
- the root `Makefile`: `inventory`, `load`, the `RELEASE_CHECKS` block, and the removals;
- the removal of `load_candidate.py`, and of `publish_artifacts.py`'s push
  subcommands;
- `scripts/check_release_components.py`;
- under `scripts/tests/`:
  - new `test_inventory.py`;
  - `test_load_stages.py` and `test_release_check_commands.py`;
  - `test_load_candidate.py`, which is removed;
  - `test_publish_artifacts.py`, `test_image_publication_contract.py` and
    `test_check_release_components.py`;
- `docs/release-handbook.md`;
- `docs/development/ARCHITECTURE.md` and `docs/development/VALIDATION_RUNBOOK.md`;
- `tools/README.md`, and `openspec/specs/market-change-workflow/README.md`;
- under `docs/guidance/repository/`: `published-packages.md`, `packaging-checks.md` and
  `static-configuration-tests.md`.

- [x] 4a.1 `make inventory` (D2, R3):
  - It takes `INVENTORY_BUCKET`, and refuses one differing from the record's.
  - It writes the layout-2 inventory from the record alone, by the wheel's
    `write_inventory` under this repository's profile.
  - It refuses, naming the artifact, unless every recorded artifact has a pushed digest
    ("The inventory is written before every push").
  - It hashes the exact bytes it uploads, as
    `inventories/simple-compute-market/sha256-<hex>.cdx.json`.
  - It reads `principal` from `gcloud config get-value account` at run time, and writes it
    nowhere in the repository.
  - It refuses a metadata value holding a comma, before the write.
  - It writes with `gcloud storage cp --if-generation-match=0`, with content type
    `application/vnd.cyclonedx+json` and the metadata `arrived-by=load`, `principal` and
    `tool-revision` (the full HEAD commit).
  - When the precondition fails, it reads the object back. It succeeds only when the
    object hashes to its name ("The same bytes are loaded again"), and never judges from
    gcloud's text.
  - It never amends an object.

  Unit tests in `test_inventory.py`:
  - the inventory's exact bytes for a fixed record, clean and dirty, parsing through
    `release_bom.parse` (`arkhai:uncommitted`, the purls' revision names, no bare tag);
  - the exact `gcloud` arguments;
  - the comma refusal;
  - the read-back, passing and failing;
  - that nothing re-serializes the bytes between hashing and upload.

  Done. `load.inventory` (`scripts/load.py inventory`, `make inventory`):
  - It binds to the record through `bound_record`, so it takes all four destination
    parameters, as the stages do, and refuses any missing one or one not the record's,
    `INVENTORY_BUCKET` included, naming both values; and a tree not the record's.
  - `inventory_components` maps the record alone to the wheel's artifacts:
    - each wheel by its file, its version the file name's second field, and its pushed
      SHA-256;
    - each image and development image by `pushed`'s manifest digest;
    - the chart at the version its `Chart.yaml` states, recovered from the packed
      version by removing `Names.chart_version`'s dirty suffix and refused unless
      `Names` gives it back, since the writer adds the suffix itself;
    - the binary at the profile's one platform.
    An artifact counts as pushed when `pushed` holds it, and for a wheel, the chart
    and a binary only when that is the recorded SHA-256. Every one not pushed is
    named, with the stage to run, and one pushed as other bytes with both values;
    nothing is written.
  - `write_inventory(PROFILE, …)` is written once to a file under `.dist/` and that
    file is the upload's source. The object is
    `gs://<bucket>/inventories/simple-compute-market/sha256-<hex>.cdx.json`.
  - `principal` is `gcloud config get-value account`, refused when empty; a comma in
    any metadata value is refused before the write.
  - The write is `gcloud storage cp <file> <object> --if-generation-match=0
    --content-type=application/vnd.cyclonedx+json
    --custom-metadata=arrived-by=load,principal=…,tool-revision=<HEAD>`. On any
    failure it reads the object back with `gcloud storage cat` and succeeds only when
    the bytes hash to the name. gcloud's stderr is not captured: its progress and its
    own report of a failure reach stderr as it writes them, and the refusal points at
    it rather than quoting it.
  - Its one stdout line is `OK: simple-compute-market inventory sha256:<hex>`; its
    report, and gcloud's progress, are on stderr. The report says whether this run
    stored the object or found the same bytes already there.
  - `release_bom.py` re-exports the wheel's writer and its artifact types.

  Tests: `test_inventory.py`, 23 unit tests. Most run `main` through the runner
  seam, at the level 4.1's note gives (the script's orchestration with a double only
  at the process boundary); the record's mapping is tested on `inventory_components`
  itself:
  - the exact bytes for a fixed record, clean and dirty, parsed back by
    `release_bom.parse`: an inventory, its `arkhai:uncommitted`, the image tags'
    revision names, no bare tag, the wheel's `file_name`;
  - the exact `gcloud` commands and the stdout line, with the copy's progress on
    stderr: the double prints it on its standard error, as gcloud does, unless the
    caller captures it, so a script capturing gcloud's stderr fails the case. That is
    the double's routing, not gcloud's; that gcloud writes its progress there is
    taken from gcloud, and the first real load (4a.8) shows it;
  - the bytes copied, read from the source file as the copy ran, hashing to the name
    and equal to the writer's bytes;
  - a comma in the account, and no account, refused before any `gcloud storage`;
  - the same bytes held already: success, read back, the object unchanged, and the
    report saying it was already there;
  - other bytes held: refused, the object unchanged; a failed copy with nothing to
    read back: refused;
  - the copy with its precondition as the only bucket write, held or not;
  - on `inventory_components`: each artifact kind with no pushed digest, named with
    its stage; a pushed wheel, chart or binary SHA-256 that is not the recorded one,
    both values named; a chart packed at a version its build does not name;
  - through `main`, an incomplete load writing nothing;
  - another bucket and another project, both values named; a dirty tree against a
    clean record.
  They fail at `8890c5a1c` as they are collected, `inventory_components` not yet
  existing (`change-workflow run test-before --at`).
- [x] 4a.2 `make load` runs `load-build`, `load-wheels`, `load-images`, `load-charts`,
  `load-cli` and `inventory`, in order, taking D4's parameters (D2, D4):
  - its stdout is exactly `OK: simple-compute-market inventory sha256:<hex>`;
  - every recipe echo, step name, and Docker, Helm and gcloud progress goes to stderr;
  - it stops non-zero at the first step that refuses.

  `inventory` and `load` join the `RELEASE_CHECKS` block, so their runs print no
  directory line. Tests in `test_load_stages.py`:
  - a run of the target with the steps stubbed through the runner seam, asserting that
    stdout is one line and the steps' output is on stderr ("The load's output is read by
    a script");
  - a Makefile dry-run test holding the order.

  Done. `make load`'s recipe is six `@$(MAKE)` lines, `load-build` to `inventory`;
  Make stops at the first that fails. `load` and `inventory` join `RELEASE_CHECKS`,
  and the sub-makes inherit `--no-print-directory` through `MAKEFLAGS`, so no step
  prints a directory line, alone or under a parent make. The block's comment now
  describes the six steps and the one stdout line.

  Outside the plan, small: `INVENTORY_BUCKET`'s default is now
  `$(if $(AR_PROJECT),$(AR_PROJECT)-inventories)`. Run bare, section 4's default gave
  `-inventories`, which argparse took for an option, so a bare `make load-build` or
  `make inventory` failed with a usage error instead of naming what it needs. Found by
  the bare-run case of 4a.5.

  Tests in `test_load_stages.py`:
  - a Makefile dry run: `make -n load` with every parameter runs `load.py`'s `build`,
    `wheels`, `images`, `charts`, `cli` and `inventory`, in order, each with the
    destination given, `build` with the packing image;
  - each of those dry-run command lines run in order through the runner seam over
    the fixture: stdout is exactly the `OK:` line naming the stored object's digest,
    stderr holds the six steps' reports in order, and the inventory's identities
    are the record's wheels, chart and binary and `pushed`'s image digests;
  - `make load` itself run with `LOAD_COMMAND` replaced on the command line by a
    stand-in that logs its step and prints as a step does: stdout is the one line,
    stderr the steps' output alone, alone and with `MAKELEVEL=1`; and a refusing
    `load-build`, `load-images` or `inventory` stops the load there, non-zero, with
    nothing on stdout. It runs in this checkout, so a dry run with the same override
    first shows that each of the six recipes is the stand-in's, and the case stops
    before running anything should the steps stop reading `LOAD_COMMAND`.
  `test_load_build.py`'s dry-run case also holds `make inventory`'s destination.
- [x] 4a.3 The removals, with no compatibility path (D4, D14):
  - `make load-candidate`, and `load_candidate.py` with its test;
  - `AR_GENERIC` and `build-candidate`;
  - the generic `wheelhouse` and `chart` packages;
  - `push-images`, `push-dev-images`, `push-charts`, `push-cli` and
    `push-runtime-artifacts`, and `publish_artifacts.py`'s push subcommands with their
    tests;
  - `dist-helm`, once only the removed targets call it, leaving `pack-chart` as the
    developer's packing.

  `test_image_publication_contract.py`'s `build-candidate` cases are re-aimed at
  `load-build`'s builds. Afterwards, `rg -n
  'load-candidate|build-candidate|AR_GENERIC|dist-helm|push-(images|dev-images|charts|cli|runtime-artifacts)'`
  finds none outside `openspec/changes/`.

  Done:
  - Removed with `git rm`: `load_candidate.py`, `test_load_candidate.py`, and
    all of `publish_artifacts.py` and `test_publish_artifacts.py`: once the
    push subcommands went, only `check`, which only the removed `_require-ar-project`
    ran, and helpers only the removed scripts used were left.
  - From the root `Makefile`: `load-candidate`, `AR_GENERIC`, `push-images`,
    `push-dev-images`, `push-charts`, `push-cli`, `push-runtime-artifacts`,
    `_require-ar-project`, `ARTIFACT_COMMAND`, `DOCKER_REGISTRY`, `HELM_REGISTRY`,
    `dist-helm`, and their `.PHONY` entries (the stale `push-dev-image` among them).
    `e2e-tests/Makefile`'s own `DOCKER_REGISTRY` stays.
  - `build-candidate` is renamed `build-declared`, the load's build target, which
    4.5's handoff asked for: a name no enumeration rule takes for a publish target.
    `load.BUILDS` names it, and `load.py`, `load_fixtures`, `test_load_build.py` and
    `test_image_publication_contract.py` read it from there.
  - `test_image_publication_contract.py`: its suffixed-build, binary and no-chart
    cases follow `BUILDS`; the unsuffixed `build-candidate` case and the push-source
    cases are removed, since a load always builds under its suffix and nothing
    pushes from the bare builds. `test_pack_chart.py`'s exact-command dry run now
    covers `pack-chart` alone, and its case that no packing target runs a host
    `helm package`, over `pack-chart`, `dist-helm` and `push-charts`, is removed:
    for `pack-chart` the exact command already shows it, and the case that no root
    recipe names `helm package` stays. `test_change_build_and_helm_targets.py`'s
    comments no longer name a push.
  - `test_check_release_components.py`'s synthetic Makefiles name `push-oci`,
    `push-helm` and `push-binary`, still of the `push-*` family, so the search
    finds nothing.

  The `git grep` form of the search finds nothing outside `openspec/changes/`.

  Left deliberately: an unsuffixed image build still tags each image
  `arkhai:<local>-<rev9>` beside its bare tag, in seven Makefiles, and
  `test_image_publication_contract.py` and `test_change_build_and_helm_targets.py`
  still hold them to it. The push targets were its only stated reader; a load builds
  under its own suffix. Whether to retire the tag is a candidate unowned row for
  closeout's index currency, not a removal this plan names.
- [x] 4a.4 `check_release_components.py`'s enumeration rule names `load`, its stages and
  `inventory`, where it named the push targets and `load-candidate` (D14). Its tests in
  `test_check_release_components.py` follow.

  Done. `_PUBLISH_TARGET` names `load`, `load-build`, the four stages and
  `inventory` in place of `load-candidate`, and `_UPLOADER` drops the removed
  scripts. The name families `push-*`, `publish-*` and `clobber-*` stay: read as
  patterns, not as the removed targets, they still judge any future target so named.
  The docstring and `packaging-checks.md` say so. `_UPLOADER` gains `gcloud storage cp`
  and `gsutil`, since the inventory's write is a bucket copy. Tests: the publish-target names
  case adds `load` and `inventory` and drops `load-candidate`; the uploader-variable
  case runs `load.py`; the declaration-reading case reads a `load` recipe of `$(MAKE)`
  steps and an `inventory`; a recipe copying to a bucket, by `gcloud storage cp` or
  `gsutil`, is a publish target. The `load` and `inventory` cases fail at `8890c5a1c`
  (`change-workflow run test-before --at`). `make check-release-components` passes
  over the tree.
- [x] 4a.5 `make inventory`'s exit contract (D11). It exits 0 with exactly one `OK:` line
  on stdout, or non-zero with every refusal on stderr. Run bare, it refuses and changes
  nothing. `test_release_check_commands.py` covers it for success, a refusal and a bare
  run.

  Done. `make inventory` runs in a scratch checkout: this checkout's `Makefile`, the
  files it reads as it starts, `scripts/*.py`, the declaration and the wheel's
  source, committed, with a stand-in `gcloud` first on `PATH` whose bucket is a
  directory. These run the real target, with real `make`, `git` and `python3` and a
  stand-in only for `gcloud`. Cases:
  - success: exit 0, one `OK:` line naming the stored object's digest, the object at
    its name;
  - a refusal, another `INVENTORY_BUCKET`: non-zero, nothing on stdout, both values
    on stderr;
  - under a parent make (`MAKELEVEL=1`): one line;
  - bare: non-zero, nothing on stdout, `AR_PROJECT`, `AR_LOCATION` and
    `INVENTORY_BUCKET` named, no object, the record unchanged and `gcloud` never run.
  `_make` there now strips an exported destination, which would override a case's
  own. All three fail at `8890c5a1c`, the section's base, with Make's "No rule to make
  target 'inventory'" (`change-workflow run test-before --at`).
- [x] 4a.6 Documentation, beside the behaviour (R7):
  - `docs/release-handbook.md`, in "The release", "Loading a release candidate", "The
    deployment's part" and "Running the lanes on a release candidate's images":
    - `make load`, its parameters (with `AR_PREFIX`'s default, D8), its stages, its
      build record and its stores;
    - the inventory's name and its write;
    - what a later load of the same revision leaves, by kind (D4);
    - what the bare tags mean (D17);
    - that the packing image is the deployer's parameter (D1);
    - that a deployer derives the record by the transform, with
      `record_from_inventory` or by hand, and checks it with `check-release-bom` (D3,
      D24);
    - that a deployment selecting an image by digest sets no `pullPolicy: Always`
      (D13);
    - `check-release-bom` among the cut's steps.

    The deployer is named generically, and a release is stated by this repository's own
    record.
  - `docs/development/ARCHITECTURE.md`:
    - "Terms" gains the rows *build*, *inventory*, *load*, *promotion*, *environment*
      and *bare tag* (D17), each citing `releasing.md`, and the *release candidate* and
      *candidate store* rows are rewritten against them (D9);
    - "Build, packaging, and initialization" states a release by its `releases/<semver>`
      branch, its tag and its bill of materials, and says that release facts come only
      from this repository and need no cloud state (D11).
  - `published-packages.md`:
    - its definitions, stated by this repository's record;
    - that a deployer derives the wheels' and the binary's `<rev9>[-dirty]` store
      versions from the inventory's `arkhai:source-revision` and `arkhai:uncommitted`,
      and finds a wheel by its parsed `file_name`, holding the bytes to each component's
      SHA-256 (D11, D19);
    - "What a release comprises": the load, in place of `build-candidate`.
  - `packaging-checks.md`: the enumeration rule (D14).
  - The documents naming the removed targets, re-pointed at the load or removed:
    - `static-configuration-tests.md`'s `build-candidate` example;
    - `VALIDATION_RUNBOOK.md`'s push commands;
    - `tools/README.md`'s `push-images`;
    - the revision tag sentence in `openspec/specs/market-change-workflow/README.md`.

  Done:
  - `docs/release-handbook.md`: the opening names the terms and the deployer
    generically, and states a release by this repository's record. "The release"
    loads with `make load` into the development environment and checks the record
    at the cut. "Loading a release candidate" is rewritten: the parameters and
    their defaults; the packing image as the deployer's parameter; the six steps
    and their stores in a table; the build record and the stages' refusals; a
    step run alone; the uncommitted build's names; the inventory's name, metadata,
    conditional write and read-back; the one stdout line; what a later load of the
    revision leaves, by kind; and the bare tags. "The deployment's part" is the
    deployer's: validation by digest, every artifact checked against the inventory,
    no `pullPolicy: Always` with a digest, the record derived by the transform
    (`record_from_inventory` or by hand) and checked with `check-release-bom`, and
    promotion by digest. "Running the lanes" compares the lanes' records with the
    inventory's digests. "Cutting a release" adds `make check-release-bom` as step 2.
    Troubleshooting names the stages' and the inventory's refusals. The headings,
    and so every anchor citing them, are unchanged. "The deployment's part" gains
    "Finding a build's artifacts": the deployer's derivation of the generic stores'
    version from `arkhai:source-revision` and `arkhai:uncommitted` (`Names.revision`,
    `revision_name`), a wheel found by its parsed `file_name`, and the bytes held to
    each SHA-256. The plan placed it in `published-packages.md`; the fresh-context
    check read it as a deployer's procedure, which a rules file does not hold, so it
    is in the handbook, which links "Layout 2" for the parsed fields.
  - `ARCHITECTURE.md`, "Terms": rows *Build*, *Inventory*, *Environment*, *Load*,
    *Promotion* and *Bare tag*, each citing `releasing.md`, and *Deployer*, citing the
    handbook's "The deployment's part", so the actor has one name; *Release
    candidate* and *Marketplace release* rewritten against them, naming the
    deployer. The *Candidate store* row is removed: a row defining a name nobody
    uses is the sentence beneath the table that rules names out, which now rules out
    "candidate store", citing `releasing.md`. "Build, packaging, and
    initialization" states the load, a release by its branch, tag and bill of
    materials, and that release facts need no cloud state.
  - `published-packages.md`: the opening states a release by this repository's
    record; "What a release comprises" names the load and `build-declared` and drops
    `push-npm`. Its opening, `package-versions.md`'s PyPI read, the handbook's
    publication step and the *Deployer* row name the actor the deployer throughout.
  - `ARCHITECTURE.md`'s sentence ruling names out rules out a bare "inventory" where a
    host's or a site's could be meant, as it does a bare "release".
  - `VALIDATION_RUNBOOK.md`'s load step links the handbook for what the load does
    rather than restating it.
  - `TESTING.md`'s release-image mode names the deployer's comparison with the
    inventory's digests, as the handbook does; `scripts/release_images.py`'s
    docstring no longer names the push targets.
  - `packaging-checks.md`: the enumeration rule's publish targets.
  - Re-pointed: `static-configuration-tests.md`'s example (`build-declared`),
    `VALIDATION_RUNBOOK.md`'s pushes (one `make load`), `tools/README.md`'s
    `push-images`, and `market-change-workflow`'s revision tag sentence. Outside
    the plan's list, `package-versions.md`'s `make dist-helm` sentence, which the
    removal's search found.
  Outside the plan, small:
  - The change's own `proposal.md`, `design.md` and `tasks.md` cited
    `load_candidate.py` and `publish_artifacts.py` by their paths under `scripts/`,
    which 4a.3 removes, and `make check-doc-citations` and the workflow's citation check both
    refused them. Each mention is now the bare file name, its meaning unchanged.
    `documentation.md`, "Citations resolve", exempts a change's own documents from
    following a removal, so the checks and the rule disagree; that is an unowned row
    in `openspec/changes/README.md` for the next guidance review.
  - The unsuffixed revision tag 4a.3 left is that index's unowned row too, rather than
    a candidate for closeout.

  Declined from the fresh-context checks:
  - The release checks' exit contract, in `published-packages.md`, "The release
    record", still lists four checks. Closeout's task 5.9 promotes D11 there, with
    `make inventory`'s place in it.
  - The handbook's "The bare tags" paragraph restates the *Bare tag* row's meaning;
    the plan places both (D17), the row as the term and the paragraph as what an
    operator sees after a load.
  - The `test_load_stages.py` case running the six dry-run command lines through
    `main` still checks the inventory's identities against the record. It is not a
    repeat of the `inventory_components` cases: it shows what the stages leave in the
    record is what the inventory lists.

- [x] 4a.7 Verification. These are unit tests, with the static configuration tests among
  them:
  - `make test-release-tooling` passes, with `test_inventory.py` and
    `test_load_stages.py`;
  - `make check-packaging` passes, `check-release-components` among its checks;
  - `make -n load AR_PROJECT=p AR_LOCATION=l HELM_PACK_IMAGE=r@sha256:<64 hex>` prints
    the six steps in order.

  End-to-end: no pipeline scenario runs `make load`, and none can be owed, since a load is
  an external mutation. The pipeline's lanes build through `build-dev`, so they are
  regression evidence for the removals.

  Done, through `change-workflow run pre-commit`, whose hooks all passed but the
  repository's citation checks. Those refused a note of 4a.6's that cited the two
  removed scripts' paths, reworded, and `make check-repository` then passed alone, the
  only edit since being that note:
  - `make test` passed, `make test-release-tooling` among it with 1734 unit tests
    passed, `test_inventory.py` (23) and `test_load_stages.py` among them. A run
    earlier in the session errored three stand-in packing cases of `test_pack_chart.py`
    which pass alone and passed in this run.
  - `make check-packaging` passed, `check-release-components` among its checks.
  - `make -n load AR_PROJECT=p AR_LOCATION=l HELM_PACK_IMAGE=r@sha256:<64 hex>`, run
    with the session's destination unset, prints `load.py`'s `build`, `wheels`,
    `images`, `charts`, `cli` and `inventory` in order.
  - The default checks, and `scripts/openspec validate --strict`, passed.

  End-to-end, confirmed: no scenario exercises the load or the inventory, and no
  `Owed by validation:` line applies.

  Handoff:
  - `load.inventory` returns the digest and whether this run stored the object, and
    `main` reports which; the `OK:` line is the same either way.
  - `load_fixtures.Processes` prints a copy's progress on the stderr it is given, and
    on `sys.stderr` when it is given none. A `gcloud storage cp` the script runs with
    stderr captured would fail `test_inventory.py`'s command case.
  - `test_load_stages.py`'s `_run_load` runs `make load` in this checkout with
    `LOAD_COMMAND` overridden, after a dry run shows each of the six recipes is the
    stand-in. A new step in `load`'s recipe changes the count the guard expects.
  - `test_release_check_commands.py`'s scratch checkout copies the `Makefile`, the
    dotfiles it reads, the declaration, `scripts/*.py` and the wheel's source. A
    script `make inventory` comes to import from elsewhere must be added to
    `CHECKOUT`.
  - The three `test_pack_chart.py` stand-in packing cases that errored once in a full
    run passed alone and in the pre-commit run. They were not diagnosed further.
- [x] 4a.8 The first real load into dev (D15), after 4a.7 passes, under the gate in
  "Readiness":
  - If the session has not been granted the mode, or its environment lacks the
    parameters, it stops and says so. It never asks for the values in a file.
  - It runs `make load` on a clean tree at the section's commit, reading its parameters
    from the environment alone.
  - It records in this task's notes only:
    - the `OK:` line;
    - the inventory, read back by its object name and hashing to the digest the line
      names, and parsing through `release_bom.parse` as an inventory;
    - the digests of this repository's own images, beside the chart package's SHA-256
      (D1).

  The notes name no project, location, prefix, bucket, image reference or principal, and
  neither the packing image's reference nor its digest. The
  load is accepted on its own run's effects (`operational-commands.md`, "An operational
  command is accepted on its own run's effects"), and the round's review and validation
  read what it recorded. A failed load is diagnosed like any failure, and stops the
  section.

  Done, under the owner's grant for this load alone (workflow log seq 147). The
  parameters came from the session's environment. The load ran on the clean tree at
  `e78917dbf`, the section's commit, in one build:
  - `make load` ran `load-build`, `load-wheels` and `load-images`: a committed build of
    `e78917dbf`, 67 wheels, 5 images and 2 development images pushed. It stopped at
    `load-charts`, where `helm push` got a 401 from the registry. Helm authenticates
    with its own registry login, not gcloud's credential helper as Docker does, and
    its stored login was refused. The owner renewed it. The first renewal was refused
    too: its token got a 401 from the registry's token endpoint, while a token from
    this environment's gcloud account got a 200. The second was accepted.
  - With HEAD and the tree unchanged, the same build's remaining steps then ran alone,
    as a resumed load: `make load-charts`, `make load-cli` and `make inventory`, each
    passing. The session runs under a parent make (`MAKELEVEL=1`), so the two stages
    run alone printed Make's directory lines; `make inventory` printed only its line.

  The `OK:` line:
  `OK: simple-compute-market inventory sha256:33b82235622b88b6051c9a51403c7e603afad1e5f57769d4e99dfda958b06fcc`.

  The inventory, read back by its object name with `gcloud storage cat`, hashes to
  that digest. It parses through `release_bom.parse` as an inventory: committed
  (`arkhai:uncommitted` false), source revision
  `e78917dbfa313130c20f87ef1554055a9940f283`, 76 components. Its chart, image and wheel
  identities are the build record's.

  This repository's own images, by manifest digest, each tagged `<name>-e78917dbf`:

  | Image | Digest |
  |---|---|
  | `bare-metal-storefront` | `sha256:c6e240725b74452ffd370520699ad612e1dd221bcb11b981e47640d12614bae4` |
  | `frp-grant-admission` | `sha256:256e758139720227e94b1ae93316f119afd6b9f5380e8595e0e11996a8836f3d` |
  | `provisioning` | `sha256:4671776d47c4ff858542b3f6d44281ce8043756505a51485522f46c6ac6f11de` |
  | `registry` | `sha256:864e9a37fe33720629e0a3e73be057a2d46c62265821095380665b964d23fedd` |
  | `storefront` | `sha256:2421012e8133f8c8c7fe9970816652fc8f52f2b19fc34b9be803dfa60edf0f05` |
  | `dev-env` (development) | `sha256:a3f0cfd418c7266bbcec32f011c4d821798afdd63f646b95466109cd10f539b6` |
  | `e2e-tests` (development) | `sha256:60b1cb70fc1a24a91d369421b773ba3055da10d55ca3c044621e5bfa858bbc2a` |

  The chart package, `arkhai-node-operator` 0.10.0, has SHA-256
  `0795148fae011b1696dd0830abbb03aba2cadd11016e72f1cbdc3550a84d6bb5`.

  Handoff: helm's registry login is an operator's prerequisite of `load-charts` that
  the handbook's "Loading a release candidate" does not name beside gcloud's. A
  troubleshooting line for a 401 from `helm push` is a candidate for the round's
  triage.

  Round 3's triage fixes (review 87, validation 88):
  - 87 F1: D16's last paragraph no longer has validation record the packing image's
    digest. It records the build the image reports beside the package's SHA-256, as D1
    says. The 3b note on `published-packages.md`'s scope now points to 73 O3.
  - 87 direction, this handoff: the release handbook's "Loading a release candidate"
    says `make load-charts` needs Helm's own registry login, and "Troubleshooting" has
    a line for `helm push` refused as unauthorized or denied, resumed by `make
    load-charts`, `make load-cli` and `make inventory`. On the owner's word, both name
    no vendor and no credential type, only a Helm login to the operator's registry.
  - Checks: documentation only, under the inert paths, so no suite applies and no test
    was written. `change-workflow run pre-commit` ran `pre-commit` alone:
    `[change-workflow] pre-commit at 64190d041…: passed, exit 0`, every check of
    `make check-repository` and the strict OpenSpec validation passing. A fresh-context check of the diff found the
    edits as decided, no vendor named in the new text and no remaining instruction to
    record the digest. It raised two wording nits, both taken: "keeps its own registry
    login apart from Docker's", which the handbook never states, became "needs its own
    registry login"; the symptom became "unauthorized or denied". It noted the
    handbook's earlier mentions of gcloud and the `AR_` parameters, outside this fix.

## 5. Closeout

The workflow's parts, in order, with this repository's own after "Campaign index
currency". Closeout changes documentation only. A part needing a code edit returns the
change to implementation. The closeout's task numbers are kept from the plan of
2026-12-19, and its parts are amended for the tool wheel.

- [ ] 5.1 **Comment hygiene — confirm.**
  - Run `make check-comment-hygiene`, `change-workflow check change-names
    load-builds-as-inventories` and `change-workflow check task-references
    load-builds-as-inventories`.
  - Read the comments and docstrings that sections 1–4a added for wording that narrates
    the change or names `load-candidate`'s retirement. Among them:
    - the wheel's modules, tests and README;
    - `release_bom.py`, `load.py`, `pack_chart.py`, `check_release_bom.py` and
      `chart_content_digest.py`;
    - the charts' helpers and the stand-in Dockerfile.

  Anything to rewrite returns the change to implementation.
- [ ] 5.2 **Import placement — confirm.** Check the imports added in the wheel, and in the
  scripts and tests the sections created or edited. Check also `release_bom.py`'s
  `sys.path` entry for the wheel's source (D21), which is placed as the scripts' entry for
  their own directory is. One that should move returns the change to implementation.
- [ ] 5.3 **Documentation compliance.**
  - Re-check D1–D31 against `openspec/README.md`'s placement table.
  - Confirm that each document sections 1–4a wrote states the current system,
    declaratively.
  - Search `docs/`, `openspec/specs/`, `AGENTS.md`, `tools/` and each `README.md`, and
    resolve each match, for:
    - `load-candidate`, `build-candidate`, `AR_GENERIC` and the push targets;
    - "candidate store", and a release defined as what a deployment promoted;
    - layout 1 described in full rather than by its pointer to `marketplace-v0.5.0`;
    - a public-channel rule not scoped to the marketplace release components.
- [ ] 5.4 **Narrative compression.** Compress the completed notes of sections 1–4a to
  final behaviour, material evidence, deferred work, and destinations. The material
  evidence is the package SHA-256 and the build the packing image reported, and the
  first real load's `OK:` line; never the packing image's reference or digest (D1). Move any rationale not yet in `design.md` there first.
- [ ] 5.5 **Roadmap currency.** Expected disposition: `docs/development/ROADMAP.md` owes
  nothing. The Package and release readiness campaign is not a roadmap goal, and no
  market behaviour changes; the tool wheel serves adopters of the release convention. Record
  the disposition in the promotion record.
- [ ] 5.6 **Campaign index currency.**
  - Set this change's row in `openspec/changes/README.md`.
  - Remove "Unowned: the candidate store is named for the binary", which R1 resolves
    (D14).
  - Correct the campaign's sentence that the bill of materials' format is defined with
    the deployment outside this repository: layout 2 is this repository's, defined by
    the tool wheel.
  - Run `make check-change-index`.
- [ ] 5.7 **Packaging.** Run `make check-packaging` and resolve every failure. Run `make
  check-architecture-change CHANGE=load-builds-as-inventories`. `make
  check-agent-skills` is owed only if a section touched `.agents/`, `.claude/` or
  `.codex/`.
- [ ] 5.8 **End-to-end pipeline.** Record, from the latest passing validation's record:
  - the pipeline run, with each lane's result, as regression evidence, since no scenario
    runs the load;
  - the `helm` kind's release of the bumped charts;
  - `tests.yml`'s job `test · test-build-inventory`, owed by section 3, and its job
    `test · test-deployment-packaging`, owed by section 3b;
  - the chart package's SHA-256, packed twice to the same bytes, and the build the
    packing image reported, from 3b.7, never the packing image's reference or digest;
  - 4a.8's first real load and its `OK:` line.

  Or record an explicit blocker naming its cause.
- [ ] 5.9 **Promotion.** Confirm that each destination below is written as sections 1–4a
  wrote it, and write any not yet written. These are the proposal's "Knowledge to
  promote" with the destinations planning settled:
  - D1:
    - `published-packages.md`, "The bill of materials": the digest is the deployer's;
    - `package-versions.md`, "The version check";
    - the release handbook, "Loading a release candidate";
    - the wheel's README.
  - D2 and D4: the release handbook, "Loading a release candidate".
  - D3 and D24:
    - `published-packages.md`, "The bill of materials";
    - the handbook, "The deployment's part";
    - the wheel's README.
  - D5 and D27: `python-version.md`, "Build requirements", and `packaging-checks.md`,
    "Checks".
  - D6: the wheel's README, and `published-packages.md`, "The bill of materials" (no file
    declared).
  - D8: the handbook, "Loading a release candidate".
  - D9 and D17: `ARCHITECTURE.md`, "Terms".
  - D10: `images.md`, "Images".
  - D11:
    - `published-packages.md`, "The release record";
    - `ARCHITECTURE.md`, "Build, packaging, and initialization".
  - D12: `package-versions.md`, "The version check".
  - D13:
    - `helm-charts.md` and `chart-render-tests.md`;
    - the handbook's `pullPolicy` statement.
  - D14: the handbook, and `packaging-checks.md`, "Checks".
  - D16 and D29:
    - `chart-render-tests.md`, "The supported Helm";
    - `static-configuration-tests.md`, "How they run";
    - `package-versions.md`, "The version check";
    - the `build-inventory/` entry of `tools/README.md`.
  - D18, D19, D23 and D26: the wheel's README, and `build-inventory`. This repository's
    profile goes to `published-packages.md`, "The bill of materials".
  - D20 and D22:
    - `tools/README.md`, "Standalone infrastructure components";
    - `package-layers.md`'s paragraph on standalone components.
  - D21: `published-packages.md`, "The release record". Planning moved it from
    `packaging-checks.md`, which describes what `make check-packaging` runs, to where the
    checks' offline promise is stated.
  - D25: `published-packages.md`, "The bill of materials", and `package-versions.md`,
    "The version check".
  - D28:
    - `build-inventory`;
    - `published-packages.md`'s "Layout 2";
    - `package-versions.md`, "The version check".
  - D31:
    - the opening of `published-packages.md`;
    - `ARCHITECTURE.md`, "Build, packaging, and initialization".
  - D7, D15 and D30 have no permanent destination.

  The archive writes `openspec/specs/deployment-state/spec.md` and the new
  `openspec/specs/build-inventory/spec.md` (5.12). The capability index,
  `openspec/specs/README.md`, gains a row in its alphabetical place: Build inventory
  (`build-inventory`), its normative contract `build-inventory/spec.md`, and `—` for its
  architecture. It has no architecture companion: the wheel's README is the
  component's description. Run `make check-spec-index CHANGE=load-builds-as-inventories`,
  and complete the design promotion record below.
- [ ] 5.10 **Guidance placement.**
  - Read each guidance section that sections 1–4a wrote against the layer test.
  - `helm-charts.md`'s "Every chart takes pod labels" is split:
    - its neutral rule moves to a new section of `docs/guidance/engineering/helm.md`;
    - the repository's instance, which is the value names, the colliding selector key
      and `test_pod_labels.py`, stays in `helm-charts.md`, citing it (O2 of round 1's
      triage).
  - Record, in the design promotion record, the candidates for the engineering guidance
    that this change does not write, each for a guidance review:
    - D17's meaning of a bare tag, for `releasing.md`;
    - D18's carefully worded suggestion to share functionality rather than duplicate it
      where that helps;
    - D31's principle, a rule scoped by the category it governs rather than naming
      exceptions, for `rules.md`.
  - Run `make check-guidance`.
- [ ] 5.11 **Documentation citations.** Run `make check-doc-citations
  CHANGE=load-builds-as-inventories` and resolve every match. Then run `change-workflow
  openspec validate load-builds-as-inventories --strict`.
- [ ] 5.12 **Archival.** Last, run `change-workflow openspec archive
  load-builds-as-inventories -y`, merging the deltas:
  - `deployment-state`: five requirements added, five modified, and "A release candidate
    is stored under its revision" removed;
  - `build-inventory`: a new specification of six requirements.

  Then read both specifications against the shipped code, and fix any text in them that
  falls behind it.

## Design promotion record

Completed at 5.9.
