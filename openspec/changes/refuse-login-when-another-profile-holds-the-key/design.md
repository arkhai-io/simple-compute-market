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
and stores neither the key nor the refresh token. The renew path needs no check: a
profile bound to the same issuer and subject whose primary is the key is the key's one
holder, and a key differing from the primary is already refused by `reconcile`.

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

Rejected: checking after the name check, which keeps the false message; checking only
primaries, which leaves the store's refusal reachable through a retained key; a message
per kind of holder, where only the binding's description differs.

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

"Having kept no session" bounds the handler: once the profile is written, or a renewed
token stored, nothing after can fail — the certificate cache write is best effort — and
a provider failure storing a renewed token leaves the earlier stored token in place,
since the provider replaces it by renaming a staged file, so revoking the new token ends
only the new session.

The rule is logout's: no session outlives the CLI's hold on it. A refused login held its
token only in memory, but left it live at the account service until it lapsed — thirty
days in the account double — and a refresh token fetches the account's private key by
writeback. A buyer working through D1's remedy logs in more than once, and each refused
attempt would otherwise leave a session behind.

Rejected: leaving the session to lapse, as today; revoking on D1's refusal alone, which
leaves the other refusals after sign-in leaving theirs with no reason to differ.

### D4 — The holder is found by one kit function, checked by login and guarded below it

- `market_identity.profiles` gains `principal_holder(store, principal)`, the active
  profile holding the principal among its non-retired principals, or `None` — the rule
  the store's own validation applies. `rotate_profile`'s check that a replacement
  principal belongs to no other profile is the same rule and may call it.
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
rewording and the revocation on refusal, with integration tests in
`core/buyer/tests/integration/test_account_login.py` against the account double. The
work is small and one flow, each slice tested through the next.

## Non-goals

- Rebinding a profile to another issuer (D2). Revisit when an account service issuer
  move is anticipated for real buyers.
- Rotating an account's key, which keys each device holds would bring (an open gap of
  the roadmap's Goal 9). A repeat login receiving another key is already refused, and
  D1's holder counts retained predecessors, so the refusal stays right once rotation
  retains them.

## Open Questions

None.

## Verification

Integration tests of `market login` against the account double, with a real profile
store, show: the refusal for a holder bound to the same account under another issuer,
to another account, and to none, each message and remedy, and that nothing was stored;
the refusal before the name check when the holder carries the name; the retired
profile's name refusal; the session revoked on a refusal after sign-in, and a failed
revocation reported without hiding the refusal. Unit tests in `kit/identity` show
`principal_holder` over primaries, retained and retired principals and retired profiles,
and a store invariant failing as `ProfileStoreError`. The delta's scenarios state each
behaviour.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/marketplace-identity/spec.md`, "Login writes the account key into an account-bound profile"; `openspec/specs/marketplace-identity/architecture.md`, "Account login and the account service" |
| D2 | `openspec/specs/marketplace-identity/architecture.md`, "Account login and the account service" (the remedy, and that a binding is fixed once bound) |
| D3 | `openspec/specs/marketplace-identity/spec.md`, "Login writes the account key into an account-bound profile"; `openspec/specs/marketplace-identity/architecture.md`, "Account login and the account service" |
| D4 | `openspec/specs/marketplace-identity/architecture.md`, "Local buyer profile boundary"; the typed failure in `openspec/specs/marketplace-identity/spec.md`, "Durable local buyer profiles separate metadata from credentials" |
| D5 | No permanent destination |
