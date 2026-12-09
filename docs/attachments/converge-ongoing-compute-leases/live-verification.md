# Live verification: converge-ongoing-compute-leases

The deployment's sanitized summary of the revision's live verification run (D14), in the
form section 7.1 states. Raw logs and records stay in the deployment's own storage.

## Provenance

| | |
|---|---|
| Run | 2026-12-01 |
| Source revision | `3075b425178a789f37f32d1f8d5ff5fd822329ca` |
| Target alias | `dev-topology` |
| Payments authority revision | `authority-build-2026-12-01a` |
| Mediation authority revision | `authority-build-2026-12-01a` |
| Provisioning mode | `mock` |
| Run settings | period 72 s, payee notice 120 s, maximum term 720 s, poll bound 120 s |
| Module | `e2e_vm_live_dispute`, `e2e-tests/tests/e2e/roles/scenarios/vms/live/test_earlier_evidence.py` |

Both authorities ran from one build of the hosted services, a different build from the
one `switch-on-hosted-per-period-vm`'s run used. Its label is opaque; the deployment holds
what it identifies. The authority's mediation publication is the one
`kit/arkhai-mediation` vendors.

## Observations

| Observation | Outcome |
|---|---|
| The payee's revision | made |

The module ran on a fresh ledger and a fresh mediation namespace. It finished with every
stage passing, in a little under four minutes of wall time. The topology's forwards stayed
up for the whole run.

## What was observed

- **The prerequisite.** The registry recommended the topology's dispute authority. Its
  description, read through `MediationClient.describe()` before any hold or purchase,
  validated against the vendored schema and advertised
  `automatic_rulings.delivery_end.revisions`.
- **The site's end, unheard.** The deal was a spot deal whose only part was the rate
  part. With event delivery and the storefront's loops held, the site's operator
  terminated the lease inside the part's second period, once the payments authority held
  the first period's earnings. The storefront heard nothing.
- **The seller's filing.** Once the payments authority held the second period's earnings,
  the seller filed its `delivery_end` at the later end. The authority ruled it
  mechanically, basis `payee_filed`, with `end_delivery` and a `returned` stop at that end.
  It reversed nothing, since no period was earned after that end. It took no penalty, since
  the spot option states none, and closed the case.
- **The revision.** After one event-delivery step and one servicing step, the storefront
  had recorded the site's earlier end, 67 s before the seller's, and filed the payee's
  `delivery_end` for it at once, as a case of its own. The run asserts that the end was
  recorded once both steps had run, not which of them brought it. The authority
  ruled it mechanically: basis `payee_filed`, `end_delivery` at the site's end, and a
  `returned` stop there. The stop's reversal returned the second period's earnings, the
  earnings between the two ends, and left the first period's held. The authority took no
  penalty and closed the case. `assert_payee_revision_ruled`, the assertion the lane twin
  shares, passed.

## Limits

- **The penalty half was not exercised live.** The spot option states no premature-stop
  penalty, so "no second penalty" held only because no penalty was owed. That the
  authority takes the penalty at most once per Agreement is not observed live. It rests
  on the producer's `payee-revision-after-payee-ruling` trace, which the shared
  assertion's unit cases replay with a penalty. The lane twin also runs on a spot option,
  so it shows this no more than this run does.
- **Row two's form was not run live.** In that form the buyer's case comes first and the
  revision follows a payee-signed ruling. Only the earlier-evidence form was run, as D14
  scopes the scenario.
