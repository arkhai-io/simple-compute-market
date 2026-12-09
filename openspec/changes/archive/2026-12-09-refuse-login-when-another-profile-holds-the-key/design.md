# Design: refuse-login-when-another-profile-holds-the-key

## Context

`AccountLogin.login` (`core/buyer/src/core_buyer/account_login.py`) signs in, looks
for a profile bound to the issuer and account subject, and renews it if one exists.
Otherwise it writes the key back, reconciles it with the market certificate, looks
for a binding again, refuses a profile name another profile holds, and creates an
account profile through `BuyerProfileService.create_account_profile`
(`core/buyer/src/core_buyer/profile_service.py`). The profile store
(`kit/identity/src/market_identity/profiles.py`) refuses any state in which one active
principal — a non-retired principal of an active profile — belongs to two profiles.
Login never checks this.

Two outcomes follow when the written-back key is already active in another profile,
such as one bound to the same account under an earlier issuer URL:

- With the name login would give the new profile taken by that profile — the common
  case, since a first login names its profile `account` — the name check refuses with a
  false message: "profile 'account' holds ed25519:K, not the account's key
  ed25519:K", the same principal twice, telling the buyer to choose another name. The
  identity specification admits that refusal only for a profile whose primary is
  another key.
- With another name, `create_account_profile` stores the key and the refresh token,
  and `add_profile` builds a `ProfileStore` whose validation raises pydantic's
  `ValidationError`. That is a `ValueError` but not the `ProfileStoreError` the CLI's
  account handler catches, so the buyer sees a traceback. The method's cleanup deletes
  both secrets first, so nothing is stored.

Either way the session the login obtained is left live at the account service. Every
other refusal after sign-in leaves its session the same way.

A profile bound under an issuer other than the configured one is already a dead end
under the new configuration: certificate refresh refuses it
(`core/buyer/src/core_buyer/account_certificates.py`), and `market logout` refuses it
but for `--local`. What frees its key is `market profile retire`, which retires every
principal of the profile; retirement is refused while a recoverable run or an active
payer binding needs the profile. A retired profile keeps its name, which stays unique
across retired profiles, and `market profile delete` removes a retired profile only
with `--confirm-history-release`.

The key is known only after the writeback, so no check before it can see the key, and
by then the account service has issued a refresh token for the login's session.

## Decisions

### D1 — Login refuses when the key is held by another profile

On the first-login path — after `reconcile` and the second binding lookup, before the
name check and before anything is stored — login looks for the profile holding the
written-back key's principal: an active profile with that principal among its
non-retired principals, primary or retained. That is the store's own invariant, so
login refuses exactly what the store would refuse, including a predecessor key that a
rotation retains. If such a profile exists, login refuses with an `AccountLoginError`
and stores neither the key nor the refresh token. The renew path needs no check: an
active profile bound to the same issuer and subject whose primary is the key is the
key's one holder, and a key differing from the primary is already refused by
`reconcile`.

A profile bound to the issuer and subject that is retired is never renewed.
`account_profile` finds a binding whatever the profile's state, and a retired profile
keeps its last primary, so without a refusal login would store a session in a profile
no command can use, and report success. At both binding lookups — before the writeback
and the one after `reconcile` — login refuses a retired bound profile with an
`AccountLoginError`, naming it, its binding and its retirement, and the remedy of
deleting it and logging in again; `create_account_profile`'s binding check counts
retired profiles, so deleting it is the one way back. Retirement stays final, as
`rotate_profile` and `retire_profile` treat it:

```
login refused: profile 'account', bound to this account at https://id.example.net, is retired;
nothing was stored, and the session this login obtained was revoked.
To log in again, delete it (`market profile delete account --confirm-history-release`),
then run `market login`.
```

The refusal is one message. It names the key, the profile and that profile's binding —
"bound to this account at <issuer>", "bound to account <subject> at <issuer>", or
"bound to no account" — says that nothing was stored, and carries D3's sentence on the
session. Its remedy depends on whether the name the new profile would take, `--profile`'s
or `account`, is the holder's:

```
login refused: the account's key ed25519:Vq3k…x0 is held by profile 'account', bound to
this account at https://accounts.example.net; nothing was stored, and the session this
login obtained was revoked.
To keep the key in a profile bound at https://id.example.net, retire 'account'
(`market profile retire account`), then run `market login --profile <another name>`, or
delete the retired profile (`market profile delete account --confirm-history-release`)
to reuse its name.
```

With the names differing, the remedy is to retire the holder, then run `market login`
again. A blocker to retirement is named by `market profile retire` itself, so the
refusal does not repeat it.

With the holder check first, the name check refuses an active profile only when it
holds another key, and keeps its wording. A retired profile under that name, which
still records its last primary, is refused in its own words:

```
login refused: profile 'account' is retired; choose another name with --profile, or delete it
(`market profile delete account --confirm-history-release`) to reuse its name
```

The specification's name refusal follows the code: it applies to the name the new
profile would take, `--profile`'s or `account`, naming both principals for an active
profile and the retirement for a retired one.

As implemented, the retired name's refusal takes the layout every composed refusal of
login shares rather than the example's single line — "…is retired; nothing was stored,
and <D3's sentence>." with the remedy on its own line — since D3 puts the session
sentence in it. The remedies' commands quote the profile name with `shlex.quote`, since
a name may hold spaces.

Rejected: checking after the name check, which keeps the false message; checking only
primaries, which leaves the store's refusal reachable through a retained key; a message
per kind of holder, where only the binding's description differs; reactivating a
retired bound profile on login, which needs a lifecycle operation of its own that no
one has asked for.

### D2 — A profile bound to the same account under another issuer is retired, not rebound

When the profile holding the key is bound to the same account subject under another
issuer, login refuses as D1 says, and the remedy is to retire that profile and log in
again. No rebinding is built: an issuer move for real buyers is not anticipated, and
the profile left under the earlier issuer can refresh no certificate and log out only
locally, so retiring it gives up only its UUID and its name, which deleting the retired
profile frees. Retirement waits for the profile's recoverable runs and active payer
bindings, which go on signing under its principal meanwhile. A profile's account
binding stays fixed once bound.

The writeback does show that the configured issuer holds the key's private half for
that account — `x` must be the public key of `d`, and the certificate binds the key to
the subject — so the CLI could tell the same custody apart from a stranger. What it
cannot tell is whether the earlier issuer is gone or a live alias of the same service.

Rejected:

- `market login --rebind`, moving the holder's binding to the configured issuer and
  keeping its name, UUID, history and payer bindings. It needs a kit operation that
  replaces a binding's issuer, relaxes the rule that a binding is fixed once bound, and
  adds a second path through login, for a move no one anticipates.
- Rebinding without asking: a configuration edit would silently move a durable
  binding, and where two issuer URLs of one service are both live, each login under the
  other configuration would flip the binding and drop its session.

### D3 — A login refused after sign-in revokes the session it obtained

Everything `login` does after `sign_in` returns runs inside one handler. When login
refuses there, having kept no session, with any of the failures the CLI's account
handler reports — `AccountLoginError`, `ProfileServiceError`, `ProfileStoreError`,
`CredentialProviderError` — it revokes the newest refresh token it holds (the
writeback grant's rotated token once it has one, the sign-in's before) by RFC 7009,
through `AccountServiceClient.revoke`, as `market logout` does, then raises the
refusal. The refusal says the session was revoked. A revocation that fails never hides
or replaces the refusal: it adds one sentence, naming the issuer and the failure and
saying the session is not kept on this machine and lapses at the account service, and
the exit status stays the refusal's. An interrupt sends nothing.

Login holds the writeback grant's rotated token as soon as the refresh answers: the
refresh and the key request are separate steps in `login`, not one call returning both
as `_writeback` does today, so a key request that fails after the refresh rotated the
token still leaves login holding the rotated one to revoke. A refresh answer that rotated
the token but holds no usable access token is refused by the account client as
`RefreshAnswerRefused`, a subclass of `AccountLoginError` carrying the rotated token,
which login holds before the refusal propagates; the client's success result is
unchanged. A service may answer a superseded token's revocation `200`
without ending the session (RFC 7009), so revoking the sign-in's token in its place
would end nothing.

"Having kept no session" bounds the handler by where each write commits. Once the
profile is written, or a renewed token stored, nothing after can fail — the certificate
cache write is best effort. Each of the four typed failures is raised before a
replacement takes effect: the secret-file provider raises `CredentialProviderError` when
its staged write or its rename fails, and the profile repository raises
`ProfileStoreError` or its revision conflict before it writes. A failure after a rename
— a directory fsync or a `chmod`, in the provider or the repository — is raised as an
untyped `OSError`, which is not one of the four, so the handler never revokes a token
that may already be stored. A keyring backend may write an entry and then raise, so the
keyring provider reads the entry back when its write raises: holding the value written,
the store succeeded and returns; holding anything else, nothing was replaced and it
raises `CredentialProviderError`; when the read-back fails too, the outcome is unknown
and it re-raises the backend's exception untyped, which the handler does not revoke on
either. Nothing in this change translates an unknown outcome into one of the four.

The rule is logout's: no session outlives the CLI's hold on it. A refused login held its
token only in memory, but left it live at the account service until it lapsed — thirty
days in the account double — and a refresh token fetches the account's private key by
writeback. A buyer working through D1's remedy logs in more than once, and each refused
attempt would otherwise leave a session behind.

As implemented, the four failures are one tuple, `ACCOUNT_FAILURES`, in
`core_buyer.account_login`, which login's handler and the CLI's account handler both
catch, so the two cannot drift apart. A composed refusal places the session sentence
between what was refused and the remedy; any other refusal has it appended to its
message, keeping its type and attributes.

Rejected: leaving the session to lapse, as today; revoking on D1's refusal alone, which
leaves the other refusals after sign-in leaving theirs with no reason to differ.

Left as it was: an interrupt raised inside a keyring backend's write is wrapped as
`CredentialProviderError`, as the provider wrapped it before this design, so login
revokes on it; changing that lies outside this decision (pre-closeout review 24, F1's
fresh-context check). The certificate refresh drops a refused refresh answer's rotated
token, a defect predating this change that only an issuer breaking RFC 6749 §5.1
reaches; the owner accepted leaving it, and it is an unowned row in
`openspec/changes/README.md` (implementation review 16, F1's triage).

### D4 — The holder is found by one kit function, checked by login and guarded below it

- `market_identity.profiles` gains `principal_holder(store, principal)`, the active
  profile holding the principal among its non-retired principals, or `None` — the rule
  the store's own validation applies. It takes a validated `ProfileStore` and
  `Identity`, whose models refuse an unknown scheme or a malformed identifier when they
  are built, and like the module's other store functions it does not check its
  arguments' types at runtime. `rotate_profile`'s check that a replacement principal
  belongs to no other profile is the same rule and calls it. Doing so changes one
  behaviour, for a state only a hand-written store holds — a retired profile keeping a
  retained principal: rotation follows the store's rule that a retired profile holds
  nothing, where its own loop refused.
- `BuyerProfileService.profile_holding(principal)` answers it over a fresh load, beside
  `account_profile` and `profile_named`, the queries login already decides through.
  `AccountLogin.login` makes D1's check with it and composes the refusal, since only
  login knows the configured issuer, the name the new profile would take and D3's
  sentence. The returned `BuyerProfile` carries everything the message needs: its name,
  its state and its account binding.
- `create_account_profile` checks `principal_holder` against the very store it
  replaces, beside its existing name and binding checks, and refuses with a
  `ProfileServiceError`, so another process creating a profile with the key between
  login's check and the write is refused rather than crashing.
- The store's validation failures — `ProfileStore` built by `_next_store`, and the
  validation in `ProfileRepository.replace` and `update` — are raised as
  `ProfileStoreError`, as `_parse_store` already raises a store it cannot read. It
  subclasses `ValueError`, so no handler changes, and any later path that breaks a store
  invariant is reported by the CLI's account handler instead of a traceback.

Rejected: the check in `create_account_profile` alone, which runs after the name check
and lacks the message's context; no guard below login, which leaves the race to crash;
leaving the store's validation error untyped, the exception no layer handles.

### D5 — Implementation cadence

One round, implemented in one session, then closeout: the kit's `principal_holder` and
its typed validation failures with their unit tests; the service's query and the guard
in `create_account_profile`; and login's check, its refusal, the name refusal's
rewording, the retired bound profile's refusal and the revocation on refusal, with
integration tests in `core/buyer/tests/integration/test_account_login.py` against the
account double; and D6's cleanup rule at its four sites, with unit tests in
`core/buyer`. The work is small and one flow, each slice tested through the next.

### D6 — A failed mutation deletes only the secrets the store does not name

The profile service stores a secret, replaces the store, and on any failure deletes the
secret it stored, in four places: creating a profile with a generated key, a rotation's
replacement key, `create_account_profile`, and `renew_account_session` when the session
had ended. `ProfileRepository._write_atomic` can raise after its rename, when its
`chmod` or directory fsync fails, with the store naming the secret already in place;
each site then deletes a secret the visible profile names, leaving a profile whose key
or session is gone.

One private service helper, used at the four sites, applies one rule: after `replace`
raises, it reloads the store and deletes only the references the reloaded store does
not name, as `profile_credential_references` lists them; when the reload fails too, it
deletes nothing, since a leftover secret is harmless and a profile naming a deleted one
is not. A secret the provider creates but then fails to report stored is the
provider's to remove: the secret-file provider's exclusive create, whose directory
fsync fails after the file exists, attempts to remove the file and raises the fsync's
`OSError` unchanged; a removal that fails too leaves an orphan secret no profile names,
which is harmless. The original exception propagates unchanged, so a failure after a rename stays
an untyped `OSError` and D3's handler never revokes on it.

Rejected: a change of its own, whose design and review would outweigh a fix in the file
and requirement this change already edits; a typed commit-uncertain error from the
repository, which D3's handler and the CLI's account handler would each have to
classify.

## Non-goals

- Rebinding a profile to another issuer (D2). Revisit when an account service issuer
  move is anticipated for real buyers.
- Rotating an account's key, which keys each device holds would bring (an open gap of
  the roadmap's Goal 9). A repeat login receiving another key is already refused, and
  D1's holder counts retained predecessors, so the refusal stays right once rotation
  retains them.
- Reporting a failure after a rename as a refusal (D6). It reaches the buyer as a
  traceback, as today; it needs an I/O error after a successful rename, and typing it
  would give the CLI a new error kind to classify.

## Open Questions

None.

## Verification

Integration tests of `market login` against the account double, with a real profile
store, show: the refusal for a holder bound to the same account under another issuer,
to another account, and to none, each message and remedy, and that nothing was stored;
the refusal before the name check when the holder carries the name; the retired
profile's name refusal; the refusal of a retired bound profile at a later login; the
session revoked on a refusal after sign-in, and a failed revocation reported without
hiding the refusal; and, when the key request fails after the refresh rotated the
token, the revocation request carrying the rotated token rather than the sign-in's —
asserted on the token sent, since the double ends the session for either. Unit tests in
`kit/identity` show `principal_holder` over primaries, retained and retired principals
and retired profiles, and a store invariant failing as `ProfileStoreError`. Unit tests
in `core/buyer` show, at each of D6's four sites, a store replacement failing after its
rename keeping the secrets the visible store names, and one failing before it deleting
them. The delta's scenarios state each of these behaviours. Unit tests in `kit/identity`
also show a keyring write that raises returning when the entry holds the value written,
raising `CredentialProviderError` when it does not, and re-raising the backend's
exception when the read-back fails; an integration test shows a repeated login whose
keyring raises after writing keeping the new session, unrevoked.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — login refuses a held key before its name check; the retired name's and the retired bound profile's refusals | `openspec/specs/marketplace-identity/spec.md#requirement-login-writes-the-account-key-into-an-account-bound-profile` (by the archive); `openspec/specs/marketplace-identity/architecture.md#account-login-and-the-account-service` |
| D2 — a profile bound under another issuer is retired, not rebound; a binding is fixed once bound | `openspec/specs/marketplace-identity/architecture.md#account-login-and-the-account-service` (the remedy is in the refusal, so `docs/buyer-quickstart.md` gains nothing) |
| D3 — a refused login revokes its newest refresh token; `RefreshAnswerRefused`; the keyring provider's read-back | `openspec/specs/marketplace-identity/spec.md#requirement-login-writes-the-account-key-into-an-account-bound-profile` (by the archive); `openspec/specs/marketplace-identity/architecture.md#account-login-and-the-account-service`; the read-back in `openspec/specs/marketplace-identity/architecture.md#local-buyer-profile-boundary` |
| D4 — `principal_holder`, the service's query and guard, the store's invariant failing as `ProfileStoreError` | `openspec/specs/marketplace-identity/architecture.md#local-buyer-profile-boundary`; the typed failure in `openspec/specs/marketplace-identity/spec.md#requirement-durable-local-buyer-profiles-separate-metadata-from-credentials` (by the archive) |
| D5 — implementation cadence | No permanent destination: it ordered this change's work alone |
| D6 — a failed mutation deletes only the secrets the store does not name; the secret-file provider's attempted removal | `openspec/specs/marketplace-identity/spec.md#requirement-durable-local-buyer-profiles-separate-metadata-from-credentials` (by the archive); `openspec/specs/marketplace-identity/architecture.md#local-buyer-profile-boundary` |
| Roadmap currency | No edit: `docs/development/ROADMAP.md`'s Goal 9 account-login paragraph states no refusal this change adds or removes, and the change closes no gap row |
| Campaign index currency | `openspec/changes/README.md`: this change's row set to `in closeout`, its notes compressed, and its link pointed at the archived directory; the campaign graph line and paragraph naming it unchanged |
| Capability index | No edit: `openspec/specs/README.md` already lists `marketplace-identity`, which has no `index.md` |
