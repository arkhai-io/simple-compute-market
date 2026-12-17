# Improve the VM and bare-metal seller quickstarts

## Why

SCM already has public VM and bare-metal seller guides, deployment examples, and commands for inventory and publication. The guides leave several points unclear for a new seller. In particular, service health, populated site projections, successful publication, and readiness to complete a rental are separate observations. A running storefront can publish automatically as soon as it sees eligible inventory, and a dry run alone does not stop that loop.

## What changes

- **Starting point for approved sellers.** Specify what the registry operator provides and what the seller configures. Identify which credentials belong to the registry, storefront, site, and payment service. Cover VM/KVM and bare-metal prerequisites in their respective guides.
- **One working example per guide.** Start with an introduction-only offer, then add a reserved rental using TEST payments. Show the expected signed listing and how a buyer finds it. Cover On-demand and Spot as follow-on options, including billing, buyer stop, and seller preemption.
- **Preview before publication.** Explain how to stage inventory safely when eligible inventory can trigger automatic publication. While loops are paused, explicitly ingest the staged site projection through the existing administrator operation; confirm the intended site and freshly loaded generation, verify the intended effective terms from their declared configuration and overrides, preview the intended candidate/source, and verify that no listing was published while paused before resuming. Keep this sequence for clean setup and restart, remaining paused on incomplete, stale, invalid, or unavailable input. After resuming, verify the signed listing and its buying options in the intended registry.
- **Troubleshooting.** Include a short table covering a healthy storefront with no eligible inventory, publication to the wrong registry, mismatched resource and offer regions, recurring options omitted when servicing is undeclared, and rental windows too short for approval, delivery, or the applicable billing period.
- **Safe reruns and targeted retirement.** Specify which seller, inventory, and offer IDs to reuse. After a timeout, check the authoritative status before retrying. Close one selected offer and verify that other listings, existing deals, and their records are preserved.

## Verification

Follow the [VM seller quickstart](../../../docs/seller-quickstart.md) independently from a clean KVM-capable Linux VM using the documented real SSH/Ansible provisioning flow and TEST settlement. Verify safe staging and preview, first publication and signed registry read-back, the introduction and reserved TEST paths, and buyer discovery. Restart the services and repeat the documented steps, then retire one selected offer and check that other listings, deals, and their records remain unchanged. Separately retain the existing isolated VM mock-mode evidence, clearly scoped as mock delivery rather than a real KVM rental. Reuse an already qualified or scheduled venue where its commands and acceptance criteria match; this design does not start a new host or TEST transaction.

Follow the [bare-metal seller quickstart](../../../docs/bare-metal-seller-quickstart.md) independently from a clean preparation on an operator-owned disposable physical host, using the guide's real SSH provisioning path and TEST settlement. Verify safe staging and preview, first publication and signed registry read-back, the introduction and reserved TEST paths, buyer discovery, authenticated host access, teardown, and access revocation. Restart the services and repeat the documented steps, then retire one selected offer and check that other listings, deals, and their records remain unchanged. The repository's bare-metal storefront does not support mock provisioning; end-to-end bare-metal acceptance remains open until that host is available. Clean preparation and static command/documentation checks can proceed independently.

For both guides, lifecycle pause is process-local and a restart resumes the loops. Start with no eligible inventory (VM: no declared capacity; bare metal: no enabled `bare_metal_publication` declaration), pause and confirm the running storefront before staging eligible inventory. Then pull the staged projection while held: VM uses `POST /api/v1/admin/capacity/projections/refresh`; bare metal uses `POST /api/v1/admin/lifecycle/site-projections/run-cycle`. Confirm the response for the configured site and relevant projection families is `loaded`, with a `revision` and `digest` matching the site's post-change version and a `fetched_at` after staging. Verify effective terms from site declarations, storefront configuration, and any per-pool override. Preview while held and confirm the planned action names the intended candidate/source; the existing preview report does not render complete settlement terms. Verify the registry has no newly published candidate before resuming, then verify its signed terms after publication. Stay paused if the site, generation, source, or candidate is incomplete, stale, invalid, or unavailable. After every restart, repeat this entire sequence. A dry run alone does not hold automatic publication or ingest changed inventory. Targeted retirement uses the authenticated seller `POST /api/v1/listings/{listing_id}/close` operation for the captured listing ID, then reads that ID back from the configured registry (`market listing show` for VM; `market bare-metal show` for bare metal) to verify it is closed. Do not use `publish --abort-all` for a single offer.

## Scope

Use SCM's existing public guides, tools, and supported interfaces. The reusable runner is a follow-up. Arkhai's deployment configuration, credentials, and sample inventory live in its private infrastructure repository. Webapp synthetic and live-rental qualification have separate schedules and evidence.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [ ] Existing subsystem specification
- [ ] New subsystem specification
- [x] No permanent documentation change expected beyond the two seller quickstarts

### Knowledge to promote

- D1: no permanent destination — this records the documentation-only scope and
  rationale for adding no capability requirement.
- D2: `docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md`, for
  the two distinct supported walkthroughs and their evidence limits.
- D3: both seller quickstarts, for safe publication staging and restart behavior.
- D4: both seller quickstarts, for targeted close and authoritative read-back.
- D5: no permanent destination — implementation cadence is temporary work
  sequencing.
