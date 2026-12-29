# Live verification: qualify-per-period-bare-metal-and-setup-charges

The deployment's sanitized summary of the live verification runs, as its coordinator
reported it, against the change's evidence requirements (`design.md`, "Evidence
requirements"). Raw logs and records stay in the deployment's own storage.

## Provenance

| | |
|---|---|
| Run | 2026-12-29 |
| Source revision | `b9ec3c642c43c34b078a94994c249c21a0ea3fb0`, for the storefronts, the buyers and the modules |
| Payments and dispute authorities | hosted, in test mode |
| Provisioning mode | `mock`, in both compute domains |
| Rule system | the authority's default, `live-verification`: the mechanical rules with revisions, then the `contested-payer-end` adjudicator, answering within 120 s, at most 20 versions |
| Advertised minimum filing window | 60 s |
| Run settings | period 252 s, payee notice 120 s, maximum term 1008 s, poll bound 120 s, dispute window 420 s |
| Starting balances | the rate payer USD 0.21, the buyer USD 10.00 |

Every storefront check passed against the topology's payments and dispute authorities. The
modules ran through `make -C e2e-tests test-module` from a clean checkout of the source
revision.

## Runs

- Run A: the three markers, on a fresh stack and ledger.
- Run B: the bare-metal and VM dispute markers, on a new ledger and run A's stack.
- Run C: the VM dispute marker, on a fresh stack and a new ledger.

| Marker | Run A | Run B | Run C |
|---|---|---|---|
| `e2e_vm_live_rate_servicing` | 168 passed | not run | not run |
| `e2e_vm_live_dispute` | 203 passed, 4 failed, 26 skipped | 80 passed, 8 failed, 145 skipped: finding 5 | 218 passed, 3 failed, 12 skipped |
| `e2e_bare_metal_live_rate_servicing` | 23 passed, 2 failed: the buyer CLI the run was given lacked the bare-metal domain | 56 passed | not run |

## Observations

| Observation | Outcome |
|---|---|
| the buyer's stop during a spot notice | made (A) |
| the term end after a late start | made (A) |
| the seller's filing | made (A, C) |
| the payee's revision | made (A, C) |
| a never-delivered deal's setup charge returned | made (A); failed in C before its deal was bought, finding 4 |
| the setup charge alone held | made (C); failed in A before its deal was bought, finding 4 |
| the surrender ruling and the payee's revision after the site's unheard end | failed (A, C) before either ruling was read, finding 1 |
| both parties' evidence in a contested case | failed: in A finding 3, in C finding 2 |
| the adjudicator's ruling on a payer-stopped part | made (C), basis `adjudicator`, by `contested-payer-end`; failed in A before the filing, finding 3 |
| a case over a paid-out part dismissed | made (A, C) |
| the buyer's filing | made (A, C) |
| the storefront's contest | made (C); failed in A, finding 3 |
| the adjudicator's ruling | made (C), basis `adjudicator`, by `contested-payer-end`; failed in A, finding 3 |
| the bare-metal buyer's stop on a setup-priced option | made (B) |
| the bare-metal spot preemption | made (B) |
| the rule system production's options take holds the mechanical rules | not made, finding 6 |

The report states no basis for the two rulings beside "made". The basis and the adjudicator
above are what the modules' shared assertion requires of a ruling before the observation is
made.

Run A also repeated the rate servicing marker's other four observations, each made: the
buyer's stop, funds running out, the spot preemption and the term end.

## Findings

1. **The end recorded after a surrender (A, C).** The storefront acknowledged the buyer's
   surrender as the selected end, then recorded the deal's end as the payer's own stop, which
   the payments authority had recorded. The stage expected the surrender.
2. **A third evidence item (C).** The authority's record of the contested filing held, beside
   the buyer's two items, one of kind `arkhai.mediation.mapping.v1`, where the shared assertion
   expected two.
3. **Two outcomes that depend on timing (A; each stage passed in C).** The adjudicator had
   already ruled the contested case, so the stage did not find the delivery still active, as
   it expected. The coordinator places the ruling before the storefront's servicing step; the
   assertion that failed follows one that found the storefront's contest on the record. The watchdog's kept
   observation stated a decision one second after its second probe, where the stage expected
   one instant.
4. **A dropped connection (A, C).** The storefront administrator's dry run of a lifecycle
   cycle ended in `Server disconnected without sending a response`, failing one VM dispute
   module's listing stage in each run; the coordinator reports it once from each of the VM and
   bare-metal storefronts. No server error or restart was logged.
5. **A second run on one stack (B).** Every VM dispute module's listing was refused `409 this
   publication source is already bound to listing …`: a listing of the earlier run still held
   each module's fixed publication source.
6. **Production's rule system.** Production's dispute authority is a release from before rule
   systems: its public description states no `rule_systems` and no `default_rule_system`. It
   advertises the mechanical rules in the earlier form, `automatic_rulings.delivery_end` with
   `first_claim: mechanical`, payee endorsement and revisions, for `arkhai.payments.v1`, and a
   minimum dispute window of 1 209 600 s. When it moves to a release with rule systems, its
   default must hold the mechanical rules, or production's deals, which name no rule system,
   lose them. The coordinator is raising that with production's deployment.
