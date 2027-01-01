# Arkhai mediation kit

This library speaks the Agreement-pinned `arkhai.mediation.v1` authority. It does
not contact payments, compute remedies or hold a servicing daemon. The owning
role supplies the exact Agreement, commitment reference and durable operation
store through `market_deal_lifecycle.adapters.submit_dispute`.

## First use

From a clean checkout, with the repository's normal Python/uv prerequisites:

```sh
make dist && env -u ALL_PROXY -u all_proxy NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 make -C kit/arkhai-mediation demo
```

This opens the library's actual filing/append/read surface against its installed,
vector-derived in-process fake: a payee claimant loses a filing response, reads
one case, retries the same key and appends evidence. Expected output includes
`unknown`, one case, `accepted`, and record sequences `[1, 2]`. No containers,
server, database, seed files or real credentials are needed. The target belongs
to the invocation; nothing remains running. The fake takes protection and ruling
answers as inputs, never simulates financial rules. Tests are library integration
against that peer; they are not hosted qualification.

```sh
env -u ALL_PROXY -u all_proxy NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 make -C kit/arkhai-mediation test
```

## Composition

- Construct `MediationClient` with the Agreement's `DisputeAuthority` and a
  `MediationCredential(identity, token=SecretStr(...))`. Identity is the entire
  interface/origin/account/record-key tuple, not just an account. The token is the
  party's owner-scoped bearer credential, which the role resolves through its
  `[[DisputeCredential]]` entry's `resolve()` (its secret overlay's `api_key`, or
  the variable `api_key_env` names); the client reads no environment. The token is
  keyword-only and checked at construction: one that is not a `SecretStr` raises
  `TypeError`, and an empty one, one with surrounding whitespace, or one with a line
  break raises `ValueError`, so a positional call passing a variable name fails
  there rather than sending the name as a token.
  Non-loopback origins require HTTPS. Redirects are never followed.
  `ca_bundle=` names a PEM bundle the client verifies the authority against in
  place of the default trust store, for an authority behind a private CA; a role
  passes its credential's `ca_bundle_path`. The bundle is loaded at construction,
  so one that is missing, unreadable or malformed raises `OSError` before any
  request, and an empty path raises `ValueError` rather than reading as the
  default store. The process's trust store is never changed, and without
  `ca_bundle` the client uses the default trust store. A `transport=` supplied
  for a test keeps its own TLS settings; the bundle is still loaded.

  ```python
  # disputes is the role's DisputeConfig; resolve() raises ValueError when the
  # credential's variable is unset, which a role reads as no usable credential.
  credential = disputes.credential_for(authority)
  if credential is not None:
      client = MediationClient(
          authority, MediationCredential(authority.identity, token=credential.resolve()),
          ca_bundle=credential.ca_bundle_path,
      )
  ```
- Construct `MediationAdapter(binding, exact_agreement, client)`, then inject it
  into the neutral dispute table. The binding must match the Agreement's authority.
  `effects_request` builds validated free-form requests. `delivery_end` maps the
  neutral intent without sending seller payment stops or reversals. Supply the
  buyer's kept `SignedDeliveryEndClaim` as `concurrence=` on the adapter (or on
  `delivery_end_request`); adoption verifies the exact claim, Agreement digest and
  seller principal. Invalid concurrence can still be submitted as raw evidence
  in an `InterfaceRequest` for operator review. Neither mapper calculates remedies.
  The foundation's caller-owned atomic operation store rejects changed command
  content before I/O. A delivery-end claim equal to one already filed on the
  Agreement, by either party, adopts that signed case. Any other claim is filed at
  once as a case of its own, naming no earlier case: SCM relies on the authority to
  read it as a revision from its own record and net earlier cases' effects, and an
  authority that does not treats it as an ordinary case for an operator. Each claim
  reserves one writer per exact commitment, Agreement, authority and fixed request,
  and its authority key binds that request, not the caller key; a concurrent
  caller of the same claim is pending until the signed case can be adopted. A claim
  is pending while an earlier, different claim of the same caller is not on the
  authority's record, whether its outcome is unknown or it was refused outright,
  since the caller's operation store records only that it was sent. Under a store
  marketplace 0.4.0's adapter wrote, whose one writer names no claim, a changed
  claim is pending until any delivery-end is on the record. Whether a claim's end has
  come is the authority's to judge, on its own clock: the adapter sends a claim whatever
  the filer's clock reads. The authority refuses one its clock has not reached
  `400 invalid_request`, the answer a malformed filing gets too, and records nothing
  under the key. Within `CLAIM_RESEND_SECONDS` of the claimed end the adapter answers
  that refusal pending, and the caller submits the same command again, which sends the
  identical request under the same key; further from it the refusal is final, as the
  authority's other 4xx refusals are at once. `MediationClient.describe()` reads the authority's public
  description at its root, validated as the published `Description`. It lists the
  authority's `rule_systems`, each a chain of links in order of precedence with the
  dispute types it takes, and its `default_rule_system`.
  `rule_systems.rule_system_taken(description, name)` gives the one a case takes
  under an Agreement naming `name`, or none: the authority refuses no name, so one
  it does not hold gives the default. A case of a dispute type outside the result's
  `accepted_dispute_types` takes the default too, which the caller compares. The result's `mechanical_rules` are the
  `mechanical` link's `rules`, or `None` where the chain has no such link. Their
  `delivery_end` says which delivery-end claims the authority rules by itself: the
  first payee-endorsed claim, and, where `revisions` is present, a payee's revision
  ending no later than the latest earlier claim, ruled once every earlier case has
  closed or applied its effects. A claim they do not rule goes on along the chain,
  to an adjudicator where one follows, and otherwise to an operator. A ruled record
  entry states its `basis`, and with basis `adjudicator` the adjudicator's id and key.
  The authority has no record for an Agreement until its first filing, and
  answers a read of the first record page `404 invalid_request`. `read`, which
  the delivery-end filing also reads through, takes that answer as an accepted,
  empty record: no dispute, no case. The authority gives a reader who is no party
  the same answer, and no published route says which account a token
  authenticates, so this rests on the credential authenticating the Agreement's
  party, which the contract gives no way to check: under a credential for another
  account every unfiled deal, and any case filed before the first accepted read,
  reads as none. A usable filing acknowledgement still requires the signed filed
  entry, and a `404` after a page was read, any other refusal, and every
  verification failure remain failures.
  Pass `client=None` when only local `DeliveryEndClaims` signing/verification is
  available: receipt-only surrender needs no authority credential or network.
- `evidence.evidence_item(kind, producer=..., at=..., body=...)` packages exact bytes
  as one evidence item, for a filing or an append alike. The caller states the
  producer, the party that produced those bytes: its own for its own evidence, another
  service's for a document that service signed. `build_append(case_ref, items,
  producer=...)` packages marketplace evidence items through it, and `build_answer`
  states the seller that signs the answer.
- `read` verifies the pinned key, Agreement, transaction, sequence continuity and
  case association across all pages. It returns signed records as independent
  evidence and projects per-part/delivery effects. Aggregate penalties stay in
  the signed authority record: SCM must not invent their per-part decomposition.
  Per-case filing protection is not an assertion that a payment extension remains
  open; only a payment-authority read establishes that.
- `case` returns the existing accepted/pending filing-outcome envelope. Accepted
  case bindings must match the requested case, Agreement and transaction; pending
  protection must name the requested case. Recovery preserves pending outcomes
  without another filing and still requires the original signed filed record.
- Supply `capture=...` on the client to persist exact response bytes in the role's
  evidence store. The record projection also retains a canonical signed entry;
  that projection is not a substitute for exact transport-byte capture.
- `access_check.check_mediation_access(credentials, offered_entry, origin)` proves
  a storefront's access to one authority from its own process, since a storefront
  builds its client only when a deal first needs it, and reports the rule system a
  case under its options takes there. From the storefront's `[[DisputeCredential]]`
  entries it takes the `arkhai.mediation.v1` one naming the origin, resolves its
  token, builds the client with its `ca_bundle_path`, and makes one authenticated
  respondent read, asserting nothing about the answer. It then awaits
  `offered_entry`, which the caller supplies, for the `DisputeEntry` the
  storefront's options under that authority take, and reads the public description,
  which must name the entry's authority. An `ok` outcome states the `rule_system` a
  case takes, the entry's or, where it names none, the authority's default, and
  `mechanical_rules`, whether its chain holds them; where `offered_entry` answers
  `None` the options do not name the authority, and the outcome says so. Otherwise
  it is the first failing step: `configuration` (no such credential naming the origin, or
  more than one, which the origin alone cannot choose between; an account or
  record key the contract refuses; plain HTTP outside loopback; a `ca_bundle_path`
  that cannot be loaded; an entry whose authority is not the one the description
  names, `params` included), `credential` (the variable `api_key_env` names is unset,
  empty or not a single-line token), `transport` (unreachable, untrusted, an answer
  outside the contract, or, with no `ca_bundle_path`, a process `SSL_CERT_FILE`
  that cannot be loaded), `refused` with the authority's code, `registry`
  (`offered_entry` raised `RegistriesUnread`, a recommendation it could not read
  deciding the entry), or `rule_system` (the authority does not hold the entry's, and its
  cases would take the default). Every detail is
  fixed text, public configuration and the authority's description, never a
  credential.
  `check_configured_mediation_access` takes a reader of the storefront's credentials
  in their place. A reader or an `offered_entry` that raises `ValueError` is the
  `configuration` step. A malformed origin raises `ValueError` from either function.
- `access_check.check_each_mediation_access(credentials)` checks each
  `arkhai.mediation.v1` credential on its own, under its binding, and names a
  failed one by account and record key. It returns nothing when the role
  configures none. It makes the respondent read alone: no rule system is judged.
- The installed `contract` APIs expose exact schema/vector bytes, publication
  status and hashes. `models` exposes generated transport models. `claims` signs
  and verifies the published frame under both marketplace identity schemes;
  verification binds the seller, Agreement digest and optional exact case claim.

## Current boundary

The published delivery-end revision is vendored (see [provenance](schema/SOURCE.md)),
and the adapter maps delivery-end intents for either party. `RulingTraceFake`
replays the 16 published automatic-ruling/manual-guard/recovery/revision traces, delegating
payments execution to an injected peer rather than implementing mediation rules.
The library integration suite compares canonical signed record, payment event,
receipt and snapshot bytes with the shared payments authority. The payments kit
is a test dependency only; this dispute kit does not import it.
Respondent discovery and signed receipt claims use the same pinned adapter.
No hosted service is prepared or qualified by this package's demo.
