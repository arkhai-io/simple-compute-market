# Design: refuse-login-when-another-profile-holds-the-key

## Context

`AccountLogin.login` (`core/buyer/src/core_buyer/account_login.py`) signs in, looks
for a profile bound to the issuer and account subject, and renews it if one exists.
Otherwise it writes the key back, looks again, refuses a profile name another key
holds, and creates an account profile. The profile store
(`kit/identity/src/market_identity/profiles.py`) refuses any state in which one
active principal belongs to two profiles. Login never checks this before creating
the profile, so the store's `ValueError`, raised inside pydantic validation, reaches
the buyer as a traceback.

The key is known only after the writeback, so a check before the writeback cannot
see it. By the time the refusal is due, the account service has already issued a
refresh token for the login's session.

## Decisions

### D1 — Login refuses when the key is active in another profile

After the writeback and before creating a profile, login looks for a profile whose
active principals include the written-back key's principal. If one exists, login
refuses with an `AccountLoginError` that names that profile and the remedies, and
stores neither the key nor the refresh token. The store's invariant stays as the
last guard; login no longer relies on it to refuse.

## Open Questions

### Q1 — The session obtained before the refusal

Whether login revokes the refresh token it obtained when it refuses (RFC 7009, as
`market logout` does), or leaves the session to lapse. Revoking leaves nothing
behind at the account service. It also adds a request whose failure must not hide
the refusal.

### Q2 — A profile bound to the same account under an earlier issuer

When the profile holding the key is bound to the same account subject under another
issuer URL, the likely cause is that the account service moved. Options:
- refuse, and name `market profile delete` as the remedy;
- offer an explicit flag that rebinds that profile to the new issuer, keeping its
  key and history;
- rebind it without asking.

Which issuers count as the same service is not something the CLI can know by
itself.

## Verification

A unit test of `AccountLogin.login` with a profile store whose other profile holds
the written-back key shows the refusal, its message, and that nothing was stored. A
scenario in the delta states the refusal.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/marketplace-identity/spec.md`, "Login writes the account key into an account-bound profile" |
