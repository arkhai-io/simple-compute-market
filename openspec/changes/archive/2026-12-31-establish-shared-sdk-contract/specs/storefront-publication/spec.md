## ADDED Requirements

### Requirement: One pool override is read by an operation of its own

A storefront that serves pool overrides MUST serve the read of one override as `GET /api/v1/admin/pool-overrides/entry`, taking `site_id`, `pool_id` and `offering_mode` in the query and binding all three into the signed resource, apart from the list at `GET /api/v1/admin/pool-overrides`. An override that does not exist MUST be answered 404.

#### Scenario: An administrator reads one override

- **WHEN** the administrator requests the entry for one site, pool and offering mode
- **THEN** the storefront answers that override alone, under a signed resource naming the three

#### Scenario: The list is given an override's identifiers

- **WHEN** the administrator requests the list with `site_id`, `pool_id` and `offering_mode` in its query
- **THEN** it is not answered as the read of one override

## MODIFIED Requirements

### Requirement: Storefront clients verify signed authority responses

A storefront client MUST verify the marketplace profile's response signature, configured authority principal, request identity, status, timestamp, and body before accepting a mutation acknowledgement. Unsigned responses, signatures from another principal, body mutations, stale responses, and request-ID mismatches MUST fail closed.

#### Scenario: An authority acknowledges a mutation

- **WHEN** the configured authority returns a valid signed response
- **THEN** the client accepts the response only after every bound field and the exact authority principal verify

#### Scenario: A different authority signs the response

- **WHEN** a valid signer that is not the configured authority signs the same response body
- **THEN** the client rejects the response
