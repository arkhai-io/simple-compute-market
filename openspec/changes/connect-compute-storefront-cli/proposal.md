## Why

A self-hosted compute seller currently needs a staff credential handoff and
manual configuration to publish through the marketplace. The agreed
self-service flow starts on the seller's CLI and uses a signed-in seller
approval page. The seller must be able to configure, install, check, replace
and disconnect the resulting storefront-specific connection without copying
a secret through a browser, ticket or prompt.

## What Changes

- `connect` in both seller CLIs, `market-storefront` and `bare-metal-storefront`,
  finds the marketplace's connection service from a configured, signed
  seller-services document under pinned directory principals (design D7), starts the
  connection signed by the storefront's principal with a fresh client key, shows the
  code to compare at the signed-in approval page, and redeems the approval.
- The issued credentials are installed into the storefront's existing protected secret
  overlay, `storefront.secrets.toml`, merging only the connection's values, with a
  private backup per operation, first creation, and resumable recovery that rolls back
  only an unchanged overlay (D1, D8); a
  manually owned value is never overwritten silently (D12). A chart seller loads the
  written file into their existing Secret.
- The acknowledgement is two-phase: `installed` within the provider's window, and
  `verified` only once the running storefront's signed status reports the connection it
  loaded and every credential checks (D2).
- The registry gains a write-key check that writes nothing, so a registry write key is verified
  without writing (D3).
- The Payments and Mediation credential is installed only against origins the signed
  seller-services document names (D5).
- `check` probes readiness through the existing checks without writing, and sends the
  result to the connection service as the storefront's claim, its one write (D9). A
  connected paid storefront reads its payout status in a `payout-status-probe` loop,
  holds its paid options on that status, and accepts no paid deal without a current
  `ready` one; a signed not-ready status is a new `authority` blocker kind, which rules
  the mechanism out as a configuration blocker does; contact offers and other mechanisms
  publish independently (D6).
- `connect --replace` and `disconnect` replace and end only the selected connection,
  keeping the original credential until the replacement is verified (D10).
- Connecting never publishes; the first publication of an offer stays the seller's,
  through the separate publication-approval change (D13).

## Capabilities

### New Capabilities

- `seller-connection`: the seller CLI's side of the storefront connection — discovery,
  start, redeem, installation, two-phase acknowledgement, readiness check, replace,
  disconnect and local custody.

### Modified Capabilities

- `registry-discovery`: adds the write-key check that writes nothing.
- `settlement-configuration`: adds the payout-readiness blocker of a connected paid
  storefront, its kind by cause, the `payout-status-probe` loop both readiness and
  acceptance read, and the refusal of a paid deal's acceptance without a current `ready`
  payout status; adds the blocker kind `authority` to "Readiness blockers state their
  kind".
- `storefront-publication`: a mechanism reporting an `authority` blocker is ruled out, as
  one reporting a configuration blocker is.

## Non-goals

- The connection service, its approval page and its issuers, which are the marketplace
  Webapp's; registry key issuance (`recover-registry-key-issuance`); binding a write key
  to its signer (`bind-registry-write-keys-to-principals`).
- Approving an offer before its first publication (`retain-compute-publication-approval`)
  and the fee quote (`consume-payments-fee-quotes-in-scm`).
- Writing a Kubernetes Secret from the CLI.
- Any staff gate, and any live credential, account, provider or registry operation.

## Acceptance

- With disposable VM and bare-metal fixtures, start the connection from each seller
  CLI, show the exact requested access for approval against a double of the connection
  service built from its published fixture, and install the result into the secret
  overlay without exposing a secret value.
- Verify missing, expired and denied approval, a lost redeem reply, an interrupted
  installation resumed, a duplicate acknowledgement and a failed replacement; keep the
  original valid credential until the replacement is verified. Disconnect only the
  selected connection.
- Confirm readiness for contact and paid setup without a write but the check report, a registry write key verified
  without a write, and that no charge or publication follows from connecting.
- Preserve manual setup and every manually owned value.

## Dependencies

- The marketplace Webapp's storefront connection service must publish its reviewed wire
  as a versioned schema and test vectors before any wire-coupled part is implemented
  (D4, D16), and its seller-services document's `payments` entry before a paid
  connection installs (D5). These are in another repository and are not recorded under
  `Depends on`.
- A live connection needs a registry the connection service issues for, which waits on
  `recover-registry-key-issuance`; this change calls no issuance route.
- Coordinated with `retain-compute-publication-approval` and
  `consume-payments-fee-quotes-in-scm`. Where operator approval governs restoring a
  withdrawn option, it governs the return of a paid option the payout hold withdrew, which
  `retain-compute-publication-approval` is to cover (D13).

No live credential, account, provider or registry operations are authorized by this
proposal.

## Impact

- `core/storefront` (lifecycle, status field), a new thin client kit for the connection
  service with its vendored contract, both seller CLIs, `core/registry` (the write-key
  check route), `kit/settlement-runtime` (the `authority` kind), `kit/arkhai-payments`
  readiness (the payout blocker, read from the probe's result), and both storefront
  compositions (the `payout-status-probe` loop and the acceptance gate).
- Configuration: a new public `[StorefrontConnection]` section; no secret setting
  changes shape.
- Wire: the provider's routes as a client; one new registry route.
- No migration: everything is new against `marketplace-v0.5.0` (D14).

## Permanent documentation impact

- [x] Existing seller configuration, CLI and storefront publication docs
- [x] Existing subsystem specification
- [x] New subsystem specification

### Knowledge to promote

Provisional destinations, for planning and review to confirm:

- D1: installing into the existing secret overlay, its backup per operation, first
  creation and recovery, to the `seller-connection` specification and companion, and
  the seller quickstarts' credential sections.
- D2: the two-phase acknowledgement and the status field, to the `seller-connection`
  specification and companion.
- D3: the write-key check that writes nothing, to the `registry-discovery` specification and its
  architecture's "Write admission".
- D4: consuming the provider through its vendored fixture, to the `seller-connection`
  companion.
- D5: installing the Payments and Mediation key only against signed origins, to the
  `seller-connection` specification.
- D6: the payout-readiness blocker, its kind by cause and the acceptance gate, to the
  `settlement-configuration` specification and its `configuration.md`; the `authority`
  kind and the `payout-status-probe` loop beside the chain probe, to its architecture's
  "Readiness, publication, and selection"; ruling out on an `authority` blocker, to the
  `storefront-publication` specification and its architecture's reconciliation.
- D7: the `[StorefrontConnection]` section and its pinned discovery, to the
  `seller-connection` specification and a `configuration.md` beside it.
- D8: local custody of the client key and the state record, to the `seller-connection`
  specification.
- D9: `check` and its report vocabulary, to the `seller-connection` specification and the
  seller quickstarts.
- D10: replace and disconnect, to the `seller-connection` specification and the seller
  quickstarts.
- D11: the client kit and the lifecycle's placement, to `docs/development/ARCHITECTURE.md`'s
  kit areas and the `seller-connection` companion.
- D12: manual values preserved, to the `seller-connection` specification.
- D13: connecting never publishes, to the `seller-connection` specification.
- D14: no permanent destination — compatibility against the last release is this change's
  reasoning.
- D15: the connection lane's doubles, to `docs/development/TESTING.md`.
- D16: no permanent destination — the implementation cadence is temporary sequencing.
