# Buyer Orchestration Specification

## Purpose

Define registry fan-in, domain plugins, policy-driven negotiation, aggregation, settlement, and run recovery.

## Requirements

### Requirement: Plugin-composed buyer CLI
The core `market` CLI MUST discover domain plugins through entry-point metadata and let each plugin register namespaced verbs without core importing the domain.

#### Scenario: A domain plugin is installed
- **WHEN** the buyer CLI starts
- **THEN** the plugin's verbs are registered without the core package importing that domain

### Requirement: Linear buy orchestration

A buy run MUST compose discovery, candidate filtering/aggregation, negotiation and the domain-owned selected settlement hook, and persist results needed for inspection and recovery. Core MUST dispatch using the exact accepted Agreement's mechanism through the buyer-role table, not escrow-proposal presence. The selected stage owns its actor sequence and kit-specific prerequisites.

#### Scenario: Settlement response is lost

- **WHEN** the run log contains accepted terms and a deal reference
- **THEN** recovery inspects or resumes that Agreement's same table entry and operation without renegotiating a second agreement

### Requirement: Fresh and resumed buyers use the same stage declaration

A domain's buy, settle-from-run and resume surfaces MUST use the same buyer-role table. Stages MUST receive exact accepted Agreement bytes, opaque settlement data and the recorded profile signer. Selection prerequisites and acceptance validation specific to a mechanism MUST be owned by its entry, and core MUST NOT require an escrow proposal or buyer-first action.

#### Scenario: Payment buy has a stray escrow field

- **WHEN** the accepted Agreement selects a declared payment stage and the outcome also contains an escrow proposal
- **THEN** dispatch still selects the payment entry solely from the Agreement and never creates an Alkahest escrow

#### Scenario: Alkahest proposal is missing

- **WHEN** the accepted Agreement selects Alkahest but its outcome lacks the required proposal
- **THEN** the selected Alkahest entry refuses its own malformed input without core choosing a different mechanism

#### Scenario: Current priority changes before resume

- **WHEN** a buyer resumes a recorded accepted Agreement after another mechanism becomes first priority
- **THEN** it uses the recorded mechanism, exact accepted inputs, profile principal and established operation identity

#### Scenario: Role entry is absent

- **WHEN** the recorded Agreement's mechanism cannot resolve in the domain's buyer-role table
- **THEN** the command reports unsupported accepted work before wallet, payment or seller mutations

### Requirement: Buyer evidence is separate from private delivery

Buyer settlement progress MUST retain its recorded opaque settlement reference, exact accepted Agreement bytes and domain settlement data for recovery. Delivery results and credentials MUST remain in the domain's authenticated result handling and MUST NOT be substituted for accepted settlement state or persisted as public run evidence. A buyer that receives a bearer credential MUST keep its secret in a private buyer credential store and MUST record in the run log only the credential's non-secret fields and the store's reference; no run-log event, including a recorded seller status body or an error's text, MAY carry the secret, and no error the buyer prints MAY quote a seller's response body. Seller delivery authorization remains the storefront's verified SettlementEvidence, not buyer-local progress.

#### Scenario: Buyer retrieves a delivered API key

- **WHEN** the buyer retrieves a grant after settlement has completed
- **THEN** buyer recovery retains the accepted settlement reference while the bearer credential uses the private result boundary and stays out of the run log

#### Scenario: Private delivery accompanies a settlement status

- **WHEN** an authenticated settlement response carries status and private delivery fields
- **THEN** progress observers receive only public status, the private result remains available to its authenticated caller and no private delivery field enters the run log

#### Scenario: A delivered secret is stored privately

- **WHEN** a settlement delivers a bearer credential with its secret
- **THEN** the secret is written to the buyer's private store and the run log records `credentials_delivered` with the key ID, base URL, balance, the service name when the delivery names one, and the store reference, and no secret

#### Scenario: A seller status body carries the secret

- **WHEN** a polled or terminal seller status recorded in the run log carries the delivered credential
- **THEN** the recorded body holds the credential without its secret

#### Scenario: A seller's error response carries the secret

- **WHEN** the seller answers a settlement call with an authenticated error whose body carries the delivered credential
- **THEN** the run log and the command's output name the call and its status and carry neither the body nor the secret

### Requirement: Domain-owned negotiation surface
Domain buyer adapters MUST own settlement compatibility checks and CLI parameters, negotiation policies MUST own opening and per-round decisions, and the core MUST deliver policy inputs without interpreting schema-specific fields.

#### Scenario: Listing has no compatible settlement tuple
- **WHEN** the selected buyer policy rejects every advertised tuple
- **THEN** the buyer reports no compatible format rather than negotiating malformed terms

### Requirement: Policy-specific opening constraints
Buyer role documentation MUST expose any configured policy constraint that can terminate negotiation before a counter-round. For the current maximizing bisection policy, an explicit opening below the seller's advertised primary rate is unsupported; the default listed-price policy opens at that rate.

#### Scenario: Buyer chooses a bisection opening
- **WHEN** a buyer explicitly configures the maximizing bisection policy
- **THEN** role guidance tells the buyer to choose an initial price at least as high as the listing's advertised primary rate

### Requirement: Schema-opaque aggregation
Core aggregation control flow MUST order and select candidates through registered policies without embedding domain or settlement-kit price vocabulary.

#### Scenario: Alkahest price ordering is requested
- **WHEN** a registered Alkahest aggregation policy is selected
- **THEN** kit code interprets price fields while core applies the resulting ordering

### Requirement: Domain-provided buyer integration
The core buyer role MUST obtain domain command registration, provision-terms construction, negotiation policy hooks, and fulfillment-result decoding through the selected market-domain contract rather than concrete-domain imports or name-based branches.

#### Scenario: Buyer invokes a domain command
- **WHEN** a discovered domain command constructs a purchase request
- **THEN** the domain hooks produce versioned provision terms, the core runs schema-opaque orchestration, and the domain decodes the terminal result

#### Scenario: Core runs without a concrete domain
- **WHEN** no domain plugin is installed
- **THEN** generic discovery and diagnostic commands remain available while domain purchase commands are absent

### Requirement: Shared domain conformance suite
Every shipped buyer domain plugin MUST pass one contract suite covering identity, command registration, terms construction, policy integration, and result decoding.

#### Scenario: Domain integration changes
- **WHEN** VM, bare-metal, or API-credit buyer integration is modified
- **THEN** the shared conformance suite runs against that implementation in addition to its domain-specific behavior tests

### Requirement: Policy-constrained settlement preference

Buyer orchestration MUST apply buyer-policy preference only to settlement candidates that
already satisfy compatibility and active chain/token constraints. A policy MUST NOT select
or introduce a candidate outside that set, and invalid policy output MUST fall back or fail
actionably without bypassing compatibility.

#### Scenario: Several compatible candidates remain

- **WHEN** noninteractive orchestration has several compatible settlement candidates and
  policy returns a valid preference
- **THEN** orchestration selects according to that preference before balance-based or
  deterministic default fallback

#### Scenario: Policy returns an unknown candidate

- **WHEN** policy output references a settlement tuple not present in the constrained input
  set
- **THEN** orchestration rejects that output and does not submit settlement using the
  unknown tuple

#### Scenario: Interactive choice is requested

- **WHEN** the buyer explicitly requests interactive selection among compatible candidates
- **THEN** the user's valid choice remains authoritative rather than being silently replaced
  by policy preference

#### Scenario: Zero or one candidate remains

- **WHEN** compatibility filtering leaves zero or one candidate
- **THEN** orchestration respectively reports no valid settlement choice or uses the sole
  candidate without requiring a preference decision

### Requirement: Mechanism-neutral constrained preference

Buyer orchestration MUST normalize legacy escrow entries and settlement options into immutable preference candidates only after installed/enabled compatibility and authoritative resource constraints. Explicit repeatable settlement clauses MUST be evaluated in command order before configured-policy ranking, and every predicate in one clause MUST match the same advertised option. Policy output MUST NOT introduce an unadvertised or incompatible choice. When no explicit clause is supplied, configured mechanism priority remains the pre-acceptance policy input.

#### Scenario: Buyer requests Arkhai payments
- **WHEN** a Arkhai payment clause and supported asset leave several payment options
- **THEN** buyer policy ranks only those matching payment options and exact deterministic fallback applies if it expresses no preference

#### Scenario: Buyer selects Alkahest
- **WHEN** an Alkahest clause or interactive choice selects an existing compatible Alkahest option
- **THEN** the existing escrow creation/submission path and run-log fields remain unchanged and no payments API is called

#### Scenario: Several clauses match
- **WHEN** more than one explicit settlement clause has compatible candidates
- **THEN** the earliest matching clause wins before configured mechanism priority and no later clause is considered after acceptance

### Requirement: Buyer normal path consumes two DSLs

Domain purchase commands MUST accept one resource-query DSL input and zero or more settlement-clause DSL inputs. Resource filtering MUST complete before settlement compatibility, clause ordering, negotiation policy, and any mechanism-specific prerequisite resolution. Removed convenience flags MUST NOT remain as hidden aliases or alternate precedence layers.

#### Scenario: Resource matches have no settlement match
- **WHEN** the resource query returns listings but the buyer has not enabled any mechanism advertised by those listings
- **THEN** the command reports a settlement incompatibility rather than claiming that the registry returned no resource listings

### Requirement: Buyer mechanism utilities are namespaced

Raw mechanism-specific setup, inspection, and mutation commands MUST live below a
`settlement <mechanism>` command group: `market settlement <mechanism>` at the root for a
domain whose plugin registers its group there, or `market <domain> settlement <mechanism>`
below the domain's own command, so that no two installed domains register one root
`settlement` group. Payment approval is an internal accepted-run step, not payer-profile
administration. Normal `market buy`, `market settle`, resume, and accepted-obligation
lifecycle commands MUST derive mechanism inputs from the selected option, persistent buyer
profile, and accepted run and MUST NOT accept chain-, token-, provider-, raw payer-ref-, or
browser-specific override flags.

#### Scenario: Accepted Alkahest run is resumed

- **WHEN** `market settle --from <run>` resumes Terms containing an Alkahest obligation
- **THEN** the command derives chain, token, decimals, and escrow identity from accepted state and typed configuration without legacy override flags

#### Scenario: A domain's mechanism utilities sit below its own command

- **WHEN** the bare-metal buyer plugin is installed
- **THEN** its contact-exchange utilities are `market bare-metal settlement contact`, and it
  registers no root-level `settlement` group

### Requirement: No payment mutation before accepted terms

Discovery, filtering, preference, and proposal construction MUST use advertised options and local configuration only. Mandate approval MUST NOT occur until exact seller-accepted Agreement bytes and settlement data are durably recorded.

#### Scenario: Negotiation exits before acceptance

- **WHEN** the buyer declines, times out, or reaches a pricing limit
- **THEN** it creates no payment transaction or domain delivery operation

### Requirement: Identity-first buyer orchestration

The core buyer role MUST receive one injected marketplace signer for discovery-authenticated actions, negotiation, storefront settlement, heartbeat, and recovery. The signer-provided buyer identity MUST be the exact canonical `{scheme, identifier}` principal; identifier equality under a different scheme MUST NOT authorize the buyer. Core orchestration MUST resolve wallet and chain settings only when the selected domain or settlement adapter declares an EVM effect, and it MUST NOT name or pass private-key strings through schema-opaque orchestration.

#### Scenario: Buyer chooses Arkhai payments

- **WHEN** an Ed25519 buyer selects a compatible `arkhai.payments.v1` option
- **THEN** core negotiation and settlement use that signer while wallet, chain, RPC, token-balance, and gas checks are not invoked

#### Scenario: Buyer chooses Alkahest

- **WHEN** the selected obligation requires an Alkahest transaction
- **THEN** the Alkahest adapter separately resolves and validates its EVM wallet and chain inputs before the chain effect

### Requirement: Buyer recovery binds public principal

Buyer run logs MUST persist the exact canonical `{scheme, identifier}` public principal, signature-contract version, settlement obligation/operation identities, and domain state needed to resume, but MUST NOT persist private signing material. A recovery command MUST fail closed unless the available signer matches the recorded principal or an active replacement authorized by a completed rotation.

#### Scenario: Another signer resumes a run

- **WHEN** a valid signer whose principal is not authorized for the recorded buyer attempts recovery
- **THEN** the buyer refuses to continue or submit a settlement mutation

### Requirement: Buyer consumes common settlement preference

Buyer orchestration MUST filter advertised options by installed/enabled mechanisms and use the canonical configured priority as policy input before accepted Terms. It MUST resolve mechanism-specific prerequisites only after a concrete option is selected and MUST NOT treat priority as permission to switch an accepted obligation.

#### Scenario: Arkhai payments is preferred

- **WHEN** a compatible Arkhai payment and Alkahest option are both advertised and `arkhai.payments.v1` is first in buyer priority
- **THEN** the buyer policy may select Arkhai payments without resolving wallet, chain, RPC, token, or gas inputs

#### Scenario: Preferred option is incompatible

- **WHEN** the first-priority mechanism has no compatible advertised option
- **THEN** policy may evaluate the next configured mechanism before negotiation acceptance, but it does not rewrite a seller option or invent fallback after acceptance

### Requirement: Buyer config template is role-appropriate

Generated buyer configuration MUST use the shared `[Settlement]` vocabulary while omitting seller-only publication, authority administration, onboarding, and provider fields. Mechanism-specific buyer constraints MAY appear only in the owning typed subsection.

#### Scenario: Payments-only buyer initializes configuration

- **WHEN** the user generates an Ed25519 payment buyer config
- **THEN** the output contains profile-store and settlement preference inputs but no private identity or wallet/chains

### Requirement: Core owns profile selection and signer injection

The core `market profile` surface MUST provide create, import, list, show, select, rotate, retire, and delete without requiring a domain plugin. Fresh domain commands MUST receive one resolved selected-primary signer plus safe immutable profile context. Recovery commands MUST receive the exact signer recorded by profile UUID and canonical principal in the run, regardless of current selection.

Every buyer plugin MUST declare `core.resolved-buyer-identity.v1`; plugin discovery MUST fail before command registration when the contract is absent. Plugins MUST NOT read `[Identity]`, resolve a raw marketplace credential, or add a fallback provider.

#### Scenario: Selection changes between fresh and resumed work

- **WHEN** a new profile is selected after a run was accepted
- **THEN** a fresh run uses the new primary signer while `--from` resolves the accepted run's retained profile and principal

#### Scenario: No profile is selected

- **WHEN** a fresh buyer command starts without one selected active profile
- **THEN** it fails before discovery, negotiation, settlement, or a domain-specific effect

### Requirement: Buyer configuration references profiles without secrets

Generated buyer configuration MUST reference the XDG profile store and credential-provider setup workflow, reject direct legacy `[Identity]` and raw secret aliases, and keep optional wallet/chain settings independent.

#### Scenario: Headless configuration is generated

- **WHEN** strict file or explicit environment credential storage is selected
- **THEN** output contains only the provider kind, bounded locator guidance, and profile commands, never the resolved signing value

### Requirement: Payment buyers preserve accepted state

VM, bare-metal, and API-credit buyers selecting `arkhai.payments.v1` MUST retain exact Agreement bytes, the advertised option, opaque settlement selection parameters, and seller-derived `settlement_data`. Resume MUST reuse that accepted state and transaction identity, not current priority or an incomplete reconstructed listing.

#### Scenario: Payment buyer resumes after approval

- **WHEN** the accepted run is resumed after an approval acknowledgement is lost
- **THEN** it validates and reuses the same mandate and transaction, then retrieves or resumes the same domain result without renegotiation

#### Scenario: Bare-metal buyer retrieves access

- **WHEN** the recorded buyer retrieves an active selected-site lease result
- **THEN** authenticated transient access coordinates are delivered separately from public payment state and never enter the run log

#### Scenario: API-credit buyer retrieves a grant

- **WHEN** a verified payment has issued credits but the buyer did not observe credentials
- **THEN** it retrieves the same grant through the authenticated seller boundary rather than approving or issuing again

### Requirement: An approved payment deal is handed off by its domain's route

After approval, a buyer MUST send `commit` through the buyer half with the negotiation ID and transaction ID on a VM or bare-metal deal, and MUST settle with `settle_agreement` on an API-credit deal. Marketplace requests MUST use the recorded profile signer and storefront trust, independently of payment credentials.

#### Scenario: A bare-metal buyer hands off an approved deal

- **WHEN** a buyer has approved the mandate of a bare-metal Arkhai payments deal
- **THEN** it sends `commit` through the buyer half with the negotiation ID and the transaction ID, signed by its recorded profile signer

### Requirement: Payment buyers approve and settle by negotiation

The buyer MUST supply its Arkhai account as `payer_account`, verify that the mandate is the mechanism's derivation of the negotiated Agreement, including its authorities, the dispute authority's account from the option, each part's holds and terms, validate it against local payment policy, approve with owner-scoped WorkOS credentials, and poll the deterministic transaction ID.

#### Scenario: Payment and marketplace credentials stay separate

- **WHEN** a payment buyer approves a VM mandate and then sends `commit`
- **THEN** the approval uses the owner's WorkOS credential, and the `commit` is signed by the recorded profile signer

#### Scenario: A mandate grants the seller an unentitled stop

- **WHEN** a mandate lists the payee as a stop authority while the selected option entitles only the payer
- **THEN** the buyer refuses to approve it

### Requirement: EVM settlement is the typed client's separate call

EVM settlement MUST be the typed storefront client's separate `settle_evm`, so EVM arguments never appear on the agreement path. Both settle calls MUST use the settle route contract, and the storefront MUST dispatch on the accepted Agreement's mechanism.

#### Scenario: A buyer settles an escrow deal

- **WHEN** a buyer settles an accepted Alkahest deal through the typed client
- **THEN** it calls `settle_evm` over the settle route contract, and the storefront dispatches the request by the accepted Agreement's mechanism

### Requirement: The typed client settles Agreement deals apart from EVM deals

The typed storefront client MUST settle an Agreement-settled deal with `settle_agreement(negotiation_id)` only where the domain has no buyer lifecycle route, which sends only the negotiation ID and the signer's principal; where the route exists the lifecycle client's `commit` replaces it.

#### Scenario: A buyer settles a payments deal through the typed client

- **WHEN** a buyer settles an accepted Arkhai payments API-credit deal with `settle_agreement`
- **THEN** the request carries the negotiation ID and the buyer's principal and no EVM fields

#### Scenario: A buyer commits a VM payments deal

- **WHEN** a buyer has approved the mandate of a VM deal
- **THEN** it sends `commit` through the lifecycle client, not `settle_agreement`

### Requirement: Agreement-settlement responses are strict on both sides

The client MUST refuse an agreement-settlement or refund response missing a required field, and each storefront MUST validate its payment payload through the core response models before returning it.

#### Scenario: A drifted settlement response is refused

- **WHEN** an agreement-settlement or refund response omits a required field
- **THEN** the client raises a storefront client error rather than returning a partial result

### Requirement: Negotiation opens from the selected advertised option

When a domain's buyer hook selects a settlement option, buyer orchestration MUST resolve that selection to the option the listing advertises before negotiating, and MUST give that option's rate and acceptance contract to the negotiation policy and to settlement revalidation. A selection that resolves to no advertised option MUST end that candidate's attempt before revalidation and without contacting its seller.

#### Scenario: A listing advertises differently priced options

- **WHEN** a buyer selects a listing's payment option and the listing also advertises an escrow option at another rate
- **THEN** negotiation opens with the payment option's mechanism and option ID, at an amount derived from the payment option's rate

#### Scenario: A selection names nothing the listing advertises

- **WHEN** a hook's selection names a mechanism or option ID absent from the listing's advertised options
- **THEN** the candidate's attempt exits as `unadvertised_settlement_selection`, and no negotiation is opened with its seller

### Requirement: The match cap counts candidates the buyer can settle with

A buy command's limit on the matches it tries MUST count only candidates with a usable settlement choice: a candidate with none MUST NOT take one of the tries.

#### Scenario: Some discovered listings cannot be settled with

- **WHEN** a buyer limits a purchase to N matches and some earlier discovered listings advertise no option the buyer can use
- **THEN** the buyer negotiates with up to N listings that do, and no unusable listing takes one of the N tries

### Requirement: Credit purchases stop selecting at the match cap

`market credits buy` MUST choose settlement for discovered listings in discovery order and stop once its match limit's worth of usable candidates is found, so no buyer is prompted, and no settlement prerequisite is read, for a listing past the limit.

#### Scenario: More usable listings are discovered than the limit

- **WHEN** a credit buyer limits a purchase to N matches and more than N discovered listings have a usable settlement choice
- **THEN** selection evaluates no listing after the Nth usable one

### Requirement: A buyer funds only what it derives

A buyer MUST fund an Alkahest escrow only from terms it derives itself, through its
domain's mechanism hooks, from its accepted proposal or selection and the release
condition the selected listing advertised, and MUST NOT fund terms a seller supplied.
The buyer MUST require the seller's accept reply to carry a settlement plan, and its
derivation to equal the plan's obligation before funding, on every path that funds an
escrow, through the plan check its domain supplies; a reply carrying none MUST be refused
before funding, naming `seller_plan_missing`. A buyer MUST record the selected listing's
advertised release conditions in its run-log at acceptance, and a resumed run MUST derive
the escrow from its recorded accepted proposal and those recorded conditions, at the
recorded Agreement's exact amount, and hold it to the recorded seller plan. A resumed run
whose run-log predates the recorded conditions and records no escrow MUST NOT fund one: it
MUST end naming that the run was accepted before release conditions were recorded.

#### Scenario: A seller's plan names another recipient

- **WHEN** a seller's accept reply carries a plan whose release condition pays a recipient
  other than the one its listing advertised
- **THEN** the buyer creates no escrow and ends the run naming the mismatch

#### Scenario: An API-credit buyer proposes an escrow

- **WHEN** an API-credit buyer's escrow proposal is accepted
- **THEN** the buyer derives the escrow, checks it against the seller's plan, and funds
  its own derivation

#### Scenario: A seller's accept reply carries no plan

- **WHEN** a seller accepts an Alkahest escrow and its reply carries no settlement plan
- **THEN** the buyer creates no escrow and ends the run naming `seller_plan_missing`

#### Scenario: A run is resumed with only an accepted proposal

- **WHEN** a buyer resumes a run whose run-log holds the accepted proposal, the Agreement,
  the seller's plan, and the listing's recorded release conditions, but no escrow and no
  started escrow creation that may have funded one
- **THEN** it derives the escrow from the accepted proposal and the recorded conditions at
  the Agreement's exact amount, requires it to equal the seller's plan, and creates it,
  rather than refusing

#### Scenario: A run-log predates recorded release conditions

- **WHEN** a buyer resumes a run whose run-log holds an accepted proposal and seller terms
  but no recorded release conditions and no escrow
- **THEN** it creates no escrow and ends the run naming that it was accepted before
  release conditions were recorded

### Requirement: Two domains may not register one root command

The core buyer application MUST refuse at startup when two installed domain plugins
register the same root-level command name, naming both domains and the command, rather
than letting the later registration replace or shadow the earlier one.

#### Scenario: Two plugins register `settlement`

- **WHEN** the buyer CLI starts with two installed domain plugins that each register a
  root-level `settlement` command group
- **THEN** it refuses to start, naming the command and both domains

#### Scenario: Bare metal's settlement commands are namespaced

- **WHEN** the buyer CLI starts with the VM and bare-metal plugins installed
- **THEN** it starts, VM's settlement commands are at the root, and bare metal's are
  under `market bare-metal settlement`

### Requirement: The buyer's end is backed by its own stop or a case

The buyer half MUST stop at the payment authority first through the payment adapter. If payments is unknown/unreachable, it MUST journal its stop and retry under the same key, and billing runs until the stop lands. The storefront MUST NOT be relied on to stop billing ([`adversarial-design.md`, "No party's protection depends on its counterparty"](../../../docs/guidance/engineering/adversarial-design.md#no-partys-protection-depends-on-its-counterparty)). It MAY additionally file delivery_end(cause=payer) with the signed request and receipt's SignedDeliveryEndClaim as concurrence, retaining any other evidence. Rate stop sequencing MUST follow canonical rate buyer-end servicing.

#### Scenario: The payment authority is down

- **WHEN** a buyer requests an end while payments is unreachable
- **THEN** the buyer journals its stop and retries it under the same key, sends end_delivery without at, retains the signed receipt if obtained, and may file a delivery_end case with receipt concurrence for automatic ruling under the mapping/time/replay guards, or triage without it, without claiming billing has stopped

#### Scenario: Both authorities are down

- **WHEN** the storefront acknowledges surrender while both authorities are unreachable
- **THEN** the buyer retains receipt evidence and journals its case for retry; delivery, stop and case progress remain distinct

### Requirement: Buyer end claims preserve their evidence basis

The buyer half MUST use the acknowledged receipt, else keep observed time as contested evidence. Uncertain surrender MUST retry its original key before filing unless the caller explicitly contests. A selected non-surrender end MUST suppress automatic payer filing. A matching receipt's SignedDeliveryEndClaim MUST be Filing.concurrence. Without valid payee agreement it MUST report triage; receipt-backed claims MUST obey authority mapping/time/replay guards. Surrender MUST NOT erase priced notice.

#### Scenario: No receipt is available

- **WHEN** the buyer files delivery_end without a seller acknowledgement
- **THEN** its kept observation is a contested claim for a person to rule

### Requirement: A buyer end filing survives an absent dispute authority

A `delivery_end` filing the dispute authority cannot receive MUST be journaled and retried under its idempotency key.

#### Scenario: A retry after restart

- **WHEN** the buyer half restarts with a journaled, unacknowledged `delivery_end` filing
- **THEN** it files under the same idempotency key and the authority records one case

### Requirement: Compute buyers end delivery through the canonical lifecycle client

The VM and bare-metal buyer end commands MUST end a deal through the buyer half's `end`, with the accepted buyer's profile signer and storefront trust, and its once-only end MUST use the lifecycle client's `end_delivery(negotiation_id)`. The canonical verb is `end` in both domains — `market end` and `market bare-metal end` — registered from the buyer half's shared command, not a domain-only transport, so both take the same options and print the same result: the end's progress, the storefront's delivery read and whether capacity is released. `market bare-metal teardown` MUST remain a deprecated alias of `market bare-metal end` for one release: it prints a notice naming `end`, ends the deal as `end` does, and keeps the output its callers parse — the end's progress alone, exiting 0.

#### Scenario: A bare-metal buyer tears down

- **WHEN** the buyer runs `market bare-metal end` for its committed deal
- **THEN** it uses the same authenticated lifecycle client method as the VM end verb and keeps the signed response

#### Scenario: A buyer runs the deprecated teardown

- **WHEN** the buyer runs `market bare-metal teardown` for its committed deal
- **THEN** a notice names `market bare-metal end`, the deal ends exactly as `end` ends it, and the command prints the end's progress alone

#### Scenario: A buyer leaves a reserved deal

- **WHEN** a buyer ends delivery on a `once`-only hosted deal or a current Alkahest deal without a lifecycle payment adapter
- **THEN** it sends `end_delivery` without trying an unsupported payment stop or claiming a refund

#### Scenario: The storefront is down

- **WHEN** a buyer's rate-part stop is accepted but the storefront cannot receive the hint
- **THEN** the command reports the accepted stop and unacknowledged hint separately and does not claim the resource was torn down

#### Scenario: The buyer obtains a site report

- **WHEN** the buyer's lifecycle read returns a site-signed `lease_ended` report
- **THEN** the buyer stores its exact bytes and proof even if it has no independently trusted site identity to verify it, without treating it as a payment authority record

### Requirement: The buyer client keeps and reports its end evidence

The client MUST verify signed responses and keep exact request and acknowledgement envelopes and any site-signed reports returned by lifecycle reads. Progress MUST distinguish delivery acknowledgement, payment-stop outcome and any case.

#### Scenario: An end with an unknown stop

- **WHEN** the storefront acknowledges `end_delivery` and the payment stop's answer is `unknown`
- **THEN** the buyer sees delivery acknowledged, the stop unknown and the filed case, and keeps both signed envelopes

### Requirement: Buyer lifecycle actions go through the buyer half

On VM and bare-metal deals, dispute filing, appending to a case, read, and any payment command the deal's parts offer the buyer MUST go through the buyer half of the lifecycle interface, dispatched by the domain's buyer stage table, without core buyer code binding the lifecycle kits. After a filed dispute the buyer client MUST send a `hint` to the seller.

#### Scenario: A buyer files a dispute on a hosted deal

- **WHEN** a buyer files a dispute on a hosted deal
- **THEN** the case goes to the agreement's dispute authority with the buyer's own credential and its case payload, not to the payments service; filing's outcome is the authority's answer, `accepted` with the case reference and each part's status; and a `hint` follows to the storefront

### Requirement: A bare-metal purchase pays the selected option's total for its duration

The bare-metal `buy` command MUST quote the selected payment option's one time-scaled `amount`
rate, identified by its field, over the requested duration, truncated to whole base units, and
MUST negotiate that quote as the deal's absolute bounds, scaled by no further unit count. A quote
that truncates to zero, and an option charging on any field other than `amount`, MUST be refused
before any request to the seller. Before the mandate is approved, and again inside the negotiation
before an accepted round is kept, the buyer MUST refuse an accepted Agreement whose amount differs
from the quote or whose duration differs from the one requested, and MUST end the run as exited
with that reason, so no approval follows and the run is not left open.

#### Scenario: Half an hour is bought

- **WHEN** a buyer buys 1800 seconds of an option charging 1000000 base units an hour
- **THEN** the buyer negotiates 500000 as both its opening and its ceiling, with a unit count of one

#### Scenario: The seller's Agreement pays another amount

- **WHEN** the accepted Agreement for that purchase names 250000, or another duration
- **THEN** the buyer refuses it, no mandate is approved, and the run ends as exited

#### Scenario: The option charges another field

- **WHEN** a payment option carries a rate on a field other than `amount`, beside its amount
  rate or alone
- **THEN** the command refuses before any negotiation request

#### Scenario: The quote is zero

- **WHEN** a buyer buys 60 seconds of an option charging 1 base unit an hour
- **THEN** the command refuses before any negotiation request

### Requirement: Public signer evidence remains loggable

Buyer run logs MUST preserve protocol evidence whose `signer` is exactly a
validated canonical public `{scheme, identifier}` identity. They MUST continue
rejecting private signer material, signer objects, noncanonical or extended
signer mappings and other secret/provider carriers at every nesting level.

#### Scenario: Delivery end returns a signed claim

- **WHEN** the accepted seller's signed acknowledgement includes a claim with its canonical public signer identity
- **THEN** the buyer logs the evidence unchanged and does not fail after the surrender was accepted

#### Scenario: A public-looking carrier contains a private field

- **WHEN** a signer mapping adds private material or a nested secret/provider carrier
- **THEN** the run log rejects it before writing the event

### Requirement: Buyers approve explicit compute price and end terms

Both compute buyers MUST display the derived product class, quote with unit,
separate setup once charge, initial reserve, maximum term/end, selected horizon,
the delivery deadline as seconds after approval within which the resource is available to the buyer,
payer/payee entitlements, notices, per-stopper and term-end `settles_through`, premature-stop penalty amount/asset/cap, and adjudication/retention terms
before approval.

#### Scenario: On-demand approval

- **WHEN** a buyer approves a payer-only recurring option with a setup once part
- **THEN** the display says on-demand, separately shows setup and recurring charge, and states payer notice and started-period treatment without granting the payee an entitled reclaim right; the display does not claim the mandate enforces that the seller will not preempt, since on-demand gives the seller no stop entry and the buyer's remedy is the penalty and a case over held money
- **AND** it explains stop-then-hint with service through the effective stop, receipt-only immediate surrender, that the storefront cannot stop billing and the buyer's journaled, retried authority stop does, and the optional delivery_end case, automatic with matching receipt concurrence and guards, otherwise triaged

#### Scenario: Payee treatment is displayed faithfully

- **WHEN** a buyer selects an interim spot option with `settles_through: started_period` for both parties
- **THEN** the display says both stops charge the started period, not that seller preemption returns it
- **AND** the display states that the setup charge is owed from approval, not reversed by a payment stop alone, and returned iff delivered=false for either cause in a qualified delivery_end claim

### Requirement: Buyer display separates billing guarantees from cooperation

Both compute buyers MUST distinguish reserve from spend, billing start from observed delivery, and authority guarantees from cooperative seller behavior. A filed case MUST be shown by the authority's per-part `held` / `not_held` answer and MUST NOT be shown as a pending refund. They MUST NOT present reserve-ahead as a dishonest-seller billing cap.

#### Scenario: Reserve is displayed

- **WHEN** a buyer views the selected option's initial reserve
- **THEN** display identifies reserved funds, not a spend floor or a cap on dishonest-seller billing

### Requirement: The buyer refuses seller ends that keep the started period

The buyer's acceptance policy MUST by default refuse an option whose payee entitlement or term end has a `settles_through` other than `last_boundary`, naming the term, and MUST let the buyer waive each refusal through its own per-term waiver, `--allow-charged-preemption` for the payee entitlement and `--allow-charged-term-end` for the term end, as "Each default refusal has its own waiver" gives them.

#### Scenario: A spot option charges the started period on a seller stop

- **WHEN** a buyer with the default policy is offered a spot option whose payee entitlement settles through `started_period`
- **THEN** the buyer refuses the option, naming the payee entitlement's `settles_through`

#### Scenario: A buyer accepts charged seller stops

- **WHEN** a buyer passes `--allow-charged-preemption`
- **THEN** the same option is acceptable, and a charged term end is still refused by name

### Requirement: Default acceptance requires an on-demand seller penalty

Buyer acceptance policy SHOULD refuse an on-demand option without positive early_termination.premature_stop_penalty and a compute option whose mechanism has a lifecycle adapter without `delivery_deadline_seconds`, and MUST expose an explicit buyer waiver for each, as "Each default refusal has its own waiver" gives them; an option without a lifecycle adapter MUST be shown as making no delivery promise rather than refused for lacking one.

#### Scenario: The full policy is enforced

- **WHEN** a default buyer evaluates the on-demand option before approval
- **THEN** Buyer acceptance policy SHOULD refuse an on-demand option without positive early_termination.premature_stop_penalty and a compute option whose mechanism has a lifecycle adapter without `delivery_deadline_seconds`, and SHOULD expose explicit buyer opt-out for each; an option without a lifecycle adapter MUST be shown as making no delivery promise rather than refused for lacking one. Before approval of a setup-bearing option it MUST state that the setup charge is owed from approval, is kept by the seller if the buyer stops, and returns only when the seller never delivered — by the seller's own filing, its signature on the buyer's claim, or a person's ruling on the buyer's evidence. It MUST display the selected value as a ceiling and explain that an unentitled seller end forfeits at most earned amounts still held after unearned-money refunds — at the start of a deal the setup charge, and nothing when nothing is earned and held; it MUST NOT present the penalty as an assured amount; an entitled notice stop pays none. A buyer claim uses the same remedy, mechanically with payee agreement and guards, otherwise through an operator.

#### Scenario: An on-demand option has no penalty

- **WHEN** the buyer uses the recommended default acceptance policy and the on-demand penalty is absent or zero
- **THEN** selection refuses it by name rather than claiming the mandate prevents preemption

### Requirement: Recurring purchase may omit a horizon

Compute buyers MUST permit omitted duration for recurring selections and use the
seller-bound horizon returned in the final accepted terms. Reserved selections
MUST carry a duration: the buyer's, or, for `bare-metal buy` alone, its configured
`default_duration_seconds`, 3600 unless configured. Both domains MUST permit recurring purchases without a
protocol minimum-spend term; setup fees and churn refusal MUST be represented as
seller pricing/policy.

#### Scenario: Unnamed bare-metal horizon

- **WHEN** a buyer selects a bounded bare-metal recurring option without naming duration
- **THEN** the buyer can proceed using its finite bound without a minimum-spend gate

#### Scenario: Missing reserved duration

- **WHEN** a fresh reserved VM selection omits duration
- **THEN** the buyer refuses rather than substituting an hour or listing maximum

#### Scenario: A bare-metal reserved purchase names no duration

- **WHEN** `bare-metal buy` selects a reserved option without a duration
- **THEN** it uses its configured `default_duration_seconds`, 3600 seconds unless configured, shown in the disclosure as the buyer's default, and never applies that default to a recurring option

### Requirement: Both buyer CLIs take a duration in seconds

`market buy`, `market negotiate` and `bare-metal buy` MUST accept `--duration-seconds`; the VM
commands MUST also keep `--duration-hours`. Giving both MUST be an error naming the conflict.

#### Scenario: Both duration flags are given

- **WHEN** a buyer runs `market buy --duration-seconds 3600 --duration-hours 1`
- **THEN** the command refuses before selection, naming both flags

### Requirement: Each default refusal has its own waiver

Both compute buyers MUST offer one waiver per default refusal — `--allow-no-delivery-deadline`,
`--allow-no-penalty`, `--allow-charged-preemption` and `--allow-charged-term-end` — each waiving
exactly its term, with `--allow-unprotected-terms` as shorthand for all four. The foundation's
missing-deadline allowance MUST be set only by the deadline waiver or the shorthand. Every
waiver used, singly or through the shorthand, MUST be recorded in run metadata and named in
the pre-approval disclosure. Codec, capability and authority checks MUST NOT be waivable.
A resumed or recovered run MUST use the waivers its run metadata recorded, and MUST refuse
waiver flags given to the resuming command.

#### Scenario: One term is waived

- **WHEN** a buyer passes `--allow-no-penalty` and selects an on-demand option with no penalty and a charged term end
- **THEN** the penalty refusal is waived, the charged term end is still refused by name, and the run's metadata and disclosure name the one waiver

#### Scenario: A resumed run keeps its waivers

- **WHEN** a VM run started with `--allow-no-delivery-deadline` is resumed with `market settle --from`, and another resume passes `--allow-no-penalty` with `market buy --from`
- **THEN** the first resume's accepted disclosure names `--allow-no-delivery-deadline` from the run's metadata, and the second is refused before any negotiation, naming that waivers apply only to fresh runs

### Requirement: The mechanism supplies the numbers a buyer is shown

Each installed mechanism registration MUST supply
`present_payment(option, requested_duration, accepted_quote)`, returning the quote, a separate
setup once charge and the initial reserve in the quote's asset and minor units, zero meaning
none and null undetermined. The registry MUST check the billing basis and asset and that an
accepted quote is returned unchanged, and MUST refuse a registration with no presenter. Buyers
MUST render these values and MUST NOT parse a mechanism's payment fields themselves.

#### Scenario: A presenter changes accepted money

- **WHEN** a mechanism's presenter returns a quote different from the accepted accessor quote
- **THEN** the registry refuses the presentation before any display or approval

### Requirement: The bare-metal buyer purchases hosted options only

`bare-metal buy` MUST purchase only the hosted options its installed stages support; its shared
rights policy and disclosure MUST still admit an Alkahest peer on the same listing as making no
delivery promise, without a fabricated purchase stage.

#### Scenario: A mixed bare-metal listing

- **WHEN** a default bare-metal buyer views a listing with a hosted on-demand option carrying a delivery deadline and an Alkahest reserved option
- **THEN** the hosted option is checked for its terms and can be bought, and the Alkahest option is shown as making no delivery promise but is not offered for purchase

### Requirement: Payment approval applies the run's terms policy
Both compute buyers MUST pass the run's terms policy, with its per-term waivers, to payment approval. Approval of a rate mandate MUST refuse each term a default buyer refuses that the run did not waive, naming it, and MUST NOT refuse a term the run waived. With no policy supplied, approval MUST refuse every term a default buyer refuses. Approval MUST NOT rank the dispute authority again: selection ranked it against the listing's registry, and the exact mandate check binds it to the accepted option.

#### Scenario: A run waives a charged term end
- **GIVEN** an accepted rate option whose term end charges its started period and whose payee stop returns
- **WHEN** a buyer whose run waived the charged term end approves its mandate
- **THEN** approval admits it

#### Scenario: A run waives a different term
- **GIVEN** an accepted rate option whose payee stop and term end both charge their started period
- **WHEN** a buyer whose run waived only the charged term end approves its mandate
- **THEN** approval refuses it, naming the charged payee stop

### Requirement: The buyer reads injected time from a lane-time file

The buyer MUST install its process time source from `[time] source`, `"wall"` by default or `"injected"`. Under injected time it MUST read the time of the world from the file `[time] file` names, holding `{"now": <Unix seconds>}` parsed by the time component's rule, on every read, so a running command sees a new instant at its next read. A buyer configured for injected time with no `[time] file`, or whose file cannot be read or holds an invalid value, MUST refuse to start, naming the setting or the file. A later read that fails MUST fail the command, naming the file, and MUST NOT fall back to wall time.

#### Scenario: A running purchase sees an advance

- **WHEN** a `buy` with the watchdog is running under injected time and the harness writes a later instant to its file
- **THEN** the buyer's next probe and staleness judgement read the later instant

#### Scenario: The file is missing

- **WHEN** the buyer runs with `[time] source = "injected"` and its file does not exist
- **THEN** it refuses to start, naming the file

#### Scenario: The file holds an invalid instant

- **WHEN** a running buyer's next read finds `{"now": "1794821400"}` in its file
- **THEN** the command fails naming the file, and no read returns wall time

### Requirement: The buyer is shown the penalty's collectible bound and why a funding stop is final

Both compute buyers' pre-approval disclosure of an on-demand option MUST state that its premature-stop penalty is collectible only from the seller's earnings still held, which under the option's holds is what the deal has earned so far and nothing in its first period without a setup charge. When a deal's rate part stops with cause `terms` before the Agreement's end, the buyer's delivery and read output and the watchdog's exit MUST say that the deal stopped because its balance could not reserve the next period, that a top-up cannot revive it, and that a new deal is needed, classifying the stop with the compute-family classifier the storefronts use.

#### Scenario: An on-demand option is disclosed

- **WHEN** a default buyer is shown an on-demand option with a premature-stop penalty before approval
- **THEN** the disclosure states the penalty is collectible only from the seller's earnings still held, nothing in the first period without a setup charge

#### Scenario: A deal stops for lack of funds

- **WHEN** a buyer reads a deal whose rate part stopped with cause `terms` one period before the Agreement's end
- **THEN** the read says the balance could not reserve the next period, a top-up cannot revive the deal, and a new deal is needed
- **AND** a deal stopped at the Agreement's end is shown as having reached its term, without that message

### Requirement: A buyer's private credential store

The buyer's private credential store MUST keep one record per run in a directory only the buyer's user can open (`0700`) and a file only it can read (`0600`), written atomically. It MUST open every directory it traverses or creates without following links and write and read through those descriptors, so no component swapped for a link redirects it; MUST refuse a directory above it that is owned by a user other than the buyer and root, or that another user can write unless it is sticky, a store directory or file that is not the user's, a record readable or writable by group or others, and a run identifier that is not a plain file name; and MUST create missing directories `0700`. The store MUST sit behind an interface that names its scheme in the reference it returns, so another store can replace it without changing the run log's shape.

#### Scenario: The store is written

- **WHEN** a delivered credential is saved for a run
- **THEN** the file holding it is readable only by the buyer's user and its reference names the store's scheme and the run

#### Scenario: The store directory is a symbolic link

- **WHEN** the store's directory is a symbolic link
- **THEN** the store refuses to write and nothing is written through the link

#### Scenario: A record is readable by others

- **WHEN** the run's credential file is readable by group or others
- **THEN** the store refuses to read it

### Requirement: A buyer retrieves a delivered credential by run

The buyer MUST provide a command that reads a run's delivered credential through the run's recovery identity and the reference its run log records, and prints it, with a machine-readable form for scripts. A run whose `credentials_delivered` event carries the secret from before private storage MUST still be readable, with the command stating that the secret is held in the run log; the run log MUST NOT be rewritten to move it.

#### Scenario: A buyer reads a stored key

- **WHEN** the buyer asks for the credential of a run whose run log records a store reference
- **THEN** the command prints the key ID, secret, base URL, and balance read from the store

#### Scenario: A buyer reads a key recorded before private storage

- **WHEN** the run's `credentials_delivered` event carries the secret
- **THEN** the command prints it, states that it is held in the run log, and leaves the run log unchanged

### Requirement: A failed private write does not lose a delivered credential

When settlement delivers a secret and the private store cannot save it, the buyer MUST show the credential to the buyer once, MUST record `credentials_unsaved` with the non-secret fields and the error's class and no secret, and MUST exit with a status distinct from every other buyer failure, telling the buyer to copy the credential now. When the store saves it and the run log cannot record the delivery, the buyer MUST still show it once, name where it is saved, and exit with a status distinct from every other, and the retrieval command MUST find it by run.

#### Scenario: The run log cannot record a saved key

- **WHEN** the key is saved and the run log refuses the `credentials_delivered` append
- **THEN** the key is shown once with the path it is saved at, and `credentials show --from <run>` still prints it

#### Scenario: The store cannot be written

- **WHEN** settlement is ready and saving the delivered secret fails
- **THEN** the credential is shown once, the run log records `credentials_unsaved` without the secret, and the command exits with the unsaved-credential status

### Requirement: The API-credit buyer derives its Alkahest inputs

The API-credit buyer's `buy`, `negotiate`, and `settle` commands MUST NOT accept an EVM address, signing key, chain, token, decimals, or escrow identity on the command line. They MUST take the wallet from the buyer's configuration; the chain from the configured chains named by the listing's accepted escrows that the buyer's policy can negotiate, prompting when several match and refusing under `--yes` with the listing and the candidates named; the token from the selected accepted escrow and its decimals from the chain; and, on settle, the chain and escrow identity from the accepted run. `settle` MUST NOT create an escrow, and MUST refuse before any chain call naming the run, when the run's last escrow creation recorded no escrow after it, unless `settle` recorded that creation ending before funding: no escrow it could derive, or none to create. Explicit display prices MUST be scaled with the decimals of the selected option's token, and refused when the selected options' tokens disagree on decimals or the selected listings settle through more than one mechanism.

#### Scenario: A buyer passes a removed flag

- **WHEN** a buyer runs `market credits buy --chain anvil` or passes `--evm-private-key`
- **THEN** the command refuses the unknown option before doing anything

#### Scenario: A listing accepts several configured chains under --yes

- **WHEN** a non-interactive buy or negotiation meets a listing whose accepted escrows the buyer's policy can negotiate name two of the buyer's configured chains
- **THEN** it refuses, naming the listing and both chains

#### Scenario: A listing accepts one configured chain

- **WHEN** a listing's accepted escrows the buyer's policy can negotiate name exactly one configured chain
- **THEN** the buyer settles on that chain without asking which chain

#### Scenario: An escrow the policy cannot negotiate names a second chain

- **WHEN** a non-interactive buy meets a listing whose one negotiable escrow is on one configured chain and whose other escrow, which the buyer's policy cannot negotiate, is on a second
- **THEN** it settles on the first chain without asking

#### Scenario: An escrow creation went unrecorded

- **WHEN** `settle --from` resumes a run whose last escrow creation recorded no escrow and was not ended by `settle` before funding
- **THEN** it refuses before any chain call, naming the run, and creates no escrow

#### Scenario: An escrow creation ended before funding

- **WHEN** `settle --from` resumes a run whose last escrow creation `settle` ended because it could derive no escrow or had none to create
- **THEN** it does not refuse for that creation and derives the escrow again

#### Scenario: Explicit prices in display units

- **WHEN** a buyer gives `--initial-price` and `--max-price` and the selected escrow's token reports two decimals
- **THEN** the opening and ceiling are those prices in the token's base units

#### Scenario: Explicit prices across mechanisms

- **WHEN** a buyer gives explicit prices and the selected listings settle through Alkahest and Arkhai payments
- **THEN** the buy refuses, naming both mechanisms, before negotiating
