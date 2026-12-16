## Why

A gated registry admits a listing or publisher write by a write-scoped key
(`admit_write`, `core_registry.api.admission`), and it authenticates who signed the
request separately. Nothing connects the two. An `api_keys` row holds a name, a hash,
a scope and a revocation time, and no principal. So any principal can use a write key:
whoever holds it can sign with a key pair of their own and publish as a new publisher,
which the registry creates lazily on first publication. They can also write the
listings of any publisher whose principal they control. A leaked key opens publication
to anyone. A key issued to one seller lets that seller publish under any number of
identities.

The registry already binds listing ownership to complete `{scheme, identifier}`
principals on a stable publisher subject ("Canonical publisher ownership"). What is
missing is a write key that only its approved signer can use. An operator can then
issue a seller a key that grants nothing to any other signer.

Requested in issue #456.

Attributing each write to the key that admitted it, from the registry's logs, ships
first as the hotfix `attribute-registry-writes-to-their-key`. A durable record of the
admitting key on stored listings and publishers, which needs a migration, is open for
this change's design or a change of its own on `dev`.

## What Changes

- An operator can issue a write key bound to one canonical signing principal, scheme
  and identifier, through the registry's administrator key routes
  (`POST /admin/api-keys`). The list route shows each key's binding.
- On a gated registry, a write that presents a bound key is admitted only when the
  admitted request's signer is the bound principal. Any other signer is refused with a
  signed answer before any listing or publisher state changes, and the rule does not
  fall back to an account.
- Replacing and revoking a bound key work as they do for unbound keys: mint a new key
  for the principal, then revoke the old one. The key's binding and the publisher's
  principals stay consistent across publisher principal rotation, as the design
  decides.
- Existing deployments get an explicit migration path for their unbound write keys.
  The schema migration adds the binding without breaking a key that works today, and
  the operator handbook gives the steps to bind or replace each key. Registry tests
  cover admission and the migration.
- The registry descriptor's `writeAdmission` discloses what a client needs to know,
  if anything, as the design decides.

Open for design, not decided here:

- whether a key binds to a principal or to a publisher subject. A principal can be
  bound before its first publication creates the publisher. A subject follows the
  publisher through rotation.
- how a bound key meets publisher principal rotation. During the overlap both
  principals are active, so the question is whether the key follows the replacement
  automatically, is re-bound by the operator, or a rotation needs a key bound to the
  replacement. A rotation's own write is admitted by the current primary's key.
- whether one key may bind several principals, for a seller whose storefronts sign
  with separate identities.
- what unbound write keys may still do after the migration: keep working until the
  operator retires them, keep working only behind a registry setting that turns them
  off, or stop on upgrade. And whether the registry's own bootstrap key
  (`REGISTRY_BOOTSTRAP_API_KEY` in `main.py`) stays unbound, as the operator's own.
- the refusal's status and body code, so a storefront names its remedy (a key bound
  to another signer), beside `admission_required`.
- whether the RFQ write routes, which also accept write keys, take the binding too.
- how much of the unowned "Registry write hardening" item in
  `openspec/changes/README.md` this change takes. That item asks for "allow-listed
  publishers (write API keys or a publisher-principal allow-list)", and a bound key is
  one form of that allow-list.

## Capabilities

### Modified Capabilities

- `registry-discovery`: "Registry writes are admitted by a fixed rule over write keys
  and authenticated accounts" gains the binding. "Publisher principal rotation" may
  need to state how rotation meets a bound key. The registry's administrator key
  routes and its configuration are covered too.

### New Capabilities

None.

## Non-Goals

- Do not grant listing or publisher writes to accounts. Those routes keep not granting
  to accounts.
- Do not change the request-signature profile, the admission core, or the account
  certificate. The binding is checked against the signer the admission core has
  already authenticated.
- Do not change `arkhai-accounts`. The account service issues no registry keys, and
  nothing here changes what it issues.
- Do not deploy. Binding the keys a deployment's storefronts hold is done for each
  environment by the release coordinator, following the handbook steps this change
  writes.

## Impact

- `core/registry`: the `api_keys` table and an Alembic revision, `api_key_auth`, the
  administrator key routes, `admit_write` and its write routes, and their tests.
- `core/registry-client` and the storefronts, only if the refusal or descriptor needs a
  client to name a new remedy.
- `docs/operator-handbook.md`: issuing a bound key, replacing and revoking it,
  rotation, and migrating unbound keys.
- A release of the registry. A deployment whose storefronts hold unbound keys follows
  the migration steps at upgrade.
