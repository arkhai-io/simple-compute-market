---
tags: [repository, configuration]
---

# Contact-exchange configuration

How a storefront composing `contact-exchange.v1` is given its seller's contacts, the
keyset the revealed ones are held under, and how long it keeps them, as this
repository's instance of
[`configuration.md`](../../../docs/guidance/engineering/configuration.md). Where a
revealed introduction is delivered is
[`introduction-delivery`'s](../introduction-delivery/configuration.md).

## Contact-exchange contacts

A storefront composing `contact-exchange.v1` (bare metal and VM) configures it in
the peer `[Settlement.contact]` table: its `profiles`, the public terms an
introduction option advertises, and the seller's contact in exactly one of two
forms.

```toml
# One storefront, one origin site: the single form.
[Settlement.contact]
enabled = true
contact_payload = { email = "sales@bob.example" }

# One storefront, several seller sites: a contact per origin.
[Settlement.contact.origins.dc-west]
contact_payload = { email = "ops@west-seller.example" }

[Settlement.contact.origins.dc-east]
contact_payload = { email = "sales@east-seller.example" }
```

An origin is the site a listing's durable binding records; the storefront reads
its configured sites (`[capacity.sites]`, on VM and bare metal alike) as the
known origins. The storefront refuses to start when both forms
are set, when the single form is set while more than one site is configured, or
when an `origins` key names no configured site. A site without an entry is legal:
its listings publish no introduction option, and a reveal for an accepted deal whose
origin has lost its entry is refused with `seller_contact_unavailable` before
anything is stored. The contact is never substituted from another origin.

Contacts are ordinary configuration, marked `never_published` rather than secret:
they may sit in the public configuration (the Helm ConfigMap included) and still
never appear in a listing, an option, readiness, or an obligation. Readiness stays
storefront-wide: the mechanism is unready only with no profiles or no contact in
either form.

## Contact-exchange custody

A storefront holds its revealed introductions in introduction custody, so it takes
custody's settings in the `[introduction_custody]` table: `keyset`, the cleartext
Tink keyset custody encrypts both contacts under, in the Secret overlay
`storefront.secrets.toml` and never in public configuration, and
`rekey_interval_seconds`, how often custody re-encrypts contacts under the keyset's
primary key. The VM storefront reads them while contact exchange is enabled, the
bare-metal storefront while a `[Settlement.contact]` section is configured, enabled
or not, and each refuses to start with no keyset, a keyset custody does not admit,
or one lacking a key a stored contact names. What each setting admits, the
refusals' messages, and the committed development keysets are
[introduction custody's configuration](../introduction-custody/configuration.md).

## Contact-exchange retention

Two seller-only settings in `[Settlement.contact]` bound how long revealed contacts
are kept:

| Setting | Default | Meaning |
|---|---|---|
| `retention_seconds` | `2592000` (30 days) | How long both contact payloads of a revealed introduction are kept, counted from the reveal. A positive integer, or `"indefinite"` for no deletion. Zero and negative values are refused, so a typo cannot delete introductions moments after reveal. |
| `retention_sweep_interval_seconds` | `3600` | How often the retention sweep runs. A positive integer. |

The window is introduction custody's retention policy, and custody's sweep applies
it, registered as the storefront's `introduction_retention` lifecycle loop while
contact exchange is enabled; its first cycle runs one interval after the storefront
starts. The storefront also sweeps at startup, before it accepts requests, until no
introduction past the window remains. The window is current policy, not a term of
any deal: a storefront restarted with a shorter window deletes, before it serves
introductions again, every introduction already past the new window, including
those revealed under the longer one. The window is published to buyers as the
`introduction_retention` readiness disclosure,
`{"window_seconds", "basis": "current_policy", "scope": "introduction_record"}`,
with `window_seconds` null for `"indefinite"`, and again in each reveal; deletion
and disclosure behaviour are specified in [contact-exchange settlement](spec.md).
