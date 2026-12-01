## ADDED Requirements

### Requirement: Registry writes are admitted by a fixed rule over write keys and trusted issuers

The registry MUST admit every signed write by one rule, with no admission mode: when `REGISTRY_REQUIRE_WRITE_API_KEY` is false, every signed write is admitted; when it is true, a listing write — publication, update, deletion, publisher rotation and retirement — MUST present a write-scoped key, and an RFQ write MUST present either a write-scoped key or an account certificate from an issuer in `REGISTRY_ADMISSION_ISSUERS` that verifies as `marketplace-identity`'s "An account certificate binds an Ed25519 key to an Arkhai account" requires, bound to the request's signing principal. A listing write MUST NOT be admitted by a certificate, and MUST be refused with a signed 400 `admission_not_accepted` when it carries one. A gated RFQ write presenting neither MUST be refused with a signed 403 `admission_required`, and one whose certificate fails verification with a signed 403 `admission_refused` naming the failed check. The rule MUST be one operation every write route calls, returning what admitted the write — the open gate, a write key, or a certificate with its verified issuer, subject, principal and expiry — and the registry MUST store nothing per account.

#### Scenario: An open registry admits a signed write

- **WHEN** the write gate is off and a signed write arrives with no key and no certificate
- **THEN** the registry admits it as open

#### Scenario: A gated registry admits a write by certificate

- **WHEN** the write gate is on and a write on a route that accepts certificates presents an unexpired certificate from a trusted issuer, bound to its signing principal
- **THEN** the registry admits it and the rule returns the certificate's account subject

#### Scenario: A listing write carries a certificate

- **WHEN** the write gate is on and a listing publication carries a valid certificate and no write key
- **THEN** the registry refuses it with a signed 400 `admission_not_accepted` and publishes nothing

#### Scenario: A gated write presents nothing

- **WHEN** the write gate is on and a write on a route that accepts certificates presents neither a write key nor a certificate
- **THEN** the registry refuses it with a signed 403 `admission_required` before dispatch

#### Scenario: A certificate has expired

- **WHEN** the write gate is on and a write presents a certificate whose `exp` has passed at the registry's instant
- **THEN** the registry refuses it with a signed 403 `admission_refused` naming expiry

### Requirement: A registry pins the keys of the issuers it trusts

The registry MUST read `REGISTRY_ADMISSION_ISSUERS` as a JSON list of entries, each naming an `issuer` whose URL scheme is `https`, the `audience` its certificates carry, its Ed25519 public `keys` as JWKs each with a `kid`, and an optional positive integer `max_lifetime_seconds`, 3600 when absent. It MUST verify certificates only against those configured keys, never against keys fetched from the issuer, and MUST treat the list as public configuration carried in its profile and chart values, never in a Secret. Startup MUST refuse, naming the entry, a malformed entry, a duplicate issuer, an issuer whose scheme is not `https`, a key that is not Ed25519, a repeated `kid` within an entry, and a lifetime that is not a positive integer.

#### Scenario: An issuer rotates its key by overlap

- **WHEN** an operator lists an issuer's current and next keys and the issuer begins signing with the next
- **THEN** certificates signed with either key verify until the operator removes the old one

#### Scenario: An issuer is configured over plain HTTP

- **WHEN** `REGISTRY_ADMISSION_ISSUERS` names an issuer `http://accounts.example.net`
- **THEN** the registry refuses to start, naming that entry

#### Scenario: An issuer serves a new key the registry does not list

- **WHEN** a certificate is signed by a key its issuer publishes but the registry's configuration does not list
- **THEN** the registry refuses the certificate

## MODIFIED Requirements

### Requirement: Registry self-description is authority-authenticated

A registry MUST publish one strict descriptor containing its public base URL,
display name, operator identity, stable authority name and active principal set,
listing schema identity and version, access posture, and write admission. It MUST
return the descriptor at `/.well-known/arkhai/registry-descriptor.json` as a public
operation: the request carries only its request identity, and the registry answers it
with the shared version 3 signed response bound over that identity.

The authority principal MUST come from the active registry signer, the schema
identity MUST come from the active filter specification, the access posture
MUST come from the active read gate, and the write admission MUST come from the active
write gate and admission issuers: `writeAdmission` MUST always be present, stating
`gated` and the `issuers` the registry trusts, an empty list when it trusts none.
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

- **WHEN** the write gate is on and `REGISTRY_ADMISSION_ISSUERS` names `https://accounts.example.net`
- **THEN** the descriptor carries `writeAdmission` with `gated` true and that issuer

#### Scenario: A registry trusts no issuer

- **WHEN** the write gate is off and no admission issuer is configured
- **THEN** the descriptor carries `writeAdmission` with `gated` false and an empty `issuers` list
