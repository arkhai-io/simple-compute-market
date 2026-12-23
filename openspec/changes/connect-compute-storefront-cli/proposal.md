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
  manually owned value, in the overlay or any other layer, is never overwritten silently
  (D12). The CLI works on the operator's own source files — the host files a Compose stack
  mounts, the VM stack gaining its secret overlay's mount, or, for a chart seller, the files
  their Secrets were built from and the rendered `storefront.json` — run in a one-off
  container of the storefront's image where every configured path resolves as deployed. It
  refuses before starting what it cannot read or write, an unresolvable path setting
  included; a chart seller loads the written overlay into their existing Secret (D1).
- The acknowledgement is two-phase: `installed` within the provider's window, and
  `verified` only once the running storefront's signed status, read through the existing
  administrator signing, reports the connection it loaded and every credential checks (D2).
  An acknowledgement whose reply was lost is resolved by its exact retry, never assumed
  failed (D8).
- The registry gains a write-key check that changes no registry state, so a registry write key is verified
  without writing (D3).
- The Payments and Mediation credential is installed only against origins the signed
  seller-services document names (D5).
- `check` probes readiness through the existing checks without writing, and with
  `--report` sends the result to the connection service as the storefront's claim, its one
  write (D9). A
  connected paid storefront reads its payout status in a `payout-status-probe` loop,
  holds its paid options on that status, and accepts no paid deal without a ready one it can
  trust at that moment, refusing it with a retryable 503 `payout_not_ready`; a signed
  not-ready status is a new `authority` blocker kind, which rules the mechanism out as a
  configuration blocker does; contact offers and other mechanisms publish independently, and
  deals already accepted are serviced as before (D6).
- A payout status is trusted only inside the 60-second window the payments service signed,
  judged at every read of the process's one time source under two proven bounds, the storefront
  host's current clock proof, evidence about that source's system clock that gives no time of
  its own, with a generation that changes across every lapse, and the provider's published bound on
  the two signed instants, never widened within a compatible contract; without either, new
  paid work is held and the operator is told which is missing. A paid seller's storefront
  host must therefore supply a clock proof, from a tool qualified under Compose and
  Kubernetes first (D17). The running storefront reports its proof and payout judgement in
  its administrator status, and paid `connect` and `check` read them there, so a paid connect
  needs a running storefront with an administrator named (D18). `connect` takes no `paid`
  case until the hold, the acceptance gate and that evidence are in place; an
  `introductions` connection waits for none of it (D6, D16).
- `connect --replace` and `disconnect --connection <id>` replace and end only the named
  connection, keeping the original credential until the replacement is verified;
  `disconnect` previews and acts only with `--apply`. After `installed`, a definitive
  verification failure — a refusal its authority attributes to the credential, never an
  outage or a misconfiguration — rolls back and then disconnects that connection (D10).
- Connecting never publishes; approving an offer before its first publication is
  `retain-compute-publication-approval`'s (D13).

## Capabilities

### New Capabilities

- `seller-connection`: the seller CLI's side of the storefront connection — discovery,
  start, redeem, installation, two-phase acknowledgement, readiness check, replace,
  disconnect and local custody.

### Modified Capabilities

- `registry-discovery`: adds the write-key check that changes no registry state.
- `settlement-configuration`: adds the payout-readiness blocker of a connected paid
  storefront, its kind by cause, the `payout-status-probe` loop both readiness and
  acceptance read, the clock bounds a payout status is trusted under, and the refusal of a
  paid deal's acceptance without a trusted ready payout status; adds the blocker kind `authority` to "Readiness blockers state their
  kind".
- `storefront-publication`: a mechanism reporting an `authority` blocker is ruled out, as
  one reporting a configuration blocker is.

## Non-goals

- The connection service, its approval page and its issuers, which are the marketplace
  Webapp's; registry key issuance (`recover-registry-key-issuance`); binding a write key
  to its signer (`bind-registry-write-keys-to-principals`).
- Approving an offer before its first publication, `retain-compute-publication-approval`'s,
  and consuming the Payments fee quote in SCM, `consume-payments-fee-quotes-in-scm`'s.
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
- Confirm readiness for contact and paid setup without a write but the `check --report` report, a registry write key verified
  without a write, and that no charge or publication follows from connecting.
- Preserve manual setup and every manually owned value.
- Before any rollback with an installed paid connection is offered, prove in each domain,
  on this change's validated build and the published release rolled back to, that disabling
  Arkhai payments for new work withdraws and refuses it while accepted deals are still
  serviced; unproven, or with no other mechanism enabled, the rollback is blocked (Migration
  Plan).

## Dependencies

- The marketplace Webapp's storefront connection service must publish its reviewed wire
  as a versioned schema and test vectors before any wire-coupled part is implemented
  (D4, D16), and its seller-services document's `payments` entry before a paid
  connection installs (D5). These are in another repository and are not recorded under
  `Depends on`.
- The paid half waits further, and none of this is met yet (D17): the reviewed vectors showing
  the payout answer's `read_at` and its states; the payments service's reviewed operating
  bound on each status's two signed instants, with evidence that it cannot widen under a
  compatible contract; the producer's reviewed ordering of a ready and a negative status; the
  connection service's reviewed account of its own verification and clock proof; and this change's own qualification of a host
  clock proof tool.
- A live connection needs a registry the connection service issues for, which waits on
  `recover-registry-key-issuance`; this change calls no issuance route.
- Coordinated with two changes held on their own branches and not yet on this change's
  base, neither a dependency that gates it:
  - **`retain-compute-publication-approval`** (planned). Its operator mode rules a mechanism
    out on an `authority` blocker, the kind this change adds, and publishes a withdrawn
    option again only on a fresh approval. So it governs the return of a paid option the
    payout hold withdrew (D13).
  - **`consume-payments-fee-quotes-in-scm`** (in implementation). It refuses a paid
    acceptance retryably without a valid fee quote, in the same acceptance path as this
    change's `payout_not_ready` refusal.

  Whichever of each pair lands second reverifies where the two meet.

No live credential, account, provider or registry operations are authorized by this
proposal.

## Impact

- `core/storefront` (lifecycle, status field), a new thin client kit for the connection
  service with its vendored contract, both seller CLIs, `core/registry` (the write-key
  check route), `kit/settlement-runtime` (the `authority` kind), `kit/arkhai-payments`
  readiness (the payout blocker, read from the probe's result), `kit/negotiation-runtime`
  (the retryable `payout_not_ready` refusal), the storefront client (its classification),
  `kit/config`'s `market_config` (the atomic replacement's backup path and mode with no
  backup, the guarded removal, and the explicit-layers resolution both storefronts'
  settings sources accept), and both storefront compositions (the `payout-status-probe`
  loop, the acceptance gate, and the refusal's answer).
- Deployment: the VM Compose stack, `compose/seller.yml`, gains a read-only secret overlay
  mount for its storefront from a gitignored copy of a committed `.example`, which an
  operator updating the stack creates and names (D1, D14). A paid connection also needs the
  host's clock proof readable from the storefront's container, under Compose and the charts
  (D17).
- Status: each storefront's signed system status gains, for administrators alone, the clock
  proof's state, its public inputs and provider bound, before any connection too, and the
  payout judgement (D18).
- Configuration: a new public `[StorefrontConnection]` section, with the payout probe's
  interval and step budget and, once a tool is qualified, where the host's clock proof is; no
  secret setting changes shape.
- Wire: the provider's routes as a client; one new registry route; a new buyer-facing
  refusal, 503 `payout_not_ready`.
- No migration: everything is new against `marketplace-v0.5.0` (D14).

## New paths

The paths this change creates:

- `core/storefront/src/core_storefront/connection_config.py` — the
  `[StorefrontConnection]` section's typed model (D7)
- `core/storefront/src/core_storefront/connection/` — the connection lifecycle, its
  checks port, installation and state record (D1, D8, D9, D11, D12)
- `kit/storefront-connection-client` — the thin client kit for the connection service,
  its vendored contract under `src/market_storefront_connection_client/contract_data/`
  (D4, D11)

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
- D3: the write-key check that changes no registry state, to the `registry-discovery` specification and its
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
- D14: compatibility against the last release is this change's reasoning; the rollback gate
  and its operator sequence, to the operator handbook and the paid seller's quickstarts.
- D15: the connection lane's doubles, to `docs/development/TESTING.md`.
- D16: no permanent destination — the implementation cadence is temporary sequencing.
- D18: the storefront's report and the CLI's reading of it, to the `seller-connection`
  specification and companion, and its preconditions to the seller quickstarts.
- D17: the clock rule and its evidence, to the `settlement-configuration` specification, its
  `configuration.md` and its architecture's "Readiness, publication, and selection"; the
  host's clock proof as a requirement of a paid connection, to the seller quickstarts and the
  operator handbook; the clock proof port, to the `seller-connection` companion.
