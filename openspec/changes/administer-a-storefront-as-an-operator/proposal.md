## Why

A deployed storefront's administrator routes admit a principal durably registered under one
of its configured administrator subjects. Its CLI's administrator client
(`market_storefront.cli_common.admin_client`) can sign only as the storefront itself: it
builds its signer with `resolve_marketplace_signer`, which refuses a credential that is not
the storefront's configured principal (`resolve_storefront_signer`), and it addresses the
request to, and expects answers published by, its signer. A request signed by any other key
is refused locally. When the configured principal is lent to an operator's key, the
storefront answers `421`, and the client reports `wrong_principal`. So an operator administers
the prod storefront only from inside its pod.

Testing against the 0.5.0 image on 2026-12-13 (in `compute-market-internal-infra`, by the
release coordinator) found that the storefront's side already works. A request signed by an
operator key registered as its own administrator subject, addressed to the storefront's
principal, is admitted through the public edge, and its answer verifies. It also found a
silent no-op. A principal added to an administrator subject already registered in the
storefront's database is accepted at startup but never activated
(`initialize_administrator_identities` in `market_storefront/admission.py`), so its requests
get `403`.

The owner asked for the procedure in the handbook and a Makefile target for convenience.

## What Changes

- The administrator client signs with an operator credential when one is supplied, read from
  an environment variable of its own, without matching it against the storefront's configured
  principal. It addresses every request to the storefront's configured principal and verifies
  answers against it. With no operator credential it signs as the storefront, as today, so
  in-pod use is unchanged. This covers every command using that client (pool overrides, deals,
  and publication's administrator calls).
- The storefront refuses to start, or warns, when a configured administrator principal is not
  durably active for its subject, so that the no-op above cannot happen silently. The design
  settles which.
- The operator handbook gives the procedure:
  - generating an operator key on the operator's own machine;
  - the minimal local configuration and the environment variable;
  - pinning the operator as an administrator subject of its own in a deployment's values.

  The Makefile gains a target that generates the key and prints only its public identifier.
- Tests: an administrator command signed by an operator key that is not the storefront's,
  admitted when that key is registered and refused when it is not.

Open for design, not decided here:

- the environment variable's name, and whether a credential file path is also accepted;
- refusal or warning for an inactive configured principal, and what a deliberate removal looks
  like;
- whether seller-role commands (escrow claims, contact re-delivery), which act as the
  storefront itself, stay in-pod only. The release coordinator's test assumed they do.

## Capabilities

### Modified Capabilities

- `marketplace-identity`, or wherever the storefront's administrator admission is specified:
  an administrator principal configured but not active is refused or reported, not ignored.

### New Capabilities

None.

## Non-Goals

- Authorizing administrators by account: that is `authorize-administrators-by-account`, which
  can build on this client.
- Deploying an operator's administrator entry: that is the deployment's, done from
  `compute-market-internal-infra`.

## Impact

- `domains/vms/storefront/src/market_storefront/cli_common.py`, `utils/config.py`,
  `admission.py`, and the storefront's tests.
- `docs/operator-handbook.md` and the Makefile.
