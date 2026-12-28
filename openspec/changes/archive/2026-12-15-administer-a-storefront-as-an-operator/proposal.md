## Why

A deployed VM storefront's administrator routes admit a principal durably registered under one
of its configured administrator subjects; the bare-metal and API-credits storefronts' admit the
principals their configuration names. Each compute storefront's CLI administrator client,
however, can sign only as the storefront itself:

- VM, `market_storefront.cli_common.admin_client`;
- bare metal, `arkhai_bare_metal_storefront.admin_cli`.

It builds its signer with `resolve_storefront_signer`, which refuses a credential that is not
the storefront's configured principal. It also addresses its requests to its signer and
expects answers published by it. So an operator administers a deployed storefront only from
inside its pod, or by copying the storefront's key out of its Secret.

Testing against the 0.5.0 image found that the storefront's side already works. A request
signed by an operator key registered as an administrator subject of its own, addressed to the
storefront's principal, is admitted, and its answer verifies. It also found a silent no-op. A
principal added to an administrator subject already registered in the storefront's database
is accepted at startup but never activated, so its requests get `403`. "Storefront
authorization bindings are durable" asks configuration only to cover the durable active set.

Two further limits came out of the design:

- **Bare metal and API credits cap their administrators at two principals in all**, so they
  cannot admit several administrators.
- **The services take their signing credential as a raw environment variable**,
  `ARKHAI_IDENTITY_CREDENTIAL`. `AGENTS.md` declares this as an exception. The registries
  already meet the identity specification with a file their configuration names.

The owner asked for the procedure in the operator handbook and a Makefile target for
convenience; triaging the implementation, the owner dropped the target for the CLI's own
command (D6).

## What Changes

- **Operator credentials in the CLI.** Both compute storefronts' administrator commands sign
  with an operator's own credential when the CLI's configuration names one. The credential is
  a credential reference: an owner-only secret file, the OS keyring, or a named environment
  variable, through the identity kit's providers. Commands address every request to the
  storefront's configured principal and verify answers against it. With no operator
  credential they sign as the storefront, as in its pod today. One resolution in
  `core_storefront` serves both CLIs (D1, D2, D3).
- **Seller-role commands.** These are closing every listing, escrow claim and refund, and
  contact re-delivery. They stay in-pod, and refuse with a message naming their in-pod form
  when an operator credential is configured (D5).
- **A clarified requirement.** "A storefront never authorizes its administrator as a party"
  is retitled and clarified: the administrator never authenticates as a party, and acts for
  the storefront through its own operations (D5). The administrator operations for the
  seller's own acts are recorded as an unowned gap.
- **Several administrators on every storefront.** VM, bare metal and API credits admit any
  number of administrator subjects, each with one or two principals, and refuse a principal
  named under two subjects. API credits moves from its flat `[identity.admin_principals]`
  list to bare metal's `[identity.administrators.<subject>]`, and refuses the old key,
  naming the new (D9).
- **Inactive principals are reported.** A configured administrator or service-peer
  principal that is not durably active is warned about at startup and reported on the signed
  system status, as `never_bound` or `not_active` (D4).
- **Signing credentials from files.** Every signing service — the three storefronts and the
  provisioning service — reads its signing credential from a file its configuration names,
  `credential_file`, as the registry does. The charts mount the existing
  `identity.credentialSecret` as a file and render its path. The retired
  `ARKHAI_IDENTITY_CREDENTIAL` is refused at startup. `AGENTS.md`'s exception shrinks to this
  form (D10).
- **New commands.** Both storefront CLIs gain `status`, which prints the signed system status
  (D11), and `administrator create-key`, which generates an operator key through a credential
  reference and prints only its principal (D6). An operator's configuration states its key's
  scheme beside the reference (D3).
- **Documentation.** The operator handbook gives the procedure: generating the key, the
  per-storefront configuration directory, pinning a subject per person, verifying with
  `status`, removal, the in-pod commands, and the upgrade from 0.5.0.
- **Tests.**
  - An administrator command signed by an operator key that is not the storefront's is
    admitted when the key is pinned and refused when it is not.
  - A seller command is refused in operator mode.
  - Three or more administrators are admitted on each storefront.
  - The warnings and the status report.
  - The charts' credential mount.
  - The lanes run every service on the file form.

## Capabilities

### Modified Capabilities

- `storefront-publication`:
  - D4: a configured principal that is not durably active is reported;
  - D5: the administrator-as-party requirement is clarified;
  - D9: every storefront admits a list of administrators, and dual-proof rotation is scoped
    to the durable subjects;
  - D1, D2, D3, D5, D6, D11: the compute storefronts' administrator commands sign with an
    operator's credential.
- `marketplace-identity`: every signing service reads its credential from a file its
  configuration names (D10).
- `deployment-state`: the bare-metal chart mounts the signing credential as a file its
  rendered configuration names, and a storefront's environment carries the configuration
  directory alone (D10).

### New Capabilities

None.

## Non-Goals

- **Administrators by account.** That is `authorize-administrators-by-account`, which builds
  on this change's resolution and on D9's subjects.
- **Administrators by role claim.** That is the roadmap's role and enterprise goal.
- **Administrator operations for the seller's own acts.** Closing listings, settlement claims
  and refunds, and contact re-delivery are an unowned gap (D5).
- **Named targets in the operator's configuration** (Open Questions).
- **Deploying an operator's administrator entry.** That is the deployment's work.

## Impact

- **The CLIs.** `core_storefront` (the shared resolution, `create-key`), and each compute
  storefront's administrator client and seller clients.
- **The storefronts' administrator admission.** VM `admission.py`, bare metal's
  administrator settings, and API credits' `resolve_admin_identities`, its configuration
  form and its compose profiles.
- **The signed system status.** Core's and bare metal's status response models, and the
  canonical client's `HealthResponse`, carry `identity` (D4, D11).
- **Startup.** Each service's startup and signer construction, `kit/identity` (the
  credential-file reader), and the registry's composition root.
- **Deployment.** The storefront, bare-metal-storefront and provisioning charts, the compose
  stacks, `dev-env/identities`, and the lanes.
- **Documents.** `AGENTS.md`, the operator handbook, both seller quickstarts,
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, marketplace identity's `configuration.md`,
  `storefront-publication/configuration.md`, and `openspec/changes/README.md`.
- **Compatibility, read against `marketplace-v0.5.0`.** Deployment values are unchanged. The
  signed system status gains one additive field, `identity`, which an older client keeps in
  `extra` and an older server omits; no other wire form and no persistence form changes. API
  credits' `[identity.admin_principals]` is refused, naming its replacement. Each service's
  configuration takes a minor bump before 1.0.0.

## Permanent documentation impact

- [x] Existing subsystem specification — `openspec/specs/storefront-publication/spec.md`,
      `openspec/specs/marketplace-identity/spec.md`.
- [x] Capability architecture — `openspec/specs/storefront-publication/architecture.md`,
      "Role and service-peer identity".
- [x] Capability guidance — `openspec/specs/storefront-publication/configuration.md`,
      `openspec/specs/marketplace-identity/configuration.md`.
- [x] Repository guidance — `AGENTS.md`, "Exceptions to shared guidance".
- [x] Description — `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- [x] Handbooks — `docs/operator-handbook.md`, `docs/seller-quickstart.md`,
      `docs/bare-metal-seller-quickstart.md`.
- [ ] New subsystem specification — none.

### Knowledge to promote

- D1: the shared administrator resolution and its seller signer go to
  `storefront-publication`'s spec and `configuration.md`, where the bare-metal CLI paragraph
  is rewritten for both CLIs.
- D2: the operator credential as an exact provider reference goes to
  `storefront-publication/configuration.md` and the operator handbook.
- D3: the operator's configuration file, the `[Administrator]` section, and one directory
  per storefront go to `storefront-publication/configuration.md` and the operator handbook.
- D4: reporting inactive configured principals goes to `storefront-publication`'s spec
  ("Storefront authorization bindings are durable") and the operator handbook.
- D5: the clarified party requirement goes to `storefront-publication`'s spec. The in-pod
  commands go to the operator handbook. The missing administrator operations go to an unowned
  gap row in `openspec/changes/README.md`.
- D6: `administrator create-key` goes to the operator handbook.
- D7: no permanent destination — it places the other decisions and names the provisional
  test levels.
- D8: no permanent destination — the cadence is this change's own.
- D9: a list of administrator subjects on every storefront goes to `storefront-publication`'s
  spec. Dual-proof rotation scoped to the VM storefront's administrators and the service
  peers, and configuration rotation for bare-metal and API-credits administrators, go to its
  spec ("Storefront-owned principals rotate with bounded overlap") and to
  `storefront-publication/architecture.md`'s "Role and service-peer identity", whose
  sentences giving durable state every administrator's authorization and dual proof every
  administrator's rotation are rewritten to match. API credits' retired
  `[identity.admin_principals]`, and the refusal of a VM configuration naming one principal
  under two subjects, which 0.5.0 started, go to the operator handbook's upgrade note. The three-step path to administrators by account and by role goes to
  `docs/development/ROADMAP.md`, "Goal 9 — Let buyers request compute and be introduced to
  sellers who can supply it", the unowned row "Sellers and their administrators
  authenticated by account", which belongs to the role and enterprise goal.
- D10: the credential file goes to `marketplace-identity`'s spec and `configuration.md`,
  `AGENTS.md`'s shrunken exception row, `docs/development/DEPLOYMENT_AND_CONFIG.md`, both
  seller quickstarts, and the operator handbook's upgrade note.
- D11: `status` goes to the operator handbook and `storefront-publication/configuration.md`.

Settled in planning: the operator handbook's procedure is a new section of
`docs/operator-handbook.md`, "Administering a storefront from an operator's machine", and
its upgrade note a new section, "Upgrading from marketplace 0.5.0"; `marketplace-identity`'s
`configuration.md` gains "The signing credential file"; `storefront-publication`'s
`configuration.md` takes the status field under "System status" and the CLIs in its
bare-metal CLI paragraph, rewritten for both.

## New paths

The paths this change creates:

- `kit/identity/src/market_identity/credential_file.py`
- `kit/identity/tests/unit/test_credential_file.py`
- `core/storefront/src/core_storefront/administrator_signing.py`
- `core/storefront/src/core_storefront/administrator_key.py`

## Dependencies and Related Changes

- `authorize-administrators-by-account` builds on D1's resolution, as an account-certificate
  source, and on D9's subjects, as an account pin beside `principals`.
- `check-storefront-environment-reads`: this change answers its design's "Signing material"
  question (D10), and its inventory loses the credential rows. Its design reverifies against
  what lands.
- `complete-service-identity-lifecycle` notes API credits' static administrator set. D9 lifts
  its count, not its lack of rotation.
