## Why

A storefront's administrator routes (`/api/v1/admin/*`) admit a request only when its
signer's principal is pinned under the storefront's `identity.administrators`. A deployed
storefront pins its own identity there, and its CLI's administrator client
(`market_storefront.cli_common.admin_client`) signs as that identity and expects answers
published by its signer. So an operator can administer a deployed storefront only from inside
its pod (`kubectl exec … market-storefront …`), or by copying the storefront's signing key out
of its Secret, which the owner does not want.

The marketplace now has accounts. `marketplace-identity` already defines the pieces an
account-authorized administrator needs: the CLI logs in to its account service and receives
its account's one key by writeback, an account certificate binds that key to the account, and
every authority's admission core verifies a request's `Market-Account` certificate against the
issuers it configures and adds the verified account to the admitted request, while "The
certificate MUST state no grant: what an authenticated account may do is each route's policy".
What is missing is a policy that grants the administrator role to an account.

## What Changes

- A storefront MAY pin an administrator by account, an issuer and an account subject, beside
  the administrators it pins by principal. A request on an administrator route whose admitted
  account matches a pinned administrator account is admitted as that administrator, whichever
  key the account certificate binds.
- Administrators pinned by principal keep working unchanged, so the storefront's own identity
  still administers from inside its pod.
- The storefront CLI's administrator commands can run from an operator's own machine against a
  deployed storefront's public base URL: they sign with the operator's logged-in account key,
  attach its account certificate, and verify answers against the storefront's published
  identity rather than the signer's.
- The operator handbook gains the procedure, and the Makefile a convenience target, for an
  operator to obtain an administrator credential on their own machine and for the operator of a
  deployment to pin the administrator account.

Open for design, not decided here:

- the configuration form of an administrator account, and whether one entry may name an
  account under several issuers;
- whether an account pin is per role (operator, provisioning, …) as principal pins are today,
  and how it meets `Role authorization binds complete principals to stable subjects`, which
  makes the subject stable across the account's key rotation;
- what the storefront does when its configured issuer is unreachable, or a certificate is
  expired or its account is disabled (admission already refuses an expired certificate;
  whether administrator routes need anything stronger, such as a shorter lifetime);
- whether the registries' administrator routes take the same policy in this change or later;
- whether an operator's machine also needs a key of its own that is not an account key, and so
  whether the handbook keeps a key-generation procedure at all.

## Capabilities

### Modified Capabilities

- `marketplace-identity`: an administrator role granted to a verified account.
- `storefront-publication`, or wherever the storefront's administrator configuration is
  specified (the design settles which).

### New Capabilities

None.

## Non-Goals

- Do not change the account certificate, key writeback or login contracts.
- Do not remove administrators pinned by principal.
- Do not deploy: pinning a real account in an environment's values is the deployment's, done
  by the release coordinator from `compute-market-internal-infra`.

## Impact

- The storefront's admission and its administrator configuration, and their tests.
- The storefront CLI's administrator client and commands.
- `docs/operator-handbook.md`, the Makefile, and the account-login guide where it names what an
  account can do.
- `arkhai-accounts` is unchanged: what it issues is SCM's contract already.
