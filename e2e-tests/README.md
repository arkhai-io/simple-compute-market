# arkhai-e2e-tests

End-to-end integration tests for Arkhai deployed blockchain environments.
Tests run against live (or local) EVM-compatible nodes and validate contract
state and wallet configuration for each target environment.

---

## Quick start

```bash
# 1. First build/init and install the full stack. A local cluster uses the
#    local overlay, so uninstalling discards the release's state
#    (docs/development/DEPLOYMENT_AND_CONFIG.md, "Stateful service persistence").
make build
make -C helm deploy-local

# 2. Run tests against local Anvil node.
make test ACTIVE_PROFILES=local
```

---

## Configuration system

Configuration is managed by [dynaconf](https://www.dynaconf.com/) and layered
from multiple sources.

### Resolution order

Highest priority wins.

| Priority | Source | Example |
|----------|--------|---------|
| 1 | `ARKHAI_*` environment variables, including those the project's `.env` file supplies (a variable already set wins over the file's) | `ARKHAI_RPC__URL=https://…` |
| 2 | `config-<profile>.yml` files (secrets injected here) | `config-staging.yml` |
| 3 | `config.yml` (in `CONFIG_DIRECTORY`) | base env config |
| 4 | `.secrets.toml` | local secrets (gitignored) |
| 5 | `settings.toml` | project defaults / schema |

### Config directory and profiles

These environment variables affect which config files are loaded.

```
CONFIG_DIRECTORY=/path/to/config    # directory containing config.yml
ACTIVE_PROFILES=staging,secrets     # comma-separated; files loaded in order
```

The loader merges `config.yml` first, then each `config-<profile>.yml` in the
order listed in `ACTIVE_PROFILES`.  This lets you stack a base environment
profile with a separate secrets-only profile:

```bash
ACTIVE_PROFILES=staging,staging-secrets
# loads: config.yml → config-staging.yml → config-staging-secrets.yml
```

### Shared payment-scenario configuration

The payment scenarios — `e2e_credits_payment_deal`, `e2e_bare_metal_payment_deal`,
`e2e_vm_payment_deal`, `e2e_vm_activation_lapse`, `e2e_vm_payment_purchase`, `e2e_vm_recurring_purchase`,
`e2e_bare_metal_recurring_purchase`, `e2e_vm_rate_servicing`,
`e2e_bare_metal_rate_servicing`, `e2e_vm_rate_watchdog`,
`e2e_bare_metal_rate_watchdog`, `e2e_vm_rate_dispute`, `e2e_bare_metal_rate_dispute`
and the live verification modules `e2e_vm_live_rate_servicing`,
`e2e_vm_live_dispute` and `e2e_bare_metal_live_rate_servicing`, and the
qualification modules
`e2e_vm_qualification`, `e2e_bare_metal_qualification` and
`e2e_real_provisioning_reapply` — read the `PAYMENTS` section (environment prefix
`ARKHAI_PAYMENTS__`) through `tests/e2e/roles/helpers/payments.py`. SERVICE_URL
names the payments target; leave it blank and the scenario reports `blocked` and
skips. With it set, supply the other four: SERVICE_IDENTITY (public Ed25519
receipt signer), BUYER_ACCOUNT, BUYER_MARKETPLACE_CREDENTIAL and
SELLER_MARKETPLACE_CREDENTIAL (the storefront's own key, in its scheme, which the
refund stages sign with); a missing one fails the scenario, naming it.
Marketplace credentials are independent of payment account IDs. Dispute
authorities are role preferences or signed registry recommendations, not a
payments-helper setting; configure the seller and the buyer's registry
accordingly. The shared buyer profile writer explicitly opts into registry
recommendations.

The `MEDIATION` section (environment prefix `ARKHAI_MEDIATION__`), read through
`tests/e2e/roles/helpers/mediation.py`, names the run's dispute authority for the
buyer: SERVICE_URL its origin, ACCOUNT and RECORD_KEY its identity, API_KEY_ENV
the variable the buyer's `[[DisputeCredential]]` names its token by, BUYER_API_KEY
that token, CA_BUNDLE_PATH the bundle it is trusted under, PROXY_URL, where its
origin resolves only inside its topology, the HTTP proxy the run reaches it
through (see "Live verification"), and, for a lane's own target, LANE_OWNED and
CONTROL_TOKEN. With SERVICE_URL set, the purchase drivers
write the buyer's credential and hand the token to each `market` process under
API_KEY_ENV; a missing required setting fails the scenario by name, an unready
lane-owned target fails setup by name, and an unready external one reports
`blocked`. With it blank, the scenarios that need an authority report `blocked`,
and a purchase writes no credential.

Each end-to-end lane configures its own target, the payments lane double
([`tools/payments-lane-double`](../tools/payments-lane-double/README.md)), which
the lane runs beside its storefronts at `https://payments-double:8443`, and
states its settings in committed runner profiles. A lane target runs the runner with
`RUNNER_PROFILES=docker,payments-lane,<lane>-lane`: `config/config-payments-lane.yml`
holds what every lane shares — the target and its identity, the fee, LANE_OWNED,
CA_BUNDLE_PATH, API_KEY_ENV and BUYER_API_KEY, both accounts and the buyer's
marketplace seed — and `config/config-<lane>-lane.yml` the payments settings
that differ, the seller's marketplace credential and, for bare metal, its
whole-host fixture's COMPUTE_HOURLY_GROSS and DISPUTE_WINDOW, beside the lane's
`lane_time` section, which names the run's time mode and every party the lane
runs for the lane-time fixture (`tests/e2e/roles/helpers/lane_time.py`). Dynaconf
merges the `payments` section key by key.
`test-buyer-machine` mounts the lane CA where CA_BUNDLE_PATH names it, and passes
the runner nothing else; rerunning markers against a lane's stack passes the
lane's RUNNER_PROFILES. The lane's settings mark the target LANE_OWNED, so an
unready one fails the scenario naming it rather than skipping; LANE_OWNED with no
SERVICE_URL fails too. `config-docker.yml` carries no `PAYMENTS` section, so a run
selecting the `docker` profile alone has no payments target.

DISPUTE_WINDOW_SECONDS is the dispute coverage, in whole seconds, of every compute
payments option the harness states — a VM listing's payments settlement, the
bare-metal lane's pool override — and the coverage its purchase checks expect of
those options. It defaults to 1296000 (15 days), which covers the 14-day minimum
filing window of the Arkhai mediation contract's default authority description
(`kit/arkhai-mediation`) plus the 300-second delivery deadline; no lane profile
sets it. A run against a dispute authority advertising a
shorter minimum may name a shorter coverage, no less than the delivery deadline plus
that minimum: 360 for a 60-second minimum. A value that is not an integer, or is less
than the delivery deadline, fails the scenario naming the setting; the storefront
refuses one below the authority's minimum. It is separate from DISPUTE_WINDOW, the
payment's own `window` input. A listing created under one coverage keeps it, so a
later run naming another fails the purchase's option check against that listing.

FEE_BPS defaults to 250. LIVEMODE, DEVELOPMENT_AUTH and LANE_OWNED default to
false and must be `true` or `false`; generated buyer tables explicitly pin the
receipt mode. Choose either DEVELOPMENT_AUTH=true (literal loopback service URL
only) or API_KEY_ENV naming the variable the buyer reads its bearer key from,
never both. The key is the setting BUYER_API_KEY, never a variable of the
runner's environment: the harness hands it to each buyer it runs under the name
API_KEY_ENV gives, to a `market` process in its environment and to an in-process
payments client as the environment it resolves the key from. An external run
states BUYER_API_KEY in a secret profile.

An unreachable or unready external `/health` also reports `blocked` and skips.
The readiness probe disables environment proxies and trusts the CA_BUNDLE_PATH
bundle alone when one is configured, as the payments client does; a bundle it
cannot load leaves the target unready. Invalid policy fails
rather than selecting another settlement mechanism. The shared serializer writes
only a named payments table — `Settlement.arkhai_payments`, or
`bare_metal.arkhai_payments`, which it supports for a bare-metal buyer — with the
configured CA bundle as its `ca_bundle_path`, and the scenario supplies domain
settings and payer.

Before any scenario runs, each lane target runs its payment storefront's
`check-payments --account <the seller's account>` in the storefront's own
container (`docker compose exec`), an authenticated read of the seller's balance
at the double through the storefront's configuration, its `ca_bundle_path` and
CA mount, and the key in its secret overlay, and
fails the lane on a nonzero exit; the command's one JSON line names the step that
failed.
See [Private Service Dependencies](../docs/development/TESTING.md#private-service-dependencies)
for the public testing boundary.

### Secret injection (Kubernetes / Vault)

In a Kubernetes environment, mount secrets as a file into `CONFIG_DIRECTORY`:

```yaml
# deployment.yaml (excerpt)
volumes:
  - name: e2e-secrets
    secret:
      secretName: arkhai-e2e-staging-secrets
volumeMounts:
  - name: e2e-secrets
    mountPath: /etc/arkhai-config/config-staging-secrets.yml
    subPath: config-staging-secrets.yml

env:
  - name: CONFIG_DIRECTORY
    value: /etc/arkhai-config
  - name: ACTIVE_PROFILES
    value: staging,staging-secrets
```

The mounted file only needs to contain the keys it overrides:

```yaml
# config-staging-secrets.yml (mounted by k8s secret)
buyer:
  private_key: "0x..."
seller:
  private_key: "0x..."
```

For Vault, use the Vault Agent sidecar to render the same file from a template.

### All configuration keys

```yaml
rpc:
  url: "http://localhost:8545"   # RPC HTTP or WebSocket endpoint
  chain_id: 31337                # must match the actual chain
  timeout_seconds: 30
  retry_attempts: 3
  retry_backoff_seconds: 2

registry:
  identity_address:   ""         # deployed IdentityRegistry contract
  reputation_address: ""         # deployed ReputationRegistry contract
  validation_address: ""         # deployed ValidationRegistry contract
  owner_address:      ""         # expected owner() of all three contracts

buyer:
  private_key:    ""             # hex private key (with or without 0x)
  wallet_address: ""             # checksummed Ethereum address

seller:
  private_key:    ""
  wallet_address: ""

tests:
  minimum_eth_balance: "0.01"   # wallets must hold more than this (ETH)
  gas_price_strategy: "medium"
  require_checksummed_addresses: true
```

Any key can be overridden via an env var using `ARKHAI_` prefix and `__` as
the nested separator:

```bash
ARKHAI_RPC__URL=https://mainnet.infura.io/v3/YOUR_KEY
ARKHAI_REGISTRY__IDENTITY_ADDRESS=0xabc…
ARKHAI_BUYER__PRIVATE_KEY=0xdeadbeef…
```

---

## Running tests

### Make targets

```bash
make test                          # all tests, ACTIVE_PROFILES=local
make test-ci                       # all tests + HTML report (for CI)
make test-module                   # limits tests tagged as that module (usually a single test file)

# Override profile and config dir
make test ACTIVE_PROFILES=staging CONFIG_DIRECTORY=/mnt/e2e-config

# Pass extra pytest args
make test PYTEST_ARGS="-k test_contract_owner -v --tb=long"
```

### End-to-end lanes

Each market domain's lane replaces its own compose stack with a fresh one,
builds its images, and runs its scenarios against it: `make test-e2e-vm`, `make
test-e2e-bare-metal`, and `make test-e2e-apicredits`. Each leaves its stack
running; `make e2e-<lane>-down` takes it down. `make test-e2e` runs all three in
turn, taking each stack down before the next. The compute lanes' provisioning
services run the mock profile unless `PROVISIONING_MODE=real`. Every lane runs
the payments and mediation lane doubles, and the VM lane's scenarios include the
six [VM dispute controls](#vm-dispute-controls) modules.

To run the lanes in GitHub Actions, push the current branch and run `make run-e2e`
from the repository's root with an authenticated `gh` CLI on PATH, then run `make
fetch-e2e-logs` there to wait for
the run and download its diagnostics. When the commit already has a run, pass the
newest run ID seen before dispatching as `E2E_AFTER_RUN`, so the earlier run is not
taken while the new one is still unlisted. How the fetch selects its run, and where
the logs land, is
[`TESTING.md`'s "System Integration Tests"](../docs/development/TESTING.md#4-system-integration-tests-end-to-end).

### Hosted VM servicing

`e2e_vm_payment_deal` runs in the VM lane: a hosted-only one-hour VM deal,
approved, committed through `LifecycleClient` and serviced; an administrator's
end of delivery without payee stop rights, with the seller's one mediation case;
and a seller refund of the held payment, apart from the callback-proven capacity
return. The mock executor proves the service wiring, not a real guest or SSH
access.

In the lane, both registries recommend the mediation lane double
([`tools/mediation-lane-double`](../tools/mediation-lane-double/README.md)) as
the dispute authority, and Bob's secret overlay
(`dev-env/identities/bob.storefront.secrets.toml`) holds an identity-bound
`[[DisputeCredential]]` for it, its `api_key` a public development value and its
`ca_bundle_path` the lane CA.

Against an external deployment, supply healthy payment and mediation
authorities, with MEDIATION.SERVICE_URL naming the mediation authority the
registries recommend; exact signed-registry recommendations and the seller's
recommendation consent; and an identity-bound `[[DisputeCredential]]` for that
authority, stated whole in the storefront's secret overlay, its `api_key` the
seller's bearer credential. A running authority without a usable party
credential is not enough. Development-auth adapters belong to the disposable
authority setup, not SCM. Before pytest, check Compose health, payment health
from host, seller and buyer, mediation health and an authenticated publication
using `option["settlement"]["schema"]`. The
[VM readiness gate](../docs/attachments/vm-end-classification/readiness.py)
and [hosted qualification packet](../docs/attachments/aeet-vm-hosted/index.md)
provide the direct entry point and observed stages; the gate reads the mediation
origin it checks as `PAYMENTS.MEDIATION_URL`, apart from the scenario's
MEDIATION.SERVICE_URL, so an external run sets both. Without a configured payment
target all four stages report blocked skips; no Alkahest fallback is used.

### The site's activation lapse

`e2e_vm_activation_lapse` runs in the VM lane, on lane time: a committed hosted
VM deal its storefront never delivers is reclaimed by the site at its activation
deadline, the Agreement's start plus the deal's accepted delivery deadline. The
site's signed report states cause `activation_lapsed`, the deadline and phase
`activation`; the storefront records it as the deal's end and sends its one
filing, which the mediation double accepts. Off injected lane time the stages
after the commit are a blocked skip.

### VM dispute controls

Six scenarios in the VM lane prove the lane's dispute wiring — the lane CA, the
storefront's dispute adapter and servicing, and both doubles' controls together.
Each is a module of its own under `tests/e2e/roles/scenarios/vms/dispute/`, with
its own marker, on its own once-only deal over its own executor, pool and
resource: a deal a buyer filed on cannot take a second delivery-end filing. Their
shared stages are `tests/e2e/roles/scenarios/vms/dispute/stages.py`.

| Marker | Module | What it proves |
|---|---|---|
| `e2e_vm_dispute_ruled_end` | `test_ruled_delivery_end.py` | a ruling held at its gate applies its reverse only on resume; the next servicing step records the end with cause `ruling` and tears delivery down |
| `e2e_vm_dispute_discount` | `test_operator_discount.py` | the storefront answers the buyer's case as respondent; an operator's partial reverse closes it with no delivery end, and delivery stays active |
| `e2e_vm_dispute_lost_filing` | `test_lost_filing_answer.py` | with the answer to the storefront's operator-end filing dropped after commit, servicing retries the filing and the adapter adopts the one case |
| `e2e_vm_dispute_mediation_unavailable` | `test_mediation_unavailable.py` | with the mediation double unavailable, servicing reads the authority's outcome `unknown` while delivery stays active, and reads the case again once the outage is removed |
| `e2e_vm_dispute_payments_hold` | `test_payments_hold_a_ruling.py` | payments losing a reverse's answer and then unavailable leaves the ruling unapplied; the decision repeated once payments answers completes it with exactly one reverse per effect |
| `e2e_vm_dispute_hold_passed` | `test_hold_passed.py` | the buyer's filing over a part already paid out is answered `not_held`, `paid_out`, and dismissed with nothing held |

Where a scenario needs a case on a delivering deal, the harness files as the
buyer (`file_as_buyer`, `tests/e2e/roles/helpers/mediation.py`), with the buyer's
token and the lane CA from the runner's `mediation` section; finding no matching
surrender, the storefront answers with a contest. The lost-filing scenario files
through the storefront's operator end instead, since a buyer's retry is a
same-key replay, not the adapter's adoption. The modules run in any order, each
removing its rules through `lane_double_rules`; lane time only moves forward, so
a module after the hold-passed one starts days later.

### VM buyer purchase

`e2e_vm_payment_purchase` runs in the VM lane: the lane's buyer, with no wallet
and Arkhai payments as its only settlement, buys one hour of a VM through
`market buy`, which selects the scenario's listing by discovery. The scenario
checks the transaction against its Agreement and the payer's balance drop
against its debit, and ends the lease by the canonical deal's expiry. The
listing names its own resource, host, pool and GPU model, and its payment stays
held in the double until the lane ends.

### Recurring purchases

`e2e_vm_recurring_purchase` runs in the VM lane and
`e2e_bare_metal_recurring_purchase` in the bare-metal lane, each lane-double
evidence of the money a buyer is shown and approves for a per-period Agreement,
of rate delivery and of the buyer's end. Each lane's storefront configuration
(`domains/vms/storefront/storefront.bob.lane.toml`,
`domains/bare_metal/storefront/storefront.dev.toml`) declares rate servicing for
`charged` and `returned`, a lane fixture no shipped configuration carries, so the
seller publishes a recurring on-demand option: VM's on a listing of the
scenario's own resource, bare metal's through a pool override. A default buyer
with no wallet buys it through the shipped `market buy` or `market bare-metal
buy` and ends it by its own `end`, which charges the started period: the payer's
balance falls by exactly one period's price, and the seller's list shows the deal
`ended`. Every instant is reached by setting lane time, never by waiting. The
stages, which every rate row below shares, are
`tests/e2e/roles/helpers/recurring_purchase_stages.py`; the payer stop is
compared through `assert_payer_stop`.

### Rate servicing rows

`e2e_vm_rate_servicing` runs in the VM lane and `e2e_bare_metal_rate_servicing`
in the bare-metal lane: modules under
`tests/e2e/roles/scenarios/<domain>/rate_servicing/`, each on its own deal,
lane-double evidence, bought by a default buyer under a shipped preset. Both
lanes' `[charged, returned]` declaration states `setup = true` beside it, a lane
fixture admitting the setup rows' setup-priced option. The rows' stages are
`tests/e2e/roles/helpers/rate_servicing_stages.py`.

| Row | Lanes | How the deal ends | Assertion |
|---|---|---|---|
| funds running out | both | paid from the double's second payer (`PAYMENTS.RATE_PAYER_ACCOUNT`), funded with three periods' price: a `terms` stop at the funded boundary, and the buyer's read says a top-up cannot revive it | `assert_funds_exhausted` |
| a spot seller's preemption | both | the seller's notice, final 120 seconds after its request, the unearned remainder returned | `assert_payee_stop_pending`, `assert_payee_stop` |
| the maximum term | both | a `terms` stop at the Agreement's end, `returned` | `assert_term_end` |
| the buyer's stop during a spot notice | both | the buyer's stop before the notice is due still stands once it passes | `assert_payer_stop` |
| the on-demand notice refused | both | the storefront refuses a seller's notice on an on-demand deal naming `delivery_end`; the buyer ends the deal | — |
| funding unconfirmed (`test_funding_unconfirmed_*.py`, three modules) | both | the payments double out of reach past the pool's `unconfirmed_funding_seconds`: the funds had run out, the deal was funded, or the pool states `none` and the deal runs on | `assert_funds_exhausted`, `assert_seller_failure_filed` |
| the setup baseline (`test_setup_baseline.py`) | both | on the setup-priced option, the buyer's stop a minute in, the setup charge left with the seller; bare metal's pool override's one settlement prices it | `assert_setup_charge_kept` |
| the maximum term after a late start | VM | the site activates past the Agreement's start, so the term ends inside a period | `assert_term_end` |
| undelivered: the create job held past the delivery deadline | VM | never delivered, on the setup-priced option | `assert_non_delivery_ruled` |
| undelivered: the payment authority's reads unanswered | VM | activated with no billing start | `assert_non_delivery_ruled` |
| undelivered: the billing start's answer lost | VM | billing started and the deal never available, on the setup-priced option | `assert_non_delivery_ruled` |

Each delivered ending is recorded by the storefront with no filing and torn down.
For an undelivered deal the storefront files `delivery_end` with `delivered:
false` for the Agreement's start, and a ruling the row installs on the mediation
double returns the setup charge, where the option prices one, and whatever the
rate part earned, so the payer ends with everything it paid. The notice rows send
the typed seller lifecycle client's notice that `deals preempt` sends, not the
command itself, which signs with the storefront's own configured identity. Off a
Compose lane's injected lane time and doubles the rows are a blocked skip, the
undelivered rows also without the lane's own mediation double.

### The buyer's watchdog against a delivered deal

`e2e_vm_rate_watchdog` runs in the VM lane and `e2e_bare_metal_rate_watchdog` in
the bare-metal lane, one module each under
`tests/e2e/roles/scenarios/<domain>/rate_watchdog/`, on a deal of its own,
lane-double evidence. The buyer's `buy --watchdog --watchdog-interval 1
--watchdog-threshold 2` of a recurring on-demand option reads `monitored` from
available, `unmonitored` once killed and stale with no stop sent, `monitored`
again after `buy --from`, and, with access lost while the storefront is paused,
sends one payer stop and hint, which the storefront records as the payer's end
with no filing. The buyer runs in the harness's process with its probe and waits
programmed (`tests/e2e/roles/helpers/in_process_buyer.py`), since mock
provisioning's endpoint reaches no machine and the watchdog paces its probes on a
clock no lane control moves; the cases are
`tests/e2e/roles/helpers/rate_watchdog_stages.py`. Off a Compose lane's injected
lane time and doubles the modules are a blocked skip.

### Rate-deal disputes

`e2e_vm_rate_dispute` runs in the VM lane: thirteen modules under
`tests/e2e/roles/scenarios/vms/rate_dispute/`, each on a rate deal of its own,
lane-double evidence. Each buys through the recurring purchase's stages under the
lane's `[charged, returned]` declaration — an on-demand option, a spot one for
the spot seller's filing and the earlier evidence, the setup-priced one for the
penalty's cap rows — and files a case once delivered. The stages are
`tests/e2e/roles/helpers/rate_dispute_stages.py`, which both compute lanes
share; each row asserts on the dispute authority's signed record, read as the
buyer through the mediation kit's public client, and on the payments snapshot,
through its assertion in `tests/e2e/roles/helpers/producer_assertions.py`.

| Module | What it proves | Assertion |
|---|---|---|
| `test_seller_filing.py` | the storefront's own `delivery_end` as the payee, ruled mechanically as the dispute authority documents: basis `payee_filed`, a `stop` returning its period with its reversal of the earnings since the end, and the premature-stop `penalty` | `assert_payee_filing_ruled` |
| `test_buyer_contested_case.py` | the buyer's filing (`file_as_buyer`), contested by the storefront, ruled by the `contested-payer-end` adjudicator with a `stop` and a `reverse` | `assert_contested_case_ruled` |
| `test_lost_filing_answer.py` | the answer to the storefront's filing lost; the seller's list names `filing_unanswered`, and the retried filing adopts the committed case | `assert_payee_filing_ruled` |
| `test_held_ruling_resend.py` | the seller's filing's ruling with the answer to its stop lost, completed once resent, payments holding one stop | `assert_payee_filing_ruled` |
| `test_buyer_end_unreachable.py` | the buyer's `market end --end-now-regardless` with payments unavailable, its stop landed on retry and its `delivery_end(cause=payer)` ruled as a payee-signed claim; the reversal past the surrender is the double's, unqualified against the dispute authority | `assert_payer_surrender_ruled` |
| `test_spot_seller_filing.py` | the seller's filing on a spot deal, ruled with no penalty | `assert_payee_filing_ruled` |
| `test_penalty_above_holdings.py` | the seller's filing on the setup-priced option, the penalty taking both parts' holdings; what it takes from the setup part is the double's rule, qualified by the live verification of the setup charge alone held, which sees no penalty taking two parts | `assert_payee_filing_ruled` |
| `test_setup_alone_held.py` | the seller's filing before the rate part has earned a period, the capped penalty taking the setup charge alone, as its live twin ("Live verification") qualifies against the dispute authority | `assert_payee_filing_ruled` |
| `test_paid_out_case.py` | the buyer's filing over a part already paid out, accepted `not_held`, `paid_out`, and dismissed with nothing held | `assert_paid_out_case_dismissed` |
| `test_seller_never_files.py` | the buyer's stop and filing while the storefront's loops are held, the unanswered case ruled by an operator decision | `assert_payer_stopped_case_ruled` |
| `test_contested_evidence.py` | the in-process watchdog's stop and the buyer's filing carrying its observation and the payments-signed snapshot of its stop, contested by the storefront; the record holds `buyer_observation` and `seller_assertion`; ruled by the `contested-payer-end` adjudicator with a `reverse` | `assert_contested_evidence`, `assert_payer_stopped_case_ruled` |
| `test_earlier_evidence.py` | on a spot deal, the site's earlier end recorded after the seller's filing closed, and the payee's revision ruled as the `payee-revision-after-payee-ruling` trace rules one | `assert_payee_revision_ruled` |
| `test_site_end_unheard.py` | the site's end unheard before the buyer's surrender, then the payee's revision ruled as the `payee-revision-after-payee-signed-ruling` trace rules one, taking the penalty; the reversal past the site's end is the double's rule, as the VM row's live twin ("Live verification") qualifies it against the dispute authority | `assert_payer_surrender_ruled`, `assert_payee_revision_ruled` |

Each ruling is programmed: on basis `payee_filed` or
`payee_signed` for the authority's mechanical rulings; `adjudicator` for the two
contested cases, whose rulings state the effects the dispute authority documents
for its `contested-payer-end` adjudicator, in its order — a delivery end, a `stop`
at the claimed end where the part still runs, then a `reverse` — under the id and
key that adjudicator has in the rule system the Agreement names; and `operator`
where a row models a person's decision, as the unanswered case does.
`assert_contested_case_ruled` and `assert_payer_stopped_case_ruled` take the basis,
and the adjudicator's id, from the row; each other assertion holds its own basis.

Where no published trace covers an output, that output is the double's own rule
over the payments engine. Two are qualified against the dispute authority by a
live verification: what the penalty takes from a setup part, by the setup charge
alone held, though no live run sees one penalty take two parts; and the
revision's reversal past the site's end, by the site's end unheard. The reversal
past the surrender, in the buyer's end with payments unreachable, is unqualified
against it. Lane time only moves forward, so the modules after the paid-out case
start where it left it. Each module removes any rules it installed through
`lane_double_rules`. Off a Compose lane's injected lane time and doubles the
modules are a blocked skip.

`e2e_bare_metal_rate_dispute` runs six of those rows in the bare-metal lane,
modules under `tests/e2e/roles/scenarios/bare_metal/rate_dispute/` named as
their VM twins and declaring the same stages but for bare metal's listing
stages: `test_seller_filing.py`, `test_buyer_contested_case.py`,
`test_buyer_end_unreachable.py`, `test_seller_never_files.py`,
`test_contested_evidence.py` and `test_site_end_unheard.py`. Each buys the lane's
recurring on-demand option on a whole host its driver seeds, through the default
buyer's `market bare-metal buy`, and ends through bare metal's own commands: the
bare-metal storefront's administrator end, `market bare-metal end`, and the
provisioning service's administrator API for the site's end. The bare-metal
storefront carries out at once the payer's end it records on a stop's hint,
where the VM storefront leaves it to its next servicing step, so the stages read
the teardown after a servicing step in both lanes (`begin_teardown`). Their
outputs, and what qualifies those no trace covers, are their VM twins'.

### Live verification

The live verification scenarios compare a hosted authority's outputs with what
the lanes' doubles emit. Each module but the account login's, described last,
extends a lane row: it runs its lane twin's
shared stages against the run's external payments target on wall time, gives the
live authority the input its twin gave the double through the same client code,
polls the authority's signed output, bounded, and compares it through its twin's
shared assertion in `tests/e2e/roles/helpers/producer_assertions.py`, which names
the fields it compares exactly, by relation, or not at all. A different output
fails the observation, and no stage runs after it. The stages and prerequisites
are shared across the compute domains (`tests/e2e/roles/helpers/live_stages.py`),
each domain's live conftest adding its buyer, purchase driver and cleanup; a
stage identifies the deal's parts by its terms, the rate part after a setup
`once` part where the option prices one, and a snapshot holding another number
or kind of parts fails the observation.

The modules are in no lane. A deployment prepares a topology meeting the
requirements below, naming no deployment, runs them through `test-module`, and
records its own sanitized summary of the outcome; raw logs and records stay in
its storage. Each module logs its live-evidence label with its provenance and,
at its end, each observation made, failed, or unproven naming what a skipped
stage lacked (`tests/e2e/roles/helpers/qualification.py`).

An unmet requirement leaves the observations needing it unproven: a blocked skip
naming it. A module checks, before its holds and anything it buys, for an
external payments target that is not lane-owned (LANE_OWNED), the provenance
settings, and every requirement below the harness can read — test mode, mock
provisioning, a payer's balance, a revision's mechanical revisions, the paid-out
case's short filing window. What only the deal shows — the dispute authority the
bought Agreement pins, the storefront's dispute credential — is checked where the
deal shows it, still a blocked skip naming it. A setting the run owes that is
missing fails the module naming the setting.
The account login's module, which buys nothing, takes no hold and reaches no
payments target, checks its own prerequisites, below.

```bash
make test-module MODULE=e2e_vm_live_rate_servicing ACTIVE_PROFILES=<the topology's profiles>
```

`e2e_vm_live_rate_servicing`, six modules under
`tests/e2e/roles/scenarios/vms/live/`, each on a deal of its own:

| Module | Lane twin | What it proves | Input to the payments authority | Assertion |
|---|---|---|---|---|
| `test_buyer_stop.py` | `e2e_vm_recurring_purchase`'s buyer end | the payer's stop, `charged`, the started periods settled | the buyer's own `market end`, a minute or more after the Agreement's start | `assert_payer_stop` |
| `test_funds_exhausted.py` | the funds-running-out row | a `terms` stop at the funded boundary, three periods settled | none beyond the purchase: the rate payer's balance | `assert_funds_exhausted` |
| `test_preemption.py` | the preemption row | a pending `payee` stop, final the notice after its receipt, `returned` | the seller's notice through the typed seller lifecycle client, as `deals preempt` sends it | `assert_payee_stop_pending`, `assert_payee_stop` |
| `test_term_end.py` | the maximum-term row | a `terms` stop at the Agreement's end, `returned` | none beyond the purchase: the Agreement's end | `assert_term_end` |
| `test_notice_buyer_stop.py` | the buyer's-stop-during-a-notice row | the notice pending, then the payer's stop still the part's past the notice's instant | the seller's notice, then, before it is due, the buyer's `market end` | `assert_payee_stop_pending`, `assert_payer_stop` |
| `test_maximum_term_late_start.py` | the late-start row | a `terms` stop at the Agreement's end inside a period of a part started late, `returned` | none beyond the purchase: the activation let through past the Agreement's start, inside its delivery deadline | `assert_term_end` |

What a topology provides for them:

- **A storefront serving the VM domain, on mock provisioning.** They prove the
  payments authority, not delivery: a storefront serving the VM domain, its
  provisioning service and the registry run with provisioning in its mock mode,
  its test controls, fulfillment convergence and lease watchdog reachable as in a
  lane, and the storefront's loops pausable through its administrator. Each
  module creates its own listing, with its own settlement. The storefront
  settles in `arkhai.payments.v1` against the payments target and declares rate
  servicing for `charged` and `returned` with `setup = true`, so it publishes the
  setup-priced on-demand option the setup modules list beside the setup-free
  ones the other modules list. A VM storefront refusing a module's listing as
  `rate_servicing_undeclared` — its declaration omitting a treatment or the setup
  charge the module's option names — is a blocked skip naming this requirement,
  so the observation is unproven rather than failed; any other refusal of the
  listing fails it. Each VM module lists from a fixed publication source, which
  backs one open listing at a time, so the storefront holds no open listing of an
  earlier run: a fresh storefront, or one whose earlier live listings were closed.
  The buyer's registry recommends a dispute authority whose
  advertised minimum filing window PAYMENTS.DISPUTE_WINDOW_SECONDS covers beside
  the delivery deadline. The site holds no reservation but the run's, and the
  topology runs no lane module, which may declare a live module's GPU model. No
  rate servicing module files a case.
- **Payments: Arkhai payments in test mode, executing rate parts.** The target
  starts a rate part, keeps it reserved ahead by its own scheduler as far as the
  payer's balance pays, holds a payee's stop with notice as pending until it is
  due, and stops a part by its terms at its funded boundary and at its mandate's
  end. LIVEMODE is false.
- **Accounts and starting balances.** The buyer account (PAYMENTS.BUYER_ACCOUNT,
  with BUYER_API_KEY) holds at least one term's price at the run's period as each
  module but funds running out starts — less is a blocked skip naming this
  requirement — and nothing else spends from it during a run. The seller account
  (PAYMENTS.SELLER_ACCOUNT) is the storefront's. Funds running out pays from a
  rate payer (PAYMENTS.RATE_PAYER_ACCOUNT, with RATE_PAYER_API_KEY) holding
  exactly three periods' price at the run's period — 49 998 USD/6 base units at
  a one-minute period, 750 000 at fifteen minutes — and nothing else; any other
  balance is a blocked skip naming this requirement, before anything is bought,
  and a run naming no rate payer or key fails that module naming the setting. No
  module funds an account.
- **Run settings.** The `PAYMENTS` section as every payment scenario reads it,
  with LANE_OWNED unset. The `LIVE` section (environment prefix `ARKHAI_LIVE__`,
  `tests/e2e/roles/helpers/live_verification.py`): PERIOD_SECONDS, the option's
  period (900); PAYEE_NOTICE_SECONDS, the spot seller's notice (120);
  MAXIMUM_TERM_SECONDS, the Agreement's duration, at most the listing's hour
  (3600); POLL_BOUND_SECONDS, how long an output is polled for once due (120);
  and the provenance SOURCE_REVISION, TARGET_ALIAS and PAYMENTS_REVISION, without
  which each module is a blocked skip naming the setting. The buyer's `market` is
  SOURCE_REVISION's own, installed from the run checkout's wheels: the buyer's
  environment `make init-buyer` builds at the repository root, or the harness's
  own once `make dist-ci` and `make -C e2e-tests init` have run, which
  MARKET_CLI_BIN names (`tests/e2e/roles/buyer_cli.py`). The period, notice and
  term set how long a run takes, the term end waiting out the whole term, so a
  deployment states short ones a deal can hold: the harness refuses a period
  longer than the term and a notice no shorter than it, and the market refuses an
  option whose five-minute approval window, five-minute delivery deadline and
  period do not fit in the listing's hour, and a term shorter than approval's
  expiry plus the delivery deadline and a period. A module also fails naming a
  setting when the run's values leave it no room:

  | Module | Fails naming | When |
  |---|---|---|
  | funds running out | MAXIMUM_TERM_SECONDS | the term lasts at most its three periods, so the term end would come first |
  | preemption | PAYEE_NOTICE_SECONDS | the notice is no shorter than the term left once the deal is delivered |
  | buyer's stop during a notice | PAYEE_NOTICE_SECONDS | the notice falls due before the buyer's stop, a minute into the term, takes effect |
  | late start | PERIOD_SECONDS and MAXIMUM_TERM_SECONDS | they and the earlier stages leave no lateness inside the delivery deadline (PAYMENTS.VM_DELIVERY_DEADLINE_SECONDS, 300) that ends the term inside a period of a part starting up to 30 seconds after the activation is let through; a one-minute period and a ten-minute term leave one. It fails, too, when the part started later than those 30 seconds |

- **What the caller owes between runs.** Resetting the rate payer to exactly
  three periods' price, which a run leaves empty, topping up the buyer, and a
  storefront with no open listing of the earlier run, as above. A
  module stops only the deal its input stops; funds running out, the term end and
  the late start leave the authority to stop theirs, and a module's cleanup ends
  an approved deal no input stopped by the buyer's own `end`. Each module
  releases the site's reserved resources and removes its mock gates' rules; once
  its holds are released the storefront services the stopped deals and tears
  them down on its own.

```bash
make test-module MODULE=e2e_vm_live_dispute ACTIVE_PROFILES=<the topology's profiles>
```

`e2e_vm_live_dispute`, eight modules under `tests/e2e/roles/scenarios/vms/live/`,
each on a deal of its own, extend `e2e_vm_rate_dispute`'s rows and the
undelivered rate servicing row the same way: each files as its lane twin does,
through the same client code, then polls the hosted dispute authority's signed
record, read as the buyer through the mediation kit's public client, until the
case is closed, within POLL_BOUND_SECONDS, and compares the record and the
payments snapshot through its twin's assertion. No module calls an operator
endpoint of the authority: a ruling is the authority's own.

| Module | Lane twin | What it proves | Input to the dispute authority | Assertion |
|---|---|---|---|---|
| `test_seller_filing.py` | the seller's filing | the authority's mechanical ruling of a payee's filing | the storefront's own `delivery_end` as the payee, on its administrator's failure end | `assert_payee_filing_ruled` |
| `test_earlier_evidence.py` | the earlier evidence after a filed end, on a spot deal | the mechanical ruling of the payee's revision of a closed case, with no penalty | the site's lease terminated unheard through the provisioning administrator API; the seller's filing, ruled and closed; then the storefront's revision for the site's earlier end | `assert_payee_filing_ruled`, `assert_payee_revision_ruled` |
| `test_undelivered.py` | the undelivered rate servicing row, on the setup-priced option | a never-delivered deal's setup charge returned whole and the payer repaid everything | the create job held past the delivery deadline; the storefront's `delivery_end` as the payee with `delivered: false` | `assert_non_delivery_ruled` |
| `test_setup_alone_held.py` | the setup charge alone held, on the setup-priced option | the penalty, above every holding, taking the setup charge alone | the storefront's filing as the payee a minute into the first period | `assert_payee_filing_ruled` |
| `test_buyer_contested_case.py` | the buyer's contested case | the adjudicator's ruling of a contested case on a running part | the buyer's filing (`file_as_buyer`), then the storefront's contest | `assert_contested_case_ruled` |
| `test_site_end_unheard.py` | the site's end before the buyer's case, on an on-demand deal | the payee-signed surrender's ruling, then the revision's, taking the penalty | the site's end held unheard; the buyer's `market end --end-now-regardless` and its `delivery_end(cause=payer)`; then the storefront's revision | `assert_payer_surrender_ruled`, `assert_payee_revision_ruled` |
| `test_contested_evidence.py` | the contested case carrying both parties' evidence | both evidence classes on the record, and the adjudicator's ruling of a part its payer stopped | the in-process watchdog's failed probes and payer stop; the buyer's filing carrying its observation and the payments authority's signed snapshot of that stop (`file_as_buyer`); the storefront's contest | `assert_contested_evidence`, `assert_payer_stopped_case_ruled` |
| `test_paid_out_case.py` | the case over a paid-out part | a case over a paid-out part dismissed, nothing held, no money moved | the buyer's own `market end`; once the part has paid out at its release, the buyer's filing (`file_as_buyer`) | `assert_paid_out_case_dismissed` |

Before its holds and anything it buys, each module reads the rule system the
buyer's registry recommends for the run's dispute authority, and that
authority's public description through the mediation kit's client. Every
observation of the module is unproven, naming the requirement, when the registry
recommends no authority with the run's identity, or that one with no rule
system; when the authority does not hold the rule system named, or holds it
without what the module needs of it, listed below; and when the vendored
contract's schema refuses the description. Any other failure to read it fails.
Once the deal is bought and before anything is filed, an Agreement naming
another rule system, or none, fails them.

What else each module observes, and what leaves an observation unproven or fails it:

| Module | Observations | Unproven (a blocked skip naming the requirement) | Fails |
|---|---|---|---|
| seller's filing | one | the storefront refuses the filing for want of a dispute credential | the authority leaves the filing unruled at POLL_BOUND_SECONDS, or rules it otherwise |
| undelivered | one | the storefront's lifecycle read after its servicing step names the missing credential | likewise |
| setup charge alone | one | the Agreement's premature-stop penalty, which the storefront states, is not above the setup charge, once the deal is bought | likewise |
| revision | one | the storefront refuses its seller's filing for want of a dispute credential | either case left unruled at the bound or ruled otherwise; the site's end outside the part's second period |
| site's end before the buyer's case | one: the surrender's ruling and the revision's | as the revision | as the revision; the buyer's surrender, a minute after the site's end, outside the part's second period; or the end the storefront records of the buyer's, the earlier of its surrender and its stop, no later than the site's |
| contested case | three: the buyer's filing, the storefront's contest, the adjudicator's ruling | no ruling once POLL_BOUND_SECONDS has passed leaves the ruling unproven, naming the requirement; a lifecycle read before the contest naming the missing credential leaves the contest and the ruling unproven; the filing stands | a ruling made with the case still open at the bound; a ruling on another basis, an operator's among them, or by another adjudicator; or one with other effects or in another order |
| contested evidence | two: both parties' evidence, the adjudicator's ruling on a payer-stopped part | no ruling once POLL_BOUND_SECONDS has passed leaves the ruling unproven, naming the requirement; no dispute credential leaves both unproven | as the contested case |
| paid-out case | one | read before its holds and anything it buys: an advertised minimum filing window that, beside the delivery deadline, is longer than MAXIMUM_TERM_SECONDS — a production authority's fourteen days among them | a different dismissal |

What a topology provides for them, beside what the rate servicing modules need
above:

- **A storefront serving the VM domain, on mock provisioning**, as above,
  holding a dispute credential for the dispute authority, which it files as the
  payee and answers the respondent listing with; a deployment proves it before a
  run with the storefront's own `check-mediation --origin <the authority's
  origin>` in the storefront's process. The buyer's registry recommends that
  authority with the rule system below, and the storefront's options take the
  recommendation or name the same, so the Agreement pins the one and names the
  other: an Agreement pinning another authority is a blocked skip naming both,
  once the deal is bought. Each module files one case but the revision and the
  site's end before the buyer's case, which file two each; those two also need
  the provisioning service's event delivery pausable and steppable through its
  administrator, as in a lane, and its lease termination reachable there. The
  contested evidence's buyer runs in the harness's process, so its watchdog's
  probe needs nothing of the topology.
- **Dispute: a hosted mediation authority serving `arkhai.mediation.v1`**
  against the payments target in test mode, so its effects move only test-mode
  money — filing with each part's protection by an extension at the payments
  target, the evidence a filing carries recorded as filed, the payments
  authority's signed snapshot of the buyer's stop among it, beside the authority's
  own mapping of the Agreement's terms, appends, the
  respondent listing, and signed record reads by either party — applying a
  ruling's effects at that payments target before it records the case closed.
  The seller's filing compares the mechanical ruling the authority documents for
  a payee's `delivery_end` — a delivery end at the claimed instant, a `stop`
  returning its period, whose application reverses any earnings since the end
  under the stop's id, and the premature-stop penalty, with no `reverse` of its
  own; the site's end before the buyer's case also the one for a payer's claim
  the payee concurs in — a delivery end at the claimed instant and a `stop`
  there under the payer's own treatment; and the paid-out case its dismissal of
  a case holding nothing. Those outputs are the authority's own, not the
  topology's, so one not made within POLL_BOUND_SECONDS of the filing fails the
  observation, as a different one does.
- **The rule system the buyer's registry recommends and the authority holds.**
  The authority's public description lists it, accepting `delivery_end` and
  `effects` claims, with a chain whose first adjudicator is `mechanical` and
  whose next is `contested-payer-end`. One such rule system serves every module,
  each of which checks only what it needs:

  | Module | Its rule system |
  |---|---|
  | seller's filing, undelivered, setup charge alone | rules a payee's `delivery_end` mechanically |
  | revision, site's end before the buyer's case | rules it mechanically, those rules naming `revisions` |
  | contested case, contested evidence | accepts `delivery_end` and has the adjudicator `contested-payer-end` |
  | paid-out case | is held by the authority, which dismisses the case before any chain sees it |

- **Mechanical rules with revisions.** The mechanical rules'
  `delivery_end.revisions`, as the vendored contract states them, rule a later
  `delivery_end` only as a revision of the latest earlier `delivery_end` case —
  payee-endorsed, with cause `payee`, ending no later than that case's claim —
  once every case filed before it has closed or applied all its effects, its
  effects netted against what the Agreement's rulings applied, with the
  premature-stop penalty at most once per Agreement. The authority rules both
  the earlier case and the revision within POLL_BOUND_SECONDS of each filing.
- **The adjudicator `contested-payer-end`.** It stands in for the person who
  rules a buyer's contested `delivery_end` in production, and exists only in the
  authority's test and mock modes. Once the payee has answered, it rules with
  basis `adjudicator`, and the authority applies the effects and closes the
  case, within POLL_BOUND_SECONDS of the contest. On a part still running, the
  contested case's, the effects are exactly a delivery end, a `stop` of the part
  returning its period, and a `reverse` of what the part still holds after that
  stop and its reversal, in that order; a stop whose time has passed is applied
  with its reversal of the earnings since. On a part its payer has already stopped, the contested
  evidence's, they are exactly a delivery end and a `reverse` of what the part
  holds, in that order, with no `stop`. The ruled delivery end and the reverse
  amount are the adjudicator's and not compared. It leaves a case unruled when
  its reverse would be of nothing, so the contested case's buyer files only once
  the part's first period is earned and held.
- **A short filing window, for the case over a paid-out part.** A stopped part
  pays out at its release, its stop plus the Agreement's dispute window, which
  the market holds to at least the authority's advertised minimum filing window
  (`minimum_dispute_window_seconds` in its public description) plus the delivery
  deadline (PAYMENTS.VM_DELIVERY_DEADLINE_SECONDS). The run waits for the release
  within MAXIMUM_TERM_SECONDS, so the authority the buyer's registry recommends
  advertises a minimum short enough that it and the deadline fit inside the term:
  a topology shaped unlike a production authority. Without it the case over a
  paid-out part is unproven.
- **Accounts and starting balances.** The buyer account holds at least one term's
  price at the run's period as each module starts, as above, and, for the two
  setup modules, the setup charge beside it (100 000 USD/6 base units, USD 0.10).
  For the setup charge alone, the Agreement's premature-stop penalty, which the
  storefront states, is above the setup charge. MEDIATION's ACCOUNT and
  RECORD_KEY are the authority's identity, the one the buyer's registry
  recommends; BUYER_API_KEY is the buyer's token at it, which the buyer's filing,
  every record read and the advertisement's read use.
- **Run settings.** The `PAYMENTS` and `LIVE` sections as above, with
  POLL_BOUND_SECONDS covering the authority's time to rule, its adjudicator's
  among it, and LIVE.MEDIATION_REVISION, the mediation authority's revision
  identifier, beside the other provenance, without which each module is a
  blocked skip naming the setting. The `MEDIATION` section
  (`tests/e2e/roles/helpers/mediation.py`) names the hosted authority, with
  LANE_OWNED unset — a lane-owned target is a blocked skip naming it — and no
  CONTROL_TOKEN. Where the authority's origin resolves only inside the topology,
  PROXY_URL names an HTTP proxy the run reaches, which the harness and the buyer
  processes it starts go through; SERVICE_URL stays the origin the Agreement
  pins, its certificate verified against it, under CA_BUNDLE_PATH when one is
  set. A missing BUYER_API_KEY fails each module naming it. The case over a
  paid-out part waits out PAYMENTS.DISPUTE_WINDOW_SECONDS after the buyer's
  stop, so the run states one no longer than MAXIMUM_TERM_SECONDS and at least
  the authority's minimum filing window plus the delivery deadline, which the
  market requires; a longer one fails naming both settings before anything is
  bought. The other timing a module needs, and the setting it fails naming
  without it:

  | Module | Needs | Fails naming |
  |---|---|---|
  | revision | the first period's earnings held early enough for the site's end to fall inside the part's second period, which a POLL_BOUND_SECONDS shorter than PERIOD_SECONDS gives | PERIOD_SECONDS and POLL_BOUND_SECONDS |
  | revision | the seller's filing before the Agreement's end: a term outlasting two periods and POLL_BOUND_SECONDS once the deal is delivered | MAXIMUM_TERM_SECONDS |
  | setup charge alone | the authority's stop inside the part's first period, which a PERIOD_SECONDS outlasting a minute, the filing and the authority's time to rule gives | PERIOD_SECONDS and POLL_BOUND_SECONDS |
  | site's end before the buyer's case | the buyer's surrender, a minute after the site's end, inside the part's second period, which a PERIOD_SECONDS outlasting POLL_BOUND_SECONDS by more than a minute gives | PERIOD_SECONDS and POLL_BOUND_SECONDS; MAXIMUM_TERM_SECONDS when the term would end first |
  | contested evidence | the watchdog's second failed probe, no earlier than two minutes after the Agreement's start, and its stop inside the part's first period | PERIOD_SECONDS; MAXIMUM_TERM_SECONDS when the second probe would fall at or past the Agreement's end |
  | contested evidence | the deal delivered and watched soon enough that the first failed probe falls at least ten seconds before the second, so the buyer's claimed end is not the payer's, which the storefront would not contest | POLL_BOUND_SECONDS |

  No filing needs any two clocks in order. The dispute authority judges on its own
  clock whether a claimed end has come, and a stage filing an end just passed sends
  its filing again under its own key until it is answered, within POLL_BOUND_SECONDS.

- **What the caller owes between runs.** Topping up the buyer, a storefront with
  no open listing of the earlier run, as above, and closing a
  case a module left open: either contested case's, awaiting an operator, when
  its adjudicator leaves it unruled, and any other module's case when the
  authority did not rule or dismiss it. The paid-out case's stopped part is left
  to pay out at its release, which no module waits for when a stage failed
  before it; it moves no money but its own. The contested case's cleanup ends a
  deal no ruling stopped by the buyer's own `end`. The seller's filing and the
  setup charge alone leave their deals to the authority's ruling, as do the
  undelivered deal once its delivery deadline has been waited out and the
  revision once its seller has filed. The site's end before the buyer's case is
  ended by the buyer's surrender, the contested evidence by its watchdog's stop
  and the paid-out case by the buyer's stop. The revision and those three end
  the deal by the buyer's own `end` when a stage failed before their own ending.
  Each module releases the site's reserved resources and removes its mock gates'
  rules, as above.

```bash
make test-module MODULE=e2e_bare_metal_live_rate_servicing ACTIVE_PROFILES=<the topology's profiles>
```

`e2e_bare_metal_live_rate_servicing`, two modules under
`tests/e2e/roles/scenarios/bare_metal/live/`, each on a whole-host deal of its
own, extend `e2e_bare_metal_rate_servicing`'s rows the same way. Each buys a
machine its module declares at the site, under a pool override stating its one
option at the run's period, through `market bare-metal buy` as a default buyer.
Each declares the shared live stages of its VM namesake, with bare metal's
publication stages in place of VM's listing stages; the buyer's stop, on a
setup-priced option, adds the shared stage holding the setup part
(`LiveSetupBaseline_SetupChargeKept`).

| Module | Lane twin | What it proves | Input to the payments authority | Assertion |
|---|---|---|---|---|
| `test_buyer_stop.py` | the bare-metal setup baseline row | on a setup-priced on-demand option, the rate part's payer stop, `charged`, and the setup charge kept by the seller | the buyer's own `market bare-metal end`, a minute or more after the Agreement's start | `assert_payer_stop`, `assert_setup_charge_kept` |
| `test_preemption.py` | the bare-metal preemption row | on a setup-free spot option, a pending `payee` stop, final the notice after its receipt, `returned` | the bare-metal storefront's notice through the typed seller lifecycle client, as `deals preempt` sends it | `assert_payee_stop_pending`, `assert_payee_stop` |

What a topology provides for them, beside the payments target the VM rate
servicing modules need above:

- **A storefront serving the bare-metal domain, on mock provisioning.** A
  storefront serving the bare-metal domain, its provisioning service and the
  registry its buyer discovers through run with provisioning in its mock mode,
  its bare-metal mock rules and drain, fulfillment convergence and lease watchdog
  reachable as in a lane, and the storefront's loops pausable and its
  publication and site projections steppable through its administrator, which
  also writes pool overrides; the site's administrator declares the module's
  pool and host, and disables that host at the module's end, and the
  storefront's own principal declares its whole machine. The storefront settles
  in `arkhai.payments.v1` against the payments target and declares rate
  servicing as the bare-metal chart's payments example does
  (`helm/charts/bare-metal-storefront/examples/payments-values.yaml`), for
  `charged` and `returned` with `setup: true`, so it publishes the setup-priced
  on-demand option the buyer's stop's pool override states and the setup-free
  spot option the preemption's states, each with a 300-second delivery deadline,
  and lists a machine for at least MAXIMUM_TERM_SECONDS. A module previews a
  publication cycle once its supply is declared: a preview refusing its option
  as undeclared rate servicing is a blocked skip naming this requirement, before
  anything is bought. The buyer's registry recommends a dispute authority whose
  advertised minimum filing window PAYMENTS.DISPUTE_WINDOW_SECONDS covers beside
  that deadline. Neither module files a case, so neither needs a rule
  system of that authority.
- **Accounts and starting balances.** The buyer account holds at least one term's
  price at the run's period as each module starts, and, for the buyer's stop, the
  setup charge beside it (100 000 USD/6 base units, USD 0.10) — less is a blocked
  skip naming this requirement — and nothing else spends from it during a run.
  The seller account (PAYMENTS.SELLER_ACCOUNT) is the storefront's.
- **Run settings.** The `PAYMENTS` and `LIVE` sections as above, and the
  `BARE_METAL_LANE` section the bare-metal fixtures read
  (`tests/e2e/roles/scenarios/bare_metal/conftest.py`), naming the topology's
  bare-metal storefront, its site and its registry, the principal each is pinned
  to, and the credentials of the storefront, its administrator, the site's
  administrator and a buyer reading the registry; a missing one fails the module
  naming it. The preemption fails naming the notice when it is no shorter than
  the term left once the deal is delivered, as the VM one does.
- **What the caller owes between runs.** Topping up the buyer, and removing what
  each module declared at the site. A module stops only the deal its input
  stops; its cleanup ends an approved deal no input stopped by the buyer's own
  `market bare-metal end`, removes its mock gates' rules, drains the provisioning
  jobs already dispatched, disables the host of the machine it declared, so the
  storefront does not list that machine again, and removes its pool override. It
  tears no deal down itself: each access reclaim runs, ungated, once the module's
  holds are released, and nothing in the run observes it. The pool, the disabled
  host and the machine a module declares, named for its run, stay declared at the
  site; the caller removes them.

```bash
make test-module MODULE=e2e_account_login_live ACTIVE_PROFILES=<the topology's profiles>
```

`e2e_account_login_live`, `tests/e2e/roles/scenarios/account/test_account_login_live.py`,
extends `e2e_account_login` against a hosted account service, on wall time. Its
buyer starts in a fresh home whose `[Account]` names the hosted issuer, the test
client and no CA bundle, and it runs the lane twin's shared stages
(`tests/e2e/roles/helpers/account_login_stages.py`) in the twin's order, giving
the hosted service the input the twin gives the account double through the same
`market` commands and client code, and holding each output to the twin's
assertion. It runs no registry stage and calls no endpoint outside the published
account service contract: whether a deployment's registries pin the issuer is the
deployment's configuration, and their admission of a certificate is the lane's
evidence. It makes five observations, each logged made, failed or unproven at its
end:

| Observation | Input | Output compared |
|---|---|---|
| the code-grant login | `market login`, its browser step taken by the harness command `BROWSER` names, which follows the authorization endpoint's redirects to the CLI's loopback listener | the account-bound profile, the written-back key and the certificate the login cached: `typ`, `alg`, `iss`, `aud` and `sub` exactly, `cnf.jkt` the key's thumbprint, `exp − iat` 1800, and the certificate verifying under ACCOUNT.ISSUER_ENTRY (`assert_account_login`) |
| rotation | on the code-grant login's session, two refreshes through the CLI's certificate source; then, once the grace and the clock bound have passed after the `iat` of the certificate the first refresh issued, the token it superseded, and then the session's current token, presented through the CLI's own client | each refresh storing a new token and the second succeeding with the first's; the superseded token refused `invalid_grant`, and then the current token refused `invalid_grant`, the session revoked |
| the device-grant login | `market login --device`, whose user code the module logs and does not approve | as the code-grant login, on a fresh session of the same profile and key |
| logout | `market logout` on the device-grant login's session | the session ended locally, the key and binding kept, and the token it held refused `invalid_grant` |
| the web client | none: the web client's records the topology hands the run | the request verifying under exactly the CLI's written-back principal with role `buyer` and no `account`; the answer verifying under exactly WEB_CLIENT_AUTHORITY, among the request's audience, with a 2xx status and the request's request ID, method and operation |

A stage whose earlier stage did not leave what it needs skips, so the
observation it serves is unproven rather than failed: the device-grant login and
the web client need the code-grant login's profile, and logout the device-grant
login's session. The CLI's certificate's `sub` being the test account, which the
login observations compare, is what makes the web client's key the account's.

What a topology provides for it, naming no deployment:

- **The hosted account service**, serving the account service contract the
  identity specification states, reached over TLS that the system roots verify.
  Its issuer entry, the one the deployment's registries pin
  (`REGISTRY_ACCOUNT_ISSUERS`' entry form), is ISSUER_ENTRY, and a certificate it
  issues verifies under it.
- **An approval policy for a dedicated test client.** A client registered in the
  development environment only, CLIENT_ID, whose every authorization request
  signs the test account in at once and redirects to the request's loopback URI
  with its code and state, serving no page, and whose every device authorization
  is approved as the test account — each through the approval path a person's
  sign-in reaches, so the tokens are the ones a person's approval yields, within
  LIVE.POLL_BOUND_SECONDS, and no other client's. The module holds no account
  credential. A login nothing approved — still waiting at the bound, a device
  code that expired, or a code-grant login `market` gave up on after its own
  wait — with no answer but a page awaiting a person, is a blocked skip naming
  this policy, its observation unproven; a refusal the service shows as a 2xx
  page reads the same way, and the skip names the page's status. One the
  service refuses otherwise fails it: an authorization request answered with an
  error status or with no answer, an error redirected to the loopback listener,
  or a login that exits with any other error. A code-grant login whose browser
  step reported no outcome fails too, naming the browser step: the browser step
  or the CLI that starts it, not the policy, is then at fault.
- **The test account**, SUBJECT, signed up and used through the hosted web
  client before the run; the account the web client acts for is that account.
  The module signs nobody up.
- **The reuse grace and the issuer's clock.** REFRESH_REUSE_GRACE_SECONDS is the
  service's grace, which runs from the refresh that superseded a token: within
  it a superseded token's reuse may revoke nothing, and past it the reuse
  revokes the session. CLOCK_BOUND_SECONDS is how far the service's clock may
  trail the runner's, which the probe waits out beside the grace. The probe's
  wait is bounded at two minutes, so the module fails naming both settings,
  before its first stage, unless the grace, the clock bound and one second fall
  within it.
- **The web client's evidence.** WEB_CLIENT_EVIDENCE names a file holding a
  version 3 request the hosted web client signed for the test account and the
  signed answer of the market authority it addressed, WEB_CLIENT_AUTHORITY, a
  complete principal, each record beside its exact body:
  `{"format": "arkhai.e2e.web-client-request.v1", "request": {"body_base64": …,
  "record": …}, "response": {"body_base64": …, "record": …}}`
  (`tests/e2e/roles/helpers/web_client_evidence.py`). The answer is the
  authority's answer to that very request: a version 3 response signs nothing of
  the request's principal or proof, so the run cannot bind the two, and the
  topology attests the pairing. A record made earlier in the deployment
  compares the same way, since the account's key does not rotate. A missing or
  unreadable file, or one of another format, is a blocked skip naming this
  requirement.
- **One SCM revision.** This repository's deployed services, the `market` under
  test, installed from that revision's wheels as the other live modules install
  it, and the kit build the web client's version 3 corpus is generated from are
  all LIVE.SOURCE_REVISION; the module cannot check the corpus's revision.
- **Run settings.** The `ACCOUNT` section (environment prefix `ARKHAI_ACCOUNT__`,
  `tests/e2e/roles/helpers/live_verification.py`): ISSUER, CLIENT_ID, SUBJECT,
  REFRESH_REUSE_GRACE_SECONDS, CLOCK_BOUND_SECONDS, ISSUER_ENTRY (a mapping, or
  its JSON in an environment variable), WEB_CLIENT_EVIDENCE and
  WEB_CLIENT_AUTHORITY, each missing one but the evidence file failing the module
  naming it; no CA_BUNDLE_PATH and no CONTROL_TOKEN, either of which fails it;
  and, where the issuer's origin resolves only inside the topology, PROXY_URL, an
  HTTP proxy the run reaches, as MEDIATION.PROXY_URL serves the dispute
  authority: the harness's own client reaches the issuer through it, and the
  buyer processes, with the browser command a login starts, receive it as their
  HTTPS_PROXY with loopback excluded. The `LIVE` section's POLL_BOUND_SECONDS
  bounds each login's approval, and its provenance is SOURCE_REVISION,
  TARGET_ALIAS, ACCOUNT_SERVICE_REVISION and WEB_CLIENT_REVISION, the last two
  opaque labels of the account service's and the web client's builds; without
  one the module is a blocked skip naming it. No `lane_time` section, which
  fails the module: the run is on wall time and reaches no party.
- **What the caller owes between runs.** Nothing at the account: each run's
  buyer is a fresh home and the account's key is stable. A run's device-grant
  session ends at its logout and its code-grant session at the reuse probe; a
  run failing before either leaves its sessions to lapse under the service's
  lifetimes, which the caller may revoke and the next run does not need revoked.

### Real bare-metal provisioning

`e2e_bare_metal_real_provisioning` runs the canonical complete deal against a
real bare-metal provisioning service and an operator-prepared relay-backed host.
It is in no default lane. Configure the `BARE_METAL_LANE` client settings for
that release and its pinned principals, and select the ignored
`real-provisioning-target` profile with a `domain: bare_metal` host. The target
contains the operator-verified OpenSSH host public key and relay identifier, and
no private key, token or signing key.

```bash
make test-module MODULE=e2e_bare_metal_real_provisioning ACTIVE_PROFILES=local,real-provisioning-target
```

Before any hold or supply write, the target, the real executor and an enabled
relay with a configured token and active grant key are checked; without a
bare-metal target the module skips before mutation. The run reconciles its own
pool, executor and whole-machine declaration, adopts exactly one open listing for
its verified machine and shape, and refuses another declaration on that host, so
reconcile older declarations under paused admission before running it: it
deletes or reassigns no unrelated supply.

It proves that the buyer reaches the host with a generated key and the pinned
machine key at the delivered relay port while an unrelated key is refused, that
grant and reclaim jobs succeed on the target with management connectivity
intact, and that lease expiry releases capacity and closes the delivered access
while keeping relay quarantine. Failure recovery truncates only the run's lease
and names unconfirmed cleanup. A passing mock pipeline does not qualify real
hardware. Use the
[operator runbook](../docs/development/VALIDATION_RUNBOOK.md#28-prepare-and-operate-buyer-relays)
to prove deployed grant admission before either real lane. Container admission
proof and native installer component tests have different scopes; neither
substitutes for a completed real purchase, SSH access and reclaim observation.

### Real-provisioning qualification

Three modules make the [runbook's owed observations](../docs/development/VALIDATION_RUNBOOK.md#observations-the-qualification-owes)
2, 4, 5 and 6: `e2e_vm_qualification` (observation 2) and
`e2e_bare_metal_qualification` (observations 4 and 5) as external-topology
extensions of the lanes' buyer purchases, and `e2e_real_provisioning_reapply`
(observation 6) as a follow-up that makes no deal, on the stack their purchases
populated. Each is in no lane and needs both the `real-provisioning-target`
profile and a configured `PAYMENTS` target (with `LANE_OWNED` unset, so an
unready target is a blocked skip); without either it is a blocked skip before any
hold or write. The deployment funds the payer, never a module, and the payer is
dedicated to the run. The VM host's listing, which the VM module creates unless an
earlier module did, states `PAYMENTS.DISPUTE_WINDOW_SECONDS` as its payments
option's dispute coverage, so a target whose dispute authority advertises a short
minimum filing window can be bought under a short hold; the bare-metal machine's
listing states the coverage its storefront's own configuration gives. Set the VM
listing's delivery allowance, `PAYMENTS.VM_DELIVERY_DEADLINE_SECONDS`, before the
offer is published, with `PAYMENTS.DISPUTE_WINDOW_SECONDS` covering it plus the
authority's minimum filing window. Run each through `test-module`, observation 6
after the other two on the same stack:

```bash
make test-module MODULE=e2e_vm_qualification ACTIVE_PROFILES=local,real-provisioning-target
make test-module MODULE=e2e_bare_metal_qualification ACTIVE_PROFILES=local,real-provisioning-target
make test-module MODULE=e2e_real_provisioning_reapply ACTIVE_PROFILES=local,real-provisioning-target
```

- `e2e_vm_qualification` (observation 2): two CPU-only guests bought through
  `market buy` on the target's VM host, the first guest's heartbeat across the
  second's create and teardown, and host diagnostics before, during and after.
- `e2e_bare_metal_qualification` (observations 4 and 5): the normal cycle, then a
  successor whose reclaim refuses a planted foreign descendant until
  fixture-only repair. Without the bare-metal host's `cleanup_qualification` both
  observations are unproven.
- `e2e_real_provisioning_reapply` (observation 6): both hosts' registrations
  reapplied and a publication cycle stepped, nothing duplicated or changed. It
  needs the `BARE_METAL_LANE` settings beside the VM lane's.

Each module logs every observation's outcome at its end: made, failed, or
unproven naming what a skipped stage lacked, such as the target's
`management_unit` or relay `admission_log`. A failure after the buyer approved a
payment refunds it as the seller and ends the delivered guest or host through its
lease, and names by negotiation and transaction whatever it cannot.

The installed buyer scenario `e2e_bare_metal_deal` keeps its separate
`BARE_METAL` configuration and operator-supplied buyer key and known-hosts file.
It uses the same SSH helper in strict pinned mode, with one fresh attempt per
access observation; only public-key
authentication refusal proves revocation, and a transport or host-key failure
fails the observation. It is outside default lanes and skips when its
configuration is absent.

### Marketplace signing and controlled EVM settlement

Real provisioning modules use the controlled Anvil/Alkahest settlement.
Marketplace signing is independent of that wallet. In an external
`CONFIG_DIRECTORY` profile, VM settings accept `buyer.marketplace_scheme`
(default `eip191`) and `buyer.marketplace_credential`;
`seller.marketplace_scheme` (default `eip191`) and
`seller.marketplace_credential` (fallback `seller.private_key`); and
`registry.authority_scheme` (default `eip191`), which the second registry shares.
Publisher pins use the seller marketplace principal, while administrator and
service credentials keep their separate roles. `buyer.private_key`,
`buyer.wallet_address` and `buyer.chain_rpc_url` are EVM wallet and chain inputs.

Bare-metal lane marketplace signing uses `buyer_scheme` and `buyer_credential`.
Set `bare_metal_lane.buyer_wallet_private_key` for its separate EVM key; local
profiles fall back to `buyer_credential`. Its `buyer_wallet_address` and
`buyer_rpc_url` are the wallet's. Ed25519 credentials use the identity kit's
canonical unpadded base64url encoding. Keep secret values in private external
configuration, never in `REAL_PROVISIONING_TARGET` or committed profiles. Local
and mock profiles keep the defaults above. These are test fixture inputs, not
settings of the public buyer CLI or of service trust.

<a id="real-vm-provisioning"></a>

### Real provisioning target and VM lane

`e2e_vm_real_provisioning` runs the canonical compute deal against a real KVM
host: the create and teardown jobs run the real playbooks, the scenario connects
to the delivered VM over SSH with a key it generates for the run, and it
confirms the VM is gone from the host once the lease ends. It also holds the
first guest's SSH session open across a second guest's create and teardown, with
at most a five-second observed gap, the two smaller guests proving tunnel
coexistence. It is in no lane, because the pipeline has no host to provision on;
it runs from an operator's machine against a deployed stack whose provisioning
service is outside its mock profile and holds the key it reaches the host with.
The host is prepared beforehand with the host-kit's `vm-setup.yaml`, and needs
hardware virtualization; it needs no GPU.

1. Copy the example target to its real name beside it and fill it in for the
   host, or render that file from your environment's own records:

   ```bash
   cp config/config-real-provisioning-target.yml.example config/config-real-provisioning-target.yml
   ```

   `config-real-provisioning-target.yml` is ignored and never committed. Its
   `REAL_PROVISIONING_TARGET` version 2 section holds at most one host per
   domain; version 1 is refused with conversion instructions, and a missing or
   misspelled field fails by name. The target carries no private key or relay
   credential.

   | Host | Fields |
   |---|---|
   | VM | its identifier; `connection` (service address, user, port and key path); `access`, direct stating `public_host` and relay only `relay_id`; sellable `capacity`; a `listing_shape` that fits twice within capacity; optionally its independently confirmed `ssh_host_public_key`, registered as the host's pin — without it the host must already hold a pin in the provisioning service, and a host with neither is refused naming the field; optionally `resource_id` (default `compute-e2e-real-001`) |
   | Bare metal | as a VM host, but no listing shape, plus `physical_host_id` and its verified `ssh_host_public_key`; optionally `pool_id` and `resource_id` (defaults `bare-metal-e2e-real-pool` and `bare-metal-e2e-real-001`) to reconcile its existing pool and declaration |

   The scenario never captures the key a host presents. The identifiers apply to
   the real deal, purchase, cleanup qualification and reapply alike, and a
   different declaration for that host or physical machine is refused. The VM
   buyer's CLI discovers by region, so the real purchase refuses before payment
   unless that query selects its listing alone: keep unrelated listings paused.
   A relay is read before any mutation and must be enabled, with a configured
   token and active grant key; the scenario never creates it.
2. Configure marketplace identities and the separate controlled Anvil wallet as
   described above. External deployments must trust the configured scheme-tagged
   principals; do not copy local development secrets onto an exposed service.
   Forward the stack's services to the ports the `local` profile names
   (`config/config-local.yml`): the storefront, the registry, the provisioning
   service, and the chain. The stack must trust the `local` profile's
   principals.
3. Run the module with both profiles:

   ```bash
   make test-module MODULE=e2e_vm_real_provisioning ACTIVE_PROFILES=local,real-provisioning-target
   ```

Without the `real-provisioning-target` profile, or with its file missing, every
stage skips naming the profile and file, and nothing is written to the stack. A
run that fails after settlement tries cleanup for both guests through their
leases, and reports each unconfirmed removal.

`e2e_vm_guest_isolation` (`tests/e2e/roles/scenarios/vms/test_vm_guest_isolation.py`)
proves VM guest isolation on the same target, on the real VM scenario's two
deals. Its guest probes run in each guest as its buyer, one fixed program
beside the module (`guest_isolation_probe.py`); its host-side stages go through
an operator route the VM host's optional `guest_isolation` section names:

```yaml
      guest_isolation:
        operator:                 # harness-local; the key is referenced, never copied
          host: <route-host>
          port: <route-port>
          user: <user that may sudo -n python3>
          key_path: <harness-local key path>
        private_destinations:     # optional; neither needs to answer
          refused: <private IPv4 address>
          listed: <private IPv4 address host preparation was given>
```

Both destinations are distinct IPv4 addresses in the guest policy's private
ranges and outside the guests' network; host preparation must have been given
`listed` in `guest_allowed_private_destinations`. Without the section every
host-side stage skips naming it, and without `private_destinations` the
private-destination stages skip naming that. The module is marked
`e2e_vm_guest_isolation`, runs in no lane, and logs each observation, O1 to O9,
as made, failed or unproven after its last stage;
[`VALIDATION_RUNBOOK.md`, "Prove guest isolation"](../docs/development/VALIDATION_RUNBOOK.md#prove-guest-isolation)
lists them and what the target needs:

```bash
make test-module MODULE=e2e_vm_guest_isolation ACTIVE_PROFILES=local,real-provisioning-target
```

---

### Bare-metal payment deal

The bare-metal lane includes marker `e2e_bare_metal_payment_deal`, which runs
against the lane's payments double: `make test-e2e-bare-metal` runs it with the
rest of the lane. To rerun it against the lane's running stack, select the
lane's runner profiles:

```sh
make test-buyer-machine \
  NETWORK=simple-market-bare-metal_default \
  BUYER_MODULE=e2e_bare_metal_payment_deal \
  RUNNER_PROFILES=docker,payments-lane,bare-metal-lane
```

The lane's profiles supply the shared PAYMENTS settings, SELLER_ACCOUNT among
them, plus COMPUTE_HOURLY_GROSS=1000000 and DISPUTE_WINDOW=P7D; another target
supplies them in the runner's config directory. The seller — the lane's
`domains/bare_metal/storefront/storefront.dev.toml` — enables the same payments
policy and trusts the double's service identity. SELLER_MARKETPLACE_CREDENTIAL
must resolve to the lane's pinned seller scheme; the purchase buyer is a separate
wallet-free Ed25519 profile. A run with no payments target configured reports a
named blocked payments prerequisite, not success.

The scenario is a buyer purchase of one whole host through the installed
`market bare-metal buy`, on a USD 1.00/hour option for a one-hour term with a
300-second delivery deadline, a 15-day dispute window
(PAYMENTS.DISPUTE_WINDOW_SECONDS's default) covering that deadline plus the
authority's minimum filing window, and an unbounded case hold; the payment's
`window=P7D` is a separate input. It checks the transaction against its
Agreement and receipt and the payer's balance drop against its debit, proves a
re-drive of the commit keeps the transaction and fulfillment unchanged, and
ends delivery by the buyer's `market bare-metal end`, after which the seller's
refund reverses the still-held payment and the site's capacity release is
proven separately. The registry recommends the lane's mediation double, with
which the buyer's teardown files a delivery-end case; where the run names a
mediation target, the case is accepted with every part held and nothing ruled,
and the filing is not read as refund evidence. The stages and the cleanup are
`tests/e2e/roles/scenarios/bare_metal/test_bare_metal_payment_deal.py` and
`tests/e2e/roles/helpers/payment_compensation.py`; a refund cleanup cannot
complete fails the run naming the negotiation and transaction, for an operator
to reverse any hold that remains and release any host the seller delivers for it
afterwards. This is mock grant/reclaim evidence, not SSH qualification.

## CI/CD

The repository's [`E2E` workflow](../.github/workflows/e2e.yml) runs the three
lanes, each as its own job, nightly and on demand. [End-to-end lanes](#end-to-end-lanes)
gives dispatching it on a branch and fetching its logs.

---

## Adding tests

1. Create `tests/test_<feature>.py`
2. Import fixtures from `conftest.py` (`w3`, `registry_settings`, etc.)
3. Mark tests with `@pytest.mark.contracts`, `@pytest.mark.wallets`, or add a
   new marker in `pyproject.toml` under `[tool.pytest.ini_options] markers`
4. Add helper utilities to `tests/helpers/` if they are reusable

```python
# tests/test_example.py
import pytest

@pytest.mark.contracts
def test_my_new_check(w3, registry_settings):
    address = registry_settings["identity_address"]
    # ... your assertions
```
