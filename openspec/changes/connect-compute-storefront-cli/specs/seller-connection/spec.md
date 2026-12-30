## ADDED Requirements

### Requirement: The connection service is found from a configured, signed document

A seller CLI MUST find the marketplace's storefront connection service only from the
`arkhai.seller-services.v1` document its `[StorefrontConnection] service_document` names,
and MUST accept that document only when its signature verifies under one of the configured
`directory_principals`, it is within its validity, and its environment is the configured
`environment`. It MUST take the service's origin, verification URI and principals from the
document's `storefront-connection` entry, MUST ignore services it does not know, and MUST
NOT take any of them from a registry. No packaged default MUST name a document or a
principal.

#### Scenario: A valid document

- **WHEN** the configured document is signed by a configured directory principal, within its validity, and names the configured environment
- **THEN** the CLI uses its connection service's origin, verification URI and principals

#### Scenario: A document for another environment

- **WHEN** a validly signed document names `dev` and the configuration expects `prod`
- **THEN** the CLI refuses it, naming both environments, and contacts no connection service

#### Scenario: A document signed by another principal

- **WHEN** the document's signer is not a configured directory principal
- **THEN** the CLI refuses it and contacts no connection service

### Requirement: A connection starts signed by the storefront's principal with a fresh client key

`connect` MUST generate a fresh Ed25519 client key for the connection, exclusively, as an
owner-only credential, and MUST sign the start with the storefront's principal under the
version 3 profile as `Market-Role: seller`, addressed to the service's principal, naming the
client key, the storefront's name and base URL, the registries it asks for by their
configured authority names, the case and any connection it replaces. It MUST verify every
answer under the version 3 response profile against the service's principals and refuse an
answer past its `validUntil`. It MUST show the user code and the verification URI and MUST
NOT print the device code, the client key or a proof.

#### Scenario: A seller starts a connection

- **WHEN** a seller runs `connect` for a storefront configured with one registry and the case `introductions`
- **THEN** the CLI prints the user code and the verification URI, keeps the client key owner-only, and records the connection's state

#### Scenario: An answer signed by another principal

- **WHEN** an answer to the start is signed by a principal the document does not list
- **THEN** the CLI refuses it, records nothing as started, and installs nothing

### Requirement: The provider's wire is held to its published fixture

The connection service's client MUST be held to the provider's published schema and test
vectors, vendored under the client kit's `contract_data/`, and no SCM test or diagnostic
MUST frame or sign a connection-service message other than through those vectors.

#### Scenario: The vendored vectors change

- **WHEN** a vendored vector of a signed redeem answer differs from what the client accepts
- **THEN** the client's contract test fails

### Requirement: Issued credentials are installed into the existing secret overlay only

The seller CLI MUST work on the storefront's public configuration, its secret overlay and
its credential at the paths `--config`, `--secrets-file`, and the configuration's
`[Identity] credential_file` or `--credential-file` name, the operator's own files rather
than a running container's read-only mounts. Before it starts a connection, it MUST refuse a
public configuration it cannot read, an overlay or a directory beside it it cannot write,
a directory beside the overlay that another user owns or that its group or others can
write, a public configuration and an overlay that are one file, a public
configuration or overlay the storefront's settings loader would not read as named (another
suffix than `.toml` or `.json`, `.toml` for the overlay; a path holding `*`, `?` or `[`; a
`.local` sibling the loader would read over it),
and any path-valued setting the run reads, such as a `ca_bundle_path`, that does not name a
readable file where the CLI runs, naming each. A refusal of a setting stated as anything but
text MUST name the setting and never its value. Wherever it resolves the named files, the
CLI MUST refuse, before the settings loader reads any file, each of these, naming the
variable, key or file and never a value: a loader control (a name ending `_FOR_DYNACONF`,
`DYNACONF_INCLUDE`, `SETTINGS_MODULE`, `DYNACONF_SETTINGS` or `DYNACONF_SETTINGS_MODULE`),
as an environment variable, bare or under a prefix the loader reads, or as a top-level key of
a named file; a value, in the loader's environment or a named file, naming a file for the
loader to read (`@read_file`); and a `dynaconf_hooks.py` beside a named file, which the
loader would execute. Otherwise it MUST read the named files as the storefront's loader merges
them. The running storefront's loading is unchanged: one that relies on any of these keeps
running, and the CLI refuses its files rather than judge them.

`connect` MUST install the redeemed credentials only into that secret overlay, merging only
the values the connection owns — each registry's `[registry.auth]` entry,
`[Settlement.arkhai_payments].api_key`, the matching `[[DisputeCredential]]`'s `api_key`,
and `[StorefrontConnection.installed]`'s `connection`, `case` and `owns`, which hold no
secret and no service origin or principal — preserving every other value and comment,
writing at mode 0600 through an atomic replacement that refuses a changed original.
`owns` MUST list each setting the connection installed, by its path, with the SHA-256 of
the value installed there; a value is the connection's only while its setting is listed and
its digest matches. A registry's URL MUST be matched as the storefront matches it when it
looks up the registry's write key, so spellings differing only in the case of the scheme or
host, or in a trailing slash, name one setting. It MUST create a missing overlay exclusively, MUST keep each
operation's exact backup as `<overlay>.<connection>.bak` at mode 0600 until the operation
ends, a backup written whole or not at all, and MUST refuse a new operation while another
connection's backup exists, naming it.
No secret value MUST appear in its output, its state record or a log.

Whenever it rolls an operation back — a lapse past the provider's window before the
`installed` acknowledgement was sent, a check failing before that acknowledgement, or a
definitive verification failure after it — the CLI MUST first compare the overlay with the
digest of the bytes the operation wrote, which its state record keeps with whether the
operation created the file and, for one it did not, the digest of the bytes it replaced. When they match, it MUST restore the operation's backup through
the same atomic replacement, writing no other backup, or remove the file the operation
created through a guarded removal: it
MUST move the file atomically to a private name in the same directory, compare the moved
bytes with the digest again, delete them only when they match, and otherwise put them back
at the overlay's path without replacing any file there, keeping the private copy when the
path is taken, and report the conflict as below. When they differ, it MUST NOT
roll anything back: it MUST keep the backup, report a conflict naming the overlay, the
backup, the connection's values and what resolves it — a created file deleted, or
the original bytes put back — exit non-zero, and leave the operation in its phase.

The CLI MUST restore from a backup, or remove it, only when its bytes match the record's
digest of the original file. Where a backup holds anything else and the overlay holds the
written bytes or the original ones, the CLI MUST change neither file, MUST NOT rename or
delete the backup, and MUST report a conflict asking the seller to move it out of the
overlay's directory without printing its contents, and leave the operation in its phase.
Neither a conflict nor its report may claim that such a backup holds the original bytes.

A rollback run again, after it stopped or after the seller resolved a conflict, MUST end
where the operation's write is already undone: an absent created overlay is removed, and an
existing overlay holding its original bytes is restored, whether its backup still holds
those bytes or is gone. Before it reports a created overlay removed, whether or not a file
is at its path, the CLI MUST look in the private holding location a removal stopped part way
left, and judge what it finds there as the guarded removal does, deleting only the written
bytes, never replacing a file and changing nothing it cannot judge. A held file it cannot
put back or delete MUST be reported as a conflict naming where it is.

#### Scenario: The first installation

- **WHEN** a seller redeems a connection and the named overlay does not exist
- **THEN** the CLI creates it at mode 0600 holding only the connection's values, with no backup

#### Scenario: An existing overlay

- **WHEN** the overlay holds a wallet key and comments
- **THEN** after installation it still holds them unchanged beside the connection's values, and the connection's backup holds the original bytes

#### Scenario: A read-only target

- **WHEN** `--secrets-file` names a file the CLI cannot write, such as a container's read-only mount
- **THEN** the CLI refuses before starting the connection, naming the file, and nothing is started or issued

#### Scenario: An unreadable configuration

- **WHEN** the public configuration `--config` names cannot be read
- **THEN** the CLI refuses before starting the connection, naming the file

#### Scenario: A path setting that names a container path

- **WHEN** the CLI runs on the host and the configuration's `[Settlement.arkhai_payments].ca_bundle_path` names a path that exists only inside the storefront's container
- **THEN** the CLI refuses before starting the connection, naming the setting and the path, and nothing is started or issued

#### Scenario: A restore leaves no other backup

- **WHEN** the CLI restores an unchanged overlay from the operation's backup
- **THEN** the overlay holds the backup's bytes and no other backup of it is written

#### Scenario: Another operation's backup remains

- **WHEN** a backup left by another connection's operation exists beside the overlay
- **THEN** the CLI refuses the new operation, naming that backup, and changes nothing

#### Scenario: A rollback after the seller edited the overlay

- **WHEN** a connection's verification fails after the seller has edited the overlay since the CLI installed into it
- **THEN** the CLI leaves the overlay as the seller left it, keeps the operation's backup, and reports a conflict naming both files

#### Scenario: A rollback of a first installation

- **WHEN** the verification of a connection whose installation created the overlay fails, and the overlay is as the CLI wrote it
- **THEN** the CLI removes the overlay and keeps no backup

#### Scenario: A conflict resolved by hand

- **WHEN** the seller puts the overlay's original bytes back after a rollback conflict and runs the command again
- **THEN** the rollback ends with the original bytes in place, whether the backup still holds them or is gone

#### Scenario: A changed backup

- **WHEN** an operation is rolled back and its backup no longer holds the original bytes
- **THEN** the CLI changes neither the overlay nor the backup, reports a conflict asking the seller to move the backup away without printing it, and refuses a new operation while it remains; run again once it is moved, with the overlay holding its original bytes, the rollback ends restored

#### Scenario: A removal stopped part way

- **WHEN** the CLI stops after moving a created overlay aside and before judging it, and the command runs again
- **THEN** it deletes the moved file when it holds the written bytes, and otherwise puts it back at the overlay's path and reports a conflict

#### Scenario: A held edit beside a new file

- **WHEN** a removal stopped part way holds the seller's edit and another file is at the overlay's path
- **THEN** the rollback replaces and deletes neither, and reports a conflict naming the held file

#### Scenario: The seller edits a created overlay while its rollback removes it

- **WHEN** the seller's edit lands in a created overlay after the CLI compared it with the written digest and before the CLI removed it
- **THEN** the CLI deletes nothing the seller wrote: the edited file is back at the overlay's path, or kept beside it under its private name when a new file has taken the path, and the CLI reports a conflict and leaves the operation in its phase

### Requirement: A manually owned value is never overwritten silently

Before it starts a connection, `connect` MUST resolve the storefront's configuration
through the storefront's own loader over the public configuration, the candidate overlay
and its environment, and MUST refuse, naming the setting, its layer and its form and never
its value, when the resolved configuration fails validation, when a credential the
connection would install is already stated in another layer or form, or when the overlay's
list would drop a lower layer's entries, or when the overlay states one registry's key
under two spellings of its URL. It MUST refuse to overwrite a credential the
overlay holds that the connection's ownership mark does not list with a matching digest,
unless the seller passes `--replace-manual`, when the old value MUST be kept in the
operation's backup, and a registry key MUST be replaced under the seller's spelling of its
URL; `--replace-manual` MUST NOT reach a value in another layer. A
storefront configured without a connection MUST work as before.

#### Scenario: A manually installed registry key

- **WHEN** the overlay holds a registry key the seller set by hand and a connection issues one for the same registry
- **THEN** the CLI refuses without `--replace-manual`, naming `[registry.auth]` and the registry, and the overlay is unchanged

#### Scenario: A registry key under another spelling

- **WHEN** the overlay holds a registry key the seller set by hand under the registry's URL with a trailing slash
- **THEN** the CLI refuses without `--replace-manual`, naming the seller's spelling, and with it replaces the key under that spelling

#### Scenario: A Payments key given by environment variable

- **WHEN** the public configuration states `[Settlement.arkhai_payments].api_key_env` and a `paid` connection would install `api_key`
- **THEN** the CLI refuses before starting, naming the setting, its layer and its form

#### Scenario: A public dispute credential for the same authority

- **WHEN** the public configuration holds a `[[DisputeCredential]]` for the authority a `paid` connection would install one for
- **THEN** the CLI refuses before starting, naming the setting and its layer, and nothing is lost from either layer

### Requirement: The Payments and Mediation credential is installed only against signed origins

A `paid` connection's Payments credential MUST be installed only where the configured
Payments `service_url` and the configured `[[Dispute]]` authority's origin are the origins
the signed seller-services document's `payments` entry names. A configured origin other than
the signed one MUST be refused, naming both. While the document names no `payments` entry,
a `paid` connect MUST be refused before it starts, naming the missing entry; an
`introductions` connect MUST go ahead.

A `paid` connect MUST also be refused before it starts, naming what is missing, where the
running storefront it connects does not report that it holds paid publication and paid
acceptance on payout readiness with a current clock proof, as "A paid connection is judged on
the running storefront's report" requires, where the CLI or the running storefront has no operating
bound of the provider's for the configured environment or their values differ, and where the configured payout probe interval plus its step
budget is 60 seconds or more. None of these MUST keep an `introductions` connect from going
ahead.

#### Scenario: The signed entry is absent

- **WHEN** a seller runs `connect` for the case `paid` and the document has no `payments` entry
- **THEN** the CLI refuses before starting, naming the missing entry

#### Scenario: A paid connect without a clock proof

- **WHEN** a seller runs `connect` for the case `paid` and the running storefront reports no current clock proof
- **THEN** the CLI refuses before starting, naming the missing proof, nothing is started or issued, and the same seller's `introductions` connect goes ahead

#### Scenario: A paid connect with a schedule that can renew nothing

- **WHEN** a seller runs `connect` for the case `paid` with a probe interval of 55 seconds and a step budget of 10
- **THEN** the CLI refuses before starting, naming both settings

#### Scenario: A configured origin differs from the signed one

- **WHEN** the configured Payments `service_url` is not the signed Payments origin
- **THEN** the CLI installs no Payments credential, names both origins, and acknowledges nothing

### Requirement: The acknowledgement is installed in the window and verified once the storefront runs on the keys

After installing and checking every credential from the written overlay, `connect` MUST
acknowledge each one `installed`, signed by the principal and proven by the client key,
within the provider's redemption window, and MUST NOT acknowledge `verified` then.
`connect verify` MUST acknowledge `verified` only when the running storefront's signed
system status reports the connection it loaded as this connection and every credential's
check passes, and MUST NOT make either acknowledgement depend on payout readiness. It MUST read that status through the administrator client, signed as
`[Administrator.credential]` where the configuration names one, otherwise as the storefront
where it is one of `[Identity.administrators]`; with neither, it MUST refuse before
contacting anything, naming the missing administrator identity, and acknowledge nothing. With
no usable URL to read it at, as "A paid connection is judged on the running storefront's
report" defines one, it MUST likewise refuse, naming `--storefront-url`, and keep its phase.
A check's failure MUST be definitive only when its authority attributes the refusal to the
credential itself: the registry write-key check's authenticated 401 `key_refused` or 403
`key_not_write_scoped`, or the Payments or Mediation
service's authentication refusal, a 401 or the code its vendored contract gives a rejected
credential. Every other failed check — a server error, throttling, a refusal of the
operation such as a payee account that is not the credential's, a transport or a
configuration failure — and a check that got no answer MUST change nothing, MUST be reported
with its code and action, and MUST leave the operation `verifying`. A definitive failure
MUST take precedence over the status: a status naming another connection, or none, only
withholds `verified`. The storefront's signed system status MUST report the connection id
from `[StorefrontConnection.installed]`, which is no secret, only while every setting the
marker owns resolves, over every configuration layer and the storefront's environment, to
the value installed; otherwise it MUST report none and log the differing settings by name,
with no value or digest.

#### Scenario: An installed value is overridden

- **WHEN** the storefront's environment gives a setting the connection installed another value
- **THEN** its status reports no connection and its log names that setting alone

#### Scenario: Installation is acknowledged

- **WHEN** every installed credential checks from the written overlay
- **THEN** the CLI acknowledges each `installed` within the window and none `verified`

#### Scenario: The storefront has not restarted

- **WHEN** a seller runs `connect verify` while the running storefront's status reports the previous connection
- **THEN** the CLI acknowledges nothing and says the storefront has not loaded the connection

#### Scenario: The storefront runs on the new keys

- **WHEN** the running storefront's status reports this connection and every check passes
- **THEN** the CLI acknowledges every credential `verified`

#### Scenario: No administrator identity

- **WHEN** a seller runs `connect verify` with no `[Administrator.credential]` and a storefront principal not among `[Identity.administrators]`
- **THEN** the CLI refuses before contacting anything, naming the missing administrator identity, and acknowledges nothing

#### Scenario: A check gets no answer at verification

- **WHEN** a credential's authority does not answer its check during `connect verify`
- **THEN** the CLI acknowledges nothing, rolls nothing back, and leaves the operation `verifying`

#### Scenario: The Payments service fails at verification

- **WHEN** the Payments service answers a credential's check with a 500 during `connect verify`
- **THEN** the CLI reports the check failed with its code, acknowledges nothing, rolls nothing back, sends no disconnect, and leaves the operation `verifying`

#### Scenario: A payee account that is not the credential's

- **WHEN** the Payments service refuses a credential's check with a 403 because the configured payee account is not the credential's
- **THEN** the CLI reports the check failed with its code and action, rolls nothing back, sends no disconnect, and leaves the operation `verifying`

### Requirement: An interrupted connection resumes from its state record

Each operation MUST keep an owner-only state record beside the overlay holding the
connection's id, service origin, environment, case, registries, any replaced connection, its
phase, and the request in flight, and no issued secret. Before it sends any request, the CLI
MUST write the operation, its request id and its canonical body to the record atomically, and
MUST advance the phase only once the reply is handled. `connect --resume` MUST continue the
operation from its phase, sending a request in flight again only as an exact retry of the
recorded request, and MUST NOT redeem a connection twice. A record left before the start was
answered MUST resume as a new connection. An operation awaiting approval, before anything
is issued, MUST keep polling on `--resume` however long ago it started, and MUST end only on
the provider's answer, reporting an expired or denied approval as that and never as a lapse.
Past the provider's redemption window, which runs from issue, an operation that has
redeemed, or begun to, and whose `installed` acknowledgement was not yet sent MUST send
nothing more, MUST roll the overlay back as the installation requirement allows if it was
written, and MUST be reported lapsed. The CLI MUST judge the window from the instant the
issuing request was written ahead, kept across its exact retries, and MUST NOT judge it
past the provider's ten minutes or a deadline the provider states. An acknowledgement whose reply was lost MUST be resolved by its recorded
exact retry, at any time, and never assumed failed: the CLI MUST act on the outcome the
provider recorded, taking the lapse only when the provider refuses it as lapsed, and change
nothing when it is not answered. An operation acknowledged `installed`, or `verifying`,
MUST NOT lapse, and `--resume` MUST continue it through `connect verify`'s steps; one that
owes a disconnect MUST send its recorded disconnect again. A lapsed or uncertain operation
MUST keep its original case. The client key and the start's device code MUST be kept owner-only until the
`verified` acknowledgement or the connection's end, and deleted then.

#### Scenario: The redeem reply is lost

- **WHEN** the redeem's reply is lost and the seller runs `connect --resume` within the window
- **THEN** the CLI sends the recorded redeem again with the same request id and body, receives the same credentials, and installs them once

#### Scenario: The acknowledgement reply is lost

- **WHEN** the `installed` acknowledgement's reply is lost and the seller runs `connect --resume` within the window
- **THEN** the CLI sends the recorded acknowledgement again with the same request id and body, and records the provider's recorded outcome

#### Scenario: The CLI stops after writing the overlay

- **WHEN** the CLI stops after installing and before acknowledging
- **THEN** `connect --resume` checks the installed values and acknowledges them `installed`

#### Scenario: The CLI stops before the start is answered

- **WHEN** the CLI stops after recording a start and before its answer
- **THEN** `connect --resume` starts a new connection, and the earlier approval is left to expire

#### Scenario: A slow approval

- **WHEN** the CLI stopped while the seller's approval was pending, and the seller runs `connect --resume` more than ten minutes after the start
- **THEN** the CLI polls the provider again and does not report the connection lapsed; when the provider answers that the approval expired, the CLI reports the approval expired

#### Scenario: A resume past the window

- **WHEN** a seller runs `connect --resume` for a `paid` operation whose `installed` acknowledgement was never sent, after the provider's redemption window has passed
- **THEN** the CLI sends no request, rolls the unchanged overlay back from the operation's backup if it was written, and reports the `paid` connection lapsed

#### Scenario: A lost acknowledgement resumed past the window

- **WHEN** the `installed` acknowledgement's reply was lost and the seller runs `connect --resume` after the window has passed
- **THEN** the CLI sends the recorded acknowledgement again with the same request id and body, and, the provider having recorded it, advances to `acknowledged` and rolls nothing back

#### Scenario: A lost verified acknowledgement

- **WHEN** a replacement's `verified` acknowledgement's reply was lost and the seller runs `connect --resume`
- **THEN** the CLI sends it again as its exact retry, records the provider's recorded outcome, and never restores the replaced connection's values

#### Scenario: A resume while verifying

- **WHEN** the seller runs `connect --resume` for an operation in `verifying` after the window has passed
- **THEN** the CLI continues `connect verify`'s steps and does not report the connection lapsed

### Requirement: A registry write key is verified without a write

The CLI MUST verify a `registry-write` credential only through the registry's write-key
check, which changes no state at the registry beyond the replay entry of its signed
request. The check passes only on an answer stating a granted write key. Against a registry that does not serve the check, the
credential MUST be reported `installed`, not `verified`, naming the registry.

#### Scenario: A registry without the check

- **WHEN** a connection's registry answers the write-key check as an unknown route
- **THEN** the CLI reports that registry's key `installed`, names the registry, and acknowledges nothing `verified`

### Requirement: Readiness is checked without writing and reported as the storefront's claim

`check` MUST run the Payments and Mediation access checks, the settlement preflight, the
registry write-key check, the storefront endpoint's reachability and, for a paid
connection, the running storefront's payout judgement, none of which changes any authority's state, a signed check
leaving only its replay entry, and MUST print
one JSON document with no secret. Each check MUST report its name, `ok`,
`failed` or `not_run`, its code and its action. A check it did not run — one that does not
apply, or one its storefront does not supply — MUST be reported `not_run`, never `ok`. The
Payments check MUST read the balance of the payee account `--account` names, and is
`not_run` without it. The Mediation check MUST read with each configured Mediation
credential on its own, under its full binding, and fail when any is refused, naming that
authority by its public binding fields. The payout check MUST read the running storefront's report,
as "A paid connection is judged on the running storefront's report" requires, MUST send no
payout status request and read no clock proof of its own, and MUST pass only where that
storefront trusts a ready status at the moment of the read; a missing, stale, disrupted or
inapplicable proof, or a missing operating bound, MUST be `failed` with a code of its own, never `ok`. The endpoint check MUST pass only on a health
response that states its status and checks. A configured URL may carry a credential: an
endpoint result MUST name the input that gave the address, `--storefront-url` or `base_url`, and
MUST NOT print the URL, and a registry MUST be named by its URL without user information, query
or fragment, or not by URL at all where those cannot be told apart. Run without `--report`, `check` MUST write
nothing of its own anywhere. With `--report`, for a connected
storefront, it MUST then send its result as `arkhai.storefront-connection-checks.v1` to the
connection service, its one write, which changes nothing at the registry, Payments,
Mediation or the storefront. The document MUST carry a `report` entry: `sent`, `failed` with
its code, `not_run` for a storefront with no connection, or `not_requested` when
`--report` was not given. `check` MUST exit 1 on any failed check or a failed report, still printing every
check's result. The check names are `payments`, `mediation`,
`settlement`, `registry_write`, `endpoint` and `payout`.

`check` MUST read the configuration only from the files `--config` and `--secrets-file` name,
over the packaged defaults and the environment as the storefront merges them, signing with the
credential `--credential-file`, else the configuration's `[Identity] credential_file`, names.
Before any check it MUST refuse, exiting 2 with no secret in its message, a configuration,
overlay or credential it cannot read, one the loader would not read as named, and a path
setting the run reads that names no readable file. A configuration the command cannot resolve
into its storefront settings, a value of the wrong type included, MUST likewise exit 2, its
message holding no value and no traceback; what a single check finds wrong fails that check. It asks no write access of any input, and MUST start no other program to resolve
the configuration. The endpoint check MUST read the health route at `--storefront-url`, else
at the configuration's `base_url`, its packaged default included. Where that `base_url` holds
the `{ZEROTIER_IP}` template and no `--storefront-url` is given, `endpoint` MUST be `not_run`
with the code `input_not_given` and an action naming `--storefront-url`, and MUST NOT count as
a passed verification. A settlement preflight that reads the storefront's database MUST open
it read-only, and MUST NOT open a database whose file header does not show a rollback-journal
mode, a WAL database among them, or cannot be read; a database it cannot use fails
`settlement` and the run, every other check still reported.

The Mediation check MUST refuse a binding (one authority's interface, origin, account and
record key) that more than one `[[DisputeCredential]]` states: it MUST report it `failed` as
a configuration problem, naming it by its public binding fields, with no request made under
any of those credentials and no key in the output.

#### Scenario: A failed check over a URL that carries a credential

- **WHEN** the storefront URL or a registry URL carries a password or a token and its check fails
- **THEN** the output holds neither, the endpoint result names the input, and the registry is named without them

#### Scenario: The storefront database is not where `check` runs

- **WHEN** a bare-metal storefront's `check` finds no database at its `db_path`
- **THEN** `settlement` is `failed`, every other check is reported, the command exits 1, and no database is created

#### Scenario: A path setting stated as a table

- **WHEN** `[Settlement.arkhai_payments].ca_bundle_path` holds a table with a key in it and `check` runs
- **THEN** the command exits 2 before any check, names the setting, and prints no value

#### Scenario: A loader control variable

- **WHEN** `check` runs with `SECRETS_FOR_DYNACONF` naming a third file
- **THEN** the command exits 2 before any check, names the variable, and reads neither that file nor contacts any service

#### Scenario: A storefront that relies on a loader control

- **WHEN** a storefront runs with a loader control in its public configuration and the seller runs `check` over that file
- **THEN** the command exits 2 naming the control, and the running storefront is unaffected

#### Scenario: The payout check has no clock proof

- **WHEN** a paid storefront's `check` runs and the running storefront reports no current clock proof
- **THEN** `payout` is `failed` with a code naming the missing proof, every other check is reported, and the command exits 1

#### Scenario: A templated base URL

- **WHEN** a VM storefront's `base_url` holds `{ZEROTIER_IP}` and `check` runs without `--storefront-url`
- **THEN** `endpoint` is `not_run` `input_not_given`, its action names `--storefront-url`, and no program is started

#### Scenario: A database in WAL mode

- **WHEN** a bare-metal storefront's database is in WAL mode and `check` runs
- **THEN** `settlement` is `failed`, every other check is reported, and the database and its directory are unchanged

#### Scenario: A dispute credential stated twice

- **WHEN** two `[[DisputeCredential]]` entries state one binding and `check` runs
- **THEN** `mediation` is `failed` for that binding, nothing is sent under either credential, and the other bindings are still checked

#### Scenario: A contact-only storefront

- **WHEN** an `introductions` storefront runs `check --report`
- **THEN** `payments`, `mediation` and `payout` are `not_run`, the others are judged, and nothing is written but the report

#### Scenario: A bare check

- **WHEN** a connected storefront runs `check` without `--report`
- **THEN** every check is judged, `report` is `not_requested`, and nothing is sent to the connection service

#### Scenario: A check the storefront does not supply

- **WHEN** a storefront's composition supplies no Mediation check
- **THEN** `check` reports `mediation` as `not_run`, never `ok`

#### Scenario: A failed check

- **WHEN** the Payments check is refused
- **THEN** `check` reports `payments` failed with its code, exits 1, and prints no credential

#### Scenario: The report fails

- **WHEN** every check of `check --report` passes and the connection service refuses or does not answer the report
- **THEN** `check` prints every check's result with `report` `failed` and its code, and exits 1

### Requirement: A paid connection is judged on the running storefront's report

A storefront with a configured source of its host's clock proof MUST report in its signed
system status, to the administrator role alone and with or without a connection: the proof's
state as current, stale, disrupted, missing or inapplicable to its time source, judged when
the status is read; its configured environment, service document and Payments origin; and
whether its own provider contract holds an operating bound for that environment, with the
value. For a `paid` connection it MUST also report its payout judgement and cause at that
read, the connection id and the status's payee. Only a build that enforces both the paid
publication hold and the paid acceptance gate MUST send the report. It MUST hold no key,
credential or digest, MUST NOT be given to the `service` role, on the health route or to a
buyer, and producing it MUST add no record, network call or write.

A seller CLI MUST read the status, for this report and for `connect verify`, at
`--storefront-url` or else the configured `base_url`, through the administrator client,
accepting only an answer the configured `[Identity.principal]` signed for that request. Where
`base_url` holds an unfilled `{ZEROTIER_IP}` template and no `--storefront-url` is given,
there is no usable URL: the CLI MUST send nothing and start no program, and MUST name
`--storefront-url`; a `paid` `connect` MUST refuse before the start, the payout check MUST be
`failed` with `input_not_given`, never `not_run`, and `connect verify` MUST refuse before
contacting anything, acknowledge nothing and keep its phase.

A `paid` `connect` MUST refuse unless the proof is current, the reported environment, service
document and Payments origin equal those of `--config`, and the storefront and the CLI each
hold an operating bound for the environment, of one value. A first paid connection, from no
marker or an `introductions` one, MUST need no key a connection issues. The payout check MUST
pass only where the status names the connection the `--secrets-file` marker names, every
value the marker owns matches its digest there, the reported inputs equal those of the files
named, the payee equals `--account` where given, and the storefront judges a ready status
trusted. No administrator identity, no answer, another principal, or a status with no report
MUST refuse the connect and fail the check.

#### Scenario: A first paid connection

- **WHEN** a storefront with no connection, or an `introductions` one, has a current proof, a bound and the service origins configured, and the seller runs a `paid` `connect`
- **THEN** the report matches and the connection starts

#### Scenario: The bounds differ

- **WHEN** the running storefront reports no operating bound for the environment, or another value than the CLI's
- **THEN** a `paid` connect is refused before it starts

#### Scenario: No usable status URL

- **WHEN** `base_url` holds `{ZEROTIER_IP}` and `--storefront-url` is not given
- **THEN** a `paid` `connect` and `connect verify` refuse and `payout` is `failed` `input_not_given`, each naming `--storefront-url`, with nothing sent or started

#### Scenario: The CLI's host and the storefront's differ

- **WHEN** the CLI's host has a clock proof and the storefront's has none
- **THEN** a `paid` connect is refused before it starts

#### Scenario: A chart seller's machine has no proof tool

- **WHEN** the storefront reports a current proof and the CLI's host has none
- **THEN** a `paid` connect goes ahead and `check` judges `payout` by the storefront's report

#### Scenario: Another connection is loaded

- **WHEN** `check` runs after a replacement is installed and before the storefront restarts
- **THEN** `payout` is `failed`, whatever the report says of the previous connection

#### Scenario: An older storefront

- **WHEN** a `paid` connect reads a signed status that carries no report
- **THEN** it is refused before it starts

#### Scenario: A service peer reads the status

- **WHEN** a site authority reads the storefront's status under the `service` role
- **THEN** the answer carries no clock proof or payout report

### Requirement: A replacement keeps the original credential until it is verified

`connect --replace` MUST start a connection naming the current one as the connection it
replaces, install over the old values keeping them in the operation's backup, and
acknowledge as the two-phase requirement says. A check failing before the `installed`
acknowledgement MUST roll the overlay back as the installation requirement allows and
acknowledge nothing, so the replacement lapses and the original keeps its credentials.

After the `installed` acknowledgement, a definitive failure during `connect verify`, as the
acknowledgement requirement defines it — of a replacement or a first connection — MUST roll
the overlay back as the installation requirement allows, and then the CLI MUST write the
disconnect of that connection ahead in its state record and send it, sending it again on
`--resume` until the provider answers. Where the storefront's status had named that
connection, the CLI's report MUST tell the seller to restart the storefront onto the
restored values. When the rollback finds the overlay edited, the CLI MUST report the
conflict and send nothing until the seller resolves it and runs the command again.

#### Scenario: A failed replacement

- **WHEN** a replacement's Payments credential fails its check
- **THEN** the unchanged overlay is restored from the backup, nothing is acknowledged, and the original connection keeps working

#### Scenario: A definitive failure after installation

- **WHEN** a replacement acknowledged `installed` has a registry key refused 401 during `connect verify`
- **THEN** the unchanged overlay is restored from the backup, the CLI then sends the signed disconnect of the replacement, and the original connection keeps working

#### Scenario: A definitive failure after the storefront loaded the connection

- **WHEN** a first connection's registry key is refused 401 during `connect verify` while the storefront's status names that connection
- **THEN** the CLI rolls the unchanged overlay back, sends the disconnect, and its report tells the seller to restart the storefront

#### Scenario: The disconnect owed is not answered

- **WHEN** the connection service does not answer the disconnect owed after a definitive failure
- **THEN** the state record keeps the disconnect owed, and `connect --resume` sends it again with the same request id and body

### Requirement: Disconnect ends only the selected connection

`disconnect` MUST require `--connection <id>` naming the connection, and MUST refuse
without it, or with an id the overlay's installed marker does not name. Run without
`--apply`, it MUST report the connection, the credentials the provider would revoke and the
overlay values it would remove, and change nothing. With `--apply`, it MUST send the signed
disconnect of that connection first and MUST remove its values from the overlay only once
the answer says `revoking` or `disconnected`: the values its ownership mark lists whose
digest still matches, naming and leaving any the seller has changed. When the service
cannot be reached, it MUST change nothing locally.

#### Scenario: The service cannot be reached

- **WHEN** a seller runs `disconnect --connection <id> --apply` and the connection service does not answer
- **THEN** the overlay and the state record are unchanged and the command may be repeated

#### Scenario: A disconnect is answered

- **WHEN** the service answers the disconnect `disconnected`
- **THEN** the CLI removes only that connection's values from the overlay and its state

#### Scenario: A bare disconnect

- **WHEN** a seller runs `disconnect` without `--connection`, or with `--connection` but without `--apply`
- **THEN** the first is refused, the second reports what it would revoke and remove, and neither sends anything or changes the overlay

#### Scenario: A mismatched connection

- **WHEN** `--connection` names a connection the overlay's installed marker does not name
- **THEN** the CLI refuses, naming both, and sends nothing

#### Scenario: A value the seller changed

- **WHEN** the seller has replaced an installed key by hand and the disconnect is answered `disconnected`
- **THEN** the CLI leaves that value, names its setting, and removes only the values whose digest still matches

### Requirement: Connecting never publishes

No step of `connect`, `connect verify`, `check`, a replacement or `disconnect` MUST write a
listing to any registry.

#### Scenario: A connection is verified

- **WHEN** a connection is acknowledged `verified`
- **THEN** no listing has been written to any registry by the CLI
