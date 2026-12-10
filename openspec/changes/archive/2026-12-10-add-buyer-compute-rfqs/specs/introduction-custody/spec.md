## ADDED Requirements

### Requirement: Custody runs on PostgreSQL

Introduction custody MUST provide PostgreSQL statements for its tables, enforcing the one-way change of a revealed introduction's contacts by a PL/pgSQL trigger function as its SQLite statements enforce it by a trigger, and its store tests MUST run on PostgreSQL as well as SQLite.

#### Scenario: A redacted contact is overwritten on PostgreSQL

- **WHEN** a statement on PostgreSQL sets a redacted introduction's contact back to a ciphertext
- **THEN** the trigger refuses it

#### Scenario: A held contact is promoted on PostgreSQL

- **WHEN** a host promotes a held contact on PostgreSQL
- **THEN** the introduction carries it and nothing remains held under that id
