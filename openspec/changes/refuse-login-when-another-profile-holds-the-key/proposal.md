# Refuse login when another profile holds the key

## Why

`market login` crashes with an unhandled pydantic `ValidationError` traceback, "an
active principal may belong to only one profile", when the key the account service
writes back is already the active principal of another profile. One case is a profile
bound to the same account under an earlier issuer URL, after the account service moves
to a new one. The service side completes: authorization, the sign-in callback, the
token grant and the writeback. But nothing is stored, and the session the login
obtained is left to lapse.

`AccountLogin.login` renews a profile bound to the account under the same issuer and
refuses a taken profile name. It never checks whether the key's principal is already
active in another profile before `BuyerProfileService.create_account_profile` adds one,
so the profile store's own invariant refuses the write as an exception no layer above
it handles.

## What Changes

- **Login refuses instead of crashing.** When the written-back key's principal is
  active in another profile, `market login` refuses with an `AccountLoginError`. The
  error names the profile that holds the key and says how to proceed, and the login
  stores nothing (design D1).
- **The session obtained does not outlive the refusal**, if the design session settles
  that it should be revoked (open question Q1).
- **A profile bound under an earlier issuer** gets the remedy the design session
  chooses (open question Q2).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `marketplace-identity`: "Login writes the account key into an account-bound profile"
  gains the refusal and its scenario.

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

- D1: the refusal, to `marketplace-identity`'s login requirement.
- Q2, once settled: the remedy for a profile bound under an earlier issuer, to
  `docs/buyer-quickstart.md` if it is a step a buyer takes.
