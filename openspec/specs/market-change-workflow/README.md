# How this repository runs the change workflow

The change workflow, the installed distribution `arkhai-change-workflow`, asks each
repository that adopts it to fill a set of roles. This document says how this
repository fills them, and why its own part of the workflow — validation's evidence
kinds, the isolation of each change's Helm validation, its workflow values, and its
checks — is shaped as it is. The [specification](spec.md) states this repository's
requirements, and its [index](index.md) organizes them by id.

## This repository is the workflow's first adopter

The workflow is meant to be adopted by other repositories, and what every adopting
repository will need is worked out here first. A general requirement in
`change-workflow` states the rule and where a repository's part plugs in —
validation's evidence kinds are the repository's (CW-zkhs); the push refuses the
repository's protected branches (CW-59c7) and runs its pre-push hook where it declares
one (CW-p7kq); each step runs on the models the repository prefers (CW-ebmo); the
clone's bootstrap is the repository's (CW-8npg) — and this capability states what this
repository adds. It is the shape every adopting repository's own capability will have:
the workflow's rules hold no repository's values, so a repository's values never need
to be read out of them. The engine holds none either: this repository's values are
fields of its committed workflow configuration, `.agents/workflow.toml` (MCW-5tgp), or
of each checkout's local one, and the branch a change lands on and the remote it is
pushed to are read from Git.

This repository adopts the workflow as any tool it installs: by its distribution,
`arkhai-change-workflow`, within the versions its committed configuration accepts
(`[workflow] version`), which every engine command reading the configuration checks,
naming the installed version and the range when they disagree (MCW-9k0c). One version
of the workflow is installed per machine. This repository holds no
copy of the workflow — engine, skills, outcome schema, guidance, specification, or
handbook — and cites it in prose, by requirement id and section, since an id and a
section mean the same in every version the range admits, where a link pinned to a
release would be rewritten at every range bump. The settings developers may vary — the
engineering-guidance pointer and each step's models — are each checkout's local
configuration, `.agents/workflow.local.toml`, which Git ignores and `change-workflow
install` writes from the committed template, `.agents/workflow.local.template.toml`
(MCW-iqh1).

The workflow is how this repository is changed, not part of how it is validated, so it
builds, tests, and releases on a machine without it (MCW-w7nb). CI installs no
workflow; no suite `make test` runs and no release target calls `change-workflow`. The
`Makefile` includes the workflow's fragment, at the path `change-workflow fragment`
prints, only where the command is on the path, printing nothing where it is not, or
where `WITHOUT_CHANGE_WORKFLOW` is set, as the scripts' tests set it: there
every build, suite, and release target works, and asking for one of the workflow's
gets make's own "no rule" error. The checks the workflow's steps run here — `make
check-repository`, the guidance check, the citation check scoped to a change, and
archive cleanup's `make record-capacity` — reach the installed command, as the steps
that run them do. `make help` lists each target's help, the workflow's among them only
where it is installed. None of the repository's own targets depends on the fragment's,
so none refuses while a round view is open: the validation and diff targets —
`validate-local`, `validate-ci`, `validate-helm`, `run-ci`, `run-e2e`, `review-diff`,
and `last-diff` — ask in their help not to be run then, since the view points the
branch at the round's base rather than its commit, and a run would describe the wrong
commit. `code-snapshot` needs no such caution: a snapshot is made from any worktree.
No interface of the workflow's tells a tool-free check that a view is open, its
round-view state being internal, so the guard is an instruction rather than a check
that a compatible release could silently pass.

## Validation's evidence kinds

Validation describes one commit and fixes nothing (CW-a7dw, CW-af15). What evidence
a commit of this repository needs follows from what it ships — Python packages built
into wheels, services deployed by Helm charts, and end-to-end scenarios across
several market lanes — so `.agents/workflow.toml` declares four evidence kinds
(MCW-r4tx): `pipeline`, the end-to-end pipeline, dispatched by `make run-e2e` and
collected by `make fetch-e2e-logs`; `ci`, owed, dispatched once per owed workflow by
`make run-ci` and judged by `make validate-ci`; `local`, `make validate-local`; and
`helm`, `make validate-helm`, declared after `local`, never beside it, since the two
share Docker and the CPU. The two dispatches start first, the pipeline being the
slowest. Each dispatch ends its output with the bare id of the workflow's newest run
before it, the marker its collect waits past. A preflight, `make check-uv-version`,
runs before every kind. No local suite stands in for the pipeline, and the pipeline
does not deploy the charts, so each kind reports what only it can show. A validation
for which the owner wants every Helm scenario, or another cluster, passes
`HELM_ALL_SCENARIOS` or `HELM_CONTEXT` through the environment, which the Helm kind's
targets read; they are values of the owner's machine, not of the configuration.

What an agent is told about each kind is its guide under `.agents/evidence/` —
[`local.md`](../../../.agents/evidence/local.md),
[`helm.md`](../../../.agents/evidence/helm.md),
[`pipeline.md`](../../../.agents/evidence/pipeline.md), and
[`ci.md`](../../../.agents/evidence/ci.md): how to read its evidence and tell its
failures apart, its section of the validation record, what its cleanup writes, and
what a plan names for it — where the scenarios are named, which CI workflows may be
owed, and the owed line's form. The guides restate none of the configuration.

`local` and `helm` describe the Git tree they ran on, and keep their evidence under
`.artifacts/evidence/<tree>/<kind>/`; `pipeline` and `ci` describe the commit, under
`.artifacts/evidence/<commit>/pipeline/` and `.artifacts/evidence/<commit>/ci-<workflow>/`,
since the run each collects is the one dispatched for that commit (MCW-zk52, MCW-7hr1)
and the CI kind's baseline is chosen by the commit's ancestry (MCW-2lzw), so neither
may stand for another commit sharing its tree. Each attempt is a directory named by
its UTC start time, `%Y%m%dT%H%M%S.%fZ`, so path order is time order, holding a
`summary.json` that names its kind, tree, commit, and attempt beside its logs; a rerun
sits beside the attempt it replaces. Each target takes its identity, `TREE=` or
`COMMIT=`, as the engine fills `{tree}` and `{commit}`, refuses one the checkout does
not hold, and without one describes what the checkout holds. The tree kinds check the
tree before and after every step rather than a clean worktree, so they run on a
worktree with changes, and a change to the tree mid-run fails the step. These are the
evidence a change's records name, which `make change-history` copies into the owner's
workspace and which move with a change into its clone.

The functional checks before a commit are the `local` kind's own run: the
configuration's `pre-commit-functional` is `make validate-local TREE={tree}`, which
clears the wheelhouse, checks packaging, and runs every suite on the worktree as it
stands, so the commit an implementation, triage, or merge makes already has its
`local` evidence, and validation finds it present. That attempt's `summary.json`
names as `commit` the `HEAD` it started on, the commit before; its tree is its
identity. This repository's scripts compute the tree as the engine does, from a copy
of the index keeping its time, since a script reaches the engine only through its
command, which prints no tree.

A pipeline fetch keeps an attempt whatever it found, so a fetch that found no run
leaves a failed attempt saying why, which the gathering treats as present; only a new
attempt of the kind, which dispatches a new run, replaces it.

Validation never relocks: `make lock` would silently repair the stale lock `make
check-packaging` exists to report, so relocking belongs to implementation, and a
stale lock sends the slice back.

The wheelhouse in `.dist` is shared by every branch built in the checkout, and
environments sync internal packages with an upgrade, so a higher version another
branch left behind is installed in place of the one the commit builds. Each kind
that builds therefore starts from `make dist-clean`; the `ci` kind builds nothing
(MCW-v3tf). End-to-end evidence comes from a pipeline run whose head is the commit,
never an earlier run (MCW-zk52).

The Helm kind builds the service images, runs the chart's render checks, a skipped
one failing (MCW-qeja), and runs the pipeline scenarios the default charts can serve,
reporting every other one as not run against Helm rather than as passed (MCW-8h0r).
It never starts from state another commit wrote, and never reaches another change's
deployment.

### The change's namespace

Each change's Helm kind deploys into a namespace of its own, `validate-<change>`, so
two changes' validations never uninstall each other's release (MCW-fnuh). A namespace
alone does not isolate images: every image the chart deploys is pulled
`IfNotPresent` from the one Docker daemon the development cluster reads, so the kind
builds every image under a tag fixed per change, the bare tag with `-<change>`
appended, and deploys those tags. A tag per change, never per commit: a rebuilt image
under a fixed tag rolls out by restarting pods, and two changes never write one tag,
so no build lock is needed. A namespace is per change, never per validated commit:
namespaces per commit would accumulate, and one per change is bounded by the active
changes.

The release is replaced by upgrading it from zero rather than uninstalling it
(MCW-a0hu): the kind scales the release's workloads to zero if a crashed run left any
up, deletes its volume claims and the out-of-band test volume, waits until they are
gone, creates the namespace's Secrets from development values, and upgrades the
release, which restores the replica counts, so every pod starts new on the images
just built against empty volumes. Uninstalling every time is needless work, and
cycling pods over kept volumes would start the new code on databases the previous
commit migrated. An upgrade the chart refuses falls back to uninstalling and
installing, said in the step's detail.

The scenarios run as a pod inside the namespace, from the change's own test image
and the release's in-cluster configuration, reaching services by name as the
pipeline's lanes do on their compose network (MCW-notv); no local port is involved,
since forwarding free ports per validation would need every scenario's addresses and
the registry's published address overridden. Afterwards the kind keeps every pod's
log, the namespace's events, the other namespaces' replica counts, and the rendered
requests and limits beside the previous validation's, then scales the namespace to
zero, keeping objects and volumes: leaving releases running would grow resident
memory with the active changes. Without a change named, the kind's target deploys into
`default` on bare tags, refusing a release volume an earlier install kept.

`make validate-parallel CLONES="<clone> <clone>"` checks that isolation on the
development cluster: it runs two clones' Helm validations at the same moment and reports
whether each kept to its own namespace, tags, and scenario pod, and left the other's
release, volumes, and pods untouched, under `.artifacts/parallel-validation/<time>/`.
It deploys two changes' releases, so it is a check of the tooling run by hand, not
part of any change's validation.

The Helm targets carry the namespace and the tags:

- **The namespace's name.** `validate-<change>`, cut to 63 characters with the first
  eight hex digits of the full name's SHA-256 appended when longer
  (`scripts/change_namespace.py`). Every `helm/Makefile` target that takes
  `NAMESPACE=` also takes `CHANGE=`, deriving the namespace the same way; giving both
  is refused. Release names do not change with the namespace, so the in-cluster
  Service names `helm/local-values.yaml` states resolve in every one, and the
  two-release topology fits in it.
- **The tags.** Every build target appends `IMAGE_SUFFIX`, empty by default: `make
  build-dev IMAGE_SUFFIX=-<change>` builds `arkhai:storefront-<change>` and its
  siblings, and the deploy names them through a values overlay naming every `arkhai`
  image `helm/values.yaml` sets (`change_namespace.py <change> --image-overlay
  <path>`); a render test holds the overlay to every image the chart renders, so an
  image added later cannot deploy under its bare tag. On a kind cluster, whose node
  keeps its own image store, the Helm kind loads the change's images into it after the
  build (`scripts/kind_load.py`), each under `docker.io/library/arkhai:<tag>`, the name
  a pod's `arkhai:<tag>` resolves to, since Podman would otherwise hand kind its
  `localhost/`-qualified name. Compose, the pipeline lanes, and
  an operator's own deployments keep bare tags; a lane run with `RELEASE_IMAGES=1`
  instead runs a release candidate's release images under its `-<rev9>` suffix
  ([`TESTING.md`, "Release-image mode"](../../../docs/development/TESTING.md#release-image-mode)).
  A suffixed build writes no commit tag; a bare build still writes
  `arkhai:<tag>-<rev9>`, the nine-character revision, beside its bare tag. A load
  builds under its own suffix, `-<rev9>[-dirty]`, and reads neither.
- **The upgrade.** The volumes deleted are the release's volume claims and the deal
  test's `arkhai-buyer-profiles`; `topology-secrets` creates the namespace's Secrets;
  `helm upgrade --install` runs with `local-values.yaml` and the change's image
  overlay, then each workload's replica count is restored and its rollout awaited.
  The chart's refusal that falls back to uninstalling is `field is immutable`.
- **Afterwards.** `make -C helm resume CHANGE=<change>` scales the namespace back to
  the replica counts the installed release states, rendering nothing from the
  checkout. `make -C helm forward CHANGE=<change>` forwards its services on the usual
  ports (8545, 8080, 8001, 8081) for running end-to-end targets by hand; the ports are
  the same for every namespace, so a port another checkout already forwards fails to
  bind, and `forward` names it and stops.
- **Teardown.** Archive cleanup records the capacity figure with `make
  record-capacity` ("Memory is shared, and checked by estimate" below), then runs
  `make -C helm teardown CHANGE=<change>`, which deletes the change's namespace in
  `HELM_CONTEXT` (`docker-desktop` by default), with every release, volume, and
  Secret in it, and removes each image the change's validation build tagged. It
  takes `CHANGE=` only, so it never deletes `default`.

### Memory is shared, and checked by estimate

The node's memory is the one resource the namespaces still share. A preflight
compares the releases that would then be running, times the memory one release was
last measured to need, with the node's allocatable memory, and fails a deployment
that would not fit as environmental (MCW-7bia). It is an estimate that reserves
nothing: two preflights can pass together. A reservation held from preflight to
scale-to-zero would bring back the cross-change coordination per-change namespaces
and tags removed, and recovery of a lease a crashed validation left, to prevent a
failure that costs one rerun.

A pod that then fails for memory is classified from the evidence the kind kept, as
any failure is, since a commit that raises a request, lowers a limit, or leaks fails
the same way (MCW-epkd): unscheduled or evicted while another change's release was
up is contention, environmental whatever the resources, with any resource change
named beside the remedy; killed at its own limit, with the limit in the rendered
resources and no node pressure, is the commit's; anything else is of unknown cause.

The figure, in `helm/validation-capacity.toml`, is written by the Helm kind's
cleanup before archive cleanup's session, from the current Helm attempt of the tree
the change's latest validation names, and only when that attempt measured memory, so
a cluster with no metrics source leaves it absent and the preflight warns that it
skipped its check; the repository installs no metrics source cluster-wide for an advisory
check. The cleanup also removes the change's namespace and images
(MCW-7ts3), and archive cleanup commits the figure alone, as the Helm guide says. The figure is advisory and expected to be overwritten often — no
branch's measurement is of the merged code, branches differ little, and it creeps
up as the code grows — so a merge conflict over it keeps the later measurement.

### Evidence only a push produces

The `ci` kind dispatches, on the change's branch, each workflow a complete section
owes as `Owed by validation (ci <workflow>):`, and judges the owed job and its observation from the run of the validated
commit (MCW-gvqb, MCW-7hr1). It dispatches only workflows on a fixed list in its
script, `scripts/ci_evidence.py`, which holds `tests.yml` (MCW-3i99): three workflows
that accept a dispatch publish, so a plan line naming one would publish from a
feature branch, and a list in the script binds interactive runs too, which the step
table does not. Only the owner extends the list.

`tests.yml` fails on `dev` in jobs unrelated to any change, so judging the run's
conclusion would fail every such validation, and judging the owed jobs alone would
let a job the commit broke pass unseen. Every other failing job is therefore
compared, failure by failure, with the same job in the latest completed run of the
workflow on `dev` whose commit the branch contains (MCW-2lzw): by each failing test's
ID and exception type, read from the line pytest already prints, or by the failing
step and its error lines where no test is printed. A job status cannot show a failure
inherited, since the branch can break another test in a job already failing; a test
ID alone cannot either, since a test failing on `dev` with a timeout can fail on the
branch another way; the exception type is compared mechanically, so a timeout whose
wording varies raises nothing. A failure the baseline shows too is reported as
already failing on `dev`; any other is diagnosed like any failure, and one with no
baseline to compare is of unknown cause (MCW-3yqn).

## Branches, models, and the clone's bootstrap

Only `main` and `dev` are protected (MCW-farr), so a commit known not to work harms
nothing while it stays on a change branch. A pushed change branch starts nothing by
itself: the pipeline runs on dispatch and nightly, and `tests.yml` on `dev`,
`staging`, and pull requests into them. The pre-push check the guarded push runs is
the same public-content scan this repository's Git hook runs, refusing recognizable
private content in the branch's name and in every outgoing commit, intermediate ones
included, without printing what it matched (MCW-q8vd): this repository is public, and
what a push publishes stays readable after a later commit removes it. Beside it runs
the hook's second check, the pinned gitleaks over the same commits, which refuses
private keys and provider credentials, likewise without printing them. Both are one
make target, `make pre-push REMOTE=<remote>`, which the configuration's `pre-push`
and the Git hook `scripts/hooks/pre-push` both run (MCW-k3vy), so the pair is
defined once.

Changes are branched from `dev` and land on it: an orchestrating session started
with `dev` checked out records `dev` as the change's landing branch, which the merge
before closeout brings in and reviews read the change against, which a prerequisite
change is proposed from, which the orchestrating session merges into a change's
branch on the owner's word, and whose latest completed CI run is the baseline the
`ci` kind compares failures with. Nothing here makes `dev` a default: a change whose
clone was made from another branch lands there.

The make fragment's targets complete in bash: source
`scripts/completions/make-change.bash` from `~/.bashrc`, after bash-completion, to
complete `CHANGE=` with the active changes — the archived ones after
`archive-cleanup`, and both after `merge` — and `KIND=` with the review kinds. The
script is this repository's, though it completes the fragment's targets.

Each checkout's local configuration names each step's models (`[models]`), as the
committed template writes them: Opus at high effort for the steps that judge, Sonnet
at medium for validation and archive cleanup, and Codex first for the review, falling
back to Claude. The committed configuration sends a review's refused draft back to
its reviewer once (`[review]`'s `format-retries`), the workflow's default, stated so
a reader of the file finds it.

A clone's bootstrap is `make init` (MCW-uqlq), the configuration's `post-clone`, run
in the clone as it is made. Its
failing is almost always the environment, which is why the workflow brings a failed
bootstrap to the owner rather than retrying it.

## This repository's checks

Some written rules of this repository were breached often enough that reviews kept
finding them, a written rule nothing checks being a finding waiting to be raised. A
check moves each from a review's finding to the change's own work, where the agent
that breaks it finds it before anyone reads the change.

### What each check enforces

Each check that enforces guidance, the rule it enforces and that rule's layer, and
where the check runs. The first six are the workflow's default checks, which its
engine runs; every other is this repository's script, even where its rule is the
workflow's or the engineering guidance's.

| Check | Rule it enforces | Rule's layer | Where it runs |
|---|---|---|---|
| Change index (`change-workflow check index`; `make check-change-index`) | each row's cells, link, status, and dependencies; one row per active change (`arkhai-change-workflow`'s guidance, "The change index" and "Campaign index currency") | workflow | the workflow's default checks, in every committing step's `run pre-commit` and in `make check-change` |
| Task list (`change-workflow check tasks`; `make check-tasks`) | every numbered task sits under its own section's heading (`arkhai-change-workflow`'s companion, "The command and its tiers") | workflow | the default checks; implementation's entry check |
| Agent skills (`change-workflow check skills`; `make check-agent-skills`) | each skill has one source for every harness, the workflow's installed in each harness's user skill directory (`change-workflow`'s CW-d8de) | workflow | the default checks; the packaging closeout part ([`openspec/README.md`, "Packaging"](../../README.md#packaging)) |
| Specification index (`change-workflow check spec-index`; `make check-spec-index`) | an indexed capability's `spec.md` and `index.md` agree on its ids, the change's deltas counted (`arkhai-change-workflow`'s guidance, "A capability organized by an index"; [`openspec/README.md`, "The index check"](../../README.md#the-index-check)) | workflow | the default checks; closeout's "Promotion" |
| Decision destinations (`change-workflow check decisions`; `make check-decision-destinations`) | each decision has a "Knowledge to promote" bullet (`arkhai-change-workflow`'s guidance, "Change documentation requirements") | workflow | the default checks |
| Strict OpenSpec validation (`change-workflow openspec validate <change> --strict`) | a change's delta requirements are well formed and carry scenarios (`arkhai-change-workflow`'s guidance, "Capability documentation pattern") | workflow | the default checks; closeout's "Documentation citations", last before the archive |
| Comment hygiene (`make check-comment-hygiene`) | no change id, section or task number, change document's name, or change directory's name in code (`arkhai-change-workflow`'s guidance, "Change references"), over the file types and exclusions [The closing checks](#the-closing-checks) names | workflow; its file types the repository's | `make check-repository`; closeout's "Comment hygiene" |
| Documentation citations (`make check-doc-citations`) | a cited path resolves and is no tombstone ([`documentation.md`, "Citations resolve"](../../../docs/guidance/engineering/documentation.md#citations-resolve)), over the directories and documents [The closing checks](#the-closing-checks) names, but the checkout's local workflow configuration, `.agents/workflow.local.toml`, which Git ignores and no branch holds, and, in an unarchived change's own documents, a path its proposal declares under `## New paths` | engineering; its directories the repository's | `make check-repository`, scoped to the change; closeout's "Documentation citations"; run unscoped, it needs no workflow |
| Citations (`make check-citations`) | every citation resolves — a cited path, a link and its anchor, a test's node id, a requirement id, a workflow guidance section — as the workflow's default citation check reads them, over every document but the archive, the changes' `reviews/`, and `docs/attachments/`, each attachment a record of the revision it names | workflow, run from this repository's copy of its check, `scripts/check_citations.py`, while `.agents/workflow.toml` turns the default off because its documents cannot be configured | `make check-repository`, scoped to what the change wrote or broke since the merge-base |
| History wording (`make check-history-wording`) | a comment or docstring the change adds describes no history ([`comments.md`, "Comments describe the current system"](../../../docs/guidance/engineering/comments.md#comments-describe-the-current-system)) | engineering | `make check-repository`, against the merge-base with the landing branch |
| Version bumps (`make check-version-bumps`) | a package's version moves at most one step from the landing branch's ([`versioning.md`, "One bump per unit of work"](../../../docs/guidance/engineering/versioning.md#one-bump-per-unit-of-work)) | engineering | `make check-repository`, against the merge-base |
| Local imports (`make check-local-imports`) | an import added inside a function gives its reason ([`dependencies-python.md`, "Imports go at module level"](../../../docs/guidance/engineering/dependencies-python.md#imports-go-at-module-level)) | engineering | `make check-repository`, against the merge-base; closeout's "Import placement" |
| Capability index (`make check-capability-index`) | every capability with a `spec.md` has a row in the capability index, and no row links nothing ([`openspec/README.md`, "Current capability documentation"](../../README.md#current-capability-documentation); the index's role, `arkhai-change-workflow`'s guidance, "The capability index and the roadmap") | repository | `make check-repository` |
| `dist`, the prerequisite of `make check-packaging` | none: it builds the wheelhouse the checks read | — | `make check-packaging` |
| `make check-uv-setup` | internal packages are derived from the lock, never listed ([`packaging.md`, "Nothing is maintained by hand"](../../../docs/guidance/engineering/packaging.md#nothing-is-maintained-by-hand); [`packaging-uv.md`, "Refreshing a same-version wheel"](../../../docs/guidance/engineering/packaging-uv.md#refreshing-a-same-version-wheel)), through `scripts/uv_project.py` ([`wheelhouse.md`](../../../docs/guidance/repository/wheelhouse.md#the-wheelhouse)) | engineering; the script the repository's | `make check-packaging`: the functional pre-commit hook, the pre-archive hook, and validation's local part |
| `make check-locks` | every lock is current and resolves internal packages from the wheelhouse ([`packaging-uv.md`, "Relock against fresh artifacts"](../../../docs/guidance/engineering/packaging-uv.md#relock-against-fresh-artifacts)), at the one lock revision ([`packaging-uv.md`, "Locks are written by a stated minimum uv"](../../../docs/guidance/engineering/packaging-uv.md#locks-are-written-by-a-stated-minimum-uv); [`locks.md`](../../../docs/guidance/repository/locks.md#locks)) | engineering; the revision and `.dist` the repository's | `make check-packaging`, wherever it runs |
| `make check-python-version` | every consumer reads the one runtime declaration ([`packaging.md`, "One declaration of the runtime version"](../../../docs/guidance/engineering/packaging.md#one-declaration-of-the-runtime-version)) | engineering | `make check-packaging`, wherever it runs |
| `make check-project-layout` | one import package, built with nothing remapped and installed editable ([`packaging-python.md`](../../../docs/guidance/engineering/packaging-python.md); [`packaging-hatchling.md`](../../../docs/guidance/engineering/packaging-hatchling.md); [`packaging-uv.md`, "Every project installs itself editable"](../../../docs/guidance/engineering/packaging-uv.md#every-project-installs-itself-editable) and "No source path to a sibling") | engineering | `make check-packaging`, wherever it runs |
| `make check-architecture` (its parts `layers`, `scope`, `dependencies`, `kinds`) | the package layer, scope, and kind rules ([`package-layers.md`](../../../docs/guidance/repository/package-layers.md)); its `dependencies` part also a package's declaring what it imports ([`dependencies.md`, "Declare what you import"](../../../docs/guidance/engineering/dependencies.md#declare-what-you-import)) | repository; its `dependencies` part engineering too | `make check-packaging`, wherever it runs; CI's `tests.yml`, on pushes and pull requests to `dev` and `staging` |
| `make check-architecture-change` | a change owns no architecture exception or override row when archived ([`package-layers.md`, "Where the current tree diverges"](../../../docs/guidance/repository/package-layers.md#where-the-current-tree-diverges)) | repository | the pre-archive hook; the packaging closeout part |
| `make check-uv-version` | the installed uv meets the minimum that writes the locks ([`packaging-uv.md`, "Locks are written by a stated minimum uv"](../../../docs/guidance/engineering/packaging-uv.md#locks-are-written-by-a-stated-minimum-uv)), the minimum itself in [`locks.md`](../../../docs/guidance/repository/locks.md#locks) | engineering; the minimum the repository's | `make lock`; validation's preflight |
| `make check-environment-reads` | a service reads its environment only for its resolver variables and the reads its package declares ([`service-configuration.md`, "Application settings stay out of the environment"](../../../docs/guidance/repository/service-configuration.md#application-settings-stay-out-of-the-environment)) | repository | `make check-packaging`; `tests.yml`'s `check · environment reads` job |
| Public content (`scripts/check_public_content.py`; `make check-public-content`, with the secret scan) | no recognizable private content in what is published ([`repository-content.md`, "In a public repository"](../../../docs/guidance/engineering/repository-content.md#in-a-public-repository), selected in [`AGENTS.md`, "Exceptions to shared guidance"](../../../AGENTS.md#exceptions-to-shared-guidance)), by the patterns of [Public repository content checks](#public-repository-content-checks) | engineering; the patterns the repository's | the Git pre-commit hook, over staged additions; `make pre-push`; CI's `public-content.yml` |
| Secret scan (`scripts/check_secrets.py`, gitleaks; `make check-secrets`) | no private key or provider credential ([`repository-content.md`, "No credentials"](../../../docs/guidance/engineering/repository-content.md#no-credentials)) | engineering | the Git pre-commit hook; `make pre-push`; CI's `public-content.yml` |
| `make pre-push` | the two rows above, over what a push would send | as the two rows above | the Git pre-push hook (`scripts/hooks/pre-push`) and the guarded push (`[hooks].pre-push`) |
| `make audit-secrets` | reports every gitleaks finding in the tracked tree and refuses nothing ([`repository-content.md`, "No credentials"](../../../docs/guidance/engineering/repository-content.md#no-credentials)) | engineering | by hand before a release ([the release handbook, "Cutting a release"](../../../docs/release-handbook.md#cutting-a-release)); listed so the table is complete |
| Guidance check (`make check-guidance`) | every guidance file's tags against the vocabularies, the installed workflow's among them, the exception tables, the link direction, and the anchors of guidance citations (`change-workflow`'s CW-g7lt, CW-d2rw, and CW-x4ex; [MCW-c4ek](spec.md#requirement-mcw-c4ek-a-changes-closing-checks-enforce-written-rules)) | workflow, enforced from this repository's script | `make check-repository`; closeout's "Guidance placement" |

### The closing checks

Every step that commits runs `change-workflow run pre-commit <change>`: the
workflow's default checks — the change index, the task list, the skills, each
indexed capability's `spec.md` against its `index.md` with the change's deltas
counted, each decision's destination, and the strict OpenSpec validation through
`scripts/openspec`, which runs the pinned
validator through `bunx`, else `npx --yes` — then this repository's `pre-commit`,
`make check-repository` (`scripts/check_change.py`), and, before a commit changing a
path outside the inert paths `.agents/workflow.toml` declares (`openspec/`, `docs/`,
every `README.md`, and `AGENTS.md`), the relock and then the wheelhouse cleared, the packaging
check, and every suite first (MCW-r4tx). The owner's complete closing
check stays `make check-change CHANGE=<change> [CHANGE_BASE=<branch>]`, which runs
the same `run pre-commit`, unrestricted as any interactive session's hooks are, so
no check runs twice and the familiar target is never partial.

`make check-repository CHANGE=<change> CHANGE_BASE=<branch>`
(`scripts/check_change.py`) prints only failures and one pass line. It runs comment
hygiene, the change's documentation citations, and the workflow's citation check as
`scripts/check_citations.py` keeps it (`make check-citations`), and holds five of the rules
beside them (MCW-c4ek); the sixth, each `### D<n>` decision under `design.md`'s
`## Decisions` having a bullet starting `D<n>` in `proposal.md`'s "Knowledge to
promote", `D<n>: no permanent destination — <reason>` where it has nothing to
promote, is the workflow's default check run before it (`make
check-decision-destinations` runs it alone):

- no comment or docstring line the change's diff adds in a `.py`, `.toml`, `.yml`,
  or `.yaml` file says "previously", "formerly", "used to", "no longer", "moved
  from", "was renamed", or "originally" (`make check-history-wording`);
- each `pyproject.toml` version the diff changes is at most one SemVer step from its
  version at the merge-base, which admits a larger bump replacing a smaller one
  (`make check-version-bumps`);
- each import the diff adds inside a function has a comment giving its reason
  (`make check-local-imports`);
- every capability with a `spec.md` has a row in `openspec/specs/README.md`, and
  every row links one (`make check-capability-index`);
- the guidance is layered as `arkhai-change-workflow`'s guidance, "The layers of
  guidance", says (`make check-guidance`, `scripts/check_guidance.py`): every guidance file
  carries one layer tag and other tags its layer's vocabulary or a lower one's
  defines, every vocabulary row is carried, every vocabulary and exception table is
  well formed and every exception row cites a guidance file and names `selects` or
  `overrides`, no guidance file links to one of a higher layer, the workflow's
  guidance links to no engineering guidance, naming the section it relies on
  instead, and every citation of
  a guidance file in any tracked Markdown file outside the archived changes and
  `docs/prompts/` names an anchor the file has.

The guidance check reads the whole tree, not the change's diff. Its guidance set is
every Markdown file under `docs/guidance/`; every Markdown file in a capability's
directory under `openspec/specs/` but its `spec.md`, its companion, and its
`index.md`, found by place so an untagged guide fails rather than escaping; every
other Markdown file outside `openspec/changes/` that carries `tags`; and the
documents `AGENTS.md`'s layer table names. The workflow's layer is the installed
workflow's guidance, outside the tree: the check reads its vocabulary, and the tags
its files carry, from the directory `change-workflow config --json` names as
`workflow.guidance`, and fails without the command, saying the workflow is needed; it
runs in the workflow's `pre-commit`. A directory carries no meaning to it: a file's
layer is its tag. `scripts/check_guidance.py --list [--tag <tag>]` prints the
guidance set with each file's tags, and `--list-exceptions` every exception row, for
whatever reads the set.

Three of them read the change's diff from its merge-base with the branch it lands
on — the clone's recorded branch, `find --json`'s `base`, unless `CHANGE_BASE` names
another, refusing, naming how to give it, with neither, as for a change worked in the
owner's workspace with no clone — since against the wrong branch a prerequisite's
commits read as the change's own. None keeps an exception marker: a false positive
is reworded, or the rule amended. Whether an import's reason is sound, and whether a
test sits at the level that can prove its behaviour, stay with review, which a
pattern cannot judge.

Comment hygiene, `make check-comment-hygiene`, holds the workflow's rule that code
names no change (`arkhai-change-workflow`'s guidance, "Change references") outside
`openspec/`: it fails on a change id, a section or task number, or a change
document's name in a `.py`, `.yml`, or `.yaml` file, and on a change directory's name
in those and `.toml` files outside `docs/`, which holds the roadmap, and `.claude/`.
It exempts nothing but the folders of generated code `openapi-build.toml` names, which Git
ignores. A comment's stable heading is in `openspec/specs` or
`ARCHITECTURE.md`, as in:

```python
# Fulfillment may depend on site and resource-pool authorities; those lower
# layers must not import fulfillment, including under TYPE_CHECKING.
# See openspec/specs/fulfillment/spec.md#dependency-boundary.
```

The citation check, `make check-doc-citations`, checks every `openspec/`, `docs/`,
`tools/`, `scripts/`, `e2e-tests/`, and `.agents/` path cited in the Markdown under
`openspec/specs/` and `docs/`, the change index, and every unarchived change's
documents but its `reviews/`. It treats a citation whose target does
not resolve as a blocking defect, and additionally rejects a citation pointing at a
*tombstone*: a tombstoned file still exists on disk while its content is gone, so a
plain existence test could never fail on a rename-to-tombstone — the likeliest
broken citation in a renaming change. Closeout runs it scoped to the change, and a
citation of a `spec.md` the change's delta creates resolves there, the paths a delta
creates being those the installed workflow's `check spec-index --json` reports. In an
unarchived change's own documents, scoped or not, a path at or beneath one its own
proposal declares under `## New paths` resolves before it exists, read as
`make check-citations` reads that list; a permanent document, another change's
documents and an archived change are held to what exists. The proposal is what the
pinned OpenSpec command, `scripts/openspec`, lists for the change's `proposal`
artifact in `status --change <change> --json`, which the check runs only for a
citation in a change's documents that resolves no other way, so such a run needs
OpenSpec's runner, Bun or Node.js, and ends with the command's reason where it cannot
run. Run unscoped, it shows the repository-wide picture and needs no workflow.

### One lock revision

Every committed `uv.lock` carries the lock revision the repository's minimum uv
writes, and `make check-packaging` fails on one that carries another (MCW-l5rv).
Agents running different uv releases rewrote each other's locks back and forth, and
nothing caught it: the minimum admitted both releases, an environment refresh checked
no version, and the lock check asked only whether a lock satisfied its project. The
minimum is therefore the first release that writes the repository's revision, and the
repository's relock and environment refresh commands refuse an older uv before
running it; a plain `uv run` that relocks a changed project is not guarded, and the
revision check fails on what it writes before it lands. The repository does not make
every `uv run` pass `--locked`: that would touch most Makefiles and need a check of its
own, and leave a hand-typed `uv run` unguarded all the same. The check is a minimum, not an exact
pin, so a newer uv still runs; the revision check stops its rewrite landing unseen.
The minimum, and how to bring a lock to the running uv's revision, are in
[`locks.md`](../../../docs/guidance/repository/locks.md#locks).

### Public repository content checks

This repository selects the public case of the engineering guidance on what enters a
repository ([`AGENTS.md`, "Exceptions to shared guidance"](../../../AGENTS.md#exceptions-to-shared-guidance)),
and two checks read content about to be published: `scripts/check_public_content.py`,
the repository's own rules below, and `scripts/check_secrets.py`, which runs the
gitleaks secret scanner for private keys and provider credentials. They run
together. `make check-public-content` runs both over the staged index, and `make
check-secrets` the second alone. The guarded branch push checks every outgoing
commit, including intermediate additions and commit messages. The Public content
CI workflow checks commits against the event base, using `origin/dev` for a
new branch without a previous tip. This retains inspection of every commit outside
the product branch, including intermediate changes, without treating existing
product history as newly published work. It runs after publication and therefore
provides detection rather than preventing the first upload.

The scanner rejects literal personal home paths and private assistant
planning/session paths. `example-user` is the synthetic fixture username;
`appuser` and `ubuntu` are documented runtime-image accounts, and `you` is an
example placeholder. These names do not authorize publishing actual operator
paths. Machine-specific names, addresses and other operational identifiers require
a private local literal denylist; arbitrary identifiers, and secrets in no format
the secret scan recognizes, are not automatically recognizable. A binary file added
or changed is refused, because this text scanner cannot inspect it, unless
`scripts/reviewed-binaries.toml` lists its path, the SHA-256 of its content and why it
is there. Each commit is held to the list it holds itself, so a binary is committed
with its entry or after it, and any other file, or other bytes at a listed path, is
refused. An entry is made only on the owner's word, since it stands for the review the
scan cannot make. Deleting a binary passes. Review remains required.
Diagnostics report location and rule without echoing matched content.

Enable the repository-owned hooks in each checkout with
`git config --local core.hooksPath scripts/hooks` after inspecting any existing
hooks configuration; preserve or chain existing hooks instead of overwriting them.
The pre-commit hook checks staged additions. The pre-push hook checks the actual
refs being sent, including ref names and annotated tag content. Each hook runs both
checks and refuses when either does. Hooks and the guarded push require Python 3.11
or newer and the pinned gitleaks; hooks may be bypassed by direct
Git options; they are local safeguards, not server enforcement. Use the guarded
`make push-branch` path for agent pushes.

Configure deployment-specific literals with
`git config --local scm.publicContentDenyFile /absolute/path/to/private-denylist.txt`.
Keep that file outside the repository, one literal per line; blank lines and
lines starting with `#` are ignored. Matching is case-insensitive. Never commit
the denylist or use real identifiers in guard tests. A configured file that cannot
be read fails the check. A CI runner without that private file runs the generic
rules only. Fetch the target remote before checking outgoing commits. Use
`python3 scripts/check_public_content.py --base <commit>` to inspect a known
committed range; this is not a complete historical secret audit.

Private keys and provider credentials are recognized by
[gitleaks](https://github.com/gitleaks/gitleaks) at the release
`scripts/gitleaks-pins.toml` pins; `make install-gitleaks` installs it, refusing an
archive whose sha256 is not the pinned one, and a check that finds no gitleaks, or
another release, refuses and names that command. The gate, `.gitleaks.toml`, runs
wherever `check_public_content.py` runs and reports locations, never content.
`make audit-secrets` runs the gate's rules and the three default rules it turns off
over the tracked tree, gates nothing, and is run before a release ships. The gate's
rules, the audit, and what both leave to review are "Secret scanning", below.

### Secret scanning

The public-content checks — the hooks, the guarded push, and the Public content
workflow ([Public repository content checks](#public-repository-content-checks))
— refuse private keys and provider credentials (MCW-s8gk) through gitleaks rather than rules
of the repository's own: a maintained scanner knows far more credential formats
than the repository could keep current. Every check runs one release, pinned with
each platform's sha256 in `scripts/gitleaks-pins.toml`, so a finding means the same
on every machine and in CI. Findings are redacted to rule, file, line and commit.
`gitleaks:allow` comments are ignored, since the repository keeps no exception
markers. Commit ranges are read with merges compared with each parent
(`--diff-merges=separate`): gitleaks reads commits through `git log -p`, which
otherwise prints no patch for a merge, so a key written only in a merge resolution
would go unseen.

The gate, `.gitleaks.toml`, is gitleaks' default rules but four. Gitleaks'
`private-key` rule accepts any 64 or more characters between a `BEGIN … PRIVATE
KEY-----` header and the next `KEY-----`, so a short test fixture's own END marker
comes too soon to end a match, which runs on into the next block and reads two
fixtures in one file as one key. The repository replaces it with
`private-key-block`, which keeps the 64-character minimum body but admits no run of
five dashes in it, so a match ends at its own block's END marker: a real key's body,
wrapped at any length or written as one string of `\n` escapes, is refused, and a
fixture whose body is a word passes however many share a file. The three other
rules turned off — `generic-api-key`, `jwt`, `curl-auth-header` — match the
repository's own fixtures and code as readily as secrets; `.gitleaks.toml` gives
the reason for each beside the list. The provider-specific rules stay, because
they match fixed formats that almost never misfire. A later fixture that trips one
is another entry in the gate's list, never a marker beside the fixture.

`scripts/tests/test_check_secrets.py` scans the whole tracked tree under the gate
and asserts it finds nothing, under any rule. A gitleaks release whose new rule the
tree trips therefore fails that test when the pin moves, rather than at someone's
commit, and a release is changed only with it passing.

The audit, `make audit-secrets`, runs the configuration the gate extends (MCW-u2dt),
`scripts/gitleaks-audit.toml`: every default rule but `private-key`, and the
repository's key rule. It scans `HEAD`'s tracked tree, read as one parentless
commit of `HEAD^{tree}` in a temporary clone, so nothing untracked or ignored is
read. It refuses nothing and keeps no baseline: most of what it lists is the
development fixtures the gate passes, and a baseline would have to be kept in step
with them. It is run by hand before an official build ships
([the release handbook, "Cutting a release"](../../../docs/release-handbook.md#cutting-a-release)).

The gate cannot see two things, and review remains the safeguard for both. A key
body edited beneath an unchanged header is invisible to a scanner reading the
change's patch, which holds no header. A random credential in no provider's format
— a generated password, say — has the character class of the identifiers
`generic-api-key` matched, so the gate does not look for it; the audit reports that
class across the whole tree, except a credential holding one of the rule's stop
words — common words such as `menu` or `boot` — since `generic-api-key` passes any
value holding one.

## Every resource is per change, shared, or checked

The branch, checkout, records, sessions, wheelhouse, environments, evidence,
port-forward state, and chart packages are the clone's; image tags, the namespace,
its releases, volumes, and Secrets are the change's ([The change's
namespace](#the-changes-namespace)). The Docker build cache and the uv and bun caches
are shared, each tool locking its own. Validation forwards no port; a manual forward
serves one namespace at a time. Node memory is shared and checked by the capacity
preflight. CPU and CI runners are shared, so slower, never wrong. The Git remote,
`gh`, and the Claude and Codex accounts are shared, and a usage limit stops every
change's runs at once. No step runs the local compose lanes.

## How this repository provides the workflow's roles

Each role is the workflow's, as `arkhai-change-workflow`'s companion, "What an
adopting repository provides", states it, and as `change-workflow config --json`
lists it in `roles`; the provision is what fills it here: a field of this
repository's committed workflow configuration, `.agents/workflow.toml`, of each
checkout's local configuration, or what neither holds. This repository keeps no test
of the statement (MCW-5tgp): review holds it complete when a change edits `[workflow]
version`, `.agents/workflow.toml`, this statement, or a make target it names, and a
provision broken between those shows when the step running it fails. It keeps no test
of its configuration of the workflow either: the engine checks both configuration
files whenever it reads them. The workflow's
own test holds its companion's roles to `roles`, which keeps the workflow consistent
with itself but reads no adopter's statement, and that its skills name no adopting
repository's targets or paths is the workflow's to verify (CW-n8tr). This repository
declares no step hook, `before-<step>` or `after-<step>`: the engine's own gathering
before validation and cleanup before archive cleanup are all it needs around a step.

| Role | Provided by |
|---|---|
| Local validation of a commit: the repository's own checks and suites against the commit, built from it | the configuration's validation preflight, then its `local` evidence kind, which `pre-commit-functional` also runs, and its guide `.agents/evidence/local.md`; `scripts/validate_slice.py`, which runs the local and Helm kinds against the tree, clearing the wheelhouse first, and writes their evidence under `.artifacts/evidence/`; the family `make validate-*` the steps that fix code run |
| Validation in a deployed environment: the change's services built and run as the repository deploys them | the configuration's `helm` kind, after `local`, and its guide `.agents/evidence/helm.md`; `make validate-parallel*`, and the chart's render checks `make -C helm test-render`, in the change's own namespace, within the capacity `helm/validation-capacity.toml` records |
| The end-to-end pipeline: a run whose head is the commit, its logs fetched | the configuration's `pipeline` kind, dispatching the run and collecting its logs into `.artifacts/evidence/`, and its guide `.agents/evidence/pipeline.md`; the scenarios under `e2e-tests/`; `make run-e2e*`, which the steps that fix code leave to validation's gathering |
| CI evidence only a push produces: the workflows validation may dispatch, from a fixed list | the configuration's owed `ci` kind, dispatching only the workflows `scripts/ci_evidence.py` lists, and its guide `.agents/evidence/ci.md` |
| Removing a change's validation resources, and recording what they used, at archive cleanup | the `helm` kind's `cleanup`, recording the capacity measured into `helm/validation-capacity.toml`, then removing the change's namespace and images |
| The repository's tests and environments: the suites, locks, builds, and environment refreshes a change's work runs | the configuration's `after-functional-change`, `make lock`, and `pre-commit-functional`, `make validate-local`, which clears the wheelhouse, checks packaging, and runs every suite; and its `[sandbox]`, whose `writable.common` gives every step, the review included, the tool state those write outside the checkout: uv's `~/.local/share/uv`, the cluster client's `~/.kube/cache`, the cloud CLI's `~/.config/gcloud`, Docker's `~/.docker`, and npm's `~/.npm`, the cache of the OpenSpec command `scripts/openspec` runs through `npx`. The steps that fix code write the whole checkout, where they run `make test`, the scripts' suite as `make test-release-tooling` (`make test-release-tooling TESTS=*`, one failing test run alone), a project's tests as `make -C <package> test` or `uv run --directory <package> pytest`, `make lock`, `make dist`, `make init`, `make reinit`, and a project's own `make -C <package> typecheck` and `make -C <package> first-use`; `uv lock --directory <package>`, a new project's first lock; a section's local bring-up, `make -C <package> migrate`, `docker run --rm`, and `docker compose -p` under a project name of the session's own; `make build-*`, the images a lane runs, `make -C e2e-tests e2e-*-down`, a lane's teardown, and `make -C e2e-tests e2e-*-logs`, its containers' logs; `make helm-values-schema`; internal dependencies from wheels and locks through `scripts/uv_project.py` |
| The packaging check before closeout | the configuration's `pre-commit-functional` and `pre-archive`: `make check-packaging`, which runs `make check-architecture` over `docs/development/ARCHITECTURE.toml`, and `make check-architecture-change` |
| The closing checks a step ends with | the configuration's `pre-commit`, `make check-repository` (`scripts/check_change.py`), after the workflow's default checks, whose strict OpenSpec validation of the change runs the pinned validator through `scripts/openspec`; `make check-change`, the owner's complete closing check, which runs `change-workflow run pre-commit`, a target only where the workflow is installed; the checks they run, each through its own target, `make check-*`, or `scripts/check_*`: `make check-comment-hygiene`, `make check-doc-citations` (`make check-doc-citations*`), `make check-spec-index` and `make check-decision-destinations`, each calling the workflow's default check alone where the workflow is installed; and `scripts/openspec`, the pinned OpenSpec CLI, run directly as `scripts/openspec validate`, and by `make check-doc-citations` as `scripts/openspec status --change <change> --json` |
| The change index at a known path | `openspec/changes/README.md`, checked in a prerequisite's proposal checkout beside this one by `make -C ../<prerequisite>-proposal check-change-index` (`make -C ../*-proposal check-change-index`) |
| The guidance documents every step reads | the engineering guidance under `docs/guidance/engineering/`, which each checkout's local configuration points at as its template `.agents/workflow.local.template.toml` writes it; the workflow's, which the installed distribution serves; then `AGENTS.md`, this repository's rules under `docs/guidance/repository/`, every Markdown file beneath it, `docs/development/ARCHITECTURE.md`, `docs/development/TESTING.md`, `docs/development/DEPLOYMENT_AND_CONFIG.md`, `openspec/README.md`, its closeout parts `openspec/README.md#this-repositorys-closeout-parts`; the roadmap `docs/development/ROADMAP.md`, which design loads too; and `openspec/config.yaml`. The workflow's handbook, which the installed distribution carries, is no guidance and no step reads it |
| Where specifications and documentation live | `openspec/` (`openspec/**`): the capabilities under `openspec/specs/`, indexed by `openspec/specs/README.md`, each `openspec/specs/<capability>/spec.md`; and `docs/` (`docs/**`), its development documents under `docs/development/` and its guidance under `docs/guidance/`, the engineering guidance under `docs/guidance/engineering/`, and this repository's rules spanning its systems under `docs/guidance/repository/` |
| Protected branches the guarded push refuses | `main` and `dev`, the configuration's `repository.protected-branches` |
| A pre-push check the guarded push runs over what it would send, where the repository provides one | the configuration's `pre-push`, `make pre-push`, which runs `scripts/check_public_content.py --pre-push`, the public-content scan of the branch's name and every outgoing commit (MCW-q8vd), its local denylist named by Git's `scm.publicContentDenyFile`; then `scripts/check_secrets.py --pre-push`, the pinned gitleaks over the same commits; the same target `scripts/hooks/pre-push` runs. A step runs the gate over its staged additions with `make check-secrets`, and the audit of every rule with `make audit-secrets` |
| The remote a change's branch is pushed to, its upstream's, from which the pipeline runs | `origin`, this repository on GitHub, which every branch of the workspace tracks, so a change's clone gives its branch an upstream there |
| The branch a change lands on, merged before closeout and reviewed against | the clone's `--from`, or else the branch the workspace had checked out when the change's clone was made, `dev` for most changes, which the clone records |
| The clone's bootstrap: one command that readies a fresh clone | the configuration's `post-clone`, `make init` |
| The make fragment's targets, included by the repository's `Makefile` | `Makefile` includes the installed fragment, at the path `change-workflow fragment` prints, only where `change-workflow` is on the path, giving `make design`, `make plan`, `make implement`, `make review`, `make triage`, `make validate`, `make merge`, `make closeout`, `make archive-cleanup`, `make orchestrate`, `make change-next`, `make change-clone`, `make change-clone-remove`, `make round-view`, `make round-done` (`make round-done*`), `make round-view-closed`, `make change-watch`, `make change-cost`, `make change-history`, `make check-change-index`, `make check-tasks` (`make check-tasks*`), `make check-agent-skills`, `make check-change-workflow-config`, `make check-review` (`make check-review*`), `make check-push-ready`, `make push-branch`, and `make change-graph`, none of which this repository's own targets depends on; run in a change's clone as `make -C <clone> implement`, `make -C <clone> push-branch`, and `make -C <clone> change-history` |

### The engine's own assumptions

How this repository meets what the engine itself holds; whether the table names
everything the engine holds is kept by review. No path of the engine's is left in the
tree: its documents, outcome schema and graph diagram among them, are the installed
distribution's, which `config --json` names by role.

| Assumption | Here |
|---|---|
| The change index's path | `openspec/changes/README.md` |
| Its command, `change-workflow`, on the path | installed from the release's wheel with `uv tool install`, then `change-workflow install`, as the workflow's handbook sets it up; every make target of the fragment and every step runs it, and this repository's own scripts reach it through `scripts/workflow_command.py`, which names it once |
| The repository's committed and local workflow configuration, each at a fixed path, checked whenever it is read | `.agents/workflow.toml`, and each checkout's `.agents/workflow.local.toml`, which Git ignores, written from `.agents/workflow.local.template.toml`; no step's sandbox lets it write either: read-only under the root, or, inside a writable checkout, mounted read-only, as `.git/config` is |
| The workflow's own documents, the outcome schema and the graph diagram among them, beside the engine | the installed distribution's; none in the tree |
| The workflow's skills in each harness's user skill directory, and a repository's own skills' one source, linked into each harness's directory | the workflow's skills, written into Claude Code's and Codex's user skill directories by `change-workflow install`; the skills this repository commits, OpenSpec's, one source under `.agents/skills`, linked from `.claude/` and `.codex/` |
| The harness's local settings and the local configuration, which a clone links to the workspace's | `.claude/settings.local.json` and `.agents/workflow.local.toml`, which the sandbox protects where each link leads: the workspace's file, outside the clone's scope and so read-only in it. A link itself, in the clone's writable checkout, is no mount: a step that removes it or renames a file over it leaves a file there the sandbox does not protect |
| The changes' directory, its archive, and each change's records under `reviews/` | `openspec/changes/`, each change at `openspec/changes/<change>/`, archived under `openspec/changes/archive/` as `openspec/changes/archive/<date>-<change>/`, beside the guidance reviews' untracked period ledger `openspec/changes/archive/guidance-reviews.jsonl`, which no reader of the archive takes for a change |
| The `workspace` remote a clone names the owner's workspace by | `workspace`, set by `change-workflow clone` |
| The harness's session id in the environment, `CLAUDE_CODE_SESSION_ID` | Claude Code's |
| The tools it invokes, `git`, `claude`, `codex`, `bwrap`, which confines every unattended step, and `sh`, which runs every command the configuration declares | each on the owner's path, `bwrap` from Ubuntu's `bubblewrap` package, without which an unattended step runs unconfined; the configuration's commands run `make`, and its `ci` and `pipeline` kinds `gh` |
| Inside the sandbox only the owner's uid is mapped, and every step has a private `/tmp` | a file handed to a step from outside the tree, such as a release's wheel it checks, sits under the owner's home directory, never under `/tmp` |

## Current limits

- A container per change, with its own Docker daemon and cluster, is not built:
  clones and per-change namespaces have kept every step and validation apart, at a
  fraction of its cost. It would be reopened when a validation fails because two
  changes' releases contend for one node, or two changes need cluster-scoped
  resources a namespace cannot separate; when side-by-side validations become
  routine, with several changes orchestrated from one session. Unattended steps are
  kept from the owner's files by the engine's sandbox, one per step run
  (`arkhai-change-workflow`'s companion, "Restrictions bind unattended runs only"),
  not by a container; a container holding an orchestrator and every session it
  starts, the hosted runner, is the workflow's repository's work.
- Teardown removes a change's images from the machine's daemon but not from a kind
  node, which keeps every change's loaded images until the cluster is recreated.
- Two releases at once may exhaust the node's memory: the capacity preflight is an
  estimate, and stays inactive on a cluster with no metrics source, which has no
  recorded figure.
- The Helm run serves only the scenarios the default charts can: the charts lack the
  pipeline's full topology, which
  [`helm-e2e-pipeline-parity`](../../changes/helm-e2e-pipeline-parity/proposal.md)
  owns.
