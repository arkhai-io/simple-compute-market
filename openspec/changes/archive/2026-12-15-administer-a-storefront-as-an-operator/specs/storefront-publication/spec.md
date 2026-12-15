## RENAMED Requirements

- FROM: `### Requirement: A storefront never authorizes its administrator as a party`
- TO: `### Requirement: A storefront's administrator never authenticates as a party and acts through its own operations`

## MODIFIED Requirements

### Requirement: Storefront authorization bindings are durable

Each VM-storefront administrator and each service peer MUST be a stable storefront-owned subject with one explicit role and one primary canonical principal. A service-peer subject MUST additionally retain its operator-owned site binding. Public configuration MAY seed an uninitialized subject, but after initialization it MUST cover every durably active principal and MUST NOT replace the durable primary principal, change the subject's role or site, overwrite a rotation overlap, or make one principal active for two subjects under the same authority. A bare-metal or API-credits administrator is configuration alone, as "Every storefront admits a list of administrator subjects" says: it holds no durable state and is admitted as configured.

A configured principal that durable state does not hold as active for its subject MUST NOT be activated by configuration, and MUST NOT prevent startup. The storefront MUST report each one, at startup as a warning and on its signed administrator status read as an entry of `identity.inactive_configured`, naming its authority, its subject, the principal and its cause: `never_bound` when the principal was never bound to that subject, or `not_active` when it was bound and is now retired, disabled, or past its overlap. A subject whose entry is removed from configuration MUST stop being admitted in its role.

#### Scenario: Startup configuration is stale during rotation

- **WHEN** configuration omits a durably active overlap principal or names a different primary principal for an initialized administrator or service peer
- **THEN** storefront startup fails closed instead of overwriting the durable authorization state

#### Scenario: Service peer asserts another site

- **WHEN** an authenticated service peer supplies a `site_id` that differs from its durable subject binding
- **THEN** the storefront rejects the request without changing the peer, routing, capacity, fulfillment, or settlement state

#### Scenario: A second principal is configured under an initialized administrator

- **WHEN** configuration names an initialized administrator subject's durable primary and a second principal never bound to that subject
- **THEN** the storefront starts, the second principal is not admitted as an administrator, a startup warning names the subject and the principal, and the signed status read lists it in `identity.inactive_configured` with cause `never_bound`

#### Scenario: A rotated-out principal is left in configuration

- **WHEN** an administrator's or service peer's rotation has completed, its overlap has passed, and configuration still names the old principal beside the new primary
- **THEN** the storefront starts and reports the old principal with cause `not_active`

#### Scenario: An administrator is removed

- **WHEN** an administrator subject's entry is removed from configuration and the storefront restarts
- **THEN** a request signed by that subject's principal under the `admin` role is refused

### Requirement: Storefront-owned principals rotate with bounded overlap

The VM storefront MUST rotate its administrator subjects, and the VM and bare-metal storefronts their service-peer subjects, only from a registered primary principal through one canonical intent signed by both that principal and its replacement. It MUST apply an identical intent idempotently, bound the overlap duration, preserve primary, overlap, retired, disabled, and audit history, and accept both principals only during the recorded overlap. Retirement MUST name the applied rotation and old principal, and disablement MUST remain distinct from replacement. A bare-metal or API-credits administrator, configuration alone, changes principal by configuration: its subject names the old and the new principal while both are to be admitted, and the old principal stops being admitted when a restart's configuration no longer names it. Bare metal's identity routes MUST refuse a rotation naming one of its administrators as not registered.

#### Scenario: Administrator or service peer begins rotation

- **WHEN** a VM administrator's or a service peer's active and replacement principals provide valid proofs over the same unexpired subject, authority, nonce, and overlap intent
- **THEN** the storefront records the replacement as primary and the old principal as active only for the bounded overlap without changing the stable subject, role, or site

#### Scenario: Retirement names another rotation

- **WHEN** an administrator attempts to retire an old principal with a nonce that does not identify its applied rotation
- **THEN** the storefront rejects retirement and preserves the recorded authorization bindings

#### Scenario: A bare-metal administrator's key is replaced through configuration

- **WHEN** a bare-metal administrator subject names its old and a new principal, and after a restart names only the new
- **THEN** requests signed by either principal under the `admin` role are admitted while both are named, and afterwards a request signed by the old principal is refused

#### Scenario: A rotation names a bare-metal administrator

- **WHEN** a rotation intent names a bare-metal administrator subject
- **THEN** the storefront refuses it as not registered and changes nothing

### Requirement: A storefront's administrator never authenticates as a party and acts through its own operations

A storefront — VM, bare metal, or API credits — MUST refuse a request signed under the `admin` role on every route whose authorization binds the caller to a deal as a party: a buyer's negotiation, settlement, heartbeat and delivery routes, a route the storefront's own seller principal calls as counterparty, and a service peer's callback. The storefront's seller MUST be its own principal, established by the request's authentication and never by its body. Its administrator MUST act on the storefront's listings, negotiations and deals only through administrator operations, which the storefront carries out as itself and records as the administrator's, so a party's history holds only what that party sent. Every storefront MUST serve a listing's negotiation list and a negotiation's detail, `GET /api/v1/listings/{listing_id}/negotiations` and `GET /api/v1/listings/{listing_id}/negotiations/{neg_id}`, to its administrator alone, through the signed request and response its other administrator routes use, and MUST refuse an unsigned request to either. A storefront's own records of its deals, such as bare-metal lease-ready evidence, MAY admit its administrator as a reader.

#### Scenario: The administrator opens a negotiation as a buyer

- **WHEN** a request signed under the `admin` role by an active administrator principal calls a storefront's negotiation-opening route
- **THEN** it is refused, and no negotiation is opened

#### Scenario: The administrator advances a negotiation

- **WHEN** the administrator advances a negotiation through the advance route
- **THEN** the round is recorded as the administrator's, not the buyer's

#### Scenario: The administrator calls a seller route

- **WHEN** a request signed by an active administrator principal that is not the storefront's own calls a route the storefront's seller principal calls, such as closing a listing
- **THEN** it is refused, and the listing is unchanged

#### Scenario: The administrator interrupts a deal

- **WHEN** the administrator interrupts a deal through the administrator interrupt route
- **THEN** the storefront carries out the interruption as itself and records it as the administrator's

#### Scenario: The API-credits storefront's negotiations are read unsigned

- **WHEN** a caller requests the API-credits storefront's negotiation list or a negotiation's detail without the administrator's signature
- **THEN** the request is refused as unauthenticated and nothing is returned

#### Scenario: The administrator reads a listing's negotiations

- **WHEN** the administrator reads a listing's negotiations on any storefront through the canonical storefront client
- **THEN** the signed response lists them

## ADDED Requirements

### Requirement: Every storefront admits a list of administrator subjects

Every storefront — VM, bare metal, and API credits — MUST admit any number of administrator subjects configured under `[Identity.administrators.<subject>]`, each naming one principal, or two during a rotation's overlap. A request under the `admin` role MUST be admitted when its signing principal is an active principal of any configured administrator subject: on the VM storefront, as durable state holds it; on the bare-metal and API-credits storefronts, whose administrators are configuration alone, as configured. A subject naming no principal, or more than two, MUST be refused at startup, and so MUST a principal named under two administrator subjects, naming both, before the storefront's trust is built. The API-credits storefront's former flat list, `[identity.admin_principals]`, is a renamed setting: a configuration stating it in any layer MUST be refused at startup, naming `[identity.administrators]`.

#### Scenario: Three administrators on a bare-metal storefront

- **WHEN** a bare-metal storefront's configuration names three administrator subjects, the storefront's own principal and two operators', each with one principal
- **THEN** it starts, and an administrator read signed by any of the three principals is admitted

#### Scenario: An API-credits storefront admits a second operator

- **WHEN** an API-credits storefront's configuration names its own principal and two operators' principals, each under a subject of its own
- **THEN** an administrator read signed by either operator's principal is admitted

#### Scenario: A subject names three principals

- **WHEN** one administrator subject names three principals
- **THEN** the storefront refuses to start, naming the subject

#### Scenario: One principal under two subjects

- **WHEN** a storefront's configuration names the same principal under two administrator subjects
- **THEN** the storefront refuses to start, naming both subjects

#### Scenario: An API-credits storefront states the retired administrator list

- **WHEN** an API-credits storefront's configuration states `[identity.admin_principals]` in any layer
- **THEN** the storefront refuses to start, naming `[identity.administrators]`

### Requirement: A compute storefront's administrator commands sign with an operator's credential

The VM and bare-metal storefront CLIs MUST resolve their administrator commands' signer through one resolution. When the CLI's configuration names `[Administrator.credential]`, an exact credential reference through the identity kit's providers (`secret_file.v1`, `keyring.v1` or `environment.v1`), administrator commands MUST sign with that credential in the scheme `[Administrator] scheme` states, `ed25519` or `eip191`, without matching it against `[Identity.principal]`; a reference named without a scheme, or a scheme without a reference, MUST be refused before any request. Otherwise they MUST sign as the storefront from its configured credential file. In both cases a command MUST address its request to, and verify its answer against, the storefront's configured `[Identity.principal]`, and MUST NOT learn that principal from an answer. A credential that cannot be loaded MUST be refused before any request, naming the reference's fingerprint and never the secret. A command that signs as the storefront's seller MUST refuse before any request when an operator credential is configured, naming the command and that it runs in the storefront's pod. Each CLI MUST serve `status`, which prints the storefront's signed system status through the administrator client, every field the storefront sent, its `identity.inactive_configured` read through the canonical client's typed `identity` field, and, when the storefront omits that field, that the storefront does not report inactive principals rather than an empty list. The client MUST read the field as absent only when the key is absent; a present `identity` that is not an object whose `inactive_configured` is a list of entries each naming an authority, a subject, a principal and a cause of `never_bound` or `not_active`, `null` included, MUST be refused as a malformed status, and `status` MUST exit with an error naming the field. Each storefront's signed status MUST carry `identity.inactive_configured`, an empty list when none is inactive. Each CLI MUST also serve `administrator create-key --reference <provider>:<locator>`, which generates an Ed25519 key through a provider that can write one, `secret_file.v1` or `keyring.v1`, refuses `environment.v1` before generating anything, naming the provider as read-only, refuses a reference already holding a secret, and prints only the key's principal and the administrator entry naming it.

#### Scenario: An operator's pinned key administers from its own machine

- **WHEN** an operator's configuration names the storefront's URL, its principal, and an `[Administrator.credential]` holding a key pinned under an administrator subject of its own, and the operator runs `pool-override list`
- **THEN** the request is signed by the operator's principal with the storefront's principal as its audience, the storefront admits it, and its answer verifies against the storefront's principal

#### Scenario: An operator's EIP-191 key administers

- **WHEN** an operator's configuration names `[Administrator] scheme = "eip191"` and an `[Administrator.credential]` holding an EIP-191 key pinned under an administrator subject of its own
- **THEN** administrator commands sign as that key's EIP-191 principal, and the storefront admits them

#### Scenario: An operator's key is not pinned

- **WHEN** the operator's key is not an active principal of any configured administrator subject
- **THEN** the storefront refuses the request with a signed 403, and the command exits 1 with the storefront's refusal

#### Scenario: The configuration names another storefront's principal

- **WHEN** the operator's configuration names one storefront's principal and its URL reaches another storefront
- **THEN** the reached storefront refuses the request with a signed 421 `audience_mismatch`, and nothing is changed

#### Scenario: In-pod use is unchanged

- **WHEN** a storefront's own configuration names no `[Administrator]` and its principal is a configured administrator
- **THEN** an administrator command signs as the storefront from its configured credential file and is admitted

#### Scenario: A seller command runs in operator mode

- **WHEN** an operator's configuration names an `[Administrator.credential]` and the operator runs `escrow claim`
- **THEN** the command refuses before sending any request, naming the command and that it runs in the storefront's pod

#### Scenario: An operator generates a key

- **WHEN** an operator runs `administrator create-key --reference secret_file.v1:<absolute path>` for a path holding no file
- **THEN** an owner-only key file is created there, and the command prints its principal and the administrator entry naming it, and nothing secret

#### Scenario: An operator generates a key over an existing one

- **WHEN** the reference already holds a secret
- **THEN** the command refuses and the existing secret is unchanged

#### Scenario: An operator generates a key into an environment variable

- **WHEN** an operator runs `administrator create-key --reference environment.v1:<name>`
- **THEN** the command refuses, naming the provider as read-only, and creates nothing

#### Scenario: An operator reads an inactive configured principal

- **WHEN** an operator runs `status` against a storefront whose configuration names a principal never bound to its subject
- **THEN** the printed status lists it under `identity.inactive_configured` with cause `never_bound`

#### Scenario: An operator reads the whole status

- **WHEN** an operator runs `status` against a storefront whose signed status reports its lifecycle loops and its time source
- **THEN** the printed status carries both, beside `identity`

#### Scenario: An operator reads status from a storefront that does not report inactive principals

- **WHEN** an operator runs `status` against a storefront whose signed status omits `identity`
- **THEN** the printed status says the storefront does not report inactive principals, rather than showing an empty list

#### Scenario: A storefront sends a malformed `identity`

- **WHEN** an operator runs `status` against a storefront whose signed status carries `identity` as `null`, or as a value that is not an object holding a valid `inactive_configured` list
- **THEN** the command exits with an error naming the malformed `identity` field, and does not print that the storefront does not report inactive principals
