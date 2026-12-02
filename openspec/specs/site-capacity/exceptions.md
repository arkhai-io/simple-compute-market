---
tags: [repository, adversarial-design]
---

# Site capacity exceptions

This file lists this capability's exceptions to shared guidance, as
[`rules.md`, "When an exception is expected"](../../../docs/guidance/engineering/rules.md#when-an-exception-is-expected)
admits them. Why the commit is shaped as it is is the companion's
["Reservation lifecycle"](architecture.md#reservation-lifecycle).

## Exceptions to shared guidance

| Shared rule | Kind | Here | Reason |
|---|---|---|---|
| [`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request): the authority refuses a repeat that changes the request, with nothing written | overrides | A repeated commit of a `leased` reservation returns the reservation as its first commit recorded it, whatever lease window or accepted `delivery_deadline_seconds` it names and whatever its pool resolves by then, and is not judged again against the pool's ceiling ([spec](spec.md#requirement-commit-begins-a-lease-once-and-never-resurrects-one)) | A commit is repeated by a storefront resuming a deal it may already have dispatched, with a window it computed again and a deadline from its own record. A 409 would hand that already-dispatched deal to the storefront's refused-commit path, which records seller failure and releases the reservation as though nothing had been delivered. The recorded window and deadline are the site's own and never move, so returning them answers the repeat with what governs the lease |
