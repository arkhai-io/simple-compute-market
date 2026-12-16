## Why

A gated registry admits a listing or publisher write by any valid write-scoped key
(`admit_write`, `core_registry.api.admission`), and it does not record which key
admitted the write. `admit_write` reports only that a write key granted it, not which
one, and nothing logs the key per write. If a key is passed on, leaks, or is used to
publish under identities its holder was not meant to have, the registry cannot tell
which key wrote which listing. So the operator cannot find the key to revoke.

The registry is about to issue write keys to external sellers. Those sellers are
parties known to the operator, so a key-holder's own conduct is accounted for, but
only if each write can be traced to its key. A write key that only its bound signer
may use is `bind-registry-write-keys-to-principals`'s, and waits for the next
release. This change gives the operator attribution first, as a hotfix to the
released registry.

## What Changes

- Every signed write that a write key admits on a gated registry writes one
  structured log line. It names:
  - the key, by its id and name, never its secret or hash;
  - the signer's complete principal;
  - the route's operation;
  - the listing, publisher or RFQ it addresses, where the route has one;
  - the request id.
- A write refused for an invalid, revoked or read-scoped key also logs a line naming
  the operation, the signer's principal and the request id, plus the key's id and name
  when the key is known.
- The operator handbook says how to find which key wrote a listing, and which writes
  a key made, from the registry's logs, and that the answer lasts only as long as the
  deployment keeps those logs.
- The registry's package version is bumped for a patch release.

Open for design, not decided here:

- whether the line is written at admission or once the route's outcome is known, so
  that it also says whether the write took effect. An exact retry answered from its
  recorded outcome is one case to cover.
- whether writes admitted as `open` or by an account log the same line. An account
  write would name the account's issuer and subject.
- the line's form: its logger name and fields, so an operator can query it.
- whether the administrator key routes (mint and revoke) log the same way, naming
  the key they changed.

## Capabilities

### Modified Capabilities

- `registry-discovery`: "Registry writes are admitted by a fixed rule over write keys
  and authenticated accounts" names the key that granted a write, and the registry
  logs it per write.

### New Capabilities

None.

## Non-Goals

- No schema change and no migration. The registry's migrations form a single line,
  and `dev` already holds a revision this release does not. A revision added here
  would fork that line. A durable record of the admitting key on stored listings and
  publishers belongs to a change on `dev`.
- Do not bind keys to principals, and do not change which writes are admitted.
  Binding is `bind-registry-write-keys-to-principals`'s.
- Do not change the request-signature profile, the admission core, or any client.
- Do not deploy. Loading, promoting and recording the patch release follow the
  release handbook's hotfix path.

## Impact

- `core/registry`: `admit_write`, its write routes (listing publication, update and
  deletion, publisher rotation and retirement, and the RFQ writes), and their tests.
- `docs/operator-handbook.md`: attributing a write to its key.
- Lands on `main` as a hotfix, then `main` is merged back into `dev` with a merge
  commit, as the release handbook says. The files it changes are the same on `main`
  and `dev` today, so the merge-back should not conflict.
