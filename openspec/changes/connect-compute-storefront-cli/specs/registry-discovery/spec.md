## ADDED Requirements

### Requirement: A write key is checked without a write

The registry MUST serve `POST /api/v1/write-access/check`, admitted as a signed request
under the registry's write rule with the key as its bearer, and MUST answer a key that
grants a write with `{"granted": true, "scope": "write", "key_id": …}`, writing no listing,
publisher or other state. A key that grants no write MUST be refused as a write would be.
The check MUST be attributed in the registry's logs to the key that was judged, as every
judged write is, and MUST NOT log the key's secret or hash.

#### Scenario: A write key is checked

- **WHEN** a seller signs a check with a write-scoped key
- **THEN** the registry answers `granted`, naming the key's id, and no row changes

#### Scenario: A read key is checked

- **WHEN** a seller signs a check with a read-scoped key
- **THEN** the registry refuses it as it would refuse a write, and no row changes

#### Scenario: A revoked key is checked

- **WHEN** a seller signs a check with a revoked write key
- **THEN** the registry refuses it as it would refuse a write
