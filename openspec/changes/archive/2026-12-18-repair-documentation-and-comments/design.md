# Design: repair-documentation-and-comments

## Context

An audit of the tree at `2abb13c69` against
[`documentation.md`](../../../../docs/guidance/engineering/documentation.md) and
[`comments.md`](../../../../docs/guidance/engineering/comments.md) found, among other
categories this pass leaves to a later one:

- **An obsolete guide in a wheel.** The policy kit's authoring guide, `policy-making.md`
  in `kit/policy/src/market_policy/`, documents a policy-callable registry (`CALLABLE_REGISTRY`, `@policy_callable`,
  `PolicyStore`, `PolicyManager`, a `policy_composites` table and a seeding callback)
  and cites five modules of a core agent policy package, none of which exists. It ships
  in the `arkhai-kit-policy` wheel, and its five citations fail `make check-citations`.
  The kit's mechanism today is the negotiation middleware chain:
  `register_negotiation_middleware`, `load_negotiation_chain` and
  `run_negotiation_chain` in `negotiation_middleware.py`, where a middleware decides or
  passes and a chain that exhausts raises `NegotiationChainExhausted`.
- **Archived links written for an active change's depth.** 138 relative links in eleven
  archived changes miss their target from the archive and reach it with one more `../`;
  the newest of those records were archived on 2026-12-10 and 2026-12-13.
- **Four current-state errors.** `DEPLOYMENT_AND_CONFIG.md`, "Bare-metal role
  configuration", requires "a maximum lease duration per pool" for publication, where
  `test_a_reserved_option_publishes_with_no_relative_maximum`
  (`domains/bare_metal/storefront/tests/test_http_publication_rates.py`) and the
  operator handbook have a pool with no maximum publish; `ARCHITECTURE.md`,
  "Operators", defers upgrade ordering "to be revisited … at the first major release";
  `storefront-publication`'s companion recounts a retired import record; and
  `settlement-servicing`'s companion describes the awaiting-delivery flag as added by
  migration.
- **Decision history and history comments.** Companion passages written as "was
  rejected", and comments and docstrings recounting moves, refactors and earlier
  assertions; twenty docstrings that are only a pointer to another API, most on the
  synchronous compute provisioning client; and the compute provisioning contract's
  version constant citing a whole specification.

Two unowned rows of [the change index](../../README.md) are this work: the
`policy-making.md` row and the row on "Some 39 sentences in the capability
documents … record decisions rather than state rationale".

Facts the design rests on:

- `marketplace-v0.5.0` is the latest release tag. Its bill of materials records
  `arkhai-kit-policy` 0.7.3; `dev` carries 0.7.4, unreleased. It records
  `arkhai-kit-alkahest` 0.14.2 and `arkhai-vms-provisioning-operator-client` 0.13.0,
  the versions `dev` carries. The VM buyer, the VM and API-credit storefronts, and the
  compute provisioning client and contracts are past their recorded versions on `dev`.
- A lock records a local wheel by path and version, with no hash, so a wheel whose
  contents change at the same version needs no relock.
- No `pyproject.toml` pins `arkhai-kit-alkahest` or
  `arkhai-vms-provisioning-operator-client` exactly.
- `docs/configuration.md`, "Custom policies", is where custom negotiation policies are
  documented. It names two registration routes, the decorator and file discovery. File
  discovery is the VM storefront's alone (`arkhai_vms_negotiation.storefront_round`,
  through `[negotiation] extra_policy_paths`); the bare-metal and API-credit
  storefronts read no such key. The buyer section says a buyer's custom policies may be
  dropped into `[negotiation] extra_policy_paths`; no buyer reads that key, and buyers
  read only `[aggregation] extra_policy_paths`. Neither section names the
  `market_policy.negotiation_middlewares` entry-point group, through which
  `load_negotiation_chain` resolves a name not yet registered.
- `kit/policy`'s `_discover_file_middlewares` registers nothing, and its docstring says
  "File discovery is still a follow-up"; `kit/policy/pyproject.toml`'s description
  names "action builders, callable registry", neither of which exists.
- `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/policy-making.md` is as
  obsolete (`ensure_negotiation_policy`, `NEGOTIATION_POLICY_MODE` and
  `EventType.NEGOTIATION` exist nowhere), and what it says is
  [`repair-rl-training-tooling`](../../repair-rl-training-tooling/proposal.md)'s to
  decide. This change reads it for the comparison only.
- The installed `change-workflow openspec archive`, exercised on a fixture holding
  links to a repository guide, a permanent specification and an archived sibling, each
  with a fragment, kept every link resolving (the coordinator's report, workflow log seq
  7).

## Decisions

### D1 — The work covers the inventory and every further instance its searches find

Each category this pass repairs is the audit's rows plus every further instance the
audit's own mechanical searches find at `HEAD` when implementation starts. The
searches are:

1. **Decision history** — `git grep -n -i -e 'was rejected' -e 'were rejected' -e 'was
   considered' -e 'we chose' -e 'stay rejected' -- openspec/specs docs AGENTS.md`, each
   hit read: a hit describing behaviour (`resource-pool-management/spec.md`'s "an
   unupgraded producer whose alias were rejected") or stating the rule itself
   (`documentation.md`) is not history. Today it adds seven passages to the audit's
   rows: `deployment-state/architecture.md` (two), `negotiation-protocol/architecture.md`,
   `registry-discovery/architecture.md`, `site-capacity/architecture.md`,
   `storefront-publication/architecture.md` and `test-compatibility/architecture.md`.
2. **Archive depth** — every relative link in a tracked Markdown file under
   `openspec/changes/archive/` that misses its target and resolves, with one more `../`,
   to a tracked file or directory, and, where it carries a fragment, to that heading.
3. **History comments** — comments and docstrings in tracked source outside the
   changes' directory whose wording recounts history ("used to", "previously", "moved
   from", "no longer", "now-removed", "was … before this change", "for now", "still a
   follow-up"), each hit read.
4. **Pointer-only docstrings** — a docstring whose whole text is "See …".

Each passage is restated as a fact about the system as it stands, keeping the
constraint, invariant or compatibility behaviour it carried, and naming an option the
system does not take only where that explains a property it keeps; a passage with
nothing current to say is removed. A live state transition, a compatibility contract,
an application tombstone, and upgrade instructions an operator needs for a recorded
release stay. What only judgement finds — material in the wrong document, implicit
references, a short docstring that is merely terse — is the later pass's.

Rejected: the audit's rows alone, which leaves the decision-history row open with seven
passages and leaves debt from archives landing before this change merges; and a full
editorial sweep, which is the later pass the owner deferred.

### D2 — The guide retires; its one valid detail and the claims beside it are corrected

The kit's `policy-making.md`, in `kit/policy/src/market_policy/`, is removed. Compared with the code,
`negotiation-protocol`'s companion and the domain authoring guide, one detail of it is
current and held nowhere else: that a policy shipped in an installed package is found by
name. Its current form, the `market_policy.negotiation_middlewares` entry-point group,
goes into `docs/configuration.md`, "Custom policies", as a third registration route:

```toml
[project.entry-points."market_policy.negotiation_middlewares"]
region_lock = "my_policies.region:region_lock"
```

`load_negotiation_chain` resolves a name not yet registered from that group, so the name
is listed in `[negotiation] policies` without its module being imported first.

In the same section and the buyer section, the page's two wrong claims are corrected in
place: file discovery under `$XDG_CONFIG_HOME/arkhai/policies/` and `[negotiation]
extra_policy_paths` is stated as the VM storefront's, and the buyer's custom policies are
registered by the decorator or the entry-point group, with no negotiation policy
directory. The file-discovery description also names the callable a policy file exposes
as `factory(cfg) -> NegotiationMiddleware`, in "Custom policies" and in the seller
configuration's comment on `extra_policy_paths`, where the VM storefront registers the
file's callable named `middleware` (`storefront_round._register_file_policy`); it is
corrected with them, as part of the same claim. The page's placement is the later pass's.

In the kit, `pyproject.toml`'s description names what the kit holds — the negotiation
middleware chain and its registry, the scalar and buyer policies, the listing-source
guards and the negotiation thread store — and `_discover_file_middlewares` keeps its body
and its call, its docstring saying what it does: it runs once before a chain resolves
and registers nothing, a middleware being registered by the decorator or found in the
entry-point group.

Decided by the owner, relayed by the coordinator (workflow log seq 9, 11, 12, with the
coordinator's context at seq 14): valid information is kept, and the separate pass the
owner named is the document-placement and capability-boundary pass, not a reason to
leave wrong claims in place.

Rejected: retiring the guide alone, which drops its one valid detail or files it beside
claims that misdescribe the buyer; deferring the two claims to the placement pass, since
they are wrong wherever the page sits; building buyer or kit file discovery to make the
page true, which is new behaviour this change does not take; and deleting the no-op hook,
which is source this documentation and comment work does not need to remove where its
docstring can say what it does.

### D3 — The change carries no delta

`.openspec.yaml` sets `skip_specs: true`, as `repair-rl-training-tooling` and
`add-full-stack-ci-job` do. The change alters no requirement; the companion passages it
restates describe behaviour their specifications already require.

### D4 — A package is bumped only where a release recorded its version

At implementation, after the edits, each package whose built wheel's contents changed is
compared with the latest `marketplace-v*` bill of materials, the release tags fetched
first: one whose version on `dev` that record carries takes one patch bump
([`package-versions.md`, "A version changes when its contents change"](../../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)),
and one already past it takes none, since bumping an unreleased version again only moves
the pins on it
([`versioning.md`, "One bump per unit of work"](../../../../docs/guidance/engineering/versioning.md#one-bump-per-unit-of-work)).
With `marketplace-v0.5.0` the latest, that is `arkhai-kit-alkahest` 0.14.2 → 0.14.3 and
`arkhai-vms-provisioning-operator-client` 0.13.0 → 0.13.1, whose dependents bound them
from below, so no pin moves, and every lock naming either is relocked with `make lock
PROJECTS=…`. `arkhai-kit-policy` takes none at 0.7.4 unless a release records 0.7.4
first, in which case it takes a patch bump and its exact pins in
`arkhai-kit-negotiation-runtime`, and that kit's in the three storefronts, move with it.
Test files, Makefiles and scripts are in no wheel. `make check-packaging` and `make
check-version-bumps` hold the result.

### D5 — The archive fixture is run again and recorded; the links are existing debt

Implementation runs `change-workflow openspec archive` on a disposable fixture outside
the tree, holding a link to a repository guide, a permanent specification and an archived
sibling, each with a fragment, and records the workflow's version and the result in the
change's records. Where it keeps every link, as reported at design, the depth links are
existing debt, repaired as D1's search finds them, each keeping its label, target and
fragment; nothing is filed. Where it does not, the defect is `arkhai-change-workflow`'s,
which this repository does not hold: closeout adds an unowned row naming it, carried to
the workflow's repository as the index's row on five active workflow changes is, and the
repairs proceed either way.

### D6 — Closeout closes the two rows this change resolves and records the later pass

The unowned `policy-making.md` row is removed with the guide, in the same commit, since
the row's citation of the guide stops resolving then and every pre-commit would refuse
it; closeout removes the "Some 39 sentences" row, and
adds one unowned row for what the later pass owns
([`AGENTS.md`, "Deferred work"](../../../../AGENTS.md#deferred-work)): the testing
description's offline review-wheelhouse procedure; the root README's Development
section; the change links in the roadmap's completed goals; the generic change-index
pointers in `DEPLOYMENT_AND_CONFIG.md` and `package-layers.md`; generated-file headers
(the payments kit's `models.py`); documentation inheritance between paired synchronous
and asynchronous APIs, beyond the local summaries D1 gives; `docs/configuration.md`'s
placement; and capability boundaries.

### D7 — Implementation cadence

One round, one session, then closeout, in this order: the guide's retirement, the
entry-point route, the page's two claims and the kit's text (D2); the archive fixture and
the depth links (D5, D1); the current-state passages; the decision history; the comments
and docstrings; then the version bumps and relocks (D4), which depend on which packages
the edits reached. The work is one kind of edit with one review, and its parts do not
need each other's review to proceed. The owner directed one round; one session is the
coordinator's input and agrees with the work's size.

## Open Questions

None.

## Found during design

- The decision-history inventory missed seven passages the index row's own grep finds;
  D1 includes them.
- Removing the guide needs no version bump today; the bumps the change owes come from
  docstring edits in packages at a recorded version (D4).
- `docs/configuration.md`, the guide's detail's destination, misdescribes the buyer's
  and the non-VM storefronts' file discovery (D2).
- Strict validation refused the change, which had no delta and no `skip_specs` (D3).

## Found during implementation

Kept here from the task notes at closeout, which now hold the outcome alone.

- **The configuration page's wording (D2).** File discovery is stated as running
  "once, before it first resolves its negotiation chain" rather than "at startup",
  since `_discover_file_policies` runs once per process from `_load_storefront_chain`.
  The buyer paragraph says a buyer's policy directories hold aggregation policies
  rather than naming `[aggregation] extra_policy_paths` as the only one, since
  `core_buyer.aggregation` also scans `$XDG_CONFIG_HOME/arkhai/aggregation_policies/`.
  Three of the page's claims rest on reading the code, no test proving them: the
  storefront reading `[negotiation] extra_policy_paths` through
  `negotiation_runtime._extra_policy_paths`, the scan running before the first chain
  resolves, and a name resolving through the entry-point group.
- **The kit's description (D2).** D2's list named "the scalar and buyer policies, the
  listing-source guards"; the kit holds the buyer-policy interface and registry
  (`buyer_policy.py`, the concrete buyer policies being the domains') and one
  listing-source check with its one guard (`classify_listing_source`,
  `has_matching_inventory_guard`), so the description names those. The hook's
  docstring also says policy files are the VM storefront's to discover, which is why
  the hook is empty.
- **The archived links (D1, D5).** Four of the drafted repairs, in
  `2026-09-13-repair-e2e-fixture-drift` and
  `2026-11-16-spot-deals-through-arkhai-payments`, wrote `../archive/<sibling>/` in the
  normalized form `../<sibling>/`; they are written `../../archive/<sibling>/`, one more
  `../` and nothing else, so each repair changes only its depth.
- **The current-state passages.** Neither draft was taken where it lost a property:
  `ARCHITECTURE.md`, "Operators", keeps the sentence that a storefront calling an
  operation its site does not offer is unsupported, and keeps "designs record where
  such ordering would matter" as a property, linking `storefront-publication`'s pool
  constraints. No re-entry step joins the operator handbook for the retired pool-keyed
  import record: it was retired by `c22453bc6`, an ancestor of `marketplace-v0.3.0` and
  later and of no `v0.2.*` tag, and the handbook's "Supported databases" upgrades a
  pre-v0.3.0 database through marketplace 0.3.0 first, whose storefront reads none of
  the record's values, so no supported upgrade meets it. `settlement-servicing`'s
  rejected typed outcome is restated as the property it explains: the ready step signals
  the wait through `defer_fulfillment`'s journal write alone, since a typed outcome
  would be a second signal that must agree with the released lease.
- **The decision history (D1).** The search found 45 history lines in 15 files at
  `af84efcc3`, besides four where a line break splits the phrase, which a multi-line
  search of the same phrases found. Each states the option the system does not take
  with the reason it carried, as the owner directed; none was removed. Restatements a
  subagent drafted were each read against their paragraph, and the section's
  fresh-context check corrected three that changed meaning — `buyer-orchestration`'s
  waivers (each refusal waived on its own, the `--allow-unprotected-terms` shorthand
  setting all four), `introduction-delivery`'s reversed reason, and
  `marketplace-identity`'s clock-advance exemption, narrowed to a signed administrator
  surface — and reworded negated "which would" clauses and four ambiguous sentences.
- **The history comments (D1).** Beyond the draft's twenty, the screen's 197 remaining
  hits held 17 more history comments, and D1's phrases over non-Python files four more;
  `pool_overrides.py`'s `positive_lease_bound` docstring, which contradicted the
  corrected bare-metal passage, was rewritten too though no search finds it. The 180
  hits left describe the system: state transitions, retired-settings contracts and
  their refusals, key and principal rotation, the ledger's resize, "replaced by" naming
  a substitution or a double, "used to" meaning "employed to", and "previously"
  ordering a test's states. The fresh-context check corrected several rewrites and
  restored what drafts dropped (the `Makefile` and `check_doc_citations.py` naming
  `scripts/tombstones.py`; `alkahest.py` keeping no copy of the addresses). The
  implementation review's one finding (10 F1) corrected the API-credit `settings.toml`
  comment to the fallback gate's real exemptions: it exempts the basic health path and
  the docs routes and gates the versioned health and version routes, and is installed
  only while the site has no signing credential or trusted principals.
- **The pointer docstrings (D1).** A subagent completed the draft's summaries; each was
  read against its body and its asynchronous counterpart, which corrected the pause
  methods' `at_gate`, `capture_host_key`, `export_hosts`, `poll_until_complete` and
  `set_time`, and the fresh-context check added `capture_host_key`'s 409 and 422 cases
  and `rotate_relay_token`'s 409 condition.
- **The bumps (D4).** The comment work reached fourteen packages, more than D4 named, so
  D4's rule picked two bumps beyond its two: `arkhai-kit-site` and
  `arkhai-compute-provisioning`, each at the version `marketplace-v0.5.0` records.

## Design promotion record

Kept during implementation and completed at closeout.

| Accepted decision | Permanent location |
|---|---|
| D1 — The work covers the inventory and every further instance its searches find | the documents and comments sections 2–5 of `tasks.md` change: `docs/development/ARCHITECTURE.md`, ["Operators"](../../../../docs/development/ARCHITECTURE.md#operators); `docs/development/DEPLOYMENT_AND_CONFIG.md`, ["Bare-metal role configuration"](../../../../docs/development/DEPLOYMENT_AND_CONFIG.md#bare-metal-role-configuration); fifteen companions under `openspec/specs/`; the archived records' links; and the comments and docstrings of fourteen packages |
| D2 — The guide retires; its one valid detail and the claims beside it are corrected | `docs/configuration.md`, ["Custom policies"](../../../../docs/configuration.md#custom-policies) and ["Buyer: negotiation policy"](../../../../docs/configuration.md#buyer-negotiation-policy); `kit/policy/pyproject.toml`'s description |
| D3 — The change carries no delta | none: the change's own OpenSpec configuration; archived with `--skip-specs`, so no `spec.md` changes |
| D4 — A package is bumped only where a release recorded its version | none: the versions and locks the change moves, under [`package-versions.md`, "A version changes when its contents change"](../../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change) |
| D5 — The archive fixture is run again and recorded | none: the change's records; the fixture kept every link, so no unowned row is owed |
| D6 — Closeout closes the two rows this change resolves and records the later pass | `openspec/changes/README.md`, ["Unowned work with no campaign"](../../README.md#unowned-work-with-no-campaign): the `policy-making.md` and decision-history rows removed, the later pass's row added |
| D7 — Implementation cadence | none: this change's plan |
| Roadmap currency | none: `docs/development/ROADMAP.md` names no goal or gap this change serves |
| Campaign index currency | `openspec/changes/README.md`, ["Independent active changes"](../../README.md#independent-active-changes): the change's row, `in closeout`; it has no campaign and no graph line |
