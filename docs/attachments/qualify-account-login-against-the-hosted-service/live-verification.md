# Live verification: qualify-account-login-against-the-hosted-service

The deployment's sanitized summary of the change's live verification run (D2, D13), in
the form section 7.1 states. It names no account identifier: each observation is stated
as the relation its comparison proved. Raw logs and records stay in the deployment's own
storage.

## Provenance

| | |
|---|---|
| Run | 2026-12-05 |
| Source revision | `4e43ccb93210dc40a9d41067c44301b88dfed3d8` |
| Target alias | `dev-account-login` |
| Account service revision | `677b9153412139aa` |
| Web client revision | `ff56ed8b485181d6` |
| Run settings | refresh reuse grace 60 s, clock bound 5 s, poll bound 120 s |
| Module | `e2e_account_login_live`, `e2e-tests/tests/e2e/roles/scenarios/account/test_account_login_live.py` |

The account service and web client revisions are opaque labels, as the run logged them.
Each is the first 16 hexadecimal characters of the SHA-256 of its build's full 40-hex
revision. That is not a commit prefix, and it cannot be reversed without that build's
repository; the deployment holds what each identifies.

The `market` under test was installed from the source revision's wheels
(`make dist-ci`, `make -C e2e-tests init`), and its `arkhai-core-buyer` was checked
byte-equal to the source revision's `core/buyer` sources. The run trusted the system
roots alone: no CA bundle setting, and no `SSL_CERT_FILE` or `SSL_CERT_DIR` in the
runner.

**Topology note (the owner's ruling under D2, change log seq 68).** The development
environment's SCM services ran `9755d0778aa79b8824dc8f2157fbe54ad1c7d0ff`, the `dev`
revision the source revision merges. Outside `openspec/`, `docs/`, `e2e-tests/` and
`tools/`, the source revision differs from it only in:
- `core/buyer`, the CLI, which no deployed service runs;
- lockfiles;
- the bare-metal buyer's version and `arkhai-core-buyer` floor;
- one VM storefront integration test;
- the root Makefile's e2e test target.

The web client's version 3 corpus was generated from `arkhai-kit-identity` 0.7.0 and
`arkhai-kit-authenticated-requests` 0.2.0 wheels byte-identical to that revision's
builds. `kit/identity` and `kit/authenticated-requests` are unchanged between it and the
source revision. Under `kit/`, only `kit/deal-lifecycle-buyer/uv.lock` differs: it
records the `arkhai-core-buyer` version change.

## Observations

| Observation | Outcome |
|---|---|
| The code-grant login | made |
| Rotation | made |
| The device-grant login | made |
| Logout | made |
| The web client | made |

All nine stages passed, in 90 s of wall time. This was the deployment's second run. The
first was interrupted at collection, before any stage ran, because its configuration
directory lacked the harness's base `config.yml`, which other modules' collection reads.

## What was observed

- **The code-grant login.** `market login` signed in through the test client's approval
  policy, its browser step taken by the harness's command.
  - The account-bound profile's certificate held ACCOUNT.SUBJECT as its subject, and
    `typ`, `alg`, `iss`, `aud`, a lifetime of 1800 s and `cnf.jkt` as the key's
    thumbprint.
  - It verified under ACCOUNT.ISSUER_ENTRY, the issuer entry the deployment's
    registries pin.
  - The profile holds the key the service wrote back.
- **Rotation.** Two refreshes through the CLI's certificate source on the code-grant
  login's session each stored a new token, and the second succeeded with the first's.
  - Past the grace and the clock bound, the token the first refresh superseded (the
    login's own) was refused `invalid_grant`.
  - Then the session's current token, the second refresh's, was refused
    `invalid_grant`: the session was revoked.
- **The device-grant login.** The test client's policy approved `market login --device`,
  without the module approving it. The login produced a fresh session on the same
  profile, with the same subject and the same written-back principal as the code-grant
  login.
- **Logout.** `market logout` ended the device-grant session locally and kept the key
  and the binding. The token that session held was then refused `invalid_grant`.
- **The web client.** The hosted web client's evidence held a version 3 `listing.list`
  request with role `buyer` and no account.
  - The request verified under exactly the principal the CLI's code-grant login wrote
    back.
  - The compute registry's answer verified under exactly WEB_CLIENT_AUTHORITY, which is
    among the request's audience, with status 200 and the request's request ID, method
    and operation.

## Limits

- The login observations ran through the test client's approval policy, as the module
  requires. A person's login by both grants, through the hosted service's own sign-in,
  was observed by the deployment separately, on the same account and principal, and is
  recorded in its own evidence.
- The web client's evidence was exported from the deployment once, before the run,
  through the web client's operator job. The deployment attests that its request and
  answer are a pair.
