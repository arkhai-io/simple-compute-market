---
tags: [repository, versioning]
---

# Deal lifecycle contracts

This file lists this capability's exceptions to shared guidance, as
[`rules.md`, "When an exception is expected"](../../../docs/guidance/engineering/rules.md#when-an-exception-is-expected)
admits them, for the contracts it exchanges with a dispute authority. How a refreshed
publication is taken is
[the mediation kit's `SOURCE.md`](../../../kit/arkhai-mediation/schema/SOURCE.md).

## Exceptions to shared guidance

| Shared rule | Kind | Here | Reason |
|---|---|---|---|
| [`versioning.md`, "A versioned contract is never changed in place"](../../../docs/guidance/engineering/versioning.md#a-versioned-contract-is-never-changed-in-place) | overrides | `arkhai.mediation.v1` may change under its one identifier. `kit/arkhai-mediation` vendors one publication of it, identified by the SHA-256 digests in [`publication.json`](../../../kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/publication.json), and takes a republication by replacing both files and both digests together. The contract's description and record forms and this repository's terms model are closed, so each is refused in another publication's form, never misread. The Agreement a filing carries is open in the contract, so an authority on an earlier publication may accept a term it does not read. An option's adjudication terms stay `"version": 1`, the only value the contract admits. The exception ends with a version 2 of the contract, once a party outside a marketplace release runs against the interface | The dispute authority owns the contract and, before 1.0.0, republishes it in place under recorded digests, so this repository can neither version it nor refuse the version its counterpart serves |
