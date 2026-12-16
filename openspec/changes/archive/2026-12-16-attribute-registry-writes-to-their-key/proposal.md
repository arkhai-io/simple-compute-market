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

- Every signed write the registry's write rule judges writes one line, once its route
  has answered, to the logger `core_registry.writes`: `[WRITE]` and one JSON object
  naming the event, the operation, the resource it addresses, the status the route
  answered, the signer's complete principal, the request id, whether it is an exact
  retry, what granted it, the key that granted it by id and name, and the
  authenticated account (design D1, D2, D4). A line never carries a key's secret or
  hash.
- A write the rule refuses logs a line with its reason: an unknown, revoked or
  read-scoped key at WARNING, a revoked or read-scoped key named by id and name, and a
  write presenting no grant at INFO. What the caller receives is unchanged (D3).
- A retry answered from its recorded outcome writes no line; a retry a re-run route
  serves is marked (D5). The bootstrap seed logs the key it seeded (D6).
- The write rule's result carries the key that granted the write (D7).
- The operator handbook says how to find which key wrote a listing, and which writes
  a key made, from the registry's logs, how a revoked key still in use shows, and that
  the answer lasts only as long as the deployment keeps those logs (D8).
- `arkhai-core-registry` is bumped one patch, 0.9.0 to 0.9.1 (D9).

## Capabilities

### Modified Capabilities

- `registry-discovery`: "Registry writes are admitted by a fixed rule over write keys
  and authenticated accounts" returns the key that granted a write, and the new
  requirement "Registry writes are attributed to their grant in the registry's logs"
  gives the line each judged write writes.

### New Capabilities

None.

## Non-Goals

- No schema change and no migration. The registry's migrations form a single line,
  and `dev` already holds a revision this release does not. A revision added here
  would fork that line. A durable record of the admitting key on stored listings and
  publishers belongs to a change on `dev`.
- Do not bind keys to principals, and do not change which writes are admitted.
  Binding is `bind-registry-write-keys-to-principals`'s.
- Do not change the request-signature profile, the admission core, or any client,
  and change no answer a caller receives.
- Do not log the admission core's own refusals, which judge no key.
- Do not deploy or cut a release: when the fix ships is the release procedure's.

## Impact

- `core/registry`: `admit_write` and `WriteAdmission`, a lookup of a key by hash that
  ignores revocation, a middleware inside the admission core's wrapper, the target
  report of listing publication and RFQ creation, the bootstrap seed's line, the
  version, and the write-admission integration tests. The write routes otherwise do
  not change.
- `docs/operator-handbook.md`: attributing a registry write to its key.
- `openspec/specs/registry-discovery/architecture.md`, "Write admission".
- Lands on `main`, where a fix ships in the next release
  ([the release handbook, "Cutting a release"](../../../../docs/release-handbook.md#cutting-a-release)).
  `main` is merged back into `dev` by the release procedure. The route, admission and
  key files are the same on both branches; the merge back should expect conflicts on
  the registry's version line, where `dev`'s 0.10.1 is kept, on the
  `arkhai-core-registry` entries of the locks pinning it, and on the change index and
  roadmap rows (design D9).

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the line written once the route has answered, from the rule's recorded judgement,
  what its status says of the write (2xx took effect, now or, on the four routes
  answering a write already applied as applied, before, with what the log can and
  cannot say of the applying key; 4xx refused before writing; 500 unknown), and each
  route's target reported as soon as it has it, to
  `openspec/specs/registry-discovery/spec.md` (the delta's added requirement) and
  `openspec/specs/registry-discovery/architecture.md`, "Write admission".
- D2: every grant logged, the key only when it granted, the account whenever
  authenticated, to registry discovery's specification and "Write admission".
- D3: the refusal reasons and levels, the revoked key named and the answer unchanged,
  to registry discovery's specification and "Write admission", and the operator
  handbook's attribution section.
- D4: the logger, the tag and the field table, to registry discovery's "Write
  admission", and the queries to the operator handbook's attribution section.
- D5: recorded retries writing no line, re-run retries marked, and the stated limit of
  a recorded retry's unjudged key, to registry discovery's specification and "Write
  admission".
- D6: the bootstrap seed's line, to registry discovery's specification, and the key
  lifecycle lines to the operator handbook's attribution section.
- D7: `WriteAdmission` carrying the key, to registry discovery's specification (the
  delta's modified requirement) and "Write admission".
- D8: attributing a write to its key and the logs' retention limit, to
  `docs/operator-handbook.md`, a new section "Attributing a registry write to its key";
  the durable record stays open for `dev`.
- D9: no permanent destination — the landing branch, the patch bump and the merge-back
  conflicts are this change's own landing, recorded in its closeout.
- D10: no permanent destination — the implementation cadence is this change's plan.
