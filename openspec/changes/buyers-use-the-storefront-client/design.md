# Design: buyers-use-the-storefront-client

> **Owed before this design is settled: reverification against
> [`establish-shared-sdk-contract`](../establish-shared-sdk-contract/design.md)**,
> which on 2026-12-28 took part of this change. It moves production buyers onto generated
> storefront clients, deletes `core_buyer`'s transport, rewrites the tests bound to it, and
> gives the heartbeat, the fulfillment reads and the seller's lifecycle commands generated
> methods. That answers D1, D2, D3, D6 and D7 here, and Q1, Q2, Q4, Q5, Q6, Q7, Q9 and Q10.
> This change keeps the four buyer command behaviours (D9, Q8), the buyer command tests
> that replace a library's name rather than their module's factory (D8), and API credits'
> `chain_name` (Q3). `contract-driven-authenticated-routing`, which the text below names, was
> absorbed by that change and is removed.

## Context

**The typed client.** `core/storefront-client` holds `StorefrontClient` and
`SyncStorefrontClient` (`core/storefront-client/src/storefront_client/client.py`).
Each signs a request under the version 3 profile, addresses it to the publisher set it
was constructed with (`expected_publishers`), verifies the signed response against the
same set, and hands both signed messages to a `capture` its caller supplies. It
remembers each recent request ID's signed content and origin, so an exact retry under
that ID repeats the origin and a changed reuse is refused before it is sent. It has a
typed method for opening and continuing a negotiation (`negotiate_new`,
`negotiate_continue`), for both settle forms (`settle_evm`, `settle_agreement`), for
settle status (`get_settle_status`) and for a refund, and a market-neutral
`authenticated_request` that other packages' typed clients are built over. A refusal
is a `StorefrontClientError` carrying the status, the body's `code` and, for a signed
refusal, the verified body. Integration tests reach a storefront through it
(`docs/guidance/engineering/integration-tests.md`, "No raw calls: the typed client is
the contract").

**What production buyers send, and through what.** Every storefront request a
production buyer makes:

| Request | Built by | Callers |
|---|---|---|
| `POST /api/v1/negotiate/new` | by hand: `negotiate_with_seller` over `_authenticated_json` (`core/buyer/src/core_buyer/negotiation_client.py`) | core's negotiate hook; the VM, API-credit and bare-metal buyers |
| `POST /api/v1/negotiate/{id}` | by hand, the same loop | the same |
| `POST /api/v1/settle/{escrow_uid}`, the Alkahest settle | by hand: `submit_settlement_request` (`core/buyer/src/core_buyer/orchestration.py`) | core's settle stage; the VM buyer (`settlement_stages.py`); the API-credit buyer (`settle_cli.py`) |
| `POST /api/v1/settle/{negotiation_id}`, the Agreement settle | by hand, the same function | the API-credit buyer alone (`payments.py`) |
| `GET /api/v1/settle/{ref}/status` | by hand: the poll loop `wait_for_settlement` (`orchestration.py`) | core; the VM buyer (`settlement_stages.py`, `arkhai_payments.py`); the API-credit buyer (`payments.py`, `settle_cli.py`) |
| `POST /api/v1/deals/{deal_ref}/heartbeat`, which the VM storefront alone serves | by hand: `send_heartbeat` over core's private `_signed_json` (`domains/vms/buyer/src/arkhai_vms_buyer/service_cli.py`) | the `market service` loop |
| `GET /api/v1/fulfillments/{negotiation_id}/status`, `/access`, `/result`, which bare metal alone serves | generated: the bare-metal storefront's client (`domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/storefront_calls.py`, `BareMetalDeliveryCalls`), which reads the last two | the `result` and `access` commands and the watchdog probe (`cli.py`) |
| The lifecycle routes: `commit`, `hint`, `end_delivery`, read | generated: each compute storefront's client, behind what `kit/deal-lifecycle-buyer` states (`LifecycleCalls`) | the VM and bare-metal buyers |
| The introduction routes: start, read, end | generated: each compute storefront's client, behind what `kit/contact-exchange` states (`BuyerIntroductionCalls`) | the VM and bare-metal buyers |

Nothing else a buyer calls is a storefront route: discovery and RFQs go to a registry
through the registry client, login to the account issuer, approval to payments.

The hand-built transport is one function, `_authenticated_json`: it serializes the
body itself, signs it, sends it with `urllib`, verifies the response and captures
both messages. `_signed_json` and `signed_storefront_json` wrap it with a trust
resolver, and `core_buyer` exports the second. No production caller of any of them
reaches anything but a storefront. Neither settle method of the typed client has a
production caller.

**Three implementations of one profile.** The version 3 request is signed and its
response verified in three places a buyer runs: `storefront_client.auth`, which
serializes a body as RFC 8785 canonical JSON and sends with `httpx`;
`_authenticated_json`, which serializes with `json.dumps` and sends with `urllib`;
and `LifecycleClient`, which signs and verifies in its own `_request`. The memory
that lets an exact retry repeat its origin exists in the storefront client, in the
lifecycle client, and in each buyer's own `storefront_calls.py`, over its generated
client.

**Where the two have diverged.**

- *A selection-only opening has two spellings.* A production buyer puts the selection
  inside the proposal, `{"proposal": {"settlement_selection": …, "fields": {}}}`, and
  the typed client puts it beside the proposal, `{"proposal": {"fields": {}},
  "settlement_selection": …}`. The request model names the member beside the proposal
  (`core/storefront/src/core_storefront/models/negotiation_models.py`,
  `NegotiateNewRequest`), and the storefront merges the two carriers before the
  runtime sees them (`kit/storefront/src/market_storefront_kit/deal_control_routes.py`,
  `opening_proposal`). `docs/guidance/engineering/adversarial-design.md`, "An
  interface leaves its sender few choices", rules out two forms a receiver must treat
  alike.
- *The typed client builds the proposal; production pins one.* `negotiate_new` takes a
  proposal's parts as keywords and fills `chain_name` with `"anvil"` and the expiry
  with an hour from now when its caller states neither. A production buyer's policy
  chain produces the opening proposal, and the buyer pins it in wire form as the
  commitment its shape guard later holds the seller to; it has to be sent as pinned.
- *API credits' Alkahest settle carries a field the typed call cannot.* `settle_evm`
  sends the negotiation, the buyer's principal and the buyer's EVM address. The
  API-credit buyer also sends `chain_name` (`settle_cli.py`), which the API-credit
  storefront's Alkahest stage requires on a first settle
  (`domains/apicredits/storefront/src/apicredits_storefront/settlement_stages.py`),
  and which the VM storefront's settle model refuses as an unknown member
  (`domains/vms/storefront/src/market_storefront/models/settle_models.py`,
  `VmSettleRequest`). `buyer-orchestration` says a settlement does not restate a
  negotiated term.
- *The typed status model and the buyers read different members.* The client's
  `SettleStatusResponse` names `fulfillment_id`, `provisioning_job_id` and
  `tenant_credentials` and puts every other member in `extra`. Every buyer reads
  `fulfillment_uid`, `connection_details` and `reason` from the body, which the
  storefronts emit.
- *A continuation can carry an action the route does not admit.* The buyer's policy
  chain can decide `reject`, and the loop sends `"action": "reject"` before ending the
  negotiation locally. The route's model admits `counter`, `accept` and `exit`
  (`NegotiateContinueRequest`), so the request would be refused and the buyer would
  raise where it meant to exit. This is read from the code, not observed in a run.
- *A continuation's absent members.* The loop omits them; `negotiate_continue` sends
  `proposal`, `settlement_selection` and `reason` as `null`.

**Publisher trust.** Under version 3 the set of principals a buyer accepts an answer
from is also the audience it signs its request to, so it is needed before signing.
A production buyer resolves it for every request: `make_publisher_trust_resolver`
(`orchestration.py`) returns a callable that re-reads the listing from its source
registry on each call and reports `publisher_trust_refreshed` through an `on_update`
its caller supplies when the set has changed. The negotiation loop calls it once per
round and the settlement wait once per poll, every five seconds for up to ten
minutes. Two callers pass a fixed set instead: the bare-metal buyer's `buy` and both
`request-introduction` commands negotiate against the principals of the listing they
have just read. The typed client takes one set at construction. The introduction
commands, the one production user of it, resolve once and build a client per command
(`domains/vms/buyer/src/arkhai_vms_buyer/introduction_cli.py`, `storefront_client`).

**Errors and the retry predicate.** `_authenticated_json` raises
`AuthenticatedHTTPError`, a `RuntimeError` carrying the status and the verified body
of a signed refusal, with the first 500 characters of the body in its message, and
wraps any transport failure in a `RuntimeError`. The typed client raises
`StorefrontClientError`, which is not a `RuntimeError`, keeps 200 characters, and
lets an `httpx` transport error through. The buyers catch `RuntimeError` around a
settle (`settlement_stages.py`, `settle_cli.py`). The one retry a buyer makes, of an
Alkahest settle refused while the chain's read of a new escrow lags, is decided by
`looks_like_propagation_lag`, which matches `"HTTP 400"` and three phrases in the
message text, in two copies (`escrow_client.py` in the VM and API-credit buyers).

**Tests.** Seventeen buyer test files are bound to the hand-built transport: they
replace `urlopen` inside `core_buyer.negotiation_client`, or a helper's name in
`core_buyer.orchestration`, or `signed_storefront_json` on the module that imported
it (nine in the VM buyer, four in core, three in the API-credit buyer, one in the
bare-metal buyer). `docs/guidance/engineering/testing-python.md`, "A command module's
factories are its seam", admits only the module's own factories, and
`docs/guidance/repository/test-placement.md` names the bare-metal buyer CLI as the one
command module with that shape. The storefront's test of the heartbeat route signs
each request raw because the sender takes no transport
(`domains/vms/storefront/tests/integration/test_deals_controller.py`), and the
bare-metal storefront's tests install the buyer package to drive the fulfillment
reads (`domains/bare_metal/storefront/pyproject.toml`).

**The seller's lifecycle clients.** `SellerLifecycleClient` and
`SyncSellerLifecycleClient` (`kit/deal-lifecycle-client`, `seller.py`) are typed
methods over a storefront client's `authenticated_request`: `notice`, `read` and
`list`, none taking a request ID. A lifecycle command has seven kinds (`CommandKind`
in `kit/deal-lifecycle-contracts`). The tests of every other kind, and every
exact-retry test, send `lifecycle_submit` through `authenticated_request` with the
path and operation written out, or sign it raw
(`kit/deal-servicing/tests/integration/test_routes.py`,
`test_route_double_dispatch.py`;
`domains/vms/storefront/tests/integration/test_payment_settlement.py`). The buyer's
`LifecycleClient` takes a request ID on every method.

**The compute buyers' commands.**

- *The SSH key.* The bare-metal provision payload checks the key only as non-empty
  (`domains/bare_metal/src/arkhai_bare_metal/provision_terms.py`,
  `BareMetalProvisionPayload`), and `market bare-metal buy` passes `--ssh-public-key`
  through as given. The VM buyer returns the given value, the configured one or the
  first of `~/.ssh/id_ed25519.pub`, `id_ecdsa.pub` and `id_rsa.pub`, unchecked
  (`domains/vms/buyer/src/arkhai_vms_buyer/common.py`, `resolve_ssh_public_key`),
  and the VM storefront checks the key it receives only as non-empty
  (`domains/vms/storefront/src/market_storefront/settlement_stages.py`,
  `payment_settlement.py`). So `--ssh-public-key "$(cat ~/.ssh/id_ed25519)"` sends a
  private key to the seller.
- *The demand.* `market bare-metal buy` starts the run log and only then builds the
  provision envelope, whose validator is where an invalid demand fails; the
  surrounding handler catches `AgreementOffQuote` alone, so an invalid demand leaves a
  started run that nothing ends. `request-introduction` has the same order.
- *`result` and `access`.* Both print the verified body as received
  (`storefront_calls.py`, each read returning `dict[str, Any]`). The response models are in
  the storefront's package, which a buyer does not install
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/models.py`), and of
  the three only the access model is closed. The plugin registers a result codec the
  command never calls (`plugin.py`).
- *The run's start.* `buy` and `request-introduction` each read the listing, match
  the option and start the run, in two copies (`cli.py`).

**The rules.** A capability that serves routes is five pieces, one of them its typed
client, and a route's client is owned with its contract
(`docs/guidance/engineering/implementation.md`, "Route contracts and their HTTP
binding"; `docs/guidance/repository/production-code.md`). A typed client outside the
storefront client's package is typed methods over `authenticated_request`, as contact
exchange's and the seller's lifecycle clients are.

**Released.** The release record is the repository's release tags, in two series.
The newest tag of all is `marketplace-v0.4.0`. It ships the buyer distributions and
the `market` binary (`manifests/release-components.json`). A 0.4.0 buyer signs the
version 2 request profile. A storefront on this branch admits version 3 alone and
answers anything else 400 `unsupported_protocol`
(`kit/authenticated-requests/src/market_authenticated_requests/core.py`), and a 0.4.0
storefront does not read version 3. 0.4.0 carries both opening spellings, the
storefront's merge of them, and API credits' `chain_name`. The `market-cli-v*` tags
are an earlier series of the buyer CLI alone, `market-cli-v0.5.0` to
`market-cli-v0.5.3` its last, every one older than `marketplace-v0.3.0`. A CLI of
that series signs a request with `X-Signature` and `X-Timestamp` headers, a scheme
neither `marketplace-v0.4.0` nor this branch reads. Marketplace 0.5.0 is merged to
`main` and not tagged, a marketplace release being tagged only once production runs
it; `main` holds the buyer and client code this document describes.

## Decisions

### D1 — A production buyer reaches a storefront through typed clients alone

Every storefront request a production buyer sends is built, signed, sent and verified
by a typed client: the storefront client's methods for negotiation, both settle forms
and settle status, and a typed client over its `authenticated_request` for a route a
domain contributes. `core_buyer`'s own transport goes: `_authenticated_json`,
`AuthenticatedHTTPError`, `_signed_json`, `signed_storefront_json` and
`submit_settlement_request`, with the re-exports in the
VM buyer's `buy_orchestrator.py`. What stays in `core_buyer` is what is the buyer's
and not a transport's: the negotiation loop and its policy chain, the settlement
wait's poll loop, the stages and the run log.

Deleting the transport is the point. While any family is sent by hand, the second
signing implementation stays, and a requirement that a buyer builds no storefront
route cannot be stated.

Rejected:

- Migrating only the families the typed client can already express. The transport
  would stay for the rest, and the divergences listed in the Context are exactly the
  requests it cannot express.
- A typed facade in `core_buyer` over the existing transport. It would type the
  second implementation and keep it.

### D2 — The settle routes migrate here, and `move-settle-out-of-core` changes the call later

The Alkahest settle, API credits' Agreement settle and settle status move onto
`settle_evm`, `settle_agreement` and `get_settle_status` in this change.
`move-settle-out-of-core` later retires those routes in favour of the lifecycle
routes; when it lands it replaces one typed call with another at each call site.
Neither change waits on the other: were that one to land first, the settle family
would already be on the lifecycle client and this change would have none of it to
migrate. Both changes' documents and rows record the edge.

Rejected:

- Leaving the settle family out. `_authenticated_json` and its helpers could not be
  deleted (D1).
- Folding the settle migration into `move-settle-out-of-core`. That change waits on
  `move-escrow-into-alkahest`, and neither has a design.

### D3 — This change is the calling side of one contract per route

A route has one contract, the storefront serves from it and a caller calls from it.
`kit-owned-storefront-shell` declares the storefronts' shared routes in one contract
table, binds the storefront's router from it and builds the typed client's requests
from it; `contract-driven-authenticated-routing` does the serving side for the
registry and deal-servicing. This change makes production buyers callers of the typed
client, so that whatever the client's methods are built from, literals today and that
table later, is what a production buyer's request has.

Two things follow:

- The change is filed in the change index under "Service-to-service trust and event
  delivery", beside `contract-driven-authenticated-routing`, and not under the
  roadmap's Goal 4. It extracts nothing from a storefront into kit, and Goal 4's
  completion test is met or missed without it.
- Nothing here decides the shell's design. What this change adds to the typed client
  is written in the form the client has when this change lands: a method stating its
  operation and resource if the table does not exist yet, a row of the table if it
  does. Where a domain-contributed route's contract and client live is Q6, which
  names how the shell's open question on a contribution's own routes bears on it.

Rejected: staying under Goal 4 on a broad reading of "kit owns what is duplicated".
It would keep the goal open on work its completion test does not need.

### D4 — No change gates this one

The storefront client's methods for negotiation, settle and settle status exist, and
`kit-owned-storefront-shell` changes no shared route's path, signed operation,
resource or wire model. Where a domain-contributed route's typed client lives is
ruled by `production-code.md` and has a built precedent in contact exchange's
clients. Nothing this change needs is delivered by another open change, so it depends
on none. The shell and this change meet in the typed client, and whichever lands
second reverifies against the other.

### D5 — What is already delivered is not this change's

- **The introduction routes' clients** are contact exchange's, typed methods over the
  storefront client's transport, and the buyer's introduction commands reach a
  storefront only through them. `contact-exchange-settlement`, "The mechanism owns the
  buyer's introduction commands", holds it.
- **The payment hand-off of a VM or bare-metal deal** is the lifecycle client's
  `commit`. `buyer-orchestration`, "An approved payment deal is handed off by its
  domain's route", holds it. Neither domain's buyer sends a payment settle request.
- **The identity of an exact retry** is the request ID and origin of the version 3
  profile, repeated under a fresh signature, and the storefront client keeps it for
  its caller. `marketplace-identity`, "Each route declares how an exact retry is
  resolved", holds the storefront's side. A buyer that retries passes the request ID
  it used and nothing else; whether a typed method must also take an origin follows
  from Q1.

### D6 — Buyer commands use the synchronous client

A buyer command is synchronous and constructs `SyncStorefrontClient`, as both
introduction commands do. Core's negotiate hook, which runs inside an event loop,
goes on running the synchronous negotiation in a thread. The client package already
keeps its two forms in parity.

### D7 — The seller's typed lifecycle clients name every seller command and take a request ID

`SellerLifecycleClient` and `SyncSellerLifecycleClient` offer every command an
administrator may submit on the lifecycle submit route, and each method takes a
request ID, so an exact retry is the same call with the same ID. The tests that send
`lifecycle_submit`, `lifecycle_seller_read` or `lifecycle_list` through
`authenticated_request` with a literal path, or sign them raw, call the typed client
instead; a test of a malformed or unauthenticated request stays raw, which the
integration-test rule admits. The methods' shape is Q9.

This is work of the same kind as the rest of the change, a typed client missing what
its callers send, in a package the buyers already install. It was an unowned gap
under the roadmap's Goal 4, which this change took whole.

Rejected: leaving it for the first production caller of a seller command other than
a notice. The tests that sign around the client are the contract's only callers
today, and they are the ones that would not notice a change to it.

### D8 — Buyer command tests replace their module's own factories and nothing else

Every buyer command module builds its collaborators through factory functions it
defines, the storefront client among them, and its tests replace those factories on
that module and nothing else. With D1 the names seventeen test files replace are
gone, so those tests are rewritten in any case: each command module gains the
`storefront_client` factory the introduction commands already have, and a test
replaces it with one returning the typed client over the storefront's application or
a fake of it. The bare-metal buyer package's unit test that replaces
`signed_storefront_json` goes with the transport it replaces.

The storefronts' operator command tests are not this change's. That half stays the
unowned gap the roadmap records under Goal 4; this change took the buyers' half.

Rejected: rewriting only the tests D1 breaks. The tests beside them that replace a
library name would stay as models for the next test written, in the packages this
change has just given a seam.

### D9 — Four buyer command behaviours are built here

Taken from `bare-metal-and-credits-domain-stacks` (archived 2026-12-11), which
drafted and did not build them.

1. **One SSH-key rule for both compute buyers.** A compute buyer refuses a key that is
   not one OpenSSH public-key line, naming private-key material as such, before any
   run event and before any request to a seller. The rule is applied where a buyer
   resolves the key, whatever its source: an argument, the configuration value or a
   file under `~/.ssh`. It is the buyer's own check: the `bare_metal.v2` provision
   payload and the VM provision terms do not change. What exactly it admits is Q8.
2. **The demand is validated before the run starts.** The bare-metal buyer builds
   and validates its provision envelope before it records a run, and an invalid
   demand records no run event.
3. **`result` and `access` decode against closed models.** The typed client D1 gives
   the fulfillment reads returns closed response models, so a body carrying a member
   its model does not name is refused and is not printed, persisted or captured as a
   result. Where the models live is Q6.
4. **`buy` and `request-introduction` share one run shape.** The listing read, the
   option match, the demand's validation and the run's start are one helper, which is
   where items 1 and 2 are enforced once.

A storefront's own refusal of private-key material is not part of item 1. A buyer's
check protects that buyer and no seller, since a seller cannot rely on a buyer's
software; a seller-side check is a refusal of something both compute storefronts
admit today, and is recorded as an unowned gap in the change index.

### D10 — Bare metal's share stays, and unification changes nothing a buyer does

Bare metal's share of this change is its three fulfillment reads, one module with two
commands and a probe behind it, the placement of their client (Q6), the four items
of D9, the first shared with the VM buyer, and its two calls of the negotiation loop,
which move with core's.
`unify-vm-and-bare-metal-storefronts` deletes bare metal's storefront program and has
the compute storefront serve the same reads at the same paths for bare-metal records.
A bare-metal buyer exists after it as before: it takes a deal's storefront address
from the listing and the run's record, and nothing in it assumes a storefront serves
one domain. The work is therefore done whichever change lands first.

One consequence is that change's: the bare-metal storefront's tests that drive the
fulfillment reads move with the program's tests, and once the reads have a typed
client both sides install they stop needing the buyer package.

### D11 — Nothing here needs a real host or a GPU

Every call site is proven in process against a storefront's application, or on a
lane that provisions through the mock. The change touches neither the Ansible layer
nor how an adapter executes it.

## Open Questions

Each is decided in this change's design session.

### Q1 — Where per-request publisher trust lives

The negotiation loop and the settlement wait send many requests in one command, and
today each is addressed to, and verified against, a set resolved just before it. The
typed client holds one set for its lifetime.

- (a) **The client takes a resolver.** `expected_publishers` is a set or a callable
  returning one; the client calls it once per request and uses the result as that
  request's audience and as the set its response is verified against.

  ```python
  client = SyncStorefrontClient(
      deal.seller_url, signer=identity.signer, caller_role="buyer",
      expected_publishers=make_deal_publisher_trust_resolver(run_id, deal, identity.signer),
      capture=evidence_store().capture,
  )
  client.settle_evm(escrow_uid, negotiation_id=nid, buyer_evm_address=address)  # resolves, signs, verifies
  client.get_settle_status(escrow_uid)                                          # resolves again
  ```

  One client serves a command, so its request memory covers every retry. The refresh
  report stays where it is, in the resolver's `on_update`, and the client learns no
  run-log vocabulary. An exact retry is signed to the set resolved for the retry,
  which is what `_authenticated_json` does today.
- (b) **A client per request, from a fresh resolution**, the form the introduction
  commands have for their one request.

  ```python
  def storefront(deal) -> SyncStorefrontClient:
      return storefront_client(deal.seller_url, identity.signer, resolve())

  with storefront(deal) as client:
      client.get_settle_status(escrow_uid)
  ```

  The client does not change. Its request memory is lost between attempts, so a
  retried settle must carry its origin from the caller, and each typed method gains
  an `origin` parameter beside `request_id`.
- (c) **Resolve once per command, and again when verification fails.** One registry
  read where a ten-minute wait makes up to 120 today. A rotation during a wait costs
  a failed poll before the buyer notices, and between the rotation and that poll the
  buyer signs to an audience the storefront may refuse.

Recommended: (a). It keeps what buyers do today and puts the per-request resolution
in the one place every request passes. The introduction commands may stay as they are
or pass the resolver; for one request the two are the same. It would move to (c) if
the registry reads of a long wait are judged a cost worth a behaviour change, which
is a change to what a buyer accepts and belongs in `buyer-orchestration`.

Under (a) and (c) no typed method needs an `origin` parameter.

### Q2 — What an opening carries

Two things are open together: how a caller-built proposal reaches the wire, and
which of the two selection spellings a production buyer sends.

- (a) **`negotiate_new` takes a whole proposal, and production keeps its spelling.**
  The method gains a `proposal` argument that is sent as given, exclusive with the
  keyword parts.

  ```json
  {"listing_id": "l-1", "buyer_principal": {"...": "..."}, "provision_terms": {"...": "..."},
   "proposal": {"settlement_selection": {"option_id": "opt-1", "settlement": {"schema": "arkhai-payments"}}, "fields": {}}}
  ```

  One client, and still two spellings on the wire: the tests' keyword form sends the
  selection beside the proposal.
- (b) **`negotiate_new` takes a whole proposal, and every caller sends the selection
  beside it**, the member the request model names.

  ```json
  {"listing_id": "l-1", "buyer_principal": {"...": "..."}, "provision_terms": {"...": "..."},
   "proposal": {"fields": {}},
   "settlement_selection": {"option_id": "opt-1", "settlement": {"schema": "arkhai-payments"}}}
  ```

  What a production buyer sends changes, to a form every storefront already accepts.
  The buyer pins its opening proposal as the commitment its shape guard reads, so the
  loop pins the proposal without the selection and holds the selection beside it, as
  a resume point already records the two apart.
- (c) **(b), and the storefront refuses a selection inside a proposal.** One spelling
  is then offered. It is a change to what a route accepts.

Recommended: (b), with (c) recorded as an unowned gap for the storefront's side: the
merge in `opening_proposal` goes once no buyer a release carries sends the inner
spelling (Q11). Under each alternative the keyword form's development defaults for
the chain and the expiry are reachable only where a caller states no proposal, which
is a test's convenience; whether the keyword form stays at all once tests can pass a
proposal is the session's to settle with it.

### Q3 — `chain_name` on API credits' Alkahest settle

The API-credit storefront requires the chain on a first Alkahest settle, the VM
storefront refuses it, and the typed call cannot send it.

- (a) **The API-credit storefront reads the chain from the accepted negotiation**, as
  the VM storefront does, and its settle model stops naming `chain_name`.

  ```text
  today      POST /api/v1/settle/{escrow_uid}   {"negotiation_id", "buyer_principal", "buyer_evm_address", "chain_name": "anvil"}
  after (a)  POST /api/v1/settle/{escrow_uid}   {"negotiation_id", "buyer_principal", "buyer_evm_address"}
  ```

  `settle_evm` then expresses every Alkahest settle, and "settlement does not restate
  a negotiated term" is true of every domain. It changes one storefront's request
  model in a change that otherwise edits buyers and clients. The same model
  (`ApiCreditsSettleRequest`) names `settlement_mechanism`, which no buyer sends and
  which the controller compares with the accepted Agreement's when it is given; it is
  a second restated term and goes with the first.
- (b) **`settle_evm` gains an optional `chain_name`.** No storefront changes. The
  typed client states a member one domain requires and another refuses, and the
  restated term stays.
- (c) **An API-credit typed settle over `authenticated_request`**, in a package of
  API credits', carrying the member. The shared method stays clean and the
  divergence gets a client of its own.

Recommended: (a). The difference is a defect of one storefront against a permanent
requirement, and against the rule that a value the receiver can derive is not accepted
at all (`docs/guidance/engineering/adversarial-design.md`, "An interface leaves its
sender few choices"). Its fix is small and understood, and it removes a divergence
where (b) and (c) give it a home. No other change removes it:
`kit-owned-storefront-shell` extracts the settle routes over each domain's own settle
hook and is settled to change no wire model. It would move to (c) if the session
holds this change to buyer code alone.

### Q4 — The delivery fields of a settle status

- (a) **The client's `SettleStatusResponse` names what buyers read**:
  `fulfillment_uid`, `connection_details` and `reason` become optional members beside
  `tenant_credentials`.

  ```python
  final = wait_for_settlement(client, reference)      # SettleStatusResponse
  if final.status == "ready":
      show(final.fulfillment_uid, final.connection_details, final.tenant_credentials)
  else:
      fail(final.reason or "provisioning_failed")
  ```

- (b) **Buyers read `extra`.** The model stays as it is and the members buyers depend
  on stay untyped.
- (c) **A typed reader per domain** over the shared response.

Recommended: (a) for a member two or more domains emit; bare metal's status carries
none of the three. The storefront's model of the same response
(`core_storefront.models.settle_models`) is a second declaration that admits further
members without naming them, and bringing the two to one is
`kit-owned-storefront-shell`'s, which settles where the wire models live. The members
are short-lived: `move-settle-out-of-core` replaces this read with the lifecycle read.

### Q5 — Errors and the retry predicate

- (a) **Buyers read the typed error.** A stage catches `StorefrontClientError` and
  `httpx.HTTPError`. The propagation-lag predicate reads the status and the verified
  body, in one copy.

  ```python
  def looks_like_propagation_lag(exc: StorefrontClientError) -> bool:
      detail = str((exc.body or {}).get("detail", ""))
      return exc.status_code == 400 and any(hint in detail for hint in _LAG_HINTS)
  ```

  Error text in a run log changes with the client's message.
- (b) **`core_buyer` translates** a client error into the `RuntimeError` its callers
  catch, with the message they match. Nothing downstream changes, and the predicate
  goes on matching text.
- (c) **(a), and the storefront codes the refusal**: the 400 a settle answers while
  the chain's read lags carries a body `code` the predicate matches exactly. An
  additive response member on the Alkahest settle.

Recommended: (a), with (c) recorded as an unowned gap for the Alkahest stage: a
predicate over message phrases is the fragile part, and (a) at least reads them from
a verified body. Run-log error text is not a form a buyer's state depends on.

### Q6 — Where the heartbeat and fulfillment-read clients live

Neither route has a typed client, and each is served by one domain's storefront. The
heartbeat's request and response models are in `core/storefront`
(`core_storefront.models.deal_models`); the fulfillment reads' are in the bare-metal
storefront's package. A buyer installs neither package.

- (a) **In the domain package both sides install, as typed methods over a transport
  it is handed.** The bare-metal vocabulary package (`domains/bare_metal`) holds the
  fulfillment reads' client and their closed response models. The VM settlement
  package (`domains/vms/settlement`), which both sides install and which holds the
  heartbeat payload's validation, holds the heartbeat's, and the heartbeat's two wire
  models go where the client can import them. Each client takes any object with
  `authenticated_request`, as the seller's lifecycle client does, so neither package
  gains a dependency on the storefront client.

  ```python
  # arkhai_bare_metal
  class FulfillmentReads:
      def __init__(self, client: Transport) -> None: ...
      def status(self, negotiation_id: str, *, request_id: str | None = None) -> FulfillmentStatus: ...
      def access(self, negotiation_id: str, *, request_id: str | None = None) -> AccessDelivery: ...
      def result(self, negotiation_id: str, *, request_id: str | None = None) -> FulfillmentResult: ...

  # buyer cli.py
  FulfillmentReads(storefront_client(deal.seller_url, identity.signer, trust)).result(deal.negotiation_id)
  ```

  The storefront's tests call the same client and drop their dependency on the buyer
  package for these routes.
- (b) **In each buyer package**, rebuilt over `authenticated_request`. Hand signing
  goes; the response models are duplicated or stay unreadable to the buyer, and the
  storefront's tests keep installing the buyer.
- (c) **A method on the storefront client for the heartbeat**, whose models core
  already holds, and (a) for the fulfillment reads. The storefront client then names a
  route one domain serves.

Recommended: (a). It is what `production-code.md` gives a domain that contributes
routes, and it survives `unify-vm-and-bare-metal-storefronts`, after which the
bare-metal package is the contribution that remains. `kit-owned-storefront-shell`'s
open question on a contribution's own routes has a contribution supply contract rows
for them; under (a) those rows and this client sit in one package, and whichever
change lands second writes its half against the other's.

The heartbeat's send time is its request's signed origin, so its method takes a
request ID and relies on the client's memory for a retry.

### Q7 — What each remaining difference converges on

The differences of the Context not settled by Q2 to Q5, with a recommendation each:

| Difference | Production buyer | Typed client | Recommended |
|---|---|---|---|
| Body serialization | `json.dumps`, sorted keys, compact separators | RFC 8785 canonical JSON | The client's. The signature covers the bytes sent, so a storefront accepts either; a buyer's captured request bodies take the client's form from then on |
| A continuation's absent members | omitted | sent as `null` | Omitted. The model treats the two alike, and one is offered |
| A continuation the buyer's policy rejects | `"action": "reject"`, which the route's model does not admit | any string its caller passes | `exit` with the policy's reason; the typed method takes the three actions the model admits. The session first confirms the refusal by a test |
| `buyer_agent_url` on an opening | not sent | sent, empty by default | Not sent unless its caller states one |
| The time a request may take | per call: 60 s for a heartbeat, 30 s otherwise | one value per client | Per client, set by the factory that builds it |
| A transport failure | `RuntimeError` naming the method and URL | the `httpx` error | Q5 |

The session's first work is to compare the two implementations request by request,
on the pattern of this table, and list any difference not here.

### Q8 — What the SSH-key rule admits

The rule of D9 has to say what "one OpenSSH public-key line" is.

- (a) **Parse it with the library the tree already uses.** `cryptography`'s
  `load_ssh_public_key` is in every buyer's environment through the identity kit, and
  the provisioning service's Ansible connection settings already hold a configured
  key to it (`provisioning/compute/ansible/src/compute_provisioning_ansible/connection.py`).
  The rule accepts a single line that the loader parses and that names the type it
  parses to, and refuses anything else.

  ```text
  ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI… alice@laptop            accepted
  -----BEGIN OPENSSH PRIVATE KEY----- …                           refused: private-key material
  ssh-ed25519 AAAAC3… alice@laptop\nssh-rsa AAAAB3… alice@old     refused: more than one line
  command="…" ssh-ed25519 AAAAC3…                                 refused: not a bare key line
  ~/.ssh/id_ed25519.pub                                           refused: a path, not a key
  ```

  The key types admitted are the loader's. Which those are in the pinned version,
  security-key types among them, is checked in the session.
- (b) **A structural check of the buyer's own**: one line of a type, a base64 blob
  and an optional comment, the type one of a stated list, and the blob's embedded
  type equal to the stated one. No reliance on what a library version reads, and a
  second parser of a format a dependency already parses.
- (c) **A prefix check**: one line beginning with a known type. It refuses a private
  key and admits a truncated or corrupt one.

Recommended: (a), with the admitted types stated in the requirement as a list the
test holds the loader to, so that a library upgrade cannot widen it silently. Three
details go with it: a private key is recognised and named before parsing, by its PEM
armour; the rule is one function in a package both compute buyers install; and the VM
buyer's file fallback passes through it like any other source.

### Q9 — The shape of the seller's lifecycle methods

- (a) **A method per command kind**, each with that command's own arguments, as
  `notice` has today.

  ```python
  seller.delivery_end(negotiation_id, operation_key="end-1", request_id=rid)
  seller.append(negotiation_id, operation_key="append-1", payload=items, request_id=rid)
  ```

- (b) **One `submit`** taking a `LifecycleCommand`, beside `read` and `list`, with
  `notice` kept as the one named convenience.

  ```python
  seller.submit(LifecycleCommand(negotiation_id="deal", kind="append",
                                 operation_key="append-1", payload=items), request_id=rid)
  ```

Recommended: (b). The command model is already the contract and already validates
each kind's members, the buyer's client has the same split between a typed message
and a method that sends it, and a new kind then needs no client change. Which kinds
an administrator may submit over the route, as against those the seller half issues
itself, is read from the route service in the session and stated with the method.

### Q10 — The buyer lifecycle client's own signed transport

`LifecycleClient` is a typed client, so D1 holds of it. It is also a third signing
and verifying implementation with a request memory of its own. It keeps the exact
signed records and response bytes of an end receipt, which `authenticated_request`
does not return to its caller.

- (a) **Out of scope, recorded as an unowned gap.** The lifecycle client stays as it
  is.
- (b) **Rebuilt over the storefront client's transport here**, with
  `authenticated_request` gaining a way to hand its caller the signed records.

Recommended: (a). The capture a storefront client is constructed with already
receives both records, so (b) may be small, but it changes the package
`move-settle-out-of-core` builds on and is not needed to delete `core_buyer`'s
transport.

### Q11 — What is owed to a release

Read from the release tags `marketplace-v0.4.0`, the newest, and `market-cli-v0.5.0`
with the three patch tags after it, the last of the buyer CLI's own series.

- **Requests.** A 0.4.0 buyer and a storefront on this branch cannot exchange a
  request, in either direction: they sign different profile versions. A
  `market-cli-v0.5.x` CLI signs with headers no storefront since has read. No request
  form this change touches is shared with a released counterpart, so none owes a
  path. A released client is in any case not owed compatibility with a later
  storefront, provided the client shipped with that storefront reads everything it
  serves (`docs/guidance/repository/package-versions.md`, "Compatibility is owed to
  what a release has shipped"); this change's buyer and storefront ship together,
  and Q2 to Q4 keep that true.
- **If a release is tagged from `main` before this change lands**, it carries the
  forms of the Context: a buyer that sends the selection inside the proposal and
  `chain_name` on an API-credit Alkahest settle, and storefronts that accept both
  opening spellings and, for API credits, require `chain_name`. Then:

  | Pair | Q2 (b) | Q3 (a) |
  |---|---|---|
  | This change's buyer, that release's storefront | works: the storefront accepts both spellings | an API-credit Alkahest settle is refused: the chain is required |
  | That release's buyer, this change's storefront | works: the merge stays | works if the model ignores the member, refused by name if it forbids it |

  The rule owes neither pair a path: buyers upgrade their clients with the
  storefront, and the buyer shipped with this change's storefront reads everything it
  serves. The session decides whether Q3 (a) lands as a refusal by name, as the VM storefront's
  model does, or accepts and ignores the member for one release, and records the
  choice with the version bump.
- **State.** A buyer's run logs and evidence store are state a user holds, and state
  owes roll-forward. This change is settled to change no run-log event and no
  evidence record's form: a run a released buyer started resumes under this change's
  buyer as it does today. The session confirms it for the two places the transport
  touches state: the request and response records a capture receives, which the typed
  client hands over in the same form, and Q7's body serialization, which changes the
  bytes of newly captured requests and no stored one.
- **Packages.** `arkhai-core-buyer` drops exported names and takes a minor version;
  each buyer domain moves its lower bound. `arkhai-core-storefront-client` and
  `arkhai-kit-deal-lifecycle-client` gain members and take a minor version.

### Q12 — Provisional answers

Each follows from something settled or from the nearest precedent, and is confirmed
or moved in the design session.

- **Requirements, their deltas written once Q1 to Q8 settle.** `buyer-orchestration`
  gains one requirement, that a production buyer reaches a storefront route only
  through its typed client and builds no route path, body or signature itself, with
  scenarios for a negotiation, a settle and its retry under one request ID, and a
  domain-contributed read. "An approved payment deal is handed off by its domain's
  route" and "The typed client settles Agreement deals apart from EVM deals" come to
  describe production and are not reworded. "EVM settlement is the typed client's
  separate call" is modified only if Q3 changes what the call carries. Four
  requirements are added for D9: the SSH-key rule, the demand validated before a run
  starts, `result` and `access` decoded against closed models, and one run shape.
  Under Q1 (c), which changes when a buyer resolves publisher trust, the session
  finds and modifies the requirement that states it. `deal-lifecycle` gains no
  requirement for D7: the typed client is how the integration-test rule is met, and
  the capability's companion describes the package. `move-settle-out-of-core` plans
  to modify the same settle requirements and follows this change.
- **Test levels.** A typed method is proven at integration level against the
  storefront application that serves its route, through the canonical client, with an
  exact-retry case under one request ID. A buyer command is proven by driving the
  command in process, its `storefront_client` factory returning the typed client over
  that application, so that a production buyer and a storefront meet in a test. The
  negotiation loop's policy behaviour stays unit-tested against a fake of the client.
  The SSH-key rule and the demand's validation are unit tests of the helper, with the
  refusing cases. No lane scenario is added; the lanes already run each buyer.
- **Placement.** The SSH-key rule is one function in the compute family's vocabulary
  package (`domains/compute`), which both compute buyers install. The propagation-lag
  predicate is one function beside the buyer's Alkahest settle stage.
- **Unowned gaps.** A storefront's own refusal of private-key material (D9) is
  recorded in the change index now. Three more are recorded when the question that
  produces each is settled as recommended: the storefront's merge of the two opening
  carriers (Q2), a body code on the propagation-lag refusal (Q5) and the lifecycle
  client's separate signed transport (Q10).
- **Documents.** `openspec/specs/buyer-orchestration/architecture.md`,
  "Identity-first execution", describes the buyer's one transport;
  `docs/guidance/repository/test-placement.md` names every buyer CLI as having the
  factory shape; the VM heartbeat test's module docstring loses its note of debt.

### Q13 — Implementation cadence

Recommended: four rounds, each one or two sessions. First, the typed client's
additions (Q1, Q2, Q4) and the seller's lifecycle methods (D7), with their
integration tests; nothing in production changes. Second, the settle family in core
and the VM and API-credit buyers, with Q3 and Q5, and those buyers' tests onto
factories. Third, negotiation: the loop over the typed client, the opening's
spelling, and the remaining rows of Q7, after which `_authenticated_json` has no
caller and goes. Fourth, the two domain-contributed clients (Q6) and the four
behaviours of D9, which share the bare-metal buyer's `cli.py`. D8's tests are
rewritten in the round that touches their command module; how many test files beyond
the seventeen replace a library name is counted when the first round is planned.

## Verification

Provisional levels are in Q12. The acceptance is that no production buyer code builds
a storefront URL, body or signature, shown by `core_buyer`'s transport being gone and
by each buyer command passing in process against the storefront application that
serves it, and that the VM, bare-metal and API-credit lanes pass with the buyers so
built. Nothing here is proven on a real host (D11).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 a production buyer reaches a storefront through typed clients alone | `openspec/specs/buyer-orchestration/spec.md`, the added requirement; `openspec/specs/buyer-orchestration/architecture.md`, "Identity-first execution" |
| D2 the settle routes migrate here | `openspec/specs/buyer-orchestration/spec.md`, "An approved payment deal is handed off by its domain's route", "EVM settlement is the typed client's separate call", "The typed client settles Agreement deals apart from EVM deals" |
| D3 the calling side of one contract per route | None: the change index's campaign records the filing, and `docs/guidance/engineering/implementation.md`, "Route contracts and their HTTP binding", states the rule |
| D4 no change gates this one | None: the change index's "Depends on" records it |
| D5 what is already delivered is not this change's | None: `contact-exchange-settlement`, `buyer-orchestration` and `marketplace-identity` already hold each item |
| D6 buyer commands use the synchronous client | None: a convention of the buyer commands' code |
| D7 the seller's typed lifecycle clients name every command and take a request ID | `openspec/specs/deal-lifecycle/architecture.md`, "Package and counterpart boundaries" |
| D8 buyer command tests replace their module's own factories | `docs/guidance/repository/test-placement.md`, "Unit tests" |
| D9 four buyer command behaviours | `openspec/specs/buyer-orchestration/spec.md`, four added requirements |
| D10 bare metal's share stays | None: `unify-vm-and-bare-metal-storefronts` records that it leaves the buyer alone |
| D11 no real host or GPU | None: it says what evidence is not owed |
