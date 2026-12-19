# Clarify documentation placement

## Why

SCM uses engineering guidance across product repositories. Its documentation
rule distinguishes descriptions, rules for work, and procedures. Applying that
rule still leaves a choice about which capability owns a guarantee and which
details a system overview or handbook needs to repeat. The architecture and
testing descriptions carry capability-specific detail alongside repository-wide
maps. A contributor can find several explanations of the same guarantee without
a clear place to update it.

## Proposed change

- Clarify the portable rule in
  [engineering documentation guidance](../../../../docs/guidance/engineering/documentation.md).
  Keep its three kinds of material, place a statement by what would make it wrong,
  and make a description's two forms explicit: the contract the system owes its
  callers and the explanation of the implemented system, apart from rules for work
  and procedures
  ([design, D2](design.md#d2--the-portable-rule-keeps-three-kinds-a-description-is-a-contract-or-an-explanation)).
  Explain what a runnable procedure may repeat from a configuration reference.
- Put SCM's capability test and document ownership in
  [OpenSpec placement guidance](../../../README.md#documentation-placement).
  A capability is a cohesive set of promises SCM makes to an identified caller,
  operator, or consuming component. Its boundary follows behavior and invariants
  that need to be understood together. A service can implement several
  capabilities. A capability can span multiple services.
- Apply those rules to four bounded moves of description, in one pull request, and
  touch no requirement
  ([design, D1](design.md#d1--the-first-pull-request-lands-the-guidance-and-four-description-only-moves)).
- Reconcile the [repository entry](../../../../AGENTS.md), the
  [architecture description's placement](../../../../docs/development/ARCHITECTURE.md#what-this-document-holds)
  and the [capability index](../../../specs/README.md) so each links the one placement
  table in the OpenSpec guide and keeps only what it alone holds. The architecture
  description keeps the system overview, service and capability maps, shared
  vocabulary, and cross-capability flows. The testing description keeps a map of
  levels, lanes, and evidence.

SCM declares a narrow exception for its tagged capability configuration references.
They may state the setting details a reader needs to prepare valid configuration,
with the normative behavior retained in the specification and procedures in the
handbook.

## Pilot boundaries

| Pilot | Owning document | Cross-system description |
|---|---|---|
| Marketplace identity | The [identity specification](../../../specs/marketplace-identity/spec.md) owns principals, authentication, and proof contracts, and its companion explains them. The capability owning a route owns who may perform its actions, as [registry write admission](../../../specs/registry-discovery/architecture.md#write-admission) is registry discovery's. | One paragraph on identity's place in SCM, linking its contract and companion. |
| Buyer compute RFQs | The [RFQ testing guidance](../../../specs/buyer-compute-rfqs/testing.md#the-lane) describes the lane scenario that proves its product behavior. | `TESTING.md` names the scenario and links it. |
| Account login lane | Marketplace identity's `testing.md` describes `e2e_account_login`, citing the [lane requirement](../../../specs/test-compatibility/spec.md#requirement-the-account-login-runs-in-the-vm-lane-against-the-account-double), which stays in Testing and Compatibility in this change. | `TESTING.md` keeps the account double and names the scenario. |
| Registry account issuers | The [registry specification](../../../specs/registry-discovery/spec.md#requirement-a-registry-pins-the-keys-of-the-account-issuers-it-trusts) owns the observable contract. The [configuration reference](../../../specs/registry-discovery/configuration.md#account-issuers) gives the setting's type, default, and refusals with a link to that requirement. The [operator handbook](../../../../docs/operator-handbook.md#registry-account-issuers) owns the task, its example values, its expected result, and recovery. | Neither restates the other: the handbook links the refusals, and the reference links the procedure. |

Package and dependency layers, and the offline review wheelhouse, are outside this
change. The wheelhouse's `make` entry points no longer exist while its specification
and `TESTING.md` describe them, which is drift recorded as unowned work
([design, D4](design.md#d4--the-review-wheelhouse-drift-is-recorded-not-repaired)), not
a placement move.

## Acceptance

- A contributor can place a shared work rule, an SCM-specific work rule, a
  capability contract, a current cross-capability description, and a runnable
  procedure by reading the guidance and its examples.
- Each pilot has an identified owner. Content moves come with a map of old and
  new locations, and citations and fragments resolve after moves.
- The moved passages preserve authorities, supported configuration, and test
  claims. A scenario is described with the product capability it proves and
  cites the requirement it proves.
- The change moves no requirement between capability folders. The allocation of
  Testing and Compatibility's product scenario requirements, decided one
  requirement at a time, and the review-wheelhouse drift are unowned rows in the
  change index.
- The change alters no product behavior. Residual audit items keep their place in
  the change index, trimmed only for work this change closes.

## Permanent documentation impact

- [x] The repository's architecture document
- [ ] Existing subsystem specification requirements
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

The portable document-kind and configuration-repetition rules belong in
engineering guidance. The SCM capability definition, its test, and the ownership
table belong in the OpenSpec placement guidance, which the repository entry, the
architecture description, and the capability index link. The moved passages land
in the capability guidance files and companions that own them.

- D1: the four moves, to `docs/development/ARCHITECTURE.md` "Marketplace identity",
  `docs/development/TESTING.md` "Private Service Dependencies",
  `openspec/specs/marketplace-identity/testing.md` "The lane",
  `openspec/specs/registry-discovery/configuration.md` "Account issuers", and
  `docs/operator-handbook.md` "Registry account issuers".
- D2: `docs/guidance/engineering/documentation.md`, "A document holds one kind of
  material"; what a capability's `testing.md` holds, to `openspec/README.md`,
  "Documentation placement".
- D3: the owner's principle, to `openspec/README.md`'s ownership table; the
  requirements' allocation, to an unowned row of `openspec/changes/README.md`.
- D4: an unowned row of `openspec/changes/README.md`.
- D5: `openspec/README.md`, "Documentation placement" and "What a capability is";
  the links from `AGENTS.md`, "Documentation placement",
  `docs/development/ARCHITECTURE.md`, "What this document holds", and
  `openspec/specs/README.md`.
- D6: `docs/guidance/engineering/documentation.md`, "A document holds one kind of
  material", and its instance in move 4.
- D7: no permanent destination — the fragment map is this change's record, and
  the citations it keeps resolving are the documents D1 and D5 edit.
- D8: the second-pass row of `openspec/changes/README.md`.
- D9: no permanent destination — this change's plan.
