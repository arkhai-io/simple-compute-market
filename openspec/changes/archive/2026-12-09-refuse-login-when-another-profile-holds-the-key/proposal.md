# Refuse login when another profile holds the key

## Why

`market login` cannot keep the account's key when the key the account service writes
back is already the active principal of another profile. One case is a profile bound
to the same account under an earlier issuer URL, after the account service moves to a
new one. The service side completes: authorization, the sign-in callback, the token
grant and the writeback. Then login fails in one of two ways:

- When the name the new profile would take is the holding profile's — the common case,
  since a first login names its profile `account` — the name check refuses with a false
  message naming the same principal twice as two keys, and tells the buyer to choose
  another name.
- With another name, the profile store's own invariant, "an active principal may belong
  to only one profile", refuses the write as a pydantic `ValidationError` no layer above
  it handles, and the buyer sees a traceback.

Nothing is stored either way, and the session the login obtained is left live at the
account service, as it is after every other refusal following sign-in.

`AccountLogin.login` renews a profile bound to the account under the same issuer and
refuses a taken profile name, but never checks whether the key's principal is already
active in another profile before `BuyerProfileService.create_account_profile` adds one.

## What Changes

- **Login refuses instead of crashing** (D1). When the written-back key is held by
  another profile, `market login` refuses before its name check and before storing
  anything, naming the profile, its binding, and how to proceed. A retired profile under
  the name login would use is refused in its own words, and a retired profile bound to
  the account is refused rather than renewed.
- **A profile bound under an earlier issuer is retired, not rebound** (D2). The remedy
  the refusal names is `market profile retire`, then a login under another name or after
  deleting the retired profile.
- **A login refused after sign-in revokes its session** (D3), best effort, for every
  such refusal; a failed revocation never hides the refusal.
- **The holder is found by one kit function, and the store's invariant fails typed**
  (D4): `market_identity.profiles` gains `principal_holder`, the profile service a query
  over it and a guard in `create_account_profile`, and the store's validation failures
  are raised as `ProfileStoreError`.
- **A failed profile mutation deletes only the secrets the store does not name** (D6):
  where a store replacement fails after its rename, the profile service keeps the
  secrets the visible store names instead of deleting them.

### Non-goals

- Rebinding a profile to another issuer (D2).
- Rotating an account's key.
- Reporting a failure after a store or secret rename as a refusal (D6).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `marketplace-identity`: "Login writes the account key into an account-bound profile"
  gains the holder refusal, the retired profile's name refusal, the refusal of a retired
  bound profile, the name refusal's alignment with the default name, and the revocation
  of a refused login's session, with their scenarios. "Durable local buyer profiles
  separate metadata from credentials" gains that a store invariant's failure is reported
  as a profile-store refusal, and that a mutation failing after its replacement became
  visible keeps the secrets the visible store names.

## Dependencies and Related Changes

- Corrects a defect in `add-buyer-account-login`'s login, found during
  `qualify-account-login-against-the-hosted-service`'s live verification. Both are
  archived.
- Independent of `add-buyer-compute-rfqs`, which builds on the same login.

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the holder refusal, its message and remedy, and the name refusal's wording, to
  `openspec/specs/marketplace-identity/spec.md` (archive), "Login writes the account key
  into an account-bound profile", and `marketplace-identity/architecture.md`, "Account
  login and the account service".
- D2: that a profile bound under another issuer is retired rather than rebound, and that
  an account binding is fixed once bound, to `marketplace-identity/architecture.md`,
  "Account login and the account service". The remedy is in the refusal itself, so
  `docs/buyer-quickstart.md` gains nothing.
- D3: a refused login's revocation of its session to `marketplace-identity/spec.md`
  (archive), "Login writes the account key into an account-bound profile", and
  `marketplace-identity/architecture.md`, "Account login and the account service".
- D4: `principal_holder` as the one rule for a principal's holder, and the store's
  invariant failing as `ProfileStoreError`, to `marketplace-identity/architecture.md`,
  "Local buyer profile boundary"; the typed failure to `marketplace-identity/spec.md`
  (archive), "Durable local buyer profiles separate metadata from credentials".
- D5: no permanent destination — the implementation cadence orders this change's work
  alone.
- D6: a failed mutation deleting only the secrets the store does not name, to
  `marketplace-identity/spec.md` (archive), "Durable local buyer profiles separate
  metadata from credentials", and `marketplace-identity/architecture.md`, "Local buyer
  profile boundary".
