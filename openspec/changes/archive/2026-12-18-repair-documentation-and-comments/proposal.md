# Repair documentation and comments

## Why

The repository audit against the engineering documentation and comments guidance
found an obsolete policy authoring guide, archived links that still use their
active change's directory depth, and prose that carries stale behavior or review
history. Correcting these passages makes the tree readable as the description of
the system it implements and restores the historical links affected by archival.

## What changes

- Compare the old event-triggered marketplace agent policy guides with current
  code and the negotiation architecture and domain authoring guide. Preserve any
  valid unique detail with its current owner and retire the obsolete kit guide.
  The one such detail, the `market_policy.negotiation_middlewares` entry-point
  group, joins `docs/configuration.md`'s custom policy routes, whose two wrong
  file-discovery claims are corrected in place; the policy kit's package
  description and its no-op discovery hook's docstring say what exists (design
  D2).
- Repair the archived relative links written for an active change's depth,
  retaining their target intent, labels and fragments. Exercise the configured
  archive command on a disposable fixture covering links to repository docs,
  specifications and archived siblings to distinguish existing link debt from
  any present tool defect.
- Correct the bare-metal lease ceiling. State the joint site and storefront
  upgrade topology and retain the pre-1.0 package rule. Keep supported upgrade
  instructions where operators need them. Describe settlement deferral as a flag
  on a pending operation, with its rollback rationale.
- Rewrite the decision history and code comments to retain current constraints,
  invariants, and compatibility behavior. Give pointer-only docstrings a local
  summary and name the relevant requirement heading beside the provisioning
  version constant.
- Each category covers the audit's rows and every further instance the audit's
  own searches find at implementation (design D1).
- Bump each package whose wheel contents change and whose version a release
  recorded, and relock the locks naming it (design D4).
- Remove the two unowned index rows this change resolves, and record the later
  pass's items as one unowned row (design D6).

## Acceptance

The repaired links resolve from their actual locations. The broad citation check
passes without the former policy citations. The documentation and comments
convey current behavior, and the repository's packaging checks accept the
affected wheels. The archive fixture records the result for the current tool.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specifications' architecture companions
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

The deployment description states the supported bare-metal lease ceiling
behavior. The architecture and affected capability companions state current
topology, ownership and invariants, with supported operator steps in the
operator handbook if still needed. The domain authoring guide retains any
verified current policy-authoring detail that it does not already explain.

- D1: no permanent destination — it sets the reach of this change's edits, which
  are themselves the edits to the permanent documents and comments.
- D2: the entry-point registration route and the corrected file-discovery claims,
  to `docs/configuration.md`, "Custom policies" and the buyer section's custom
  policies; the kit's description to `kit/policy/pyproject.toml`.
- D3: no permanent destination — the change's own OpenSpec configuration.
- D4: no permanent destination — the versions and locks the change moves, under
  rules `docs/guidance/repository/package-versions.md` already states.
- D5: no permanent destination — the fixture's result is the change's record;
  a tool defect, if found, becomes an unowned row in `openspec/changes/README.md`.
- D6: the change index's unowned rows, `openspec/changes/README.md`.
- D7: no permanent destination — this change's plan.

## Scope of this pass

The engineering rules stay in force. Document placement, capability
boundaries, and the broader review of the development descriptions belong to a
separate pass after this change lands. This change alters no product contract.
