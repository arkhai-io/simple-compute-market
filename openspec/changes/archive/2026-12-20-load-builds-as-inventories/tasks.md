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
  with the root context and the pod's selector labels as a map. It merges the chart's own
  `podLabels` over `global.podLabels`, turns each value into a string, fails naming the
  key when the selector map holds it, and renders nothing when the result is empty; each
  workload template wraps it in `with`. The VM storefront passes its selector with the
  per-agent `app.kubernetes.io/component`, and mailpit its own `$selector`. Renders of the
  umbrella's defaults and of both releases, diffed against `ae39da1ca`, differ only in
  1.3's `helm.sh/chart` versions and the checksum annotations hashing them.

  Correction to the plan's premise: the umbrella's own templates render no pod (they are
  the Helm tests' shared ConfigMap, Secret and ExternalSecret), and `e2e-tests` and
  `validate-contracts` render only Helm test pods, so nothing includes their helper; the
  umbrella's comment says so. Outside the plan: an unreferenced, packaged copy of the
  umbrella's helpers at the chart's root, outside `templates/`, is removed, under 1.3's
  bump.
- [x] 1.2 Each chart's values and schema take the value (D13):
  - every chart's `values.yaml` gains `podLabels: {}`;
  - every `values.schema.json` admits `podLabels` as D13's JSON gives it, and admits
    `global.podLabels` as a map of strings;
  - no chart's values set `global.podLabels`.

  Helm validates the values against each schema on every render, so 1.4's renders prove
  them. The charts with no schema (`dev-env`, `registry`, `validate-contracts`) take the
  value and admit any global, as Helm does.

  Done: `podLabels: {}` in all nine charts' and the umbrella's `values.yaml`. Every schema
  (the umbrella's, `bare-metal-storefront`'s, `e2e-tests`', `mediation-lane-double`'s,
  `payments-lane-double`'s, `provisioning`'s and `storefront`'s) admits D13's `podLabels`
  and `global.podLabels` as a map of strings with no default; the `provisioning`,
  `e2e-tests` and `storefront` schemas gain an open `global` property for it. The
  storefront schema still matches `make helm-values-schema`'s output.
  `test_a_pod_label_value_that_is_not_a_string_is_refused` holds each of the six subchart
  schemas alone, and in release one the umbrella's and each enabled subchart's, to
  refusing a number under `podLabels` and `global.podLabels`, naming the chart and the
  path.
- [x] 1.3 Each chart whose packaged files change takes one version bump, and the
  umbrella's `helm/Chart.yaml` dependency entries follow. The umbrella takes one bump of
  its own (D13, "The charts bump once"; `package-versions.md`, "A version changes when
  its contents change"). `helm/tests/test_subchart_pins.py` passes.

  Done: a minor bump each: `bare-metal-storefront` 0.7.0, `dev-env` 0.2.0, `e2e-tests`
  0.3.0, `mediation-lane-double` and `payments-lane-double` 0.2.0, `provisioning` 0.4.0,
  `registry` 0.5.0, `storefront` 0.7.0, `validate-contracts` 0.2.0, and the umbrella
  0.10.0 with its ten dependency entries. `test_subchart_pins.py` passes.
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
  existing `helm/tests/test_*.py` loop with no edit to the script. Each test rendering
  pods reads every Deployment's selector and pod-template labels and every Helm test
  pod's labels, and fails on any other kind that runs a pod. The two topology releases
  render all eight workload templates between them, a set the test holds exactly. The
  stand-in parent's `Chart.yaml` takes `file://../../charts/provisioning` at `>=0.0.0`, so
  a later provisioning bump needs no fixture edit; the test copies it with the chart into
  a scratch directory and runs `helm dependency build` under scratch `HELM_*_HOME`s.
  Collisions are refused for `app.kubernetes.io/name` and `instance`, own and global, and
  for `app.kubernetes.io/component` on both storefronts; a component key on provisioning,
  which no selector of it uses, renders.

  Test-before at `ae39da1ca`: 7 failed, 1 passed (the default render, which holds on the
  base by design); the stand-in parent test failed only on its missing fixture.
- [x] 1.5 Documentation, beside the behaviour (D13):
  - `helm-charts.md` gains "Every chart takes pod labels": the two values, the merge
    order, the collision refusal, and that Helm test pods take none;
  - `chart-render-tests.md`, "Where they live and how they run", names
    `test_pod_labels.py` and the stand-in parent fixture.

  Done: `helm-charts.md`, "Every chart takes pod labels"; `chart-render-tests.md`, "Where
  they live and how they run", names `test_pod_labels.py`, what it renders, and the
  stand-in parent fixture.
- [x] 1.6 Verification. These are static configuration tests
  (`static-configuration-tests.md`), run where unit tests run:
  - `make -C helm test-render` passes, with `test_pod_labels.py`,
    `test_subchart_pins.py` and every chart's `tests/test_render.py`;
  - `make test-deployment-packaging` passes.

  End-to-end: no pipeline scenario sets pod labels, and none is owed: the lanes deploy
  no chart. The `helm` kind's release renders the charts with `podLabels` empty and
  serves `HELM_SCENARIOS`, which is regression evidence for the templates only.

  Done: `make -C helm test-render` passes, 263 `ok` lines with `test_pod_labels.py`'s
  eight; its one skip is the provisioning host-definitions parser, whose service
  environment this checkout does not initialise. `make test-deployment-packaging` passes,
  1545 passed. `change-workflow run pre-commit` passes. The end-to-end statement holds,
  and nothing is owed by validation. The not-a-string test finds Helm's refusal anywhere
  in a chart's list of refusals, which Helm gives in no fixed order.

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

  Done: `release_bom.parse` read both layouts through one `_Reader`, its refusals naming
  the layout. `Bom` gained `layout`, `uncommitted`, `inventory`, and a `version` that is
  None for an inventory (`is_inventory`). A layout-2 subject with no version is an
  inventory, with exactly the three properties; one with a version is a record and must
  carry `arkhai:inventory`. The dirty names follow `arkhai:uncommitted`. An uncommitted
  record and a `dev-image` parse, refused by the record checks (2.5, 2.6). The layout-2
  builders are in `release_bom_fixtures.py`; the normative example is built there with
  its placeholders filled, not parsed from the document. `test_release_bom.py` gained 17
  layout-2 unit test functions, and its unknown-layout case uses `3`.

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

  Done: `release_bom.read_chart_package(package, chart_dir, ignored=)` returned
  `ChartPackage(name, version, sha256, content_digest)` from the package file alone, its
  name and version from the package's own `Chart.yaml`. It refuses a path stored twice
  (`archive_files`), members outside one top-level directory, a `Chart.yaml` with no name
  or version, a file that is not a gzipped tar, and any member path Git ignores.
  `git_ignored_members(chart_dir, paths)` runs `git check-ignore -z --stdin` in the chart
  directory over chart-relative paths, which also serves a chart outside the checkout;
  exit 1 passes, 128 is refused, and a tracked file an ignore rule matches passes.
  `git_ignored_files` is removed. The archive cases are unit tests through the `ignored`
  seam; the ignore cases ask real Git in a scratch repository. The content digest of a
  fixed package is pinned by value (`ed1afd50…`) across archives differing in order and
  metadata.

  Correction (replanned against D18, D19, D25): `read_chart_package` and
  `git_ignored_members` move into the wheel, as `read_chart_package(path, ignored=)` and
  `build_inventory.git.ignored_under(chart_dir)` (3.4). 3a.1 re-points their callers.
  The content digest stays here, over the package's `members`. 3b.3 removes
  `package_chart`, and 3b.4 re-aims the real-Helm cases.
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

  Done: `check(root, tag=, package=, dist_dir=)` takes exactly one subject, refusing
  neither or both. `Identity` carries `sha256` and `content_digest`; `violations` compares
  in the earlier record's identity and refuses a pair the subject cannot compute, naming
  the chart, the version and the record, and saying to bump the chart's version. Outside
  the plan, the refusal is symmetric: a layout-1 `TAG=` subject against a layout-2 record
  of the same chart version is refused too, being equally uncomputable. A package of
  another chart, or failing 2.2's checks, is refused. The Makefile target guards a bare
  run and passes `--package`/`--tag`. Tests against real git in a scratch repository and
  package tarballs the tests write cover the planned cases, both directions of the
  spanning pair, a package held to both layouts at once, a package of another chart, one
  storing an ignored file, and a missing package.

  Correction (D28, 35 F2): a refused run names every tag it compared as well (3a.3).
- [x] 2.4 Until section 4 removes it, `load_candidate.py` keeps the load working on the
  check's new subject. It runs `make dist-helm` before the version check and passes that
  package as `PACKAGE=`, since every record a checkout holds today is layout 1. Its unit
  tests in `test_load_candidate.py` assert the order and the parameter.

  Done: the load ran `make dist`, `make dist-helm`, then `make check-release-versions
  IMAGE_SUFFIX= PACKAGE=<.dist/<chart>-<version>.tgz>`, with unit tests of the order, the
  parameter and the failing command's name.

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

  Done: rule 3 accepts layout 1 or 2, then `not_a_release` refuses an inventory or an
  uncommitted record ("… an uncommitted build is never released"); a missing or malformed
  `arkhai:inventory` is the reader's refusal. Rule 5, `component_problems`, shared with
  2.6, refuses a `dev-image/` bom-ref and a declared development image under either kind.
  Tests against real git in a scratch repository cover the planned cases (the well-formed
  record's chart at 0.2.0, since a shared chart version is the spanning pair), a missing
  inventory digest, and a layout-2 record reusing a layout-1 wheel and chart version.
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

  Done: `scripts/check_release_bom.py` and `make check-release-bom BOM=`. It parses either
  layout, refuses `not_a_release`, refuses a revision `git cat-file -e <rev>^{commit}`
  lacks, naming the commit and `git fetch <remote> <commit>` (no remote name is common to
  every checkout), then applies `component_problems` at that revision. It runs git alone;
  no test asserts the absence of a store read. Tests against real git in a scratch
  repository cover the three named scenarios, a layout-1 record, an undeclared component,
  an uncommitted record, a dev image, a missing and a malformed inventory digest, an
  unreadable file, and the one `OK:` line.
- [x] 2.7 `chart_content_digest.py` and `make chart-content-digest PACKAGE=`
  print a package's layout-1 content digest on one `OK:` line, for the layout-1 records
  already cut (D11). Unit tests in `test_chart_content_digest.py` cover a fixed package's
  digest and a refused package.

  Done: `scripts/chart_content_digest.py` prints `OK: <name> <version> content digest
  <hex>`, judging the package by 2.2's checks against the declared chart's directory.
  Tests through `main` against a scratch repository and real git: a fixed package's
  digest by value (`8062bbda…`), a path stored twice, a missing package. Over `helm
  package helm/` of this tree it printed one `OK:` line.
- [x] 2.8 The exit contract of `check-release-bom`, `check-release-versions`,
  `check-release-record` and `chart-content-digest` (D11). Each exits 0 with exactly one
  `OK:` line on stdout, or non-zero with every refusal on stderr. Run bare, each refuses,
  saying what it needs, and changes nothing. `make inventory`'s is section 4's. A test in
  `scripts/tests/` runs each `make` target and asserts:
  - on success, exit 0 and one stdout line beginning `OK:`;
  - on a refusal, a non-zero exit, nothing on stdout, and the refusal on stderr;
  - on a bare run, a non-zero exit, stderr naming the missing parameter, and no file
    changed ("A check is run bare").

  Done: `scripts/tests/test_release_check_commands.py`, external-process integration with
  `make`, `python3` and `git`. It runs each real target with `MAKEFLAGS`/`MAKELEVEL`
  stripped, again with `make -C` from elsewhere and under `MAKELEVEL=1`, reading a scratch
  repository through `GIT_DIR`/`GIT_WORK_TREE` (`chart-content-digest` reads this
  checkout's `helm/`). It asserts the planned outcomes, a bare `check-release-versions`
  for both `PACKAGE=` and `TAG=`, and this checkout's `git status --porcelain
  --untracked-files=all` and `git diff HEAD` unchanged. Each bare guard is a `test -n` in
  the recipe, and `check-release-versions`' script refuses one as well. Through `make`
  the version check is tested with `TAG=` only; its `PACKAGE=` recipe, run by hand over
  `helm package helm/` and the full wheelhouse, printed one `OK:` line naming
  `marketplace-v0.4.0` and `marketplace-v0.5.0`.

  Outside the plan: GNU make prints its directory on stdout under `-C` or a parent make,
  so the root Makefile adds `--no-print-directory` when a release check is a goal, in a
  block at its top, before any `$(shell)` that would print first. `published-packages.md`
  says so, and that a relative `BOM=`/`PACKAGE=` is read from the checkout's root.
- [x] 2.9 Every Makefile that runs `uv build` exports `SOURCE_DATE_EPOCH=1580601600`
  (D5). `check_build_requirements.py` refuses a Makefile running `uv build` without it,
  or with another value, naming the Makefile ("A Makefile builds a wheel without the
  timestamp"). Its unit tests are in `test_check_build_requirements.py`.

  Done: all 51 Makefiles running `uv build` exported `SOURCE_DATE_EPOCH := 1580601600`
  after `UV_BUILD_CONSTRAINT`. `check_build_requirements.py` refuses a Makefile running
  `uv build` with no uncommented export, or with another or an empty value, naming the
  Makefile, with unit tests of each. `make check-build-requirements` passes over the
  tree. The root Makefile's export reaches every recipe, its Docker builds and `helm
  package` among them; nothing reads their member times, and `python-version.md` says so.
  The packing build sets its own `SOURCE_DATE_EPOCH` (D1).

  Correction (D27, 37 O1): 3a.4 moves the literal to `.source-date-epoch`. Every Makefile,
  and `check-build-requirements`, then reads it from there.
- [x] 2.10 A release-tooling test builds `tools/injected-time`'s wheel through its
  target, once with `SOURCE_DATE_EPOCH=0` in the outer environment and once without the
  variable, and asserts one SHA-256 ("The environment sets another timestamp", D5). It
  needs only `make` and `uv`, which every runner has.

  Done: `scripts/tests/test_wheel_timestamp.py` builds `arkhai-injected-time` through
  `make dist-injected-time DIST_DIR=<tmp>` with `SOURCE_DATE_EPOCH=0` and without it, and
  asserts the two SHA-256s are equal. It is external-process integration with uv and the
  pinned Hatchling, run in `test-release-tooling`, its build environment from uv's cache
  or index as `dist-identity` already takes it. Observed, not asserted: `cb110a97…`, the
  SHA-256 `marketplace-v0.5.0` records. Test-before at `ae39da1ca`: it fails, with
  `37ef5479…` under `SOURCE_DATE_EPOCH=0`, the bytes the design measured.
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
  - `published-packages.md`, "The release record": rule 3 for both layouts with its
    refusals, a development image under either kind in rule 5, `check-release-bom`'s
    declaration rule and offline refusal, and the exit contract, citing
    `operational-commands.md`. "The bill of materials": this repository owns the layouts
    and the deployer produces and checks each record; "Layout 2" gives the kinds with
    `file`, the normative inventory, and the record transform as three exact steps for an
    outside producer, with no command applying it (D3).
  - `package-versions.md`, "The version check": the identity per layout, the
    `PACKAGE=`/`TAG=` subject, the never-packing, the spanning pair's refusal in both
    directions, `chart-content-digest`, and the member paths judged through `git
    check-ignore`.
  - `python-version.md`, "Build requirements": the declared `SOURCE_DATE_EPOCH` beside the
    pin, why its value is Hatchling's default, its test, and the root export's reach.
  - `packaging-checks.md`'s `check-build-requirements` row: the timestamp rule.

  Outside the plan: the release handbook's load step named `make dist-helm` and
  `PACKAGE=`, and `chart-render-tests.md`, "The supported Helm", stopped claiming the
  content digest enforces the Helm pin; 4a.6 and 3b.6 rewrote both. The handbook's "The
  deployment's part" and the cut's `check-release-bom` step, left here, are 4a.6's.

  Deferred to closeout: `published-packages.md` does not link the new exit-contract
  requirement, whose anchor exists only once the archive merges the delta.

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

  Done. Correction to the plan's wording: the section's suites are unit tests and
  external-process integration with git, make and uv; none is a static configuration
  test.
  - `make test-release-tooling` passes: 1634 passed, no skips, the `HELM_REQUIRED` cases
    among them under `.helm-version`'s Helm v4.3.0.
  - `make check-packaging` passes, `check-build-requirements` among its checks.
  - `make check-release-record` and `make check-release-versions` pass with
    `TAG=marketplace-v0.5.0`, the latter comparing it with `marketplace-v0.4.0`, and with
    `TAG=marketplace-v0.4.0`. `make check-release-bom BOM=` passes over
    `marketplace-v0.5.0`'s record written to a file.
  - `change-workflow run pre-commit` passes, its `make test` included.

  Test-before at `ae39da1ca`: `test_wheel_timestamp.py`,
  `test_check_build_requirements.py` (4), `test_check_release_versions.py` (27 of 28) and
  `test_load_candidate.py` (2) fail on their assertions; the five other files fail at
  collection on names only this section adds.

  End-to-end: confirmed, none exercises the checks, and nothing is owed by validation.
  The fresh-context check's findings were fixed, and none was declined.

  Returned to design by round 1's triage (`reviews/35-implementation.triage.md`), on the
  owner's word, for the tool wheel (D18–D31). Its owed fixes were planned on 2026-12-20:
  79.1 in 3.2, 3.5 and 3a.2; 35 F1 in 3.2 and 3a.1; 35 F2 in 3a.3; O1 in 3a.4; O3 in 3.7
  and 3a.5; O2 in 5.10.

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

  Done: `tools/build-inventory/` as planned, with the `.gitignore` the other tools carry;
  its Makefile exported the literal `SOURCE_DATE_EPOCH := 1580601600` until 3a.4. The lock
  resolves mypy, pytest and their dependencies from public PyPI, nothing from the
  wheelhouse. `test-build-inventory` sits in `make test` after `test-injected-time` and in
  `tests.yml`'s matrix beside it, which `scripts/tests/test_tests_workflow.py` holds.
  `make check-packaging` passes, each of its checks `OK:`.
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

  Done: `build_inventory/reader.py`'s `parse`, `Bom` (its `by_ref()` listing every
  component per bom-ref), `Component` (`tag` and `file_name` defaulting to None, so 3a's
  layout-1 reader can build one), `Refusal`, `BomRefused` and `Code`, the reader's fifteen
  codes as a `str` enum; `profile.py`'s `Profile`. `where` names a component by bom-ref
  (`components[<i>]` where the bom-ref is unreadable), a subject property by its name, and
  otherwise the field's dotted path. Beyond 2.1's reader:
  - a bom-ref named twice is refused (`duplicate-component`); layout 1 keeps a repeat for
    `check-release-record` to name;
  - a component with an unknown key is judged in its other fields too;
  - where the subject's revision or flag is refused, the components' names are not judged;
  - the purl patterns exclude whitespace, so a trailing newline on a wheel's purl is
    `purl`, not `file-name`.

  A wheel's file name is matched whole in the binary distribution format's grammar
  (`wheel_file_name_pattern`), as `design.md`'s "Layout 2" states it, on the coordinator's
  input (workflow log seq 123), a compressed set's member never empty. The README and the
  `build-inventory` delta state it, the delta with "A wheel's file name has two tags".

  `tests/unit/test_reader.py`, 81 with parametrization, over documents the writer writes,
  each changed where its case says: every scenario of the requirement; each key a kind
  does not admit or requires; a URL anywhere; every profile field, and another profile
  reading its own documents; the file-name grammar, 7 names admitted and 15 refused. The
  `file-name` refusals for two tags and an empty tag are held by their vectors (3.5). All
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
  `NOT_AN_INVENTORY` and the artifacts (`Artifact`); `names.py`'s `Names`, with `rev9`,
  refusing a revision that is not 40 lowercase hex. The writer reads back what it wrote
  under the profile and refuses (`BomRefused`) an artifact the layout does not admit. The
  transform writes the writer's form whatever form its inventory came in (D19, D24),
  `arkhai:inventory` last among the subject's properties, and reads its result back, so a
  semver the layout does not admit is the reader's `value` refusal; a document that is no
  inventory is `not-an-inventory`, a code apart from the reader's.

  `tests/unit/test_writer.py`, 21: each planned case, `file` and `npm` keys in the table's
  order, a malformed artifact refused, another producer's compact and reordered inventory
  giving the writer's record, a semver refused, and four revisions `Names` refuses. All
  pass.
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
  version, sha256, members)` (`members` a read-only mapping of archive path to bytes) and
  `PackageRefused`; `ignored` is required, so no caller skips the check. `Chart.yaml`'s
  name and version are read by pattern, as `scripts/release_components.py`'s `chart_field`
  does. A truncated package is refused as unreadable, beside 2.2's refusals. `git.py`'s
  `ignored_under` is 2.2's `git_ignored_members` as a callable.

  `tests/unit/test_package.py`, 14, through the seam: each refusal, the paths asked about,
  and a fixed package's members and SHA-256 by value (`4242b540…`, its bytes embedded as
  base64). `tests/integration/test_git.py`, 5, in a scratch repository: the two scenarios,
  a tracked file an ignore rule matches, paths judged by name, and a directory outside any
  repository refused (`GIT_CEILING_DIRECTORIES` bounding Git's search). All pass.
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

  Done: `manifest.json` (`layout`, `profile`, `cases`) and 48 cases: 5 valid, the four
  planned and `wheel-file-names.cdx.json` (an uppercase distribution, a build tag and
  compressed sets), and 43 refused, every reader code among them, the coordinator's
  wheel-file-name cases included. A valid case states its `expect`, every `Bom` field and
  each component's in document order; a refused case its `(code, where)` pairs exactly,
  each a single fault but "several problems" and the URL case. The documents are fixed
  data, written once by the writer and each changed in one place.

  `tests/unit/test_vectors.py`, 53: every valid case to its `expect`, every refused case
  to its refusals, the manifest naming every file and each case one kind, and
  `codes_without_a_case` naming a planted code ("The reader gains a refusal"). All pass.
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

  Correction to the plan's placement: the structure test is `test_structure.py` at two
  levels, since a test starting a process is external-process integration
  (`test-levels.md`, "Integration tests"), under `tests/integration/`
  (`testing-python.md`, "Test layout").
  - `tests/unit/test_structure.py`, 16: the imports, by every import form, relative ones
    resolved, each with a planted case naming the module; no runtime dependency; the lock
    resolving nothing from the wheelhouse; `missing_from_wheel` naming a planted missing
    vector. 3b.2 adds `packing` to the process modules.
  - `tests/integration/test_structure.py`, 3: a fresh `-I -S` interpreter, with a finder
    refusing `subprocess` and an audit hook refusing every event that starts a process,
    imports the core and parses every valid vector; the component's `make build`,
    `MAKEFLAGS` stripped, writes a wheel carrying every vector file; that wheel, installed
    by `uv pip install --offline --no-deps --target` into a scratch directory, is read
    outside the checkout with that directory alone on `sys.path`.

  All pass, with no skip: Git, `make` and `uv` are on every runner, as
  `scripts/tests/test_wheel_timestamp.py` relies on. The build may fetch Hatchling where
  uv's cache lacks it, as `make dist` does.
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

  Done: the wheel's README states each point planned, with a wheel file name's exact
  grammar, every refusal's code and `where`, and how a Python adopter and one in another
  language run the vectors; `tools/README.md` has the `build-inventory/` entry;
  `package-layers.md`'s standalone paragraph names it with its capability.

  Correction to the plan: only `tools/README.md` and `package-layers.md` link
  `openspec/specs/build-inventory/spec.md`. The wheel's README, lifted as it stands, links
  none of this repository's specifications, as no other standalone component's does.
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
  - `make test-build-inventory` passed: `mypy --strict` on 7 source files, then 193 tests,
    185 unit (reader 81, vectors 53, writer 21, structure 16, package 14) and 8
    external-process integration (the `git` helper 5, the structure 3).
  - Every scenario of the first four requirements, and of the vectors requirement but the
    packing cases, has a test named in 3.2–3.6, except "A reader in another language is
    checked", which no test here can run: `test_vectors.py` runs that check over this
    reader, and the README states how another runs it.
  - `make check-packaging` passed, and `make test-release-tooling` within `change-workflow
    run pre-commit`'s `make test`.
  - Test-before at `46a83f685`: `test_reader.py` fails at collection, `No module named
    'build_inventory'`; the base holds no part of the project.
  - End-to-end: confirmed, none exercises the wheel, and none is owed.

  Declined at the round's review, as the design's: a skip or gate for the external-process
  tests, whose Git, `make` and `uv` every runner has; and splitting the integration tests
  out of `test-unit`, which runs them as its siblings' `test-unit` targets run theirs.

  Correction, round 2's triage (73 O2, the owner's decision at workflow log seq 130,
  reversing the round's decline of the same finding): the vectors, the README and the
  tests are under D23's neutral example profile, and the structure test holds them to it.
  - Its artifacts are image `server`, chart `example-chart`, wheels `example-lib`,
    `example-core` and `example.tool_kit`, binary `example-cli` and npm package
    `example-widget`; `dev-env` and `notes.txt` keep their names, and `another-subject`'s
    subject is `other`.
  - The 46 of the 56 vector documents naming the profile or an artifact were renamed
    textually, each keeping its form and its one fault, and every document digest the
    manifest and the records state was recomputed, a record's `arkhai:inventory`
    included. Every case keeps its codes; a `where` changed only where it names a bom-ref.
  - The README's normative inventory and examples are under the same profile; wording in
    the README and the docstrings that matched a listed term was changed.
  - `tests/unit/test_structure.py` gains the siblings' `MARKET_TERMS`:
    `test_the_source_vectors_and_readme_name_no_market_concept` reads every file of the
    package, the README and `pyproject.toml`, admitting only the layout's five `arkhai:`
    property names and the distribution's name; `test_a_planted_market_term_is_found`
    plants a term in each place it reads.
  - The `build-inventory` delta's scenario examples are unchanged, as the owner agreed:
    the delta is this repository's specification and does not ship with the wheel.
  - Evidence: `make test-build-inventory` passed, `mypy --strict` on 9 source files and
    263 tests (255 before, the eight new the market check and its seven planted cases).
    Test-before of `test_structure.py` at `2a3ef968f` fails on the market check alone,
    naming the README, `packing_build.py`, `reader.py` and the vectors. The fresh-context
    check confirmed every manifest digest, every record's `arkhai:inventory` and the
    writer's order, and found no market name and no real identifier left.
    `change-workflow run pre-commit` passed over 54 changed paths, `make validate-local`,
    `make check-packaging` and the full `make test` among it. End-to-end: none is owed.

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

  Done: `release_bom.py` inserts the wheel's source on `sys.path` after its own imports
  (`# noqa: E402`, as `scripts/architecture.py` does) and holds `PROFILE`, D19's values.
  `parse(data, source)` reads the stated layout from a plain JSON load:
  - `2` goes to the wheel's `parse` under `PROFILE`, every refusal the wheel's
    `BomRefused`, a repeated key among them (`repeated-key`);
  - `1` goes to `_parse_layout_1`, which decodes again refusing a repeated key;
  - anything else is `BomError`, "only layouts 1 and 2".

  `_Layout1Reader` matches every field and purl with `fullmatch` and takes the subject,
  vcs link, namespace, npm group and platform from `PROFILE`. It returns the wheel's
  `Bom(layout="1", uncommitted=False, inventory=None)` and `Component`, leaving `tag` and
  `file_name` None, which no check reads, and keeps a bom-ref named twice for the record
  check. `content_digest(package)` is `dirhash(package.members.items())`. Removed: the
  layout-2 rules, `archive_files`, `archive_digest`, `archive_paths`,
  `git_ignored_members`, and its own `ChartPackage` and `read_chart_package`.

  Outside the plan: `release_bom` re-exports the wheel's names the scripts use, listed in
  `__all__`, as the scripts' one way into the wheel, and `scripts/tests/conftest.py` puts
  the wheel's source on the path for the tests.

  `test_release_bom.py`, 45 tests, unit but for the real-Helm cases (external-process
  integration with Helm, run here under `.helm-version`'s v4.3.0, not skipped), all pass:
  - the layout-1 reader's cases, a trailing newline refused on six layout-1 fields, and a
    layout-1 document holding `file`;
  - the dispatch: a layout-2 inventory read under the profile; refusals of a committed
    dirty tag as `(dirty-name, image/registry)`, another vcs link as `profile`, a layout-2
    repeated key as `repeated-key`, a stated layout of `"3"`, of the number `2` and of
    none, and not-JSON;
  - the dirhash, the wheelhouse digest, and the fixed package's content digest
    (`ed1afd50…`, unchanged), shared by two archives differing in order and metadata;
  - the pinned Helm's stub and real-Helm cases, over the wheel's `read_chart_package` and
    `content_digest`.

  The layout-2 and package-archive cases' counterparts are the wheel's `test_reader.py`,
  `test_package.py`, `test_writer.py`, `test_vectors.py` and `test_git.py`.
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

  Done: the four checks import from `release_bom` alone. `check_release_versions.py`'s
  `package_subject` and `chart_content_digest.py` read the package with
  `read_chart_package(package, ignored=ignored_under(chart_dir))` and take layout 1's
  identity from `content_digest`. The record and bill-of-materials checks catch
  `BomRefused` beside `BomError`, the version check `PackageRefused` too. A `BomRefused`'s
  text is its source, then one line per refusal, `  <where>: <message> (<code>)`, and
  each check prints every line on stderr. Outside the plan:
  - `check-release-bom` prints the refusals under its own line naming the record, once;
  - `check_release_record`'s tag pattern is matched with `fullmatch`, since its `$`
    admitted a trailing newline.

  `release_bom_fixtures.py`: `declared_components(layout="2")` gives the wheel's `Wheel`,
  `Image`, `Chart` and `Binary`, typed `Declared`; `inventory` is `write_inventory` under
  `PROFILE`, and `layout_2_record` `record_from_inventory` of it, each returning bytes,
  the latter with an `uncommitted` flag; `as_document` loads bytes for a case to edit.
  Removed: `chart_2`, `file`, `record_transform`, `normative_inventory`, and `image`'s
  `uncommitted`.

  Tests, external-process integration against real git in a scratch repository, all pass:
  - re-pointed: an uncommitted record is written with every dirty name, so the reader
    admits it and `not_a_release` refuses it; `arkhai:inventory`'s refusals are asserted
    by `where` and code;
  - "A committed record names dirty artifacts", through `main`: in
    `test_check_release_record.py`, stderr names `chart/chart` and `image/registry`, each
    `(dirty-name)`; in `test_check_release_bom.py`, the record once and the two refusals
    under it; in `test_release_check_commands.py`, `make check-release-record` names
    `image/registry` and `dirty-name`;
  - in `test_check_release_versions.py`, through `main`: an earlier layout-2 record naming
    a dirty image refuses the check, stderr naming that record, then `image/registry`,
    `(dirty-name)`;
  - a tag ending in a newline is refused, in
    `test_a_name_that_is_not_a_marketplace_tag_is_refused`;
  - `_make` runs every command with `PYTHONPATH` unset, and, outside the plan, with
    `PYTHONPATH` naming a `build_inventory` that fails to import, `make
    check-release-record` still passes over a layout-2 record.

  The tests show the checkout's source precedes a `PYTHONPATH` entry. That it precedes
  every other entry follows from the insertion at index 0, and, since the targets run uv's
  environment's `python3` under `make test-release-tooling`, that a host's plain `python3`
  with nothing installed runs the checks is shown only by 3a.6's runs by hand.
- [x] 3a.3 A refused `check-release-versions` names every tag it compared, on one more
  stderr line (D28, 35 F2). A test in `test_check_release_versions.py` covers a wheel that
  matches one earlier record and conflicts with another ("One earlier record matches and
  another conflicts").

  Done: on a version's refusal, `check()` returns the summary `compared <subject> with
  every earlier record (<tags>)`, which `main` prints after the refusals as
  `check-release-versions: compared ….`. An unreadable record or package is refused
  alone, and the pass's `OK:` line is unchanged.
  `test_one_earlier_record_matches_and_another_conflicts`, external-process integration
  with git through `main`, releases `arkhai-core` 0.1.0 in `marketplace-v1.0.0` and 0.2.0
  in `v1.1.0`, checks a 0.2.0 wheel with other bytes, and asserts the whole stderr, one
  refusal naming `marketplace-v1.1.0` then the line naming both tags, and an empty stdout.
  It passes.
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

  Done: `.source-date-epoch` holds `1580601600` and a newline. All 52 Makefiles that
  exported the literal export D27's line by their own relative path (the root's `cat
  .source-date-epoch`), `tools/build-inventory/Makefile` among them, each comment and
  `check-build-requirements`' help naming the file. `check_build_requirements.py`:
  - refuses a missing `.source-date-epoch`, and one not matching `[0-9]+\n?` whole;
  - holds every uncommented line setting `SOURCE_DATE_EPOCH`: an `export` or `unexport`,
    a make assignment of any flavour, or a recipe's own `SOURCE_DATE_EPOCH=…`;
  - requires of a Makefile running `uv build` at least one such line, each D27's form by
    a path resolving to the root file, and otherwise refuses it as not exporting the time
    "from .source-date-epoch alone", quoting each other line;
  - refuses any other Makefile setting the variable otherwise, since a sub-make's
    command-line value holds over the sub-make's own export;
  - reads its `OK:` line's value from the file.

  `test_check_build_requirements.py`, 39 unit tests, pass: the comment-only, literal
  (`1580601600`, `0`, nothing) and missing exports; outside the plan, each other setting
  after the declared export (a literal, every make assignment flavour and an override, an
  `unexport`, a recipe's `SOURCE_DATE_EPOCH=0 uv build`), and, for a Makefile running no
  `uv build`, a sub-make handed `SOURCE_DATE_EPOCH=0` refused and the declared export
  passing; a path not reaching the file; a file holding `-1`, `abc`, nothing, a trailing
  space or two newlines; a missing file; and this tree through `main`.

  `test_wheel_timestamp.py` passes, external-process integration with make and uv: two
  builds, one under `SOURCE_DATE_EPOCH=0`, write the same bytes. By hand, `make
  dist-injected-time` under `SOURCE_DATE_EPOCH=0` still writes `cb110a97…`, the SHA-256
  `marketplace-v0.5.0` records, so no wheel's bytes changed. Test-before at `1b4a4f456`:
  32 failed, 7 passed, on their assertions, the base check refusing the declared export
  and knowing no file.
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

  Done, as planned, with these specifics:
  - `published-packages.md`:
    - "The release record": rule 3 also refuses a layout-2 record naming an artifact by
      an uncommitted build's name, and a new paragraph states D21, `scripts/` being no
      project and having no lock, naming the wheel's own `make build` and suite for the
      built form;
    - "The bill of materials" cites the README's "Layout 2" and the `build-inventory`
      specification, and gives the dispatch;
    - "Layout 2" holds the profile's values as a table (`release_bom.PROFILE`), the
      components a record holds, that no file is declared and a `dev-image` is refused,
      the dirty-name rule, and the transform as `record_from_inventory`. The kinds' table,
      the normative inventory and the three-step transform are removed, the README
      stating them.
  - `package-versions.md`, "The version check": only a version's refusal ends with the
    line naming every tag compared; layout 1's content digest is
    `release_bom.content_digest`, over the members the wheel's `read_chart_package` reads
    with `ignored_under`, and no part of the wheel.
  - `python-version.md` and `packaging-checks.md`: `.source-date-epoch`, D27's export line
    by a resolving path, any other line setting the variable refused, and the file's
    refusal.
  - Outside the plan, `tools/README.md`'s `build-inventory/` entry: no script invokes the
    wheel, and the release checks import its source through `release_bom.py`.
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

  Done, all passing, unit tests and external-process integration with git, make and uv:
  - `make test-release-tooling`: 1630 passed, no skips, the real-Helm cases among them
    (1634 at section 2: the layout-2 and archive cases left for the wheel's suite, and
    this section's joined);
  - `make test-build-inventory`: `mypy --strict`, then 193 passed;
  - `make check-packaging`: "… SOURCE_DATE_EPOCH=1580601600 from .source-date-epoch";
  - `change-workflow run pre-commit`;
  - `make check-release-record` and `make check-release-versions` with
    `TAG=marketplace-v0.5.0` and with `TAG=marketplace-v0.4.0`, each comparing the other;
  - `make check-release-bom BOM=` over `marketplace-v0.5.0`'s record written to a file.

  Test-before at `1b4a4f456`: `test_check_build_requirements.py` fails on its assertions
  (3a.4), and `test_check_release_versions.py` at collection, importing `PackageRefused`
  from `release_bom`; the other suites, each importing a name the base lacks, were not run
  there. End-to-end: confirmed, nothing is owed by validation.

  Two fresh-context checks found no layering or packaging break and no history in a
  comment; every problem they reported was fixed, in the code, its comments and
  docstrings, and the documents, as the notes above state. Declined: the paragraph in
  `published-packages.md`'s "The release record" stays, as 3a.5 places it under D21.
  Deferred to closeout's promotion (5.9): `deployment-state`'s `architecture.md`,
  "Artifact and package boundary", does not mention the release checks' source import.
  It is not wrong for consumers, since the checks are not consumed.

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
  `PackingRefused` and `PackingCode`, its twelve codes. Beyond the plan, each a rule the
  contract states rather than leaves to a caller:
  - `check_image(image)`, the digest refusal alone, which `pack_arguments` uses and
    `pack_chart.py` calls first. It also refuses a reference beginning with `-`, which
    `docker run` would read as an option.
  - `PackingBuild.parse` holds each value to its form (`v…`, 40 hex, `clean|dirty`,
    `go…`), and refuses a repeated key, not-JSON and a non-object.
  - `check_report` reads only the one `version.BuildInfo{…}` line, and refuses a
    compared field the report does not state, as `build-differs` naming it.
  - `pack_arguments` refuses a relative `chart_dir` or `out_dir`, or one holding `:`,
    which `docker run -v` would read as a named volume or a separator, and a `version`
    that is no `<x.y.z>-dirty.g<rev9>` (matched with `[0-9]`). `version=None` is a
    committed build, which gets no `--version`: a caller passes `chart_version(v)` only
    for an uncommitted build.

  Vectors, in the layout-2 manifest's `packing` key: `build`, `packing/helm-build.json`,
  D1's build; `reports`, seven under `packing/reports/` (the declared build, one
  differing only in `KubeClientVersion`, which passes, one per differing field, and the
  `--short` form as the unparsable one); `arguments`, `clean`, `dirty` and, beyond the
  plan, `image-named-by-a-tag` with its refusal.

  Tests, all passing: `tests/unit/test_packing_build.py`, 36 with parametrization, the
  three named above among them; `tests/unit/test_vectors.py` gains 11, and its manifest
  test names every packing file.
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
  version=None, runner=run) -> Path`, with `Runner` and the default runner `run`. It
  takes `pack_arguments` first, so an image with no digest runs nothing, and refuses an
  `out_dir` that exists, at the start or appearing before it is made (`path`): the
  caller names a fresh path, which `pack` creates. It then runs `version` and
  `check_report`, and only then the packing, as `os.getuid():os.getgid()`, returning the
  one `.tgz` emitted. A failing command is refused as `run`, naming `docker` with its
  output; the default runner answers a command that cannot start, such as a `docker` not
  on `PATH`, as exit 127; a run emitting other than one package is `emitted`.

  `tests/unit/test_packing.py`, 11 through the runner seam, all pass. The structure
  test's `PROCESS_MODULES` is `git` and `packing`, its four planted `packing` imports
  each found, and its no-process interpreter checks every packing vector.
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
  - `helm/helm-build.json` holds D1's four fields on one line, and `helm/.helmignore`
    names `/helm-build.json`. `.helmignore` is packaged, and the chart was already at an
    unreleased 0.10.0, so no bump.
  - `scripts/pack_chart.py`'s `main(argv, root=, runner=, ignored=)` refuses an absent
    or digestless `--image` through `check_image` before reading anything, takes the
    chart's directory from the release declaration, refuses a missing `helm-build.json`
    and reads it through `PackingBuild`, and packs through `pack` into a scratch
    directory inside `--dist-dir`. It holds the package to `read_chart_package` with
    `ignored_under(chart_dir)`, and only then moves it to `<dist>/<name>-<version>.tgz`,
    replacing an earlier one, so a refused package never reaches `.dist/`. Its one stdout
    line is `OK: packed <name> <version> to <path>, SHA-256 <hex>`; each refusal, an
    `OSError` among them, goes to stderr, exit 1. It never passes `version`: `make
    pack-chart` packs under the committed version.
  - The root `Makefile`'s `pack-chart` runs `python3 scripts/pack_chart.py --image
    "$(HELM_PACK_IMAGE)" --dist-dir "$(DIST_DIR)"`, and `dist-helm` has it as its
    prerequisite and no recipe; both are on a `.PHONY` line of their own.
  - `release_bom.package_chart`, `pinned_helm`, `run_helm` and `HELM_VERSION_FILE` are
    removed. `release_bom` re-exports the wheel's `Ignored`, `PackingBuild`,
    `PackingRefused`, `check_image`, `Runner`, `pack` and `packing.run` (as
    `run_command`), the scripts' one way in. No script reads `.helm-version` now; the
    tests do.

  Outside the plan, the documents naming the host packing were brought to it: the
  release handbook (`load-candidate` and `push-charts` under `HELM_PACK_IMAGE=`),
  `VALIDATION_RUNBOOK.md`'s artifact push, `publish_artifacts.py`'s `chart_package`
  docstring, `helm/tests/test_subchart_pins.py`'s docstring, and `python-version.md`'s
  "Build requirements" (no root recipe runs `helm package`; the packing passes its own
  `SOURCE_DATE_EPOCH=0`).

  `scripts/tests/test_pack_chart.py`, 17 tests, all passing: 7 unit through the
  `runner` and `ignored` seams; 7 static configuration, by `make -n` over `pack-chart`,
  `dist-helm`, `push-charts` and `build-candidate` and a scan of the root `Makefile`'s
  recipe text, none naming `helm package`; and 3 stand-in (3b.5). 4a.3 later removed
  `dist-helm` and its callers, with their static cases, leaving `pack-chart` alone.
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

  Done. Each case packs a copy of `helm/`'s tracked files with a test-only `helm package`
  under the pinned Helm, and judges it by `read_chart_package` with
  `ignored_under(REPO_ROOT / "helm")`; Git judges member paths by name, so the copy is
  judged by the chart's own rules. The ignored-file case drops `.port-forward.pids` from
  the copy's `.helmignore`; the stored-twice case drops `charts/*.tgz` after `helm
  dependency update` (Helm 4.3.0 stores both); the coverage case holds `helm-build.json`,
  the tooling, tests and release values unstored; the content-digest case holds local
  state to the clean copy's digest, with Git's real answer. Removed: the two-host-packings
  case, the `_StubHelm` cases of `package_chart`, and the stub-ignored `notes.local` case.
  `.helm-version`'s test holds the pin to `v<x>.<y>.<z>`.

  41 pass, with no skips, under `.helm-version`'s v4.3.0. Test-before at `de9bb36ec`: 1
  failed (the coverage case, with no `helm-build.json`), 40 passed.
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
  - The Dockerfile's `fetch` stage, `alpine` pinned by digest, downloads Helm's linux
    tarball and its `.sha256sum` from `get.helm.sh` and checks it with `sha256sum -c`.
    Its final stage is `scratch`, holding only `helm`, an empty `/out` and a `1777`
    `/tmp`, with `USER 65532:65532` and `ENTRYPOINT ["/usr/local/bin/helm"]`; `scratch`
    has no base to pin, and every image it is built from is pinned. Built by hand, it
    reports v4.3.0 and runs no shell.
  - The gate is `HELM_PACK_REQUIRED=1`, set in `tests.yml`'s packaging job beside
    `HELM_REQUIRED`.
  - The module fixture starts a digest-pinned `registry` on a free port published as the
    port it listens on, since Docker Desktop's daemon cannot reach a remapped host port
    (its comment says so); waits on its `listening on` line within a bound; builds the
    stand-in with `.helm-version`'s Helm from an empty context, pushes it and names it by
    its `RepoDigests` entry; and cleans up.

  Three external-process integration tests through `pack`'s real runner pass locally
  under `HELM_PACK_REQUIRED=1`, with Docker Desktop: the matching build, read from the
  report by the test's own regex, emits `stand-in-chart-0.1.0.tgz` through the mount,
  owned by the caller; a dirty build emits `stand-in-chart-0.1.0-dirty.g97f39de5e.tgz`;
  another commit is refused `(build-differs, GitCommit)`, with no `out_dir`. Short of
  D16, `HOME=/tmp` is held by the argument list's unit tests and vectors only: a chart
  with no dependencies may write nothing under `HOME`, so no stand-in test fails without
  it.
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

  Done, each destination as planned:
  - the wheel's `README.md`, "The packing contract", with the image's properties, why
    no image is recorded, the API and the codes' table, and "Test vectors"' `packing`
    key; its opening, "Operations" and "Development", and `pyproject.toml`'s
    description, follow;
  - `tools/README.md`'s `build-inventory/` entry, naming `release_bom.py` and
    `pack_chart.py` as the module's importers;
  - `package-versions.md`, "The version check", and its `.helmignore` list;
  - `chart-render-tests.md`, "The supported Helm", which states the rule and where the
    cases are;
  - `static-configuration-tests.md`, "How they run";
  - `published-packages.md`, "The bill of materials": the packing image's digest is the
    deployer's and is never committed, neither beside `helm-build.json` nor in a record.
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
    tests, 62 more than section 3's 193.
  - `make test-release-tooling`, under `HELM_REQUIRED=1 HELM_PACK_REQUIRED=1`: 1643
    passed, no skips.
  - 3b.5's three stand-in cases pass locally under `HELM_PACK_REQUIRED=1`, against
    Docker Desktop.
  - "An unchanged chart is packed twice": with the deployer's packing image, which
    the coordinator supplied in the session's environment, `make pack-chart`, run
    twice on one tree, printed `OK: packed arkhai-node-operator 0.10.0 to …, SHA-256
    0795148fae011b1696dd0830abbb03aba2cadd11016e72f1cbdc3550a84d6bb5` both times. The
    image reported `v4.3.3-pr32670`, `7dd2eb88…`, `clean`, `go1.27.5`, `helm-build.json`'s
    build. The tree was this section's worktree before its commit; the package stores no
    file the commit changes but `.helmignore`, packed as the commit holds it.
  - `make check-packaging` passes.
  - Test-before at `de9bb36ec`: `test_pack_chart.py` fails at collection, with no
    `pack_chart`; `test_release_bom.py` as 3b.4 says; the wheel's
    `test_the_core_starts_no_process` fails, with no `packing.py`.

  End-to-end: confirmed, none owed. The `Owed by validation` line stands:
  `test-deployment-packaging` runs `test-release-tooling` under its `HELM_PACK_REQUIRED`
  and `HELM_REQUIRED`.

  Fresh-context check: no layering, packaging or public-content break. Its fixes are in
  the notes above: the runbook's `push-runtime-artifacts`, a missing `docker` refused
  rather than raised, `pack`'s late `out_dir`, the dirty-version pattern, the
  docstrings of `git.py` and `publish_artifacts.chart_package`,
  `chart-render-tests.md`'s paragraph, the `.PHONY` line, and overstated notes.
  Correction: `published-packages.md`'s "never committed" was scoped to the repository
  naming no image, then narrowed by round 2's triage (73 O3): no evidence names the
  image's digest (D1). Declined: unit tests of
  `pack` and `pack_chart.main` beyond the runner seam (D16, D29), and moving the gate's
  sentence out of `static-configuration-tests.md`, where 3b.6 places it.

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

  Done. `scripts/load.py build` (`make load-build`, an `@`-silent recipe whose step
  reports on stderr alone, so stdout stays the caller's):
  - It refuses a missing destination parameter, and an absent `HELM_PACK_IMAGE` or one
    with no digest, before any command runs. It removes any earlier record before
    building, so a failed build leaves the stages nothing to push.
  - It reads `helm/helm-build.json` through `PackingBuild` and the tree through
    `tree_state`. It runs `make dist`, then `release_bom.pack`, at `Names.chart_version`
    only when uncommitted, into a scratch directory under `.dist/`, holds the package to
    `read_chart_package` with `ignored_under(chart_dir)`, and moves it into `.dist/`.
  - It runs `make check-release-versions PACKAGE=<that package>`, clean or dirty. It
    then removes each image's local `arkhai:<local>-<rev9>[-dirty]` and runs `make
    build-candidate IMAGE_SUFFIX=-<rev9>[-dirty]`, each image target writing that one
    tag and leaving the local bare tags alone.
  - It refuses, writing no record, an image or the binary not built, an image whose
    `org.arkhai.wheelhouse-digest` is not the wheelhouse's, and a wheelhouse whose
    digest moved during the build.
  - It writes `.dist/build-record.json` (`RECORD`) with D4's keys, the destination as
    the Makefile resolved it and `pushed` `{}`, with one departure from D4's example:
    the development images are a map of their own, `development-images`, beside
    `images`.

  Outside the plan: `make build-candidate` stopped running `dist-helm`, whose second
  packing would have replaced the load's package in `.dist/`. The handbook's step 2,
  `load_candidate.py`'s docstring and the image-publication, pack-chart and
  load-candidate tests followed; `test_image_publication_contract.py` gained
  `test_the_candidate_build_packs_no_chart` and a suffixed-build case per declared
  image. 4a.3 later renamed the target `build-declared` and removed `dist-helm`.

  Tests:
  - `test_load_build.py`, 32 tests:
    - Through the runner seam, every process doubled by `load_fixtures.Processes`, a
      shared stub over a synthetic tree whose packing writes a real, deterministic
      `.tgz`. The plan calls these unit tests; by `test-levels.md` they are integration,
      a double only at the external boundary. They hold the record's bytes and the
      steps' order, clean and dirty; the dirty packing's `--version` pair; every
      refusal above, and another build's `GitCommit`, a `Chart.yaml` with no version, a
      stored ignored `Chart.lock` and an earlier tag that cannot be removed; no remote
      write, clean or dirty; and the report on stderr alone.
    - External-process integration with Git: `tree_state` over a real repository, for
      each kind of dirty state D9 names, and a tree holding only what Git ignores.
    - Static configuration tests (Makefile dry runs, exported destination stripped):
      `AR_PREFIX`'s and `INVENTORY_BUCKET`'s defaults, and each stage's destination.
  - Test-before: `test_the_candidate_build_packs_no_chart` fails at `13c69ba84`, and
    `test_load_build.py` and `test_load_stages.py` fail there at collection, since
    `load` is new.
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
  their targets:
  - Each reads the record through `bound_record`, refusing as planned, and compares all
    four destination parameters, `INVENTORY_BUCKET` included, naming the Make variable
    and both values. Each names every revision from the record's `Names`.
  - A wheel, the chart or the binary is refused when its SHA-256 is no longer the
    record's, and an image when its local `arkhai:<local>-<rev9>[-dirty]` no longer
    resolves to the recorded id. The stages read the declaration only for images' local
    names and binaries' paths.
  - A departure from D10: no stage reads the record's `wheelhouse`; the wheels' stage
    holds each wheel to its recorded SHA-256, which refuses the same moves.
  - Before writing, a stage drops its own entries from `pushed` and saves the record,
    and it sets them again once every push has passed, so a part-way failure records
    nothing of its own as pushed.
  - `pushed` holds hex: the wheels' and binaries' SHA-256s, each image's and development
    image's manifest digest, and the chart package's SHA-256, its layer digest in
    `<prefix>-helm`.
  - Images are tagged from the recorded id, suffixed and bare, and both are pushed. The
    manifest digest is the image's one repo digest in `<registry>/arkhai`, refused
    unless there is exactly one. No push output is parsed.
  - The wheels' and binary stages list, then delete their own revision's version of each
    package, every delete before any upload, by the listing-based delete ported from
    `load_candidate.py`.

  Tests: `test_load_stages.py`, 54 tests through the runner seam, at 4.1's level. Beside
  the planned cases, they hold `pushed` after every stage, its accumulation, and a
  part-way failure; each artifact kind changed since its build, and a wheel gone; a
  record that is not JSON; every destination refusal per stage; and two repo digests.
  In the clean revision loaded twice, the only deletes are the revision's wheel and
  `market` versions, each before its store's uploads; the wheels' and chart's unchanged
  SHA-256s there show the stages, not reproducibility, since the stub rebuilds them to
  their bytes. Since a stage refuses a tree other than the record's, the exact-command
  tests are what hold the names to the record's revision and dirty state.
- [x] 4.3 `check_release_components.py`'s enumeration rule names `load-build` and the four
  stages beside the targets it names today (D14). 4a.4 removes the push targets and
  `load-candidate` from it. Unit tests in `test_check_release_components.py` cover a stage
  that lists a component itself, refused and named ("A publish target names its own
  list").

  Done. `_PUBLISH_TARGET` names the five targets and `_UPLOADER` names `scripts/load.py`,
  so any target running the load is a publish target. Unit tests in
  `test_check_release_components.py` cover the five names, a `load-images` and a
  `load-wheels` each naming a component, refused and named, a target running `load.py`,
  and the load's targets passing. Seven fail at `13c69ba84`. `make
  check-release-components` passes over the tree.
- [x] 4.4 Documentation, beside the behaviour:
  - `images.md`, "Images": the wheelhouse label's check in `load-build` (D10);
  - `package-versions.md`, "The version check": in a load, the check's subject is the
    package the load packed, clean or dirty (D12).

  Done:
  - `images.md`'s wheelhouse paragraph states `make load-build`'s refusal, that it then
    writes no record, and that the record and the wheels' stage tie the stored wheels to
    the ones the images installed.
  - `package-versions.md`'s `PACKAGE=` subject states that `make load-build` runs the
    check on every build, committed or not, and what it refuses and passes.
- [x] 4.5 Verification. These are unit tests, with the static configuration tests among
  them:
  - `make test-release-tooling` passes, with `test_load_build.py`, `test_load_stages.py`
    and `test_check_release_components.py`;
  - `make check-packaging` passes, `check-release-components` among its checks.

  End-to-end: no pipeline scenario runs the load, and none can be owed, since a load is
  an external mutation. Nothing here writes to a real store; the first real load is
  4a.8.

  Done: `make test-release-tooling`, `make check-packaging` (`check-release-components`
  among its checks), `change-workflow run pre-commit` (`make test` among its hooks, after
  a docstring's "no longer" was reworded for the history-wording check) and `make
  check-repository` pass. No scenario exercises the load, and nothing is owed by
  validation. The fresh-context check's findings were fixed, but for two declined: a
  named refusal for a record missing a key, and `_repo_digest`'s refusal before the
  pushes.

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
  - It binds to the record through `bound_record`: it takes all four destination
    parameters, as the stages do, and refuses a missing one, one not the record's
    (`INVENTORY_BUCKET` included), naming both values, or a tree not the record's.
  - `inventory_components` maps the record alone to the wheel's artifacts: each wheel by
    its file and pushed SHA-256; each image and development image by `pushed`'s manifest
    digest; the chart at its `Chart.yaml` version, the packed version less
    `Names.chart_version`'s dirty suffix, which the writer adds itself; the binary at the
    profile's one platform. An artifact not pushed is named with the stage to run, and
    one pushed as other bytes with both values; nothing is written.
  - `write_inventory(PROFILE, …)` is written once to a file under `.dist/`, the upload's
    source. `principal` is refused when empty.
  - On any failed copy it reads the object back with `gcloud storage cat`. gcloud's
    stderr is not captured: its progress and its own report reach stderr, and the refusal
    points at it rather than quoting it.
  - Its one stdout line is `OK: simple-compute-market inventory sha256:<hex>`. Its report
    is on stderr with gcloud's progress, and says whether this run stored the object or
    found the same bytes already there.
  - `release_bom.py` re-exports the wheel's writer and its artifact types.

  Tests: `test_inventory.py`, 23 unit tests. Most run `main` through the runner seam;
  the record's mapping is tested on `inventory_components`. Beyond the plan's cases they
  hold the copy as the only bucket write, an incomplete load writing nothing, a chart
  packed at a version its build does not name, and another bucket, another project and
  a dirty tree against a clean record refused. The double prints the copy's progress on
  stderr unless the caller captures it, so a script capturing gcloud's stderr fails the
  command case; that gcloud writes its progress there, 4a.8 shows. They fail at
  `8890c5a1c` as they are collected (`change-workflow run test-before --at`).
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

  Done. `make load`'s recipe is six `@$(MAKE)` lines, `load-build` to `inventory`; Make
  stops at the first that fails. In `RELEASE_CHECKS`, the sub-makes inherit
  `--no-print-directory` through `MAKEFLAGS`, so no step prints a directory line, alone
  or under a parent make.

  Outside the plan, small: `INVENTORY_BUCKET`'s default is now
  `$(if $(AR_PROJECT),$(AR_PROJECT)-inventories)`, since run bare the old default gave
  `-inventories`, which argparse took for an option, so a bare run failed with a usage
  error instead of naming what it needs (found by 4a.5's bare-run case).

  Tests in `test_load_stages.py`: the dry run of `make -n load` holding the six `load.py`
  steps in order with the destination; those command lines run in order through the
  runner seam, stdout exactly the `OK:` line and the inventory's identities the record's
  and `pushed`'s; and `make load` itself with `LOAD_COMMAND` replaced by a stand-in,
  alone and with `MAKELEVEL=1`, and stopped non-zero with nothing on stdout by a
  refusing `load-build`, `load-images` or `inventory`, guarded by a dry run showing each
  of the six recipes is the stand-in's (a new step changes the count the guard expects).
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
  - Removed: `load_candidate.py`, `test_load_candidate.py`, and all of
    `publish_artifacts.py` and `test_publish_artifacts.py`, since without the push
    subcommands only a `check` no remaining target ran and the removed scripts' helpers
    were left. From the root `Makefile`, the planned targets, `_require-ar-project`,
    `ARTIFACT_COMMAND`, `DOCKER_REGISTRY` and `HELM_REGISTRY`, and their `.PHONY`
    entries; `e2e-tests/Makefile`'s own `DOCKER_REGISTRY` stays.
  - `build-candidate` is renamed `build-declared`, the load's build target, a name no
    enumeration rule takes for a publish target (4.5's handoff). `load.BUILDS` names it,
    and the scripts and tests read it from there.
  - `test_image_publication_contract.py` follows `BUILDS`; its unsuffixed
    `build-candidate` and push-source cases are removed, since a load always builds under
    its suffix. `test_pack_chart.py`'s dry run covers `pack-chart` alone, and its case
    that no packing target runs a host `helm package` is removed, the exact command and
    the case that no root recipe names `helm package` holding it.
  - `test_check_release_components.py`'s synthetic Makefiles name `push-oci`,
    `push-helm` and `push-binary`. The search's `git grep` form finds nothing outside
    `openspec/changes/`.

  Left deliberately: an unsuffixed image build still tags each image
  `arkhai:<local>-<rev9>` beside its bare tag, in seven Makefiles, held to it by
  `test_image_publication_contract.py` and `test_change_build_and_helm_targets.py`; its
  only stated reader was the push targets. It is the unowned row "an unsuffixed image
  build's revision tag has no reader" in `openspec/changes/README.md`.
- [x] 4a.4 `check_release_components.py`'s enumeration rule names `load`, its stages and
  `inventory`, where it named the push targets and `load-candidate` (D14). Its tests in
  `test_check_release_components.py` follow.

  Done. `_PUBLISH_TARGET` names `load`, `load-build`, the four stages and `inventory` in
  place of `load-candidate`. The families `push-*`, `publish-*` and `clobber-*` stay as
  patterns judging any future target so named, as the docstring and
  `packaging-checks.md` say. `_UPLOADER` drops the removed scripts and gains `gcloud
  storage cp` and `gsutil`, since the inventory's write is a bucket copy. The tests
  follow, a recipe copying to a bucket among the publish targets; the `load` and
  `inventory` cases fail at `8890c5a1c` (`change-workflow run test-before --at`). `make
  check-release-components` passes over the tree.
- [x] 4a.5 `make inventory`'s exit contract (D11). It exits 0 with exactly one `OK:` line
  on stdout, or non-zero with every refusal on stderr. Run bare, it refuses and changes
  nothing. `test_release_check_commands.py` covers it for success, a refusal and a bare
  run.

  Done. The cases run the real `make inventory`, with real `make`, `git` and `python3`,
  in a scratch checkout holding this checkout's `Makefile`, the files it reads as it
  starts, `scripts/*.py`, the declaration and the wheel's source, committed, with a
  stand-in `gcloud` first on `PATH` whose bucket is a directory:
  - success: exit 0, one `OK:` line naming the stored object's digest, the object at its
    name;
  - another `INVENTORY_BUCKET`: non-zero, nothing on stdout, both values on stderr;
  - under a parent make (`MAKELEVEL=1`): one line;
  - bare: non-zero, nothing on stdout, `AR_PROJECT`, `AR_LOCATION` and
    `INVENTORY_BUCKET` named, no object, the record unchanged and `gcloud` never run.
  `_make` there strips an exported destination. A script `make inventory` comes to
  import from elsewhere must be added to `CHECKOUT`. All three fail at `8890c5a1c`, the
  section's base, with Make's "No rule to make target 'inventory'" (`change-workflow
  run test-before --at`).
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
  - `docs/release-handbook.md`: "The release", "Loading a release candidate"
    (rewritten), "The deployment's part" and "Running the lanes" carry the planned
    content; "Cutting a release" adds `make check-release-bom` as step 2;
    "Troubleshooting" names the stages' and the inventory's refusals. The headings, and
    so their anchors, are unchanged.
  - "The deployment's part" gains "Finding a build's artifacts": the deployer's
    derivation of the generic stores' versions, a wheel found by its parsed `file_name`
    and the bytes held to each SHA-256, linking "Layout 2". The plan placed it in
    `published-packages.md`; the fresh-context check read it as a deployer's procedure,
    which a rules file does not hold.
  - `ARCHITECTURE.md`, "Terms": the six planned rows, each citing `releasing.md`, and
    *Deployer*, citing the handbook's "The deployment's part", so the actor has one name;
    *Release candidate* and *Marketplace release* rewritten against them. The *Candidate
    store* row is removed, since a row defining a name nobody uses belongs in the
    sentence beneath the table, which now rules out "candidate store", and a bare
    "inventory", citing `releasing.md`. "Build, packaging, and initialization" states the
    load, a release by its branch, tag and bill of materials, and that release facts need
    no cloud state.
  - `published-packages.md`: the opening states a release by this repository's record;
    "What a release comprises" names the load and `build-declared` and drops `push-npm`.
    It, `package-versions.md`'s PyPI read, the handbook and the *Deployer* row name the
    actor the deployer throughout.
  - `packaging-checks.md`: the enumeration rule's publish targets. `TESTING.md`'s
    release-image mode names the deployer's comparison with the inventory's digests;
    `VALIDATION_RUNBOOK.md`'s load step links the handbook; `scripts/release_images.py`'s
    docstring names no push target.
  - Re-pointed: the four planned documents, `VALIDATION_RUNBOOK.md`'s pushes as one `make
    load`, and, outside the plan's list, `package-versions.md`'s `make dist-helm`
    sentence, which the removal's search found.

  Outside the plan, small: the change's own documents named the two removed scripts by
  their paths under `scripts/`, which `make check-doc-citations` and the workflow's
  citation check refused, so each mention is now the bare file name. That the checks
  disagree with `documentation.md`, "Citations resolve", is the unowned row "the
  documentation citation check reads an open change's own documents" in
  `openspec/changes/README.md`.

  Deferred: the release checks' exit contract in `published-packages.md`, "The release
  record", still lists four checks; closeout's task 5.9 promotes D11 there, with `make
  inventory`'s place in it.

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
  repository's citation checks, which refused a note of 4a.6's citing the removed
  scripts' paths; reworded, `make check-repository` then passed alone:
  - `make test` passed, `make test-release-tooling` among it with 1734 unit tests
    passed, `test_inventory.py` (23) and `test_load_stages.py` among them.
  - `make check-packaging` passed, `check-release-components` among its checks.
  - The dry run, with the session's destination unset, prints `load.py`'s `build`,
    `wheels`, `images`, `charts`, `cli` and `inventory` in order.
  - The default checks, and `scripts/openspec validate --strict`, passed.

  End-to-end, confirmed: no scenario exercises the load or the inventory, and no
  `Owed by validation:` line applies.

  Unresolved: three stand-in packing cases of `test_pack_chart.py` errored in one full
  run earlier in the session; they passed alone and in this run, and were not diagnosed.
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

  Done, under the owner's grant for this load alone (workflow log seq 147), its
  parameters from the session's environment, on the clean tree at `e78917dbf`, the
  section's commit, in one build. `make load` ran `load-build`, `load-wheels` and
  `load-images` (a committed build of `e78917dbf`; 67 wheels, 5 images and 2
  development images pushed) and stopped at `load-charts`, where `helm push` got a 401:
  Helm's stored registry login was refused, and the owner renewed it. With HEAD and the
  tree unchanged, the same build's remaining steps then ran alone, as a resumed load:
  `make load-charts`, `make load-cli` and `make inventory`, each passing.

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

  Round 3's triage fixes (review 87, validation 88):
  - 87 F1: D16's last paragraph records the build the packing image reports beside the
    package's SHA-256, as D1 says, no longer the image's digest. The 3b note on
    `published-packages.md`'s scope points to 73 O3.
  - 87 direction, on the load's 401: the release handbook's "Loading a release
    candidate" says `make load-charts` needs Helm's own registry login, and
    "Troubleshooting" has a line for `helm push` refused as unauthorized or denied,
    resumed by `make load-charts`, `make load-cli` and `make inventory`. On the owner's
    word, both name no vendor and no credential type, only a Helm login to the
    operator's registry.
  - Checks: documentation only, so no suite applied and no test was written.
    `change-workflow run pre-commit`: `[change-workflow] pre-commit at 64190d041…:
    passed, exit 0`, every check of `make check-repository` and the strict OpenSpec
    validation passing. A fresh-context check found the edits as decided, no vendor
    named and no remaining instruction to record the digest; its two wording nits were
    taken.

## 5. Closeout

The workflow's parts, in order, with this repository's own after "Campaign index
currency". Closeout changes documentation only. A part needing a code edit returns the
change to implementation. The closeout's task numbers are kept from the plan of
2026-12-19, and its parts are amended for the tool wheel.

- [x] 5.1 **Comment hygiene — confirm.**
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

  Done, 2026-12-20: `make check-comment-hygiene`, `change-workflow check change-names` and
  `change-workflow check task-references` each passed. The comments, docstrings, help
  text and READMEs the diff adds outside `openspec/` and `docs/` were read whole (about
  1,300 lines, Python comments and docstrings extracted by `tokenize` and `ast`): none
  narrates the change, names `load-candidate`'s retirement, or names a change, task,
  review or decision. Borderline and kept, as describing the current system:
  `release_bom.py`'s "the layout-1 reader kept here … frozen, since no layout-1 record is
  cut again" and "it serves only layout 1, so it stays here", and `tools/README.md`'s
  statement that the tools are to move to a repository of their own (D22's planned
  destination). No fix round is owed. The closeout review's triage (99 F1) corrected the
  last: the planned move is no current state, so the entry no longer states it, and the
  README's introduction says a standalone component can be lifted into a repository of
  its own as it stands.
- [x] 5.2 **Import placement — confirm.** Check the imports added in the wheel, and in the
  scripts and tests the sections created or edited. Check also `release_bom.py`'s
  `sys.path` entry for the wheel's source (D21), which is placed as the scripts' entry for
  their own directory is. One that should move returns the change to implementation.

  Done: no import the diff adds sits inside a function or class body (an AST scan of
  every added Python file). `release_bom.py`'s `sys.path.insert` for
  `tools/build-inventory/src` sits at module level beside the standard imports, and the
  imports after it carry `# noqa: E402` under a comment giving the reason, as the
  scripts' entry for their own directory is; `scripts/tests/conftest.py` adds the same
  path beside `scripts/`. The imports in `test_structure.py`'s subprocess strings are a
  child interpreter's. Nothing moves.
- [x] 5.3 **Documentation compliance.**
  - Re-check D1–D31 against `openspec/README.md`'s placement table.
  - Confirm that each document sections 1–4a wrote states the current system,
    declaratively.
  - Search `docs/`, `openspec/specs/`, `AGENTS.md`, `tools/` and each `README.md`, and
    resolve each match, for:
    - `load-candidate`, `build-candidate`, `AR_GENERIC` and the push targets;
    - "candidate store", and a release defined as what a deployment promoted;
    - layout 1 described in full rather than by its pointer to `marketplace-v0.5.0`;
    - a public-channel rule not scoped to the marketplace release components.

  Done:
  - D1–D31 against `openspec/README.md`'s placement table, as `dev` now has it: each
    contract went to a `spec.md` (`deployment-state`, `build-inventory`), each rule
    spanning systems to its file under `docs/guidance/repository/`, the description to
    `ARCHITECTURE.md` and the wheel's README, the procedures to the release handbook;
    D7, D15 and D30 have none. The design promotion record below names each.
  - The documents sections 1–4a wrote state the current system: a search of their added
    lines for change-relative wording found only behaviour ("no longer has its recorded
    identity", "replaced").
  - The searches: `load-candidate`, `build-candidate`, `AR_GENERIC` and the push targets
    remain only in `deployment-state`'s requirement the archive removes, in this change's
    own documents, and in the change index, where the unowned row on deployment targets
    acting bare named the removed push targets and now names the deploying targets
    alone. "Candidate store" remains only in `ARCHITECTURE.md`'s sentence ruling the name
    out. Layout 1 is described only by its pointer to `marketplace-v0.5.0`. Every
    public-channel statement is scoped to the marketplace release components, but for
    `deployment-state`'s "Continuous integration publishes nothing", unchanged by D31.
  - A release defined by promotion: `published-packages.md`'s opening and
    `ARCHITECTURE.md`'s *Marketplace release* row and "Build, packaging, and
    initialization" state a release by this repository's own record — its branch, tag and
    bill of materials — and name its validation and promotion by the deployer as steps
    before the cut, not as what defines it. Kept as written, for the closeout review to
    read.
- [x] 5.4 **Narrative compression.** Compress the completed notes of sections 1–4a to
  final behaviour, material evidence, deferred work, and destinations. The material
  evidence is the package SHA-256 and the build the packing image reported, and the
  first real load's `OK:` line; never the packing image's reference or digest (D1). Move any rationale not yet in `design.md` there first.

  Done: sections 1–4a's notes compressed to final behaviour, material evidence,
  deferrals and destinations, from 2,853 lines to 2,016; every task's planned text,
  `End-to-end:` and `Owed by validation` line kept verbatim, checked by script. Session
  handoffs already delivered were dropped. Moved to `design.md` first: the record's
  `development-images` map, the stages reading identities from the store and the two
  declined refusals (D4); `load-build` alone reading the wheelhouse digest (D10); the
  umbrella rendering no pod (D13); the root export's reach (D5); the stand-in registry's
  port and `HOME=/tmp`'s coverage (D16); `Chart.yaml` read by pattern (D18); the reader's
  refusal grouping, the duplicate bom-ref and `pack_arguments`' version (D19); the
  re-exports, `tools/README.md`'s rule and the release record's paragraph (D21); the
  structure test's property names (D23); the fixed package bytes, the unskipped
  external-process tests and the six-step stage test (D29); why the wheel's rounds came
  first (D30); the wheel-file-name grammar's provenance ("Layout 2"); D27's count of
  Makefiles corrected to 52. The material evidence kept: 3b.7's package SHA-256 packed
  twice and the build the image reported, and 4a.8's `OK:` line, read-back and digests;
  no packing image reference or digest is anywhere in the change.
- [x] 5.5 **Roadmap currency.** Expected disposition: `docs/development/ROADMAP.md` owes
  nothing. The Package and release readiness campaign is not a roadmap goal, and no
  market behaviour changes; the tool wheel serves adopters of the release convention. Record
  the disposition in the promotion record.

  Done: no roadmap goal is affected; `docs/development/ROADMAP.md` names no load, release
  candidate or bill of materials, and is unchanged. Recorded in the promotion record.
- [x] 5.6 **Campaign index currency.**
  - Set this change's row in `openspec/changes/README.md`.
  - Remove "Unowned: the candidate store is named for the binary", which R1 resolves
    (D14).
  - Correct the campaign's sentence that the bill of materials' format is defined with
    the deployment outside this repository: layout 2 is this repository's, defined by
    the tool wheel.
  - Run `make check-change-index`.

  Done: the row is `in closeout`, its notes naming the archive, validation 94 and the
  first real load; "Unowned: the candidate store is named for the binary" is removed;
  the campaign's sentence on the bill of materials now says its layouts are this
  repository's, layout 2 defined by the tool wheel; the campaign's graph lists this
  change, behind no change. Reconciled beside it: the unowned row on deployment targets
  acting bare drops the removed push targets. Added: "Unowned: three stand-in packing
  cases errored once, undiagnosed", from 4a.7's unresolved note. No other row's status or
  `Depends on` changed. `change-workflow check index` and `make check-change-index`
  pass.
- [x] 5.7 **Packaging.** Run `make check-packaging` and resolve every failure. Run `make
  check-architecture-change CHANGE=load-builds-as-inventories`. `make
  check-agent-skills` is owed only if a section touched `.agents/`, `.claude/` or
  `.codex/`.

  Done: `change-workflow run pre-archive load-builds-as-inventories` passed at
  `aed656609`: `make check-packaging`, every check passing, and `make
  check-architecture-change CHANGE=load-builds-as-inventories`, "owns no architecture
  row". No section touched `.agents/`, `.claude/` or `.codex/`, so `make
  check-agent-skills` is not owed; the skills check runs in `run pre-commit`'s defaults.
- [x] 5.8 **End-to-end pipeline.** Record, from the latest passing validation's record:
  - the pipeline run, with each lane's result, as regression evidence, since no scenario
    runs the load;
  - the `helm` kind's release of the bumped charts;
  - `tests.yml`'s job `test · test-build-inventory`, owed by section 3, and its job
    `test · test-deployment-packaging`, owed by section 3b;
  - the chart package's SHA-256, packed twice to the same bytes, and the build the
    packing image reported, from 3b.7, never the packing image's reference or digest;
  - 4a.8's first real load and its `OK:` line.

  Or record an explicit blocker naming its cause.

  Done, from validation 94 at `247530805`, the pre-closeout commit, which pre-closeout
  review 95 read. The merge of `dev` after it (`984363dfd`, `aed656609`) changed only
  inert paths, and the merge run judged the validation to stand for `HEAD`, so no waiver
  was needed; closeout changes no code, so it describes the closeout commit's code too:
  - pipeline: `e2e.yml` run 50667977118, success, its VM, bare-metal and API-credits
    lanes' logs gathered; regression evidence only, since no scenario runs the load;
  - `helm`: the bumped charts' release on a local cluster passed: build, render, deploy,
    every workload ready, the scenarios pod (14 passed), and the payments and mediation
    checks;
  - `tests.yml` run 50667981158: `test · test-build-inventory` passed (263 passed, mypy
    clean), owed by section 3, and `test · test-deployment-packaging` passed (1734
    passed, no skips, so the stand-in packing and `HELM_REQUIRED` cases ran), owed by
    section 3b;
  - local: `make test` and `make check-packaging` passed, the tree unchanged;
  - 3b.7: `arkhai-node-operator` 0.10.0 packed twice by the deployer's image to SHA-256
    `0795148fae011b1696dd0830abbb03aba2cadd11016e72f1cbdc3550a84d6bb5`, the image reporting
    `v4.3.3-pr32670`, `7dd2eb88…`, `clean`, `go1.27.5`;
  - 4a.8: the first real load into dev, `OK: simple-compute-market inventory
    sha256:33b82235622b88b6051c9a51403c7e603afad1e5f57769d4e99dfda958b06fcc`, its inventory
    read back by name and hashing to it.
- [x] 5.9 **Promotion.** Confirm that each destination below is written as sections 1–4a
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

  Done: every destination above was written by sections 1–4a, each confirmed in place.
  Written at closeout:
  - `published-packages.md`, "The release record": `make inventory` holds to the release
    checks' exit contract (4a.6's deferral);
  - `deployment-state`'s `architecture.md`, "Artifact and package boundary": the release
    checks and the load import the wheel's source, being no project (3a's deferral);
  - the capability index's `build-inventory` row.

  `make check-spec-index CHANGE=load-builds-as-inventories` passes. The link from
  `published-packages.md` to the exit-contract requirement waits for the archive, which
  creates its heading (2.11's deferral). The design promotion record below is
  complete.
- [x] 5.10 **Guidance placement.**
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

  Done: the guidance sections sections 1–4a wrote are repository instances, but for
  `helm-charts.md`'s pod-labels rule, which holds in any repository: it moved to a new
  section of `docs/guidance/engineering/helm.md`, "Every chart takes pod labels, its own
  and a global one", with an `orders` chart for its example, and `helm-charts.md`'s
  "Every chart takes pod labels" keeps this repository's instance — the source-revision
  label, the charts installed alone, the VM storefront's colliding selector key,
  `test_pod_labels.py` — citing it. The three candidates are in the promotion record. No
  placement needs a decision. `change-workflow check guidance` and `make check-guidance`
  pass.
- [x] 5.11 **Documentation citations.** Run `make check-doc-citations
  CHANGE=load-builds-as-inventories` and resolve every match. Then run `change-workflow
  openspec validate load-builds-as-inventories --strict`.

  Done: `make check-doc-citations CHANGE=load-builds-as-inventories` passed, every cited
  path resolving; the workflow's citation check is disabled here, and
  `scripts/check_citations.py` runs in `make check-repository`. `change-workflow openspec
  validate load-builds-as-inventories --strict`: valid. `change-workflow run pre-commit`
  before the archive passed every check but `make check-capability-index`, which refused
  the index's new `build-inventory/spec.md` link, the file the archive writes; it is run
  again after the archive (5.12).
- [x] 5.12 **Archival.** Last, run `change-workflow openspec archive
  load-builds-as-inventories -y`, merging the deltas:
  - `deployment-state`: five requirements added, five modified, and "A release candidate
    is stored under its revision" removed;
  - `build-inventory`: a new specification of six requirements.

  Then read both specifications against the shipped code, and fix any text in them that
  falls behind it.

  Done, 2026-12-20: the deltas were not synchronized by hand, so they merged:
  `change-workflow openspec archive load-builds-as-inventories -y` created `build-inventory`
  (six added) and updated `deployment-state` (five added, five modified, one removed), and
  moved the change to `openspec/changes/archive/2026-12-20-load-builds-as-inventories/`,
  re-pointing the index row. A script compared every requirement of both specifications
  with the deltas and with `deployment-state` before the archive: each added and modified
  requirement is there once, as its delta states it, the removed one is gone, and no
  other requirement changed. Read against the shipped code, then fixed in place:
  - `build-inventory`'s placeholder Purpose, which named this change, states the
    capability;
  - "A load stores a build and its inventory" adds what `scripts/load.py` refuses beyond
    it: `load-build` writing no record for a wheelhouse moved while it built, a stage's
    missing destination parameter, and `make inventory`'s binding to every destination
    parameter and to each artifact's recorded identity;
  - "The packing contract is the wheel's" adds `pack_arguments`' refusal of a relative
    path or one holding `:`, and of a version that is no uncommitted build's.

  `published-packages.md`, "The release record", now links "A release check is an offline
  command with one exit contract", whose heading the archive created (2.11's deferral).
  `change-workflow run pre-commit` then passed.

## Design promotion record

Each accepted decision and where it now lives. The specifications are named by
requirement: the archive writes `deployment-state`'s and the new `build-inventory`'s.

| Decision | Permanent location |
|---|---|
| D1, the packing by the declared build | `deployment-state`, "The chart is packed only by the declared packing build"; `build-inventory`, "The packing contract is the wheel's"; [`package-versions.md`, "The version check"](../../../../docs/guidance/repository/package-versions.md#the-version-check); [`published-packages.md`, "The bill of materials"](../../../../docs/guidance/repository/published-packages.md#the-bill-of-materials) (the digest is the deployer's); [the release handbook, "Loading a release candidate"](../../../../docs/release-handbook.md#loading-a-release-candidate); [the wheel's README, "The packing contract"](../../../../tools/build-inventory/README.md#the-packing-contract) |
| D2, the inventory's write | `deployment-state`, "A load stores a build and its inventory"; [the release handbook, "Loading a release candidate"](../../../../docs/release-handbook.md#loading-a-release-candidate) |
| D3 and D24, the record transform and no command applying it | `build-inventory`, "The wheel writes an inventory and derives a record"; [`published-packages.md`, "Layout 2"](../../../../docs/guidance/repository/published-packages.md#layout-2); [the release handbook, "The deployment's part"](../../../../docs/release-handbook.md#the-deployments-part); [the wheel's README, "Layout 2"](../../../../tools/build-inventory/README.md#layout-2) |
| D4, the stages, the build record and the retention by kind | `deployment-state`, "A load stores a build and its inventory"; [the release handbook, "Loading a release candidate"](../../../../docs/release-handbook.md#loading-a-release-candidate) |
| D5 and D27, the declared `SOURCE_DATE_EPOCH` in `.source-date-epoch` | `deployment-state`, "Wheels build with a pinned backend"; [`python-version.md`, "Build requirements"](../../../../docs/guidance/repository/python-version.md#build-requirements); [`packaging-checks.md`, "Checks"](../../../../docs/guidance/repository/packaging-checks.md#checks) |
| D6, the `file` kind | `build-inventory`, "Layout 2 is read under a repository's profile"; [the wheel's README, "The kinds"](../../../../tools/build-inventory/README.md#the-kinds); [`published-packages.md`, "Layout 2"](../../../../docs/guidance/repository/published-packages.md#layout-2) (no file declared) |
| D7, D15 and D30 | None: they set this change's scope, cadence and first real load |
| D8, `AR_PREFIX`'s default | `deployment-state`, "A load stores a build and its inventory"; [the release handbook, "Loading a release candidate"](../../../../docs/release-handbook.md#loading-a-release-candidate) |
| D9, what is uncommitted, and its names | `deployment-state`, "An uncommitted build is loadable and marked"; [`ARCHITECTURE.md`, "Terms"](../../../../docs/development/ARCHITECTURE.md#terms) (*Build*, *Release candidate*) |
| D10, the wheelhouse label's check | [`images.md`, "Images"](../../../../docs/guidance/repository/images.md#images) |
| D11, the checks over both layouts, `check-release-bom` and the exit contract | `deployment-state`, "A release check is an offline command with one exit contract", "A version changes when its contents change" and "A marketplace release is recorded by a tagged commit on its release branch"; [`published-packages.md`, "The release record"](../../../../docs/guidance/repository/published-packages.md#the-release-record); [`ARCHITECTURE.md`, "Build, packaging, and initialization"](../../../../docs/development/ARCHITECTURE.md#build-packaging-and-initialization) (release facts from this repository alone) |
| D12, the version check on every load | `deployment-state`, "A version changes when its contents change"; [`package-versions.md`, "The version check"](../../../../docs/guidance/repository/package-versions.md#the-version-check) |
| D13, `podLabels` and `global.podLabels` | `deployment-state`, "Every chart takes a pod-labels value"; [`helm.md`, "Every chart takes pod labels, its own and a global one"](../../../../docs/guidance/engineering/helm.md#every-chart-takes-pod-labels-its-own-and-a-global-one); [`helm-charts.md`, "Every chart takes pod labels"](../../../../docs/guidance/repository/helm-charts.md#every-chart-takes-pod-labels); [`chart-render-tests.md`, "Where they live and how they run"](../../../../docs/guidance/repository/chart-render-tests.md#where-they-live-and-how-they-run); the `pullPolicy` statement in [the release handbook, "The deployment's part"](../../../../docs/release-handbook.md#the-deployments-part) |
| D14, `load-candidate` and its store removed | `deployment-state`'s removed "A release candidate is stored under its revision"; [the release handbook, "Loading a release candidate"](../../../../docs/release-handbook.md#loading-a-release-candidate); [`packaging-checks.md`, "Checks"](../../../../docs/guidance/repository/packaging-checks.md#checks) (the enumeration rule); the change index's unowned row removed |
| D16 and D29, the tests needing the packing build, and the wheel's tests | [`chart-render-tests.md`, "The supported Helm"](../../../../docs/guidance/repository/chart-render-tests.md#the-supported-helm); [`static-configuration-tests.md`, "How they run"](../../../../docs/guidance/repository/static-configuration-tests.md#how-they-run); [`package-versions.md`, "The version check"](../../../../docs/guidance/repository/package-versions.md#the-version-check) (`.helm-version` beside `helm-build.json`); [`tools/README.md`, `build-inventory/`](../../../../tools/README.md#build-inventory) |
| D17, the bare tags | `deployment-state`, "An uncommitted build is loadable and marked"; [`ARCHITECTURE.md`, "Terms"](../../../../docs/development/ARCHITECTURE.md#terms) (*Bare tag*); [the release handbook, "Loading a release candidate"](../../../../docs/release-handbook.md#loading-a-release-candidate) |
| D18, D19, D23 and D26, the wheel, its interface, layout 2's definition and its versions | `build-inventory`'s six requirements; [the wheel's README](../../../../tools/build-inventory/README.md) ("Layout 2", "The profile", "Operations", "The writer's form", "Test vectors", "Versions"); this repository's profile in [`published-packages.md`, "Layout 2"](../../../../docs/guidance/repository/published-packages.md#layout-2) |
| D20 and D22, the component and its distribution | [`tools/README.md`, "Standalone infrastructure components"](../../../../tools/README.md#standalone-infrastructure-components) and its `build-inventory/` entry; [`package-layers.md`, "Kind"](../../../../docs/guidance/repository/package-layers.md#kind) (standalone components) |
| D21, the scripts import the wheel's source | `deployment-state`, "A release check is an offline command with one exit contract"; [`published-packages.md`, "The release record"](../../../../docs/guidance/repository/published-packages.md#the-release-record); `deployment-state`'s companion, ["Artifact and package boundary"](../../../specs/deployment-state/architecture.md#artifact-and-package-boundary) |
| D25, layout 1, the content digest and the dispatch kept here | [`published-packages.md`, "The bill of materials"](../../../../docs/guidance/repository/published-packages.md#the-bill-of-materials); [`package-versions.md`, "The version check"](../../../../docs/guidance/repository/package-versions.md#the-version-check) |
| D28, the dirty-name rule, full-string matching and every compared tag | `build-inventory`, "Layout 2 is read under a repository's profile"; `deployment-state`, "A version changes when its contents change" and "The release bill of materials holds content identities only"; [`published-packages.md`, "Layout 2"](../../../../docs/guidance/repository/published-packages.md#layout-2) |
| D31, the public-channel rule scoped to the release components | The opening of [`published-packages.md`](../../../../docs/guidance/repository/published-packages.md); [`ARCHITECTURE.md`, "Build, packaging, and initialization"](../../../../docs/development/ARCHITECTURE.md#build-packaging-and-initialization) |

- **Capability index.** [`openspec/specs/README.md`](../../../specs/README.md) gains the row
  Build inventory (`build-inventory`), with `—` for its architecture: the wheel's README
  is the component's description.
- **Roadmap currency.** No goal is affected: the Package and release readiness campaign
  is no roadmap goal, and no market behaviour changes. `docs/development/ROADMAP.md` is
  unchanged.
- **Campaign index currency.** This change's row in `openspec/changes/README.md`, the
  campaign's graph and its sentence on the bill of materials' layouts; "Unowned: the
  candidate store is named for the binary" removed; the unowned row on deployment
  targets acting bare reconciled; "Unowned: three stand-in packing cases errored once,
  undiagnosed" added.
- **Candidates for the engineering guidance, for a guidance review**, none written by
  this change:
  - D17's meaning of a bare tag — the image an environment's most recent image stage
    pushed, of any build, and no build's own name — for `releasing.md`;
  - D18's direction to share functionality rather than duplicate it where that helps,
    as a carefully worded suggestion rather than a rule;
  - D31's principle, a rule scoped by the category it governs rather than naming its
    exceptions, for `rules.md`.
