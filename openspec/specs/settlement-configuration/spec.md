# Settlement Configuration Specification

## Purpose

Define one typed operator and consumer contract for configuring, validating, inspecting, migrating, publishing, and selecting independently implemented settlement mechanisms.

## Requirements

### Requirement: Payments configuration separates accounts and credentials

Arkhai payments registration, typed configuration and owner-scoped client provision MUST live in `kit/arkhai-payments`'s `settlement_config.py`. `[Settlement.arkhai_payments]` MUST hold the trusted service origin, Ed25519 receipt identity, fee policy, an optional CA bundle path, and the API key either as `api_key`, a secret setting a service states in its secret overlay, or as `api_key_env`, the environment variable a buyer's provider reads; the two MUST be mutually exclusive, and each with `development_auth`. One key resolution MUST serve client construction, readiness and the payments check. When `ca_bundle_path` is set, the payments client MUST verify the service against that bundle alone, without changing the process's trust store. The credential MUST NOT appear in public options, Agreement bytes, run logs, status, or a chart's public configuration. A `dispute_authority` setting MUST be rejected naming `[[Dispute]]`.

#### Scenario: The retired dispute authority key is set

- **WHEN** a role's configuration sets `[Settlement.arkhai_payments].dispute_authority`
- **THEN** validation fails with a diagnostic naming `[[Dispute]]`

#### Scenario: Credentials stay out of public surfaces

- **WHEN** a storefront or buyer is configured for Arkhai payments
- **THEN** the credential appears in no public option, Agreement, run log, status or public configuration file

#### Scenario: A storefront's key is in its secret overlay

- **WHEN** a storefront's secret overlay states `[Settlement.arkhai_payments].api_key`
- **THEN** its payments client, readiness and payments check authenticate with that key and read no environment variable for it

#### Scenario: Both key forms are set

- **WHEN** a role's payments configuration states both `api_key` and `api_key_env`
- **THEN** validation fails naming both

#### Scenario: A private CA is configured

- **WHEN** a role's payments configuration names a `ca_bundle_path`
- **THEN** its payments client trusts that bundle for the payments service, and the role's other HTTPS clients keep their own trust

#### Scenario: An undeclared mode accepts no live receipt

- **WHEN** a storefront or buyer configured for Arkhai payments does not set `livemode`
- **THEN** it expects test-mode receipts, and a receipt signed with `livemode` true does not verify

### Requirement: Payment accounts come from domain input and the accepted option

Buyer domain input MUST supply `payer_account` independently of marketplace identity and service policy: VM uses `[vms].payer_account` and API credits `[apicredits].payer_account`. Seller client ownership MUST come from the accepted option's `settlement.payee_account`, not service policy.

#### Scenario: Buyer chooses a payer account

- **WHEN** an Ed25519 buyer selects `arkhai.payments.v1`
- **THEN** its account travels in `SettlementSelection.settlement.payer_account` and Agreement `settlement_params`, separately from its signer and API credential

### Requirement: Agreement attachment is a policy each side owns

The buyer's `attach_agreement` setting, default `false`, MUST be the only control that attaches the Agreement at approval. A seller asks for the Agreement through its payment option's `deposit_agreement` and, when the buyer did not attach it, MUST attach it after verifying the receipt and before any delivery effect.

#### Scenario: A seller configuration sets the buyer's attachment policy

- **WHEN** a seller's `[Settlement.arkhai_payments]` section sets `attach_agreement`
- **THEN** publication preflight reports a blocker, because the setting belongs to the buyer

#### Scenario: The seller deposits what the buyer did not attach

- **WHEN** the selected option sets `deposit_agreement` and the approved transaction has no Agreement attachment
- **THEN** the seller attaches the Agreement after recording the verified receipt and before any delivery effect

### Requirement: The refund failure action is opt-in and follows the accepted mechanism

A seller's `[fulfillment.failure_policy].actions` MAY include `refund`, off by default, meaning "refund the buyer when my own fulfillment fails". The action MUST dispatch on the deal's accepted Agreement: Alkahest keeps its token refund, and Arkhai payments reverses the held payment.

#### Scenario: A payments deal's fulfillment fails before delivery

- **WHEN** the refund action is enabled and fulfillment of an undelivered payments deal fails
- **THEN** the seller reverses the held payment and the deal ends `refunded`

#### Scenario: A delivered deal is not refunded automatically

- **WHEN** the refund action is enabled and a payments deal had already been delivered
- **THEN** the action does not run, and a refund stays an operator decision

#### Scenario: The reversal fails

- **WHEN** the action's reversal fails
- **THEN** the deal stays failed with the action's recorded failure, and the operator refund route remains the backstop

#### Scenario: The action is not enabled

- **WHEN** a seller has not enabled the refund action
- **THEN** a failed fulfillment refunds nothing automatically

### Requirement: Common sanitized mechanism readiness

Preflight for every mechanism MUST report canonical mechanism ID, configured, enabled, ready, stable blocker codes/messages, capabilities, and contract/schema versions, with only allowlisted safe public detail. A status check MUST be observational and MUST NOT publish, create Account Links or Checkout sessions, submit chain/provider mutations, change settlement state, or expose credentials, provider IDs, private RPC data, transient URLs, or administrator state.

#### Scenario: Enabled mechanism is not ready

- **WHEN** a required public trust pin, account readiness result, wallet/chain dependency, deployed address, or capability is absent
- **THEN** status reports `ready=false` and the mechanism-owned sanitized blocker without performing a side effect

### Requirement: Priority orders choices but never changes accepted settlement

Storefront publication MUST emit options in configured priority order for every enabled and ready registration with a valid publication clause and a supported seller-stage entry. Buyer compatibility/selection MUST intersect registration compatibility with supported buyer-stage entries and MAY use priority as policy input. Accepted Terms MUST pin one exact option; configuration, readiness or priority changes MUST NOT switch an accepted or in-flight mechanism.

#### Scenario: One of two enabled mechanisms is unready

- **WHEN** one supported mechanism preflight fails and the other is ready
- **THEN** publication suppresses only the unready mechanism, reports its blocker and advertises the ready mechanism

#### Scenario: No enabled mechanism is ready

- **WHEN** every enabled mechanism fails preflight
- **THEN** publication derives no option and refuses the candidate, as storefront publication's "A compute candidate with no settlement option yields no listing" requires, without replacing existing accepted Terms or starting a settlement

#### Scenario: Registration lacks a domain stage

- **WHEN** an installed registration has no supporting entry for the publishing or selecting role
- **THEN** no fresh option for that role is published or selected, even if its configuration and preflight are valid

### Requirement: Mechanism clause projections are public and observational

A mechanism's settlement-clause projection MUST derive only deterministic public values from the advertised option and MUST perform no preflight, client construction, RPC/provider call, account mutation, publication, or settlement transition. Credentials, provider IDs, raw URLs, webhook data, private RPC configuration, administrator state, and opaque receipts MUST NOT be declared or projected as clause fields.

#### Scenario: Clause is evaluated during discovery

- **WHEN** buyer discovery evaluates mechanism-qualified predicates across advertised options
- **THEN** evaluation is deterministic from listing data and performs no chain or provider I/O

### Requirement: Uniform configuration precedence and secret placement

Resolution MUST apply declared CLI overrides, then environment/Secret overlay, then role/user TOML, then committed defaults; a higher-layer list MUST replace the lower list. Public identity, authority, manifest, capability, account reference, currency, condition profile, chain name, and deployed-address configuration MAY be ordinary values. Private identity/wallet/request credentials MUST come from approved secret files or environment/Secret overlays and MUST never appear in generated public templates, ConfigMaps, status, source reports, logs, or release artifacts. Hosted provider/admin/webhook secrets MUST be rejected by marketplace schemas.

#### Scenario: Environment replaces priority

- **WHEN** an environment overlay supplies a valid priority list over TOML
- **THEN** the entire ordered list is replaced and the resolved source is reportable without revealing any secret value

### Requirement: Migration is repeatable and maps only supported settings

Repeating migration MUST be a no-op. Legacy `fiat.stripe.v1` or `[Settlement.stripe]` settings MUST be rejected with an actionable removal diagnostic and MUST NOT be converted to `arkhai.payments.v1`. `[Settlement.alkahest].oracle_gated = true` MUST map to `release_models = ["oracle_gated"]`, `interruptible = true` to `["interruptible"]`, and neither to `["recipient"]`.

#### Scenario: Neither legacy release flag is set

- **WHEN** migration encounters an Alkahest section setting neither `oracle_gated` nor `interruptible`
- **THEN** it writes `release_models = ["recipient"]`

### Requirement: Explicit atomic configuration migration

Each affected role MUST provide dry-run and write modes that map still-supported legacy Alkahest settlement settings to the typed hierarchy, derive canonical priority, leave identity/wallet/chains in their owning namespaces, preserve unrelated configuration, redact secrets, refuse conflicting old/new values, validate the complete result, write and back up with restrictive permissions, and replace atomically.

#### Scenario: Migration preview is requested

- **WHEN** an operator runs config migration in check mode
- **THEN** it reports every moved/removed key and conflict with secret values redacted and changes no file

#### Scenario: Old and new values conflict

- **WHEN** a legacy Alkahest key and its destination both exist with different values
- **THEN** migration aborts without modifying the source or backup and identifies both key paths

#### Scenario: Migration is repeated

- **WHEN** a successfully migrated file is processed again
- **THEN** the tool reports no changes and preserves byte-equivalent effective configuration

#### Scenario: Stripe settings are encountered

- **WHEN** migration encounters `fiat.stripe.v1` or `[Settlement.stripe]`
- **THEN** it refuses to map those values to Arkhai payments and reports that the obsolete settings must be removed

#### Scenario: The interruptible flag is migrated

- **WHEN** migration encounters `[Settlement.alkahest].interruptible = true`
- **THEN** it writes `release_models = ["interruptible"]` and removes the flag

### Requirement: Settlement configuration selects explicit peer mechanisms

Settlement configuration MUST have one root with a duplicate-free ordered list of mechanism IDs and one typed subsection per installed mechanism (`alkahest.v1` as `[Settlement.alkahest]`, `arkhai.payments.v1` as `[Settlement.arkhai_payments]`). `fiat.stripe.v1` MUST NOT be registered, aliased, or mapped to Arkhai payments. Identity, wallet, and chain resources MUST stay outside mechanism subsections. Unknown IDs or keys, duplicates, and role-inapplicable required fields MUST fail validation.

#### Scenario: Seller enables Arkhai payments only

- **WHEN** `[Settlement].priority` contains `arkhai.payments.v1`, its typed subsection is valid and enabled, and Alkahest is disabled
- **THEN** seller configuration is valid without a wallet or chain section

#### Scenario: Priority names an uninstalled mechanism

- **WHEN** configuration names a mechanism for which the composition root has no registration, including `fiat.stripe.v1`
- **THEN** startup and publication fail with the unknown canonical mechanism ID and do not substitute another mechanism

### Requirement: New configuration chooses no mechanism

New defaults MUST enable no mechanism and no implicit priority; initialization MUST require an explicit choice, while migration of still-supported settings MUST preserve the effective enabled set and order.

#### Scenario: New config has no mechanism choice

- **WHEN** an operator generates or starts from defaults without selecting a settlement mechanism
- **THEN** no mechanism is enabled or preferred and publication/settlement remains unavailable until configuration is explicit

### Requirement: Mechanism registrations own typed configuration and readiness

Each installed mechanism MUST register its canonical ID, configuration key and schema, applicable roles, preflight, listing-option builder, buyer compatibility hook, typed public settlement-clause projections, and any mechanism-specific operator commands. A client factory and accepted-obligation or verifier hooks MAY be absent for an Agreement-based stage that does not use the conditional-escrow runtime.

#### Scenario: Arkhai payments readiness is evaluated

- **WHEN** common status preflights `arkhai.payments.v1`
- **THEN** its registration returns a common sanitized result without exposing an API credential or performing a payment mutation

#### Scenario: Agreement-deposit preference is evaluated

- **WHEN** a buyer clause filters on the public agreement-deposit setting of an advertised `arkhai.payments.v1` option
- **THEN** the mechanism registration projects that typed option value and shared selection compares it without interpreting opaque parameters

### Requirement: Mechanism clause fields stay in their namespace

Mechanism-contributed clause fields MUST live under their mechanism's configuration key and declare their roles, operators and value types; the lifecycle codec's common fields (`adjudication.*`, `early_termination.*`) are the one exception, which the codec owns for every mechanism. The shared foundation MUST own registration, grammar integration, ordering, common status, exact option correlation and composition; it MUST NOT interpret chain-, arbiter-, condition- or financial-authority fields.

#### Scenario: A mechanism contributes a clause field

- **WHEN** a mechanism adds a publication clause field
- **THEN** the field lives under the mechanism's configuration key with its declared roles, operators, and value types, and the shared grammar composes it without interpreting its value

#### Scenario: A lifecycle term is filtered

- **WHEN** a clause names `early_termination.payer`
- **THEN** the lifecycle codec's projection evaluates it for every mechanism whose options carry the term

### Requirement: Mechanism-specific commands stay registration-owned

Seller and buyer CLIs MUST expose common settlement status and normal lifecycle commands without mechanism-specific flags. Setup, diagnostics, raw inspection, and raw mutation operations that are genuinely mechanism-specific MUST live under `settlement <mechanism>` and MAY consume only that registration's typed configuration and resources. A mechanism namespace MUST NOT create a separate publication path, settlement lifecycle, priority model, or accepted-agreement interpretation.

#### Scenario: Arkhai payment diagnostics are invoked

- **WHEN** an operator invokes a mechanism-specific Arkhai payment diagnostic
- **THEN** it runs through the `arkhai.payments.v1` registration and does not alter common publication, priority, or Agreement semantics

#### Scenario: Buyer inspects an Alkahest escrow

- **WHEN** the buyer invokes the raw escrow inspection utility
- **THEN** it resolves under `market settlement alkahest` and no raw escrow command remains at the top level

### Requirement: Common seller status covers enabled mechanisms

The storefront CLI MUST expose one `settlement status` summary and mechanism-owned subcommands under `settlement <mechanism>`. Alkahest checks MUST use its configured wallet/chains only when invoked or enabled. Normal publication MUST remain mechanism-neutral.

#### Scenario: Seller requests common status

- **WHEN** Alkahest and `arkhai.payments.v1` are both installed
- **THEN** one machine-readable response contains a common result for each in configured order plus mechanism-owned sanitized blockers

#### Scenario: Seller invokes an Alkahest check

- **WHEN** the seller invokes an Alkahest check
- **THEN** the command uses Alkahest's configured wallet and chain resources without making those resources prerequisites for Arkhai payments

### Requirement: Recovery follows the accepted settlement option

Run logs MAY record configuration-schema version, the public resolved mechanism set, the selected settlement option, and non-secret mechanism references, but MUST NOT store credentials, provider data, or raw actions. Recovery MUST use the accepted Agreement's exact mechanism, settlement option, opaque parameters, and stable operation identity rather than current priority, current readiness, or another mechanism's state.

#### Scenario: Priority changes during an Arkhai payment

- **WHEN** recovery resumes a transaction after another mechanism becomes first priority
- **THEN** it continues with the accepted `arkhai.payments.v1` option and the same transaction ID without fallback

#### Scenario: A mechanism is disabled for new agreements

- **WHEN** recovery resumes an accepted operation after its mechanism is disabled for new deals
- **THEN** it continues under the accepted mechanism and exact operation identity rather than converting the Agreement to another mechanism

### Requirement: Settlement options keep mechanism-owned parameters opaque

A listing MUST advertise choices as `{option_id, price?, settlement, lifecycle?}`. `price`, when present, contains the asset and rates. `settlement` contains a nonempty `schema` naming the mechanism, with its parameters flat beside it; a mechanism MUST NOT define a parameter named `schema`. Core MUST keep mechanism parameters opaque. Lifecycle terms MUST have their own key, owned by the lifecycle codec, not a mechanism model. Rateless introductions MUST omit price; hosted parameters MUST NOT repeat its asset.

#### Scenario: Alkahest option is published

- **WHEN** a seller publishes an Alkahest choice
- **THEN** its escrow policy is interpreted by the Alkahest kit under `settlement`, with no lifecycle terms

### Requirement: Each mechanism's option carries its own parameters

Alkahest options MUST carry their escrow policy in mechanism-owned parameters; legacy Alkahest listing fields remain supported by the escrow path and MUST NOT become requirements of Arkhai payments. An `arkhai.payments.v1` option MUST carry the mechanism-owned payee account, approval window, and agreement-deposit setting needed to derive and disclose its payment policy, and its hold follows the option's `adjudication.dispute_window_seconds`.

#### Scenario: Arkhai payment option is published

- **WHEN** a seller publishes an `arkhai.payments.v1` option
- **THEN** the option identifies its payee account, approval window, dispute window, and agreement-deposit setting while core exposes only the shared option envelope

### Requirement: Registration and settlement execution are distinct

Registration MUST remain the shared contract for typed configuration, publication, readiness and compatibility. Settlement execution MUST use the domain role table, not a required registration settlement hook. Existing obligation/artifact hooks MUST NOT imply that every mechanism uses the obligation runtime or follows a shared stage convention.

#### Scenario: An Agreement-only mechanism is installed

- **WHEN** a domain composes an Agreement-only stage and its typed registration
- **THEN** publication and compatibility work without conditional-escrow clients, a servicing worker or a universal settle interface

#### Scenario: A mechanism opts out of the convention

- **WHEN** a domain supports a stage with a different actor sequence or fused delivery
- **THEN** it remains a full registered peer and requires no opt-in-convention adapter

### Requirement: Accepted recovery retains supported stage identity

Disabling publication or selection for a mechanism MUST NOT reinterpret accepted work. Recovery MUST retain the domain entry required by the recorded Agreement or report an unavailable accepted stage before effects. It MUST NOT restore eligibility through escrow-shaped fallback or current configuration priority.

#### Scenario: A mechanism is disabled after acceptance

- **WHEN** a previously accepted Agreement is resumed after its registration is disabled for new work
- **THEN** its existing entry resumes that exact mechanism and operation identity without advertising it for fresh work

### Requirement: An Alkahest section that cannot settle makes Alkahest unready

A configured `[Settlement.alkahest]` section that parses but under which no deal could be
settled MUST make the Alkahest mechanism unready, with a configuration blocker naming the
setting, and MUST NOT stop the storefront, whether or not the section is enabled. That
covers an oracle-gated section with no trusted oracle; a trusted or interruptible oracle
equal to the seller wallet's address or to the account its key signs as; an interruptible
section with no interruptible oracle; a seller wallet with neither an address nor a key,
whatever clients the storefront composes; a missing wallet key or no configured chain
where the storefront needs them to settle. A release model the storefront's domain cannot
deliver is not such an input: it refuses startup (see "Alkahest release models are listed
per option"). A release condition MUST NOT fall back to the seller wallet as its oracle.
A section that does not parse MUST stop startup, as any configuration does.

#### Scenario: An oracle-gated section names no oracle

- **WHEN** a storefront starts with an oracle-gated Alkahest section that lists no trusted
  oracle
- **THEN** it starts, Alkahest is unready with a configuration blocker naming the missing
  oracle, and its other mechanisms publish

#### Scenario: The oracle is the seller's own wallet

- **WHEN** a storefront's Alkahest section names the seller wallet as its trusted oracle
- **THEN** Alkahest is unready with a configuration blocker, and no candidate is refused
  per cycle for it

#### Scenario: The seller wallet has no address

- **WHEN** a VM or API-credit storefront composes Alkahest clients but its seller wallet
  states no address and has no key to derive one from
- **THEN** Alkahest is unready with a configuration blocker, and no listing advertises a
  release condition with no recipient

### Requirement: Readiness blockers state their kind

Every mechanism's readiness blocker MUST carry a kind: `configuration`, which the
storefront's own configuration causes and only an operator can clear, or `reachability`,
raised because a dependency the mechanism needs could not be reached, or has not yet been
probed, to determine readiness. The kind MUST be set on every blocker: by each
mechanism's preflight on the blockers it reports, and by the settlement runtime on the
`not_configured` and `disabled` blockers it builds itself, which are configuration
blockers. Status MUST report it. A mechanism whose readiness contacts nothing reports only
configuration blockers. A disabled section's readiness MUST list, after `disabled`, the
configuration blockers its mechanism's preflight reports for it.

#### Scenario: A chain cannot be reached

- **WHEN** Alkahest's chain probe cannot reach a configured chain
- **THEN** its blocker is the reachability blocker `alkahest.chain_unreachable`

#### Scenario: A required contract is not deployed

- **WHEN** Alkahest's chain probe reaches a chain that has no code at an address its
  address configuration requires
- **THEN** its blocker is the configuration blocker `alkahest.contract_missing`

#### Scenario: A wallet is missing

- **WHEN** Alkahest's seller wallet states no address and has no key to derive one from
- **THEN** its blocker is a configuration blocker

#### Scenario: A mechanism is disabled

- **WHEN** a mechanism's section is absent or disabled
- **THEN** the settlement runtime's `not_configured` or `disabled` blocker is a
  configuration blocker

#### Scenario: A disabled section could not settle

- **WHEN** a seller's Alkahest section is disabled and lacks its wallet key
- **THEN** its readiness reports `disabled` followed by the configuration blocker naming
  the problem, and no reachability blocker

### Requirement: Alkahest probes its chains apart from readiness

A storefront composing Alkahest MUST probe each configured chain apart from readiness
evaluation, in its `alkahest-chain-probe` lifecycle loop, which the Alkahest kit supplies
and the storefront registers beside its other loops, with the pause and explicit step
every storefront loop has: reading the chain's identity and the code at each contract
address its address configuration requires, the loop's timer probing each chain once per
configured probe interval and an explicit step probing at once, with every call bounded by
a timeout. Alkahest readiness MUST read each chain's
last probe result and MUST NOT call a chain itself. A chain not yet probed since start
MUST read as a reachability blocker. A result MUST NOT expire while the loops are held. A
chain whose client could not be constructed MUST be probed at each probe until its
client's construction succeeds, a probe finding no construction running starting one and
waiting for it no longer than the same timeout; at most one construction per chain MUST
run at a time, a probe finding one still running MUST start no other, and a construction
finishing after its probe's wait MUST be adopted by a later probe; until it succeeds the chain MUST read as a reachability blocker whatever its RPC answers,
and every consumer of the storefront's Alkahest clients MUST read them through the map the
probe updates, so the storefront recovers without a restart. Readiness MUST judge the
chains a publication names, and with no publication input every configured chain; every
storefront's status MUST evaluate readiness with no publication input, and report each
chain's last result and when it was taken.

#### Scenario: Readiness is evaluated for many candidates

- **WHEN** a publication cycle evaluates Alkahest readiness for every candidate it builds
- **THEN** no chain is called more than its probe interval allows

#### Scenario: A storefront starts with its chain down

- **WHEN** a storefront starts while its chain's RPC is unreachable, and the RPC later
  answers
- **THEN** Alkahest is unready with a reachability blocker until a probe succeeds, then
  ready, without a restart

#### Scenario: A chain answers but its client cannot be built

- **WHEN** a chain's RPC answers the probe's calls but its client's construction fails or
  does not finish within the timeout
- **THEN** Alkahest is unready with a reachability blocker for that chain, and the next
  probe that constructs the client makes it ready, without a restart

#### Scenario: A client's construction never returns

- **WHEN** a chain's client construction never returns, across many probes
- **THEN** only that one construction runs, the chain reads as a reachability blocker at
  each probe, and the storefront's other work goes on

#### Scenario: A configured chain no listing publishes on stops answering

- **WHEN** a storefront configures two chains, its listings publish on one, and the other
  stops answering
- **THEN** status reports Alkahest unready with a reachability blocker, since servicing a
  deal accepted on that chain needs it, while publication on the answering chain goes on

#### Scenario: A scenario holds the loops

- **WHEN** a storefront's loops are held after a probe and its chain later stops answering
- **THEN** readiness keeps reporting the held result, with the time it was taken, until
  the `alkahest-chain-probe` loop is stepped or resumed

### Requirement: A publication clause's mechanism input is a mapping

A settlement publication clause MAY omit `mechanism_input`, which then means no input. A
stated `mechanism_input` MUST be a mapping: a clause stating any other value -- null, a
list, a number, or text -- MUST be refused as malformed rather than read as no input, by
every consumer that reads clauses, whatever the clause's mechanism and before that
mechanism's enablement is judged.

#### Scenario: A clause states a mechanism input that is not a mapping

- **WHEN** a publication clause, in a storefront's configuration or in a pool's hint,
  states `mechanism_input` as null or as a list
- **THEN** the clause is refused as malformed, naming `mechanism_input`, whether or not
  its mechanism is enabled

#### Scenario: A clause omits its mechanism input

- **WHEN** a publication clause states no `mechanism_input`
- **THEN** it is read as a clause with no mechanism input

### Requirement: A seller's wallet address and key name one account

A seller's Alkahest readiness MUST report `alkahest.wallet_address_mismatch` when its
configured wallet address is not the address its wallet key signs as, in every storefront.
A seller that states no address MUST use the key's. Alkahest's check that a release oracle
is not the seller MUST compare the oracle with the signing account as well as the address.

#### Scenario: The address names another account

- **WHEN** a storefront's `[Wallet].address` differs from the address its key derives
- **THEN** Alkahest is unready with `alkahest.wallet_address_mismatch`, the storefront keeps
  running its other mechanisms, and no Alkahest option is published

#### Scenario: The address is omitted

- **WHEN** a seller configures a wallet key and no address
- **THEN** the storefront uses the key's address wherever the seller's address is named

#### Scenario: The oracle is the signing key

- **WHEN** a seller configures as its release oracle the account its wallet key signs as
- **THEN** Alkahest is unready, whatever address is configured

### Requirement: Alkahest address books are named per chain in the Alkahest section

A role MUST name each chain's Alkahest address book only in `[Settlement.alkahest.address_books]`,
a table from configured chain name to book; a chain it does not name uses the SDK's
built-in addresses. Every reader of a chain's book MUST resolve it through that table. A
key naming no configured chain MUST make Alkahest unready. `[Chains.<name>].alkahest_address_config_path`
and `[Settlement.alkahest].address_config_path` MUST be refused with a diagnostic naming the
table, and migration MUST move either into it.

#### Scenario: A seller trades on two chains

- **WHEN** a seller names an address book for `anvil` and none for `base_sepolia`
- **THEN** publication, verification, and claim servicing use the book for `anvil` and the
  built-in addresses for `base_sepolia`

#### Scenario: A retired key is stated

- **WHEN** configuration states `[Chains.anvil].alkahest_address_config_path`
- **THEN** the role refuses it, naming `[Settlement.alkahest.address_books]`

#### Scenario: A configuration is migrated

- **WHEN** an operator migrates a configuration naming a book under either retired key
- **THEN** the book is named under `[Settlement.alkahest.address_books]` for its chain, and
  migration refuses two different books for one chain

#### Scenario: The section key does not reach every chain

- **WHEN** an operator checks the migration of a seller configuration whose
  `[Settlement.alkahest].address_config_path` moves to some of several configured chains
- **THEN** migration names each other configured chain, whose claims will be serviced
  against its entry in `[Settlement.alkahest.address_books]` or, where it has none, the
  SDK's built-in addresses, before anything is written

### Requirement: Registry-recommended dispute authorities follow configured entries

`use_registry_dispute_authorities` MUST append the registry descriptor's recommended authorities after the `[[Dispute]]` entries when true. It MUST default to true for a storefront and false for a buyer; a buyer with no entries and the setting false MUST refuse every hosted option with a diagnostic naming both remedies. Shipped buyer profiles and development fixtures MUST set it explicitly.

#### Scenario: A buyer accepts no authority

- **WHEN** a buyer has no `[[Dispute]]` entries and `use_registry_dispute_authorities` is false
- **THEN** it refuses every hosted option with a diagnostic naming both remedies

### Requirement: Dispute authorities are configured as preferences

`[[Dispute]]` entries MUST be ordered by preference, each naming one authority by `interface`, `origin`, `account` and `record_key`, with interface-owned `params` and a copy of its advertisement (payment mechanisms, minimum dispute window and case hold); an entry MAY be marked not offered or not accepted. An entry MAY state `rule_system`, the rule system of that authority the role's deals name, and `dispute_window_seconds` and `case_hold_max_seconds`, the window and case hold of a seller's options that state none of their own. Configuration MUST refuse a `rule_system` that is not a name the authority's contract admits, and a `case_hold_max_seconds` beside no `dispute_window_seconds`. No setting but an entry MAY state a rule system.

#### Scenario: A buyer prefers one authority

- **WHEN** a buyer lists two accepted authorities and a listing offers equal options naming each
- **THEN** the buyer selects the option naming its first entry

#### Scenario: A rule system's name is malformed

- **WHEN** a role's entry states `rule_system = "Mechanical Only"`
- **THEN** configuration is refused when it loads, naming the entry's key

#### Scenario: A local entry stands in for a recommendation

- **WHEN** a seller's own entry and its registry's recommendation name the same authority with different rule systems
- **THEN** the seller's entry is used whole, and its options name the seller's rule system

### Requirement: Dispute credentials are bound by identity and no template ships an authority

`[[DisputeCredential]]` entries MUST bind a credential to an authority identity, either as `api_key`, a secret setting a service states in its secret overlay, or as `api_key_env`, an environment-variable reference, and MAY name a `ca_bundle_path`. Every consumer MUST obtain the credential through the entry's one resolution and pass the resolved token, and any CA bundle, to the mediation client, which MUST NOT read the environment itself. No configuration template MAY ship an authority. Resolved credentials MUST NOT appear in any option, Agreement or status.

#### Scenario: A template is written

- **WHEN** a role CLI writes a fresh configuration template
- **THEN** it contains no `[[Dispute]]` entry and no operator's authority account, origin or key

#### Scenario: A storefront's dispute credential is in its secret overlay

- **WHEN** a storefront's secret overlay states a `[[DisputeCredential]]` with an `api_key` for an authority
- **THEN** servicing contacts that authority with that token and reads no environment variable for it

#### Scenario: A mediation credential is built from an unusable token

- **WHEN** a mediation credential is constructed with a token that is not a secret value, or is empty, has surrounding whitespace, or contains a line break
- **THEN** construction fails, and no mediation client authenticates with that value

#### Scenario: A dispute credential names a private CA

- **WHEN** a role's `[[DisputeCredential]]` names a `ca_bundle_path`
- **THEN** its mediation client verifies that authority against that bundle alone, without changing the process's trust store, and a credential naming none uses the default trust store

### Requirement: Alkahest release models are listed per option

`[Settlement.alkahest].release_models` MUST list the release models a storefront offers, drawn from `recipient`, `oracle_gated` and `interruptible`, and the storefront MUST publish one Alkahest option per model. Oracle-address settings MUST be validated against list membership, and a storefront whose section, enabled or not, lists a model its domain cannot deliver MUST refuse to start. A listing MUST NOT carry a listing-level interruptible marker.

#### Scenario: A storefront offers two Alkahest release models

- **WHEN** a VM storefront configures `release_models = ["recipient", "interruptible"]`
- **THEN** each listing carries two Alkahest options, only the interruptible one's release condition describes interruption, and the listing resource has no interruptible field

#### Scenario: A domain is configured for a release model it cannot deliver

- **WHEN** a bare-metal storefront's Alkahest section, enabled or disabled, lists `interruptible` with an interruptible oracle
- **THEN** startup is refused naming the undeliverable model, before any loop starts, rather than Alkahest being reported unready

### Requirement: Rate servicing is a composition capability

The composition MUST declare, per mechanism, the `settles_through` treatments it has qualified
against that mechanism's payment authority, and whether it services a setup charge (`setup`).
An absent or empty declaration means no rate servicing. All three doors — publication,
acceptance of a cached selection before persistence, and materialization — MUST read that one
declaration and refuse an option naming any undeclared treatment on an entitlement or at the
term end, or bearing a setup charge where `setup` is not declared. An option is admitted only
where the mechanism's helper supports a treatment and the composition declares it.
Materialization and continuation consumers MUST receive the same declaration, not an
option-local copy; accepted-deal continuation MUST NOT read it. Continuation execution remains
the servicing consumer's responsibility. A seller's `[Settlement]` root holds the declaration as
`rate_servicing`, one table per installed mechanism keyed by its configuration key
(`[Settlement.rate_servicing.arkhai_payments]`), holding `treatments`, named as the payment
authority names them (`charged`, `returned`, `prorated`), and `setup`, false when absent. A
buyer's root MUST refuse `rate_servicing`, and a table naming no installed mechanism, an unknown
key or an unknown treatment MUST fail validation.

#### Scenario: A treatment the composition has not qualified

- **WHEN** a composition declares `treatments = ["charged"]` for `arkhai_payments` and a recurring option's payee entitlement settles through `last_boundary`
- **THEN** publication omits the option, and a cached selection of it is refused before acceptance persists

#### Scenario: Setup is not yet declared

- **WHEN** the declaration for a mechanism has `setup = false` and an option carries a setup charge
- **THEN** each of the three doors refuses it

#### Scenario: No declaration

- **WHEN** a composition declares no rate servicing
- **THEN** no recurring option publishes, and accepted deals continue to be serviced

#### Scenario: A buyer's root declares rate servicing

- **WHEN** a buyer's `[Settlement]` root contains a `rate_servicing` table
- **THEN** configuration fails validation naming the unknown key

### Requirement: Terms expose servicing declaration without enabling rate execution

Terms publication and acceptance MUST expose one composition-owned declaration contract
for rate materialization and continuation to consume. Terms alone MUST NOT enable recurring
execution; its qualification MUST remain distinct from consumer materialization/startup evidence.

#### Scenario: Terms are qualified before rate consumers

- **WHEN** declaration, publication and acceptance fixtures pass but rate continuation is not composed
- **THEN** terms can qualify those fixtures without claiming materialization/startup readiness or enabling deployed rate offers

### Requirement: Hosted rate parameters are explicit and unit-safe
SCM MUST admit period and reserve_ahead_seconds together or neither and require positive fixed-unit values. Rate options MUST have a finite maximum term. Materialization MUST reject fractional Agreement starts. Optional setup_amount MUST be a disclosed positive minor-unit amount in the selected asset; omission MUST mean no setup part. Approval expiry and dispute holds MUST remain separate.

#### Scenario: Only one rate parameter is set
- **WHEN** an option supplies period without reserve_ahead_seconds or the converse
- **THEN** publication and mandate derivation refuse it with the missing parameter named

#### Scenario: Calendar units cannot define a billing period
- **WHEN** an option declares a calendar month or year period
- **THEN** the kit refuses it rather than approximating it in seconds

#### Scenario: A rate Agreement has a fractional start
- **WHEN** rate materialization receives a fractional-second start_utc under an integer-second payment contract
- **THEN** it refuses rather than round upward past the accepted capacity window or rewrite signed Agreement bytes
- **AND** once-only fractional timestamp handling is unchanged

#### Scenario: Rate end treatment is explicit
- **WHEN** a rate option is published or accepted
- **THEN** only early_termination.settles_through supplies term-end treatment through the deal-lifecycle codec and is checked against the servicing declaration
- **AND** an unknown value or undeclared treatment refuses instead of defaulting from current configuration

#### Scenario: A rate option is projected for billing
- **WHEN** the installed billing projection reads a payments option with paired period and reserve_ahead_seconds, with or without setup_amount
- **THEN** it projects `per_period` with the period and its seconds
- **AND** a lone period, a lone reserve_ahead_seconds or a setup_amount without a rate refuses, naming the pairing rule, and nothing projects `total`

#### Scenario: A seller opts out of setup
- **WHEN** a complete rate option omits setup_amount
- **THEN** derivation emits no setup part
- **AND** neither compute domain requires a minimum spend

### Requirement: Rate materialization requires a servicing declaration
SCM MUST refuse to materialize a rate mandate whose treatments or setup charge the composition's rate-servicing declaration does not list, checking the same declaration the publication and acceptance doors check. The refusal MUST be `RateServicingUnavailable` with the `settlement_option_withdrawn_refetch` code the acceptance door uses. This gate MUST also apply to accepted-but-unmaterialized work. Removing publication enablement MUST NOT abandon already materialized deals.

#### Scenario: An accepted option outlives its declaration
- **GIVEN** a previously accepted rate option and no current servicing declaration
- **WHEN** settlement attempts to materialize its mandate
- **THEN** materialization refuses with `settlement_option_withdrawn_refetch` before approval or delivery

#### Scenario: The declaration lacks a treatment or the setup charge
- **GIVEN** a declaration listing some treatments but not one the option's entitlements or term end name, or not declaring a setup charge the option carries
- **WHEN** the materialization door is called
- **THEN** it refuses before deriving or approving a rate mandate
- **AND** a declaration listing every treatment and the setup charge the option uses admits it

#### Scenario: The seller stage reads the composition's declaration
- **WHEN** a compute composition constructs its payments seller stage
- **THEN** it passes the declaration its publication and acceptance doors read, so materialization admits exactly what they admit

#### Scenario: Publication is disabled after materialization
- **WHEN** a previously materialized rate deal is recovered with new publication disabled
- **THEN** its existing servicing continues under accepted terms

### Requirement: Approval expiry is one term under two names
Approval expiry in `arkhai.payments.v1` option parameters MUST be read under either name, `window` or `approval_window`, as one term, and a document giving both a value MUST be refused rather than reconciled; a null names neither. Rate options MUST be written with `approval_window`; once options MUST be written with `window`, whichever name the seller's clause used, so buyers reading only `window` read them. The `arkhai_payments.approval_window` discovery field MUST project approval expiry for every option; `arkhai_payments.window` MUST project it only for once options.

#### Scenario: A buyer reads either name
- **WHEN** a buyer reads an option naming approval expiry `window` or `approval_window`
- **THEN** both give the same expiry
- **AND** an option naming both is refused, even when they agree

#### Scenario: A seller's clause names approval_window for a once option
- **WHEN** a once option is published from a clause that names `approval_window`
- **THEN** the option carries the expiry as `window` and not `approval_window`

#### Scenario: A rate option is discovered
- **WHEN** a buyer filters on approval expiry
- **THEN** `arkhai_payments.approval_window` matches rate and once options alike
- **AND** `arkhai_payments.window` is absent for a rate option

#### Scenario: The registry holds a rate option
- **WHEN** a storefront publishes a rate option naming `approval_window`
- **THEN** the registry accepts and returns it unchanged, holding mechanism parameters opaquely

### Requirement: A receipt identity change is a cutover
A payments receipt identity that a buyer's or storefront's configuration no longer trusts — neither its `service_identity` nor an entry of `receipt_identities` — MUST stop proving any deal it approved: that deal's snapshots, receipt checks and stored-receipt revalidation MUST refuse it, as for any unconfigured issuer. No record a party holds MAY keep a removed identity trusted, and the payments kit MUST NOT re-anchor a running deal to another key. Open payment deals approved under an identity are drained, or refunded, before the identity leaves configuration.

#### Scenario: A deal approved under a removed identity
- **GIVEN** a payment deal whose receipt the old identity signed
- **WHEN** the storefront's configuration names only the new identity and the deal is read, admitted or its stored receipt revalidated
- **THEN** each check refuses the deal, whether or not a snapshot signed by the new identity embeds its receipt

### Requirement: Compute buyers select what the payments buyer helper can approve
Both compute buyers MUST take the lifecycle capabilities of their payments term context — a stoppable rate part and the partial-period treatments the vendored contract encodes — from the payments kit's buyer helper, the same set mandate derivation and seller presets use, rather than declare their own. Other mechanisms keep their own contexts. A buyer whose term validation or dispute-authority acceptance refused every advertised option MUST be told each distinct reason at normal verbosity, and a `buy` that finds nothing for that reason MUST NOT exit as a successful empty search.

#### Scenario: A buyer selects a seller's spot or on-demand option
- **GIVEN** spot and on-demand options a storefront's preset helper derived, and a buyer accepting their dispute authority
- **WHEN** the buyer selects either one
- **THEN** term validation admits it and the buyer discloses its class, per-period price, notices, penalty and partial-period treatments before negotiating

#### Scenario: Every advertised option is refused
- **WHEN** term validation refuses every option a `buy` discovered
- **THEN** the command prints why each was refused after "No listings matched" and exits 2

### Requirement: A storefront reads again a registry whose recommendations it could not read

A storefront MUST keep, for each registry it publishes through, whether its last descriptor read succeeded and when it last failed. Each time it composes listing options — at each publication cycle in the VM and bare-metal storefronts, and when the API-credit storefront creates or seeds a listing — a storefront MUST first read again every registry whose last read failed, so that its recommended dispute authorities reach the first options composed after it answers, without a restart. A successful read MUST be kept until the storefront restarts. While a registry is unread and `use_registry_dispute_authorities` is true, the readiness of each mechanism whose options name a dispute authority MUST report, in its public details under `dispute_authorities_unread`, each unread registry and when its read last failed; each such mechanism's registration MUST allowlist that public detail, and its preflight MUST take it from the readiness resources the storefront supplies. The report MUST NOT be a readiness blocker and MUST NOT change the mechanism's readiness: the options the storefront's local dispute entries allow MUST still be published while a registry is unread. The report MUST be shown in each mechanism's readiness on the storefront's system status route (`GET /api/v1/system/status`); the `settlement status` command, which checks configuration in its own process, does not carry it. The storefront's health MUST NOT depend on it.

#### Scenario: A storefront starts before its registry

- **GIVEN** a storefront whose startup read of its registry's descriptor failed, so it offers no option naming a recommended authority
- **WHEN** the registry answers and the storefront next composes listing options
- **THEN** it reads the registry's recommendations and publishes the options they allow (or, in the API-credit storefront, accepts a listing they allow), without a restart

#### Scenario: A registry is still unread

- **WHEN** an operator reads a storefront's system status (`GET /api/v1/system/status`) while its registry has not been read
- **THEN** each mechanism whose options name a dispute authority reports `dispute_authorities_unread` in its public details, naming the registry and when its read last failed, with no readiness blocker for it, and the storefront's health is unaffected

#### Scenario: A storefront with local authorities whose registry is unread

- **GIVEN** a storefront with `use_registry_dispute_authorities` true and a local dispute entry its options can use
- **WHEN** its registry's descriptor read fails and the storefront composes listing options
- **THEN** the options the local entry allows are published, the mechanism stays ready, and its readiness reports the unread registry

#### Scenario: A registry was read

- **WHEN** the storefront composes listing options after a registry's descriptor was read successfully
- **THEN** the registry is not read again until the storefront restarts

#### Scenario: One of several registries could not be read

- **GIVEN** a storefront publishing through two registries, whose last read succeeded for one and failed for the other
- **WHEN** the storefront composes listing options
- **THEN** it reads again only the registry whose read failed, and keeps the other's recommendations

### Requirement: An option's dispute window comes from its clause or its authority's entry

A payments clause's `dispute_window_seconds` and `case_hold_max_seconds` MUST be taken as one pair. A clause stating a window MUST give the option its own pair, the case hold unbounded where the clause states none; a clause stating no window, whether the key is absent or null, MUST give it the pair of the entry of the authority the option names. A clause stating a case hold and no window MUST be refused. Where neither states a window, the option MUST be refused with a diagnostic naming the clause's key and the entry's, while the candidate's options under other mechanisms publish. The bounds on dispute timing MUST be checked on the resulting pair, whichever stated it. A stored clause that states a window MUST keep its meaning whatever an entry states.

#### Scenario: The clause states no window

- **WHEN** a payments clause states neither key and its authority's entry states a window of 1296000 seconds and no case hold
- **THEN** the option carries `dispute_window_seconds` 1296000 and `case_hold_max_seconds` null, checked against the authority's minimums and the option's delivery deadline

#### Scenario: The clause states its own window

- **WHEN** a payments clause states a window of 2592000 seconds and no case hold, and its authority's entry states both a window and a case hold
- **THEN** the option carries the clause's window and an unbounded case hold, and nothing from the entry's pair

#### Scenario: Neither states a window

- **WHEN** neither a payments clause nor its authority's entry states a window
- **THEN** the option is not published, and the diagnostic names both places a seller can state one

#### Scenario: A case hold has no window beside it

- **WHEN** a payments clause states `case_hold_max_seconds` and no `dispute_window_seconds`
- **THEN** the clause is refused, naming the missing window

### Requirement: Registries whose recommendations for one authority differ are reported

A storefront publishing through several registries offers an authority only where every registry's resolved entry for it is equal. Where registries recommend one authority, by its full identity, with entries that differ in any key, the storefront MUST warn when it resolves its authorities, naming the authority and the registries, and that a local entry for the authority settles it. It MUST NOT choose one registry's entry over another's.

#### Scenario: Two registries recommend different rule systems

- **WHEN** a storefront with no local entry publishes through two registries that recommend one authority with different `rule_system` values
- **THEN** it offers no option under that authority, and its log names the authority and both registries

#### Scenario: A local entry settles the difference

- **WHEN** the same storefront states its own entry for that authority
- **THEN** it offers options under its own entry through both registries, and warns of nothing
