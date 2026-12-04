# Design

## Decisions

### D1 — Keep this as a procedural documentation change

Keep the seller setup and lifecycle instructions in the existing public guides:
`docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md`. The
proposal changes no runtime interface and adds no runner. Arkhai-specific
deployment configuration, credentials, and sample inventory remain outside this
public repository.

This is a procedural documentation change. Per `openspec/config.yaml`, durable
runtime behavior and normative requirements belong in OpenSpec; this change
documents existing behavior only. It adds no capability requirement and needs
no delta-spec files. Its two target documents are the permanent procedures named
in the proposal; the design rationale and historical evidence remain here until
the change closes.

The alternative, adding or changing an OpenSpec requirement, is rejected because
the proposed work changes no runtime behavior, ownership boundary, or supported
interface. The selected destination is the seller procedures themselves.

### D2 — Separate VM real KVM and mock evidence from bare-metal real-host acceptance

The public VM quickstart's `compose/seller.yml` is a real provisioning stack:
it uses the real SSH/Ansible runner against a KVM host. Its documented host
smoke check is an Ansible ping through `seller-provisioning`; it is not a
simulated-delivery command. Full quickstart acceptance therefore follows this
flow on a clean KVM-capable Linux VM with TEST settlement.

The separate, supported VM mock environment is the development topology:

```bash
PROVISIONING_MODE=mock docker compose -p simple-market-service \
  -f compose.vms.yml -f compose.vms-local.yml up -d
```

It uses committed dev-only identities that must never be used on a
public network. Its mock-delivery evidence is useful and should be retained,
but it is a separate scoped check; it does not prove the quickstart's real
KVM/Ansible path or an actual VM rental. Reuse an already qualified or scheduled
venue where its commands and criteria match; this design starts no host or
TEST transaction.

The bare-metal guide cannot use simulated provisioning. It requires a real
whole-host SSH target, dedicated provisioning key, pinned host key, and a pool
that explicitly delivers `bare_metal`. Its end-to-end acceptance therefore
uses a clean setup on an operator-owned disposable physical host, the real
SSH-based provisioning path, and TEST settlement. Clean preparation and
documentation checks can happen without the host; live publication, buyer
access, teardown, and access revocation remain unaccepted until the host is
available. No mock or direct executor substitutes for this evidence.

The bare-metal guide also supports an operator-supplied signed registry as an
optional deployment path. The default local-registry recipe keeps its original
required healthy dependencies. The external path adds one overlay that profiles
the local registry and uses Compose's `!reset null` on each dependent's single
registry edge. This removes only those two edges; the Redis and provisioning
health gates remain required. The seller and buyer pin the same exact public
registry origin, response-signing authority, and principal. Registry signing
material stays with the registry operator. This path does not start the local
registry or depend on its health endpoint.

The alternative of treating mock evidence as full acceptance for either public
quickstart is rejected: `compose/seller.yml` uses real SSH/Ansible, and the
bare-metal guide's public flow requires actual host access and revocation. The
isolated mock path remains useful evidence at its narrower scope. No new host or
TEST transaction is started during design.

### D3 — Stage supply under a process-local publication pause

Both storefronts automatically publish eligible capacity. A dry run previews
one cycle over the storefront's held projections; it neither pauses the periodic
loop nor ingests a changed site projection. The lifecycle pause holds both the
publication and site-projection loops. Therefore the sequence must explicitly
step projection ingestion while held before previewing; otherwise the preview
can report an earlier empty or stale generation and resuming can publish supply
that the preview did not contain.

The lifecycle pause is process-local. The publication capability specifies
that a restarted storefront resumes its loops (`openspec/specs/market-composition/spec.md`,
"The loop pause MUST be process-local"). Therefore the documented safe
sequence is:

1. Start or restart with no eligible inventory: no VM capacity declared for
   publication; for bare metal, no enabled `bare_metal_publication` declaration.
2. Pause lifecycle loops through the authenticated
   `POST /api/v1/admin/lifecycle/pause` route and verify the paused loop state
   in `GET /api/v1/system/status`.
3. Stage the intended capacity/offer at the selected site. Read its current
   source identity from the configured site authority after the change:
   `GET /api/v1/capacity/site-resource-pools/version`, and for a VM source that
   uses capacity buckets also `GET /api/v1/capacity/site-capacity-buckets/version`.
   The configured site ID and trusted service peer identify which authority to
   read; do not substitute another site or a similarly named host.
4. While still paused, ingest the changed projection through the storefront
   administrator: VM's
   convenience route is `POST /api/v1/admin/capacity/projections/refresh`; bare
   metal uses the existing `POST /api/v1/admin/lifecycle/site-projections/run-cycle`
   step. Both operations report per-site projection status. Confirm the response
   names the site's configured ID and the relevant family (`resource_pool`, and
   `capacity_bucket` where the VM path uses it), with `state: loaded`, a present
   `revision` and `digest` matching the post-change source version, and
   `fetched_at` after the site change. A missing site/family, mismatched
   generation, failed route, `not_loaded`, `stale`, `invalid`, or `unavailable`
   is not an empty inventory result: keep the storefront paused and do not treat
   it as a successful read.
5. Before preview, check the intended effective resource and commercial terms
   against the selected site's pool declaration, storefront pricing settings,
   and any per-pool override. Existing commands include
   `market-storefront pool-override get` and
   `bare-metal-storefront pool-override get`. The publication preview's `publish`
   action identifies its source but does not serialize the complete settlement
   options; do not claim it does.
6. Run `market-storefront publish --dry-run` or
   `bare-metal-storefront publish --dry-run` while paused. Its report must include
   the intended candidate/source. Read the configured registry before resuming:
   the new candidate must still be absent, and existing records must be
   unchanged. This confirms a projection change's pending wake did not publish
   while loops were held. If preview omits the candidate or source, remain
   paused.
7. Resume lifecycle loops deliberately to expose the offer, then use the
   intended registry's signed, authenticated listing read to verify publisher,
   listing identity, resource, and settlement options.

The matching resume route is `POST /api/v1/admin/lifecycle/resume`. After every
restart, repeat these steps in order before resuming. A previous pause
does not survive the restart; the guides must not promise that it does. The VM
guide already distinguishes lifecycle pause from trading pause:
holding publication does not stop buyer negotiations. Bare-metal lifecycle
pause has the same separation.

The alternatives of relying on `--dry-run` to stop automatic publication,
previewing an unrefreshed projection, or assuming the pause survives a restart
are rejected by current behavior and the `market-composition` lifecycle
requirement. The existing preview report does not include complete settlement
options, so the seller verifies intended terms from the effective configuration
and pool override before preview, then verifies the signed published listing's
options from the registry after resuming. Start/restart without eligible supply,
pause, stage, read the intended source generation, explicitly refresh while
held, validate terms, and confirm candidate presence and no publication before
resuming. Do not advertise the pause as a trading stop.

### D4 — Retire one captured listing through the seller API

For VM, use `market-storefront publish --dry-run` / `market-storefront publish`;
for bare metal, use `bare-metal-storefront publish --dry-run` /
`bare-metal-storefront publish`. Both commands call the running storefront's
admin API and use its held projections; neither opens the storefront database.
Use `market listing show <listing-id>` for VM and
`market bare-metal show <listing-id>` for bare metal to read the listing from
the configured registry with the buyer's authenticated registry client.

Retire exactly one captured ID through the seller-authenticated
`POST /api/v1/listings/{listing_id}/close` route, then verify the same ID's
closed state in the authoritative configured registry. The VM route is declared
in `domains/vms/storefront/src/market_storefront/controllers/listings_controller.py`;
the bare-metal route is declared in
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`. The
`publish --abort-all` option is explicitly unsuitable because it closes every
open seller listing. Re-read remaining listings and existing deal records to
confirm they did not change. After a timeout, perform the authoritative read
before deciding whether to retry the same close request.

The alternative of `publish --abort-all` is rejected because its scope is every
open listing. Removing capacity and relying on reconciliation is also unsuitable
for this walkthrough: it tests a different closure reason and does not identify
the seller's targeted close operation.

### D5 — Implement both guides in one round and one session

1. Update the VM quickstart's clean real-KVM path, safely staged introduction
   and reserved TEST example, signed registry read-back, restart, and targeted
   retirement. Keep the separate local mock-mode evidence labelled with its
   scope.
2. Update the bare-metal quickstart's clean real-host preparation, publication
   staging, introduction and reserved TEST example, buyer access, teardown,
   revocation, restart, and targeted retirement. Preserve a clear external-host
   prerequisite for live acceptance.
3. Reconcile shared terms, troubleshooting, credential ownership, rerun IDs,
   and links across both guides. Run the repository's documentation citation
   and change-index checks; complete only those guided rehearsals supported by
   the already qualified or scheduled venues and exact acceptance criteria.

This is one documentation-only round: one implementation session updates both
guides, followed by one independent review before closeout work. The two guide
edits are related and must agree on the shared pause, publication, read-back,
and close procedures; splitting them across rounds would add review overhead
without creating an independently useful release. Planning may order its
sections by the three listed slices while preserving their acceptance boundary.

## Verification evidence

The VM and bare-metal guide checks are separate. VM acceptance covers the
quickstart's real KVM/Ansible clean setup, staged preview, signed
publication/read-back, introduction and reserved TEST paths, buyer discovery,
restart, and targeted close. Existing VM mock-mode evidence is retained
separately with its mock-delivery scope. Bare-metal acceptance covers the same
publication and buyer steps plus actual SSH access, teardown, and access
revocation on the disposable physical host. If no such host is available, record
that live acceptance as open rather than treating the VM simulation, host
preparation, or a helper test as equivalent evidence.

Documentation checks should confirm every shell command and endpoint against
the corresponding guide, CLI, or route. No product code or deployment changes
are part of this change.

## Outstanding acceptance prerequisite

No owner decision is needed to permit simulation to stand in for bare metal:
the existing bare-metal contract expressly rules that out. The accepted design
keeps preparation independent and leaves live bare-metal acceptance open until
an operator-owned disposable host is available. Host availability is an
external acceptance prerequisite, not a design choice. If the owner intended
the bare-metal guide to be accepted without the real host, that would conflict
with its stated support boundary and would require a separate explicit scope
change.
