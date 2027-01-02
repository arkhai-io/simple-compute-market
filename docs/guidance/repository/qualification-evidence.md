---
tags: [repository, testing]
---

# Qualification evidence

What a claim that rests on a live deployment or on real hardware must rest on: a
change's live evidence, a real-host run, and an accepted Arkhai purchase's physical
qualification.

## A change that gates on live evidence

A change whose completion needs an output only a hosted authority can give declares each
observation it needs, and gates its closeout on them. In its design it states, for each:

- the observation, as its live verification module logs it;
- the module that makes it, and the lane row it extends;
- the minimum commit holding that module, the stages it runs and the product code it
  exercises in the form the observation needs. For a module the change writes or
  reshapes, that is a commit of its own, recorded when it is implemented; it is never a
  commit of another unmerged change, whose branch may yet be rewritten;
- whether the closeout may proceed with it unproven, and where the gap is then recorded.

The topology requirements stay in prose beside the module, in
[`e2e-tests/README.md`, "Live verification"](../../../e2e-tests/README.md#live-verification),
naming no infrastructure.

A coordinator, whoever deploys a topology meeting them, runs the modules at the minimum
commit or a later one and supplies only what needs the live deployment. It writes a
sanitized summary into the change, under `docs/attachments/<change>/`: the commit run and
each observation made, failed or unproven naming the requirement the topology did not
meet, with no host, project or path. The change takes that evidence in good faith and
does not judge how current it is; it is not gated on evidence from production, which no
commit of the change could make pass or fail.

Everything the change's own runs can gather — the pipeline's lanes, chart render tests,
unit tests, and a local Helm deployment — is the change's own evidence, gathered in its
implementation and validation, and never the coordinator's.

## When a real-host run is owed

A run on real hosts verifies the Ansible layer and how each provisioning adapter executes
it. It is owed again when a change touches either, and not otherwise: a change to
settlement, disputes, publication or the buyers owes none, since its end-to-end lanes
deliver through mock provisioning over the same delivery path. The run needs a live
deployment, so it is a coordinator's, or the release's that carries the change to the
layer. Its procedure begins at
[`VALIDATION_RUNBOOK.md`, section 21](../../development/VALIDATION_RUNBOOK.md#21-provide-real-compute-hosts).

## Accepted Arkhai purchase qualification

The procedure is
[`VALIDATION_RUNBOOK.md`, section 29](../../development/VALIDATION_RUNBOOK.md#29-qualify-an-ordinary-arkhai-purchase).

An external physical qualification exercises discovery, negotiation, signed TEST payment, delivery, and ordinary teardown through the shipped ordinary buyer CLI, and takes its independent lifecycle observations through the supported typed operator clients, never through a payment-specific full-deal driver imported for operator visibility. Buyer credentials are kept apart from operator credentials. Its restricted evidence binds the source and the selected artifacts and configuration to the run, and correlates the accepted Agreement, funding evidence, receipt, rental debit, reservation, fulfillment, jobs, delivered access, and teardown observations; a public summary omits credentials, private service records, and raw deployment data.

Require actual paid-buyer journeys for claims about tenant identity, negotiated privilege, grant admission, GPU work, delivery, ordinary teardown, fresh access denial, and capacity restoration. A supplemental network-policy probe is admissible only from an actual operator-only CPU guest on the same paid deployment, using the pinned guest base, its actual default bridge and virtio NIC, and the loaded policy structure. It may establish only the finite selectors observed on that path; it establishes none of the paid tenant identity, credential, privilege, grant, GPU, payment, delivery, or lifecycle facts and does not prove universal isolation. A namespace-only probe is not a substitute for this guest-path evidence. Published vectors, local component tests, and controlled smokes are narrower evidence. Record unrun markers as unrun: an equivalent ordinary-buyer method does not mean an older named test marker executed.
