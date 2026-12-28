## ADDED Requirements

### Requirement: Registry writes are attributed to their grant in the registry's logs

For every signed write `admit_write` judges, the registry MUST write one line to its logger `core_registry.writes` once the route has answered: `[WRITE]` and one JSON object carrying `event`, `reason`, `operation`, `resource`, `status`, `principal`, `request_id`, `exact_retry`, `granted_by`, `key` and `account`, each `null` where it does not apply. An admitted write MUST log `admitted` at INFO with its grant, `key` naming a granting write key's id and name only, and `account` the authenticated account's issuer and subject whenever there is one. A refused write MUST log `refused` with its reason — `unknown_key`, `revoked_key` or `read_scoped_key` at WARNING, a revoked or read-scoped key named by id and name, or `no_grant` at INFO — and its answer MUST be unchanged. `event` MUST record the rule's judgement, not whether the write was stored: `status` MUST be the status the route answered, a 500 where the route raised, and a route MUST NOT refuse with a 4xx after its write is committed, so a 2xx line is a write that took effect, now or, on a route that answers a write already applied as applied — publisher rotation by its nonce, retirement, a response's selection and an introduction's end — before, its `key` the key presented with the request and not necessarily the key that applied it, a 4xx line a write its route refused before writing, and a 500 line a write whose outcome is unknown. `resource` MUST be the resource the request binds; for a publication, its body's `listing_id` when that is a non-empty string, reported before the rule judges it, so a refused publication names it too; for a creation, the RFQ it created, reported before its commit; and `null` otherwise. A line MUST NOT carry a key's secret or hash. A write answered from its recorded outcome MUST write no line, and an exact retry a re-run route serves MUST log `exact_retry` true. Seeding the bootstrap key MUST log the key's id and name.

#### Scenario: A write key publishes a listing

- **WHEN** the write gate is on and a listing publication presenting a valid write-scoped key is published
- **THEN** the registry logs one INFO line, `admitted` and `write_key`, naming the key's id and name, the signing principal, the request id, the body's listing id as `resource` and status 201, and the line carries neither the key's secret nor its hash

#### Scenario: A key-admitted write is refused by its route

- **WHEN** the write gate is on and a valid write-scoped key admits an update of a listing another publisher owns
- **THEN** the registry answers 403 and logs one line, `admitted` with status 403, naming the key

#### Scenario: An admitted write whose route fails is logged as unknown

- **WHEN** a write is admitted and its route raises after admission
- **THEN** the registry answers the signed 500 and logs one line, `admitted` with status 500

#### Scenario: A refused publication names its listing

- **WHEN** the write gate is on and a listing publication whose body names listing L presents a revoked key
- **THEN** its `refused` line's `resource` is L

#### Scenario: An open registry ignores a presented key

- **WHEN** the write gate is off and a signed write presenting a key is admitted
- **THEN** its line's `granted_by` is `open` and its `key` is `null`

#### Scenario: An account closes an RFQ

- **WHEN** the write gate is on and an RFQ close carrying no key is granted to its authenticated account
- **THEN** its line's `granted_by` is `account`, its `account` names the account's issuer and subject, and its `key` is `null`

#### Scenario: An RFQ creation names the RFQ it created

- **WHEN** an RFQ creation is admitted and creates its RFQ
- **THEN** its line's `resource` is the created RFQ's id

#### Scenario: A revoked key is presented

- **WHEN** the write gate is on and a write presents a key that has been revoked
- **THEN** the registry answers the signed 401 `"Invalid or revoked API key"` as before, and logs one WARNING line, `refused` with `revoked_key`, naming the key's id and name and the principal that signed

#### Scenario: An unknown key is presented

- **WHEN** the write gate is on and a write presents a key matching no stored key
- **THEN** the registry answers the signed 401, and logs a WARNING line with `unknown_key` and a `null` key

#### Scenario: A read-scoped key is presented

- **WHEN** the write gate is on and a write presents a valid read-scoped key
- **THEN** the registry answers the signed 403, and logs a WARNING line with `read_scoped_key` naming the key's id and name

#### Scenario: A gated write presents no grant

- **WHEN** the write gate is on and a listing publication presents neither a key nor an account
- **THEN** the registry answers `admission_required`, and logs an INFO line with `no_grant`

#### Scenario: A recorded retry writes no line

- **WHEN** an exact retry of a completed listing publication is answered from its recorded outcome
- **THEN** the registry writes no `[WRITE]` line for the retry

#### Scenario: A re-run retry is marked

- **WHEN** an exact retry of a publisher rotation runs again
- **THEN** its line's `exact_retry` is `true`

#### Scenario: A retry answered as applied names the key it presented

- **WHEN** the write gate is on, a publisher rotation applied with one write key is retried exactly with another
- **THEN** the retry's line is `admitted` with status 200 and `exact_retry` true, naming the second key, and no second rotation is stored

#### Scenario: The bootstrap key is seeded

- **WHEN** the registry starts with `REGISTRY_BOOTSTRAP_API_KEY` set and an empty key table
- **THEN** it logs the seeded key's id and name

## MODIFIED Requirements

### Requirement: Registry writes are admitted by a fixed rule over write keys and authenticated accounts

The registry MUST admit every signed write by one rule, `admit_write`, with no admission mode, and each write route MUST declare whether it grants to accounts; listing publication, update and deletion and publisher rotation and retirement MUST NOT grant to accounts. When `REGISTRY_REQUIRE_WRITE_API_KEY` is false, every signed write MUST be admitted as open, whatever key or account it presents. When it is true: a write presenting a valid write-scoped key MUST be admitted by that key, whether or not it carries an authenticated account; a write presenting an invalid or revoked key MUST be refused with a signed 401, and one presenting a key without `write` scope with a signed 403, even where an authenticated account would have granted it; a write presenting no key MUST be admitted by its authenticated account on a route that grants to accounts; and any other write MUST be refused with a signed 403 whose body code is `admission_required` and whose `accepts` lists what the route grants on — `["write_key"]` on a route that does not grant to accounts, `["write_key", "account"]` on one that does. An authenticated account is the one `marketplace-identity`'s "Every authority authenticates the signer's account in its admission core" adds to the admitted request; the rule MUST NOT verify a certificate itself. The rule MUST return what granted the write — `open`, `write_key` or `account` — the key that granted it, by its id and name alone, on a `write_key` grant, and the authenticated account, if any, whatever granted the write, and the registry MUST store nothing per account.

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
- **THEN** the registry admits it by the key, and the rule returns `write_key` with the key's id and name and the account
