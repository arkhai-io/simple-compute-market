# Add buyer compute RFQs

## Why

A buyer who needs a block of compute for a term can search advertised supply.
They also need to publish demand so providers can offer available capacity. A buyer
may need 100 eight-GPU nodes for six months and welcome independent introductions
to providers who can supply different parts of it.

## What Changes

- A buyer can publish a compute RFQ in the registry and omit every input field.
  The registry assigns an identifier and defaults the response deadline to 30 days.
  A buyer can provide specific shared hardware fields, quantity, start window,
  rental tenor, target price or a free-form note. A price identifies its currency
  or asset and quote unit. Published details describe negotiable terms (D4, D5, D9).
- Optional location alternatives support countries, geographic regions, cities and
  bare cloud-region codes. Exact code search and verified geographic matching
  reuse published reference data. Specific filters require a matching value and
  general browsing includes requests with omitted fields. The registry publishes
  the RFQ filter declaration with its own query version (D4, D5).
- Open RFQ search and lookup follow the registry's supply-read posture. The
  ordinary buyer signs through the selected marketplace profile. The registry
  applies its configured write admission. A buyer account certificate admits the
  signed RFQ operation under its scope. Any admitted principal other
  than the owner to respond. The complete flow works in the CLI through the APIs
  used by a browser integration. An authorized agent can run it with the buyer's
  existing profile in their workspace (D1–D3).
- A respondent can offer partial capacity or express interest. Each introduction
  requires both parties' explicit consent to share their chosen contact with the
  checked counterparty. The buyer can select multiple respondents independently.
  The parties arrange any deal separately (D6, D11).
- Pending contacts use shared introduction custody in the registry transaction.
  Selection promotes the contact. Ending a pending response discards it. A live
  introduction follows the current configurable 30-day-default window, and either
  party can end that access early. Exact retries preserve the original operation's
  identity and contact reads check current authorization (D7, D12).
- While the RFQ is open, buyers can move its response deadline. They close and
  repost for other edits and can link a replacement. Operator takedown removes
  the RFQ from public discovery and ends pending responses. Completed introductions
  retain their ordinary contact policy. Bounds apply to request sizes, deadlines
  and records per principal. A fixed cap from creation bounds repeated deadline
  extensions without requiring respondents to confirm again (D8–D10).

## Capabilities

### New Capabilities

- `buyer-compute-rfqs`: demand records, discovery, responses, consent and
  contact access.

### Modified Capabilities

- `registry-discovery`: RFQ discovery shares the existing registry's schema
  vocabulary, access posture and signed replay boundary.

## Dependencies and Related Changes

- `add-buyer-account-login` provides login and key-bound RFQ admission. The hosted
  account integration provides a user-authorized browser signer for the same
  buyer-principal operations.
- `unify-introduction-custody` provides held and revealed contact operations. This
  change composes their schema, workers, admin controls and restore path in the
  registry. Both dependencies gate implementation.
- `search-rfqs-in-the-database` follows this change and owns seller location alignment
  and indexed search. `rotate-registry-account-principals` owns key-change continuity.
- `redesign-authenticated-requests` owns revisions to the shared envelope and
  replay framework. RFQs use the shared contract available at implementation.

## Impact

Reuse the listing schema vocabulary, declarative search, registry signing and
admission, buyer profiles, and the custody kit. Keep draft-branch code and tests
where they fit those interfaces. The RFQ service owns demand records and transitions.
The buyer CLI and browser integration share an API, and applications own their
presentation.

Verify the registry on SQLite and PostgreSQL and exercise the shipped CLI in a
deployed lane. Qualify the real non-production account integration with synthetic
records for browser, interactive CLI and authorized workspace agent use. Record the
qualification result in the repository and retain its detailed version-linked
evidence and reference in operator custody.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [x] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: principal ownership and the browser, CLI and workspace-agent contract to the RFQ
  capability, `docs/development/ARCHITECTURE.md` and `docs/buyer-quickstart.md`.
- D2: configured admission to the RFQ and registry discovery specifications.
- D3: open discovery and projection rules to the RFQ and registry discovery specifications.
- D4: optional fields, typed prices and shared validation to the RFQ specification and companion.
- D5: published notes and location matching to the RFQ specification. Record source data
  and loading in the registry capability's configuration.
- D6: pairwise consent and responses to the RFQ specification and buyer quickstart.
- D7: shared custody and retention to the RFQ specification, registry configuration,
  `docs/development/DEPLOYMENT_AND_CONFIG.md` and `docs/operator-handbook.md`.
- D8: deadline-only editing and replacement to the RFQ specification and buyer quickstart.
- D9: bounds and defaults to the RFQ specification and registry configuration.
- D10: operator takedown to the RFQ specification and operator handbook.
- D11: the marketplace outcome to the RFQ specification.
- D12: contact-free retries to the RFQ specification and the registry-discovery companion.
- D13: no permanent destination — the delivery cadence and reuse map apply to this change.
  Index the delivered capability in `openspec/specs/README.md` and update Goal 9 and
  the change index at closeout.
