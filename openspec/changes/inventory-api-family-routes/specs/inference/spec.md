## MODIFIED Requirements

### Requirement: One listing is one served model

An inference listing MUST describe exactly one served model at one seller. Its
`listing_resource` MUST carry a non-empty `model_id`, an
`artifact_ref` naming the weights served under any scheme, the
`served_model_name`, `context_length`, an enumerated `quantization`, an
architecture block naming modality, `supported_parameters`, an `api_style` of
`openai.v1`, a complete rate card, a `provenance` of
`self-hosted` or `resold`, and `offering_mode` equal to `inference`; it MAY
carry an `artifact_digest`, a mutable `display_name`, a `model_owner` principal
distinct from the seller, and an `attestation` envelope. It MUST NOT carry an
address. Every field describing what is served — `model_id`, `artifact_ref`,
`artifact_digest`, `served_model_name`, `api_style`, the context and completion
limits, `quantization`, the architecture block, `supported_parameters`, and
`provenance` — MUST be the value the listing's route registers at the inference
authority; the storefront's offer states the display name and the rate card. A
listing omitting any
required field MUST be refused before it is published: the domain's listing
codec refuses it on the storefront's publication path, and a registry serving
the inference specification refuses it against the served shape at publication
and in its dry-run validation. The codec also holds what the served shape
cannot express, the unit rate and the one-asset rule.

A route SHOULD derive `model_id` by the domain's derivation rule — the
upstream owner and repository name, lowercased, with revision and quantization
suffixes stripped; the owner's namespace for private weights; the fine-tuner's
for a fine-tune — so that independent sellers of the same weights converge on
one identifier. Quantization and context limits MUST be carried as explicit
fields, and `model_id` MUST NOT be the only place a deployment property is
expressed. The domain MUST NOT maintain a list of admitted models. A registry
MAY narrow the accepted `model_id` vocabulary by operator policy through its
filter specification and MUST NOT mint, resolve, or alias identifiers. A resold
listing is a legitimate listing.

#### Scenario: Seller serves several models

- **WHEN** a provider registers three routes for three models at one address
  and the seller's storefront states an offer for each
- **THEN** the storefront publishes three listings, each with its own
  `listing_id` and one model card, and a filter on one model's rate matches
  only that model's listing

#### Scenario: Two sellers serve the same weights

- **WHEN** two sellers' routes independently derive `model_id` for the same
  upstream weights and their listings publish with different `quantization`,
  `artifact_ref`, and rate cards
- **THEN** both listings carry the same `model_id`, a filter on it returns both,
  and filters on quantization and rate distinguish them

#### Scenario: Listing omits a required field

- **WHEN** a listing candidate lacks `context_length`, `provenance`, or a rate
  card entry
- **THEN** publication is rejected before the registry stores it

#### Scenario: Listing states an address

- **WHEN** a listing candidate carries an endpoint or base URL
- **THEN** publication is rejected before the registry stores it

#### Scenario: Registry operator narrows the vocabulary

- **WHEN** a registry's filter specification enumerates the `model_id` values it
  accepts and a listing names another
- **THEN** the registry rejects the listing at validation, and no component of
  the domain or registry resolves or aliases the identifier

#### Scenario: Listing is resold

- **WHEN** a listing is published with `provenance: resold` fronting a
  model hosted elsewhere
- **THEN** the listing is accepted and discoverable, and a buyer may filter on
  provenance

### Requirement: Quota-backed publication

An inference listing MUST be derived from a route registered at the inference
authority of a configured site, whose identity is the listing's quota
resource, and from the offer the storefront's configuration states for the
route's `served_model_name`; publication MUST require that route to be enabled
with available credits. Reconciliation MUST close an open listing when
authoritative
availability reaches zero and MAY reopen it when availability later becomes
positive, MUST close it when its route is withdrawn, and an unavailable
authority MUST preserve the last complete listing state
rather than be read as zero.

The declared quota is a sales cap, not capacity. An inference listing MUST carry
the backed value of the declared backing property; a listing MUST NOT change
backing in place, and admitting the unbacked value is a filter-specification
version change.

#### Scenario: Seller declares no sellable quantity

- **WHEN** a route is registered with a zero declared quantity
- **THEN** no listing is published for it, because version 1 admits only the
  backed value, and the provider declares a cap instead

#### Scenario: Declared credits are sold out and later replenished

- **WHEN** reconciliation observes zero available credits for an open listing and
  later observes a positive quantity
- **THEN** it closes the listing and subsequently republishes it from the new
  authoritative view

#### Scenario: A route is withdrawn

- **WHEN** the operator registers an open listing's route as not enabled
- **THEN** the listing closes

### Requirement: The issuance projection names the served model and pins the accepted terms

The inference storefront's issuance projection MUST digest the accepted
listing's `served_model_name` as the service identity and its `resource_id`
as the resource, MUST fill the subject's accepted terms with the canonical
JSON of the accepted card's `rate_card` and `attestation`, their digest, and
its request charge with the card's `request_credits`, and MUST NOT name an
address, so a grant is bound
to the model name the gateway admits and to the price and attestation the
buyer accepted. The connection payload's base URL is the address the inference
authority resolves from the route at issuance.

#### Scenario: Two listings of one model are purchased

- **WHEN** a buyer purchases from two sellers whose cards share a `model_id`
  but serve under different names
- **THEN** the two grants' digested service identities differ, and each
  credential's base URL is the address its own seller's route registers
