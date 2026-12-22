## ADDED Requirements

### Requirement: A write key is checked without a write

The registry MUST serve `POST /api/v1/write-access/check`, a signed request with the key as
its bearer, and MUST judge the presented key whether or not the registry requires write keys,
by the same judgement its write rule applies to a presented key. It MUST answer a key that
grants a write with `{"granted": true, "scope": "write", "key_id": …, "write_key_required":
…}`, `write_key_required` stating whether the registry requires a write key. It MUST change
no listing, publisher, key or other state: all it leaves is the replay entry every signed
request leaves. It MUST refuse an unknown or revoked key 401, a
read-scoped key 403, and a check with no bearer key 401. A refusal of a key, from the check
or from an ordinary write, MUST state its reason's code beside its detail: `key_refused`
(401), `key_not_write_scoped` (403) or `key_required` (401, no key). The check MUST be attributed in the
registry's logs to the key that was judged, as every judged write is, and MUST NOT log the
key's secret or hash. Writes other than the check MUST keep their admission unchanged.

#### Scenario: A write key is checked

- **WHEN** a seller signs a check with a write-scoped key
- **THEN** the registry answers `granted`, naming the key's id, and only the replay entry is added

#### Scenario: A read key is checked

- **WHEN** a seller signs a check with a read-scoped key
- **THEN** the registry refuses it 403, and only the replay entry is added

#### Scenario: A revoked key is checked

- **WHEN** a seller signs a check with a revoked write key
- **THEN** the registry refuses it 401

#### Scenario: An unknown key is checked

- **WHEN** a seller signs a check with a key the registry never issued
- **THEN** the registry refuses it 401, answering as for a revoked key

#### Scenario: No key is presented

- **WHEN** a seller signs a check with no bearer key
- **THEN** the registry refuses it 401, and only the replay entry is added

#### Scenario: The registry does not require write keys

- **WHEN** a registry that admits writes without a key receives a check with a revoked key
- **THEN** it refuses the check 401, and a valid write key's check answers `granted` with `write_key_required` false
