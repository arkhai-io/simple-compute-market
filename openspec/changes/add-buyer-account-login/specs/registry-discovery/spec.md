## ADDED Requirements

### Requirement: Registry writes are admitted by a fixed rule over write keys and authenticated accounts

The registry MUST admit every signed write by one rule, `admit_write`, with no admission mode, and each write route MUST declare whether it grants to accounts; listing publication, update and deletion and publisher rotation and retirement MUST NOT grant to accounts. When `REGISTRY_REQUIRE_WRITE_API_KEY` is false, every signed write MUST be admitted as open, whatever key or account it presents. When it is true: a write presenting a valid write-scoped key MUST be admitted by that key, whether or not it carries an authenticated account; a write presenting an invalid or revoked key MUST be refused with a signed 401, and one presenting a key without `write` scope with a signed 403, even where an authenticated account would have granted it; a write presenting no key MUST be admitted by its authenticated account on a route that grants to accounts; and any other write MUST be refused with a signed 403 whose body code is `admission_required` and whose `accepts` lists what the route grants on — `["write_key"]` on a route that does not grant to accounts, `["write_key", "account"]` on one that does. An authenticated account is the one `marketplace-identity`'s "Every authority authenticates the signer's account in its admission core" adds to the admitted request; the rule MUST NOT verify a certificate itself. The rule MUST return what granted the write — `open`, `write_key` or `account` — and the authenticated account, if any, whatever granted the write, and the registry MUST store nothing per account.

#### Scenario: An open registry admits a signed write

- **WHEN** the write gate is off and a signed write arrives with no key and no account
- **THEN** the registry admits it as open

#### Scenario: A gated route that grants to accounts admits an account

- **WHEN** the write gate is on and a write on a route that grants to accounts carries an authenticated account and no key
- **THEN** the registry admits it, and the rule returns `account` with the account's issuer and subject

#### Scenario: A listing write carries an account and no key

- **WHEN** the write gate is on and a listing publication carries an authenticated account and no write key
- **THEN** the registry refuses it with a signed 403 `admission_required` whose `accepts` is `["write_key"]`, and publishes nothing

#### Scenario: A gated write presents no grant

- **WHEN** the write gate is on and a write on a route that grants to accounts carries neither a key nor an account
- **THEN** the registry refuses it with a signed 403 `admission_required` whose `accepts` is `["write_key", "account"]`

#### Scenario: A revoked key is sent beside an account

- **WHEN** the write gate is on and a write on a route that grants to accounts carries a revoked key and an authenticated account
- **THEN** the registry refuses it with a signed 401 naming the key, and does not fall back to the account

#### Scenario: A key and an account are both valid

- **WHEN** the write gate is on and a write carries a valid write-scoped key and an authenticated account
- **THEN** the registry admits it by the key, and the rule returns `write_key` with the account

### Requirement: A registry pins the keys of the account issuers it trusts

The registry MUST read `REGISTRY_ACCOUNT_ISSUERS` as a JSON list of entries, each naming an `issuer` whose URL scheme is `https`, the `audience` its certificates carry, its Ed25519 public `keys` as JWKs each with a `kid`, and an optional integer `max_lifetime_seconds` of at least 2100 — the 30-minute issuance plus 300 seconds for an issuer whose clock runs ahead — 3600 when absent, and MUST pass them to its admission core as its account issuers. It MUST verify certificates only against those configured keys, never against keys fetched from the issuer, and MUST treat the list as public configuration carried in its profile and chart values, never in a Secret. Startup MUST refuse, naming the entry, a malformed entry, a duplicate issuer, an issuer whose scheme is not `https`, a key that is not Ed25519, a repeated `kid` within an entry, and a lifetime that is not an integer of at least 2100.

#### Scenario: An issuer rotates its key by overlap

- **WHEN** an operator lists an issuer's current and next keys and the issuer begins signing with the next
- **THEN** certificates signed with either key verify until the operator removes the old one

#### Scenario: An issuer is configured over plain HTTP

- **WHEN** `REGISTRY_ACCOUNT_ISSUERS` names an issuer `http://accounts.example.net`
- **THEN** the registry refuses to start, naming that entry

#### Scenario: An issuer's lifetime bound is below the minimum

- **WHEN** `REGISTRY_ACCOUNT_ISSUERS` names an issuer with `max_lifetime_seconds` 2099
- **THEN** the registry refuses to start, naming that entry

#### Scenario: A fresh certificate verifies at the minimum bound

- **WHEN** an issuer's `max_lifetime_seconds` is 2100 and its clock runs 300 seconds ahead of the registry's, and a request carries a 30-minute certificate it has just issued
- **THEN** the registry's admission core accepts the certificate

#### Scenario: An issuer serves a new key the registry does not list

- **WHEN** a certificate is signed by a key its issuer publishes but the registry's configuration does not list
- **THEN** the registry refuses the certificate

## MODIFIED Requirements

### Requirement: Registry self-description is authority-authenticated

A registry MUST publish one strict descriptor containing its public base URL,
display name, operator identity, stable authority name and active principal set,
listing schema identity and version, access posture, account issuers, and write
admission. It MUST
return the descriptor at `/.well-known/arkhai/registry-descriptor.json` as a public
operation: the request carries only its request identity, and the registry answers it
with the shared version 3 signed response bound over that identity.

The authority principal MUST come from the active registry signer, the schema
identity MUST come from the active filter specification, the access posture
MUST come from the active read gate, the account issuers MUST come from
`REGISTRY_ACCOUNT_ISSUERS`, and the write admission MUST come from the active write
gate: `accountIssuers` MUST always be present, listing the issuers the registry
authenticates accounts from, an empty list when it trusts none, and `writeAdmission`
MUST always be present, stating `gated`, apart from the issuers.
Operator-authored public fields MUST remain ordinary configuration. Signer credentials
and read keys MUST NOT enter the descriptor. A bootstrap client, which needs no key of
its own, MUST verify the signed response, bound to its fresh request ID, against the
principal set carried in the validated descriptor before returning it; a client
configured with the registry's principals MUST verify it against them. A bootstrap
client MUST refuse a URL whose scheme is not `https`, with certificate verification,
unless its caller explicitly opts into plain HTTP for local or test use, and MUST
refuse a descriptor whose base URL is not the URL it bootstrapped from.

#### Scenario: Client inspects a public registry

- **WHEN** any client requests the well-known descriptor with a fresh request identity
- **THEN** the registry returns the complete descriptor under a response proof from the principal named in that descriptor, bound to that request identity

#### Scenario: Registry reads require a key

- **WHEN** the registry requires a read key
- **THEN** the descriptor remains readable without that key and declares `key-gated` posture with an acquisition pointer

#### Scenario: Descriptor configuration contradicts access policy

- **WHEN** a key-gated registry has no acquisition pointer or a public registry configures one
- **THEN** startup fails before the registry serves a contradictory descriptor

#### Scenario: Descriptor is used as a trust bootstrap

- **WHEN** a client verifies the signed response against the principal carried in the descriptor
- **THEN** the proof establishes credential possession but does not by itself establish third-party endorsement of the operator or URL

#### Scenario: A replayed descriptor is offered to a bootstrap

- **WHEN** a bootstrap client receives a descriptor whose signed response binds a request ID other than the one it sent
- **THEN** the client rejects the descriptor

#### Scenario: A bootstrap is given a plain-HTTP URL

- **WHEN** a client bootstraps a registry from an `http` URL without opting into plain HTTP
- **THEN** the client refuses before sending any request, naming the scheme

#### Scenario: A descriptor claims another base URL

- **WHEN** a bootstrap client reads a correctly signed descriptor whose base URL differs from the URL it bootstrapped from
- **THEN** the client rejects the descriptor rather than pinning its principal under the claimed URL

#### Scenario: A gated registry trusts an issuer

- **WHEN** the write gate is on and `REGISTRY_ACCOUNT_ISSUERS` names `https://accounts.example.net`
- **THEN** the descriptor carries `accountIssuers` listing that issuer and `writeAdmission` with `gated` true

#### Scenario: A registry trusts no issuer

- **WHEN** the write gate is off and no account issuer is configured
- **THEN** the descriptor carries an empty `accountIssuers` list and `writeAdmission` with `gated` false
