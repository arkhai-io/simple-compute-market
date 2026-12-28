# Design: attribute-registry-writes-to-their-key

## Context

A gated registry admits a signed write by one rule, `admit_write`
(`core/registry/src/core_registry/api/admission.py`). The rule finds the presented
write key's row through `verify_api_key` and drops it, returning only
`WriteAdmission(granted_by, account)`, and nothing logs per write. The registry already
keeps durable evidence of who signed: each listing keeps its latest publication's and
updates' signed request records, principal and request id included
(`publication_evidence`, `api/listing_routes.py`), which `GET /listings/{id}` returns,
and each RFQ keeps a consent record. What it cannot say is which key was presented, and
the key is the operator's handle for revocation (`DELETE /admin/api-keys/{id}`).

The key travels in `Authorization`, which the request signature does not cover
([registry discovery architecture, "Write admission"](../../../specs/registry-discovery/architecture.md#write-admission)),
so the attribution names the key presented with a request the principal provably
signed. It is the operator's own record, not evidence a seller cannot dispute
([`adversarial-design.md`, "A party's own log is believed as far as others hold commitments over it"](../../../../docs/guidance/engineering/adversarial-design.md#a-partys-own-log-is-believed-as-far-as-others-hold-commitments-over-it)).
A request id is unique per principal, as the replay store keys requests by
`(principal, request_id)`, so a line is joined to stored evidence on both.

Facts the design rests on:

- After `admit_write` a route can still refuse — 403 not the owner, 404, 409, 422, 400
  — or fail with a 500.
- `listing.publish` binds no resource: its listing id is in the body. `rfq.create`
  creates its RFQ's id in the route.
- On a `RECORDED` route an exact retry is answered from the recorded outcome and the
  route never runs, so `admit_write` does not judge its key. On a `RERUN` route —
  publisher rotation and retirement, `rfq.select`, `rfq.introduction.end` — the retry
  runs again and is judged again (`admitted.exact_retry`).
- `verify_api_key` filters `revoked_at IS NULL`, so today a revoked key and an unknown
  one are indistinguishable at refusal.
- Minting and revoking a key already log its id and name (`api/api_key_auth.py`); the
  bootstrap seed (`main.py`) logs no id.
- The registry logs plain text through `basicConfig`,
  `%(asctime)s - %(name)s - %(levelname)s - %(message)s`, at `LOG_LEVEL`, `info` by
  default in its configuration, its chart and its Compose file.
- The admission core's application wrapper keeps per-request state in
  `scope["state"]`, which the registry's own code also writes, and a middleware the
  registry adds to its application runs inside that wrapper and sees each route's
  answer.

The change lands on `main`. `marketplace-v0.5.0` is the latest release tag, and no
release has carried these lines.

## Decisions

### D1 — The line is written once the route has answered

`admit_write` records its judgement — admitted with its grant, key and account, or
refused with its reason — on the request's state before it returns or raises. A
middleware the registry adds to its application, inside the admission core's wrapper,
writes one line once the route has answered, carrying the status it answered; a route
that raised is logged with 500. The two routes whose target comes out of the route,
`listing.publish` and `rfq.create`, report it on the same state as soon as they have
it, before anything can stop them: publication its body's `listing_id`, when it is a
non-empty string, before it calls `admit_write`; RFQ creation its RFQ's id once
generated, before its commit. A request the rule never judged — one the core refused
before any route ran, or an exact retry answered from its record — writes no line.

`event` is the rule's judgement, not a claim that anything was stored; the status says
what became of the write. A 2xx means the write took effect, now or before: the four
routes that answer a write already applied as applied — publisher rotation by its
nonce, retirement of a retired rotation, selection of a selected response, and an end
of an ended introduction — answer with a 2xx that wrote nothing, whether or not as an
exact retry, and since the signature does not cover the key, its line names the key
presented with it, not necessarily the one that applied the write (15 F1). The log
gives candidates for the applying write's line, not an answer (22 F1): a selection's
are the 2xx lines carrying the principal and request id its consent record keeps; a
rotation's, whose line binds only its publisher, the 2xx rotation lines on it at or
after the rotation's `applied_at`; a retirement's the 2xx retirement lines on its
resource at or after its `retired_at`, none for a rotation with no overlap, which
retired its old principal itself; and an introduction's end's the 2xx end lines at or
after its `payloads_deleted_at`, none when its retention, the operator's deletion or a
restore's redaction ended it. The earliest names the applying key only when the
applying write left a line and no line naming another key was logged just after it: a
line is written once the route has answered, not at its commit, so a request arriving
between the two can log first, and a process stopped between them, or a log rotated
since, leaves the applying write no line. Otherwise the log cannot tell which key
applied it, and each key a candidate names was presented with a request the principal
signed (D8). A 4xx means the route refused it before writing: every route
refusal in the registry is raised before its route's commit. A 500 means the outcome is unknown: a route can raise after its commit
— RFQ creation commits before building its answer — and the admission core says of a
handler that raised that "whether the handler wrote anything before it raised is not
known here". The operator resolves a 500 from the registry's state for the line's
request and target (D8). Refused attempts are the misuse signal the operator wants
beside the writes. A process stopped between the commit and the answer leaves no line
for that write; the stored evidence still names its principal and request id.

A route reporting separately that it committed was rejected (08-design F1): it would
make a 2xx filter exact without a state read, but touches every write route's
transaction path in a hotfix, where only the 500 and the four routes' repeats are
uncertain. A field reporting whether the route applied the write, set by those four
routes' answers to a write already applied, was declined for the same hotfix
(15 F1): the line still names a key the principal presented with a signed request,
which revocation needs, and the log narrows the applying key to the keys its candidate
lines name, each in use by the principal (22 F1). Such a field would settle a line's
own effect, but not restore an applying line a stopped process or a rotated log lost.

Rejected:

- Writing the line at admission, in `admit_write`. It is the smallest change, but
  "admitted" is not "wrote": a key-holder's refused attempt on another publisher's
  listing would read as a write of it, publication would have to pass its body's
  listing id in, and an RFQ creation could not name its RFQ.
- An admission line and an outcome line both. A crash after the commit would still
  leave a line, at the cost of two lines per write and a join in every query.
- The admission core's signed-outcome hook. It fires for reads too, runs in a worker
  thread where a raise keeps the answer from being sent, is the seam for evidence
  capture, and its records do not hold the key, which the signature does not cover.

### D2 — Every write the rule admits logs a line

Every write `admit_write` admits logs, whatever granted it. `granted_by` is `open`,
`write_key` or `account`. `key` is the granting key's id and name for a `write_key`
grant alone: an open registry ignores a presented key without verifying it, and never
names it. `account` is the authenticated account's issuer and subject whenever the
core authenticated one, whatever granted the write, as `WriteAdmission` already
returns it.

One rule — every judgement of the rule writes one line — serves the three grants
through the same middleware and fields. Account writes become attributable to their
account, which revocation at the account service needs as key revocation needs the
key. An operator who later switches the write gate on has the history from before.
Registry writes are few, and the account's subject, which the registry already keeps
in its consent records, is no secret.

Rejected: write-key grants only, as proposed, which leaves account writes and every
write of an open registry, the default posture, without a trace; write-key and account
grants but not open ones, a branch that drops the case where the principal is the only
attribution.

### D3 — Every refusal the rule makes logs a line, a revoked key named

`admit_write` looks the presented key up by its hash without the revocation filter,
in one query as today, and its refusal line names its reason:

| Reason | Status | Key named | Level |
|---|---|---|---|
| `unknown_key` | 401 | no | WARNING |
| `revoked_key` | 401 | by id and name | WARNING |
| `read_scoped_key` | 403 | by id and name | WARNING |
| `no_grant` | 403 `admission_required` | no key was sent | INFO |

What the caller receives is unchanged: the 401 still says
`"Invalid or revoked API key"`, so a caller cannot tell a revoked key from an unknown
one, and the timing is the one query either way. A revoked key in use is the follow-up
a leak investigation needs: who still presents it, signing as which principal. A
`no_grant` refusal is usually an unconfigured storefront or a buyer not signed in, so
it is no security signal. A registry whose gate is off refuses nothing.

Rejected: key refusals only, the key named only where known, which cannot tell a
revoked key from a mistyped one and leaves `no_grant` untraced; naming no revoked key,
which drops the refusal line that matters most for a few lines of code; logging a hash
or a hash prefix of an unknown key to correlate attempts, which the proposal rules out
and the principal already correlates; logging the core's own refusals, where no key is
judged and which would change the core.

### D4 — The line's form: `core_registry.writes`, `[WRITE]` and one JSON object

The line is written to a logger of its own, `core_registry.writes`, so moving modules
never moves it and an operator filters on the logger's name. Its message is the tag
`[WRITE]` followed by one JSON object, inside the registry's existing format, with
every field present on every line, `null` where it does not apply:

| Field | Value |
|---|---|
| `event` | `admitted` or `refused` |
| `reason` | a refusal's reason (D3); otherwise `null` |
| `operation` | the route's operation, such as `listing.update` |
| `resource` | the resource the request binds — the listing id, the publisher id, the RFQ id, `<rfq_id>:<reference>` for a response, the introduction id; the body's `listing_id` for `listing.publish`, admitted or refused; the RFQ id `rfq.create` created, whatever its status; `null` for a publication whose body has no non-empty string `listing_id` and an RFQ creation that created no RFQ |
| `status` | the status the route answered: 2xx took effect, now or, on the four routes answering a write already applied, before; 4xx refused before writing; 500 unknown (D1) |
| `principal` | the complete signing principal, `<scheme>:<identifier>` |
| `request_id` | the request id, read with `principal` |
| `exact_retry` | whether a re-run route serves an exact retry (D5) |
| `granted_by` | `open`, `write_key` or `account` when admitted; `null` when refused |
| `key` | `{"id", "name"}` of the granting key, or of a revoked or read-scoped key refused; otherwise `null` |
| `account` | `{"issuer", "subject"}` of the authenticated account; otherwise `null` |

```
2026-12-16 10:41:07,530 - core_registry.writes - INFO - [WRITE] {"event": "admitted", "reason": null, "operation": "listing.update", "resource": "lst-9f2", "status": 200, "principal": "ed25519:3b6a…da29", "request_id": "01JFB3Q5R8M2V6X9T4K7N0PZ1C", "exact_retry": false, "granted_by": "write_key", "key": {"id": 4, "name": "acme storefront EU"}, "account": null}
```

JSON keeps every value exact whatever a key's operator-chosen name holds, and the
frp plugin's admission line is the precedent for it
([frp grant admission](../../../specs/frp-grant-admission/spec.md)). Keeping the
process's one format changes no logging configuration and keeps the lines in time
order with the rest. Adding a field later is compatible, as a query ignores it;
renaming or removing one changes what the handbook's queries rely on, and takes the
bump an incompatible change takes. The line is no wire contract a release has
carried (`marketplace-v0.5.0` read), so this change owes no compatibility.

Rejected: `key=value` pairs after the tag, the registry's own convention, whose quoting
of free text is an encoding of its own and whose substring matches need their
delimiters right; a dedicated handler writing whole-line JSON, which suits a pipeline
parsing only whole-line JSON but puts two formats in one process's output and adds
logging configuration to a hotfix. A separate publisher id on a publication's line was
dropped: the principal names the publisher, and one target field keeps queries
uniform. A `null` resource on every refused publication was rejected (08-design F2): it
would leave a revoked key's attempt on a listing out of the handbook's resource query,
while the body is parsed before the route runs and its `listing_id` is one the
principal's signature covers.

### D5 — An exact retry answered from its record writes no line

Following D1: a retry a `RECORDED` route answers from its recorded outcome was never
judged and wrote nothing, and the first attempt's line already attributes the write, so
it writes no line. An exact retry a `RERUN` route serves is judged again, and writes its
own line with `exact_retry` true.

A stated limit, which this change leaves as it was: a recorded retry presenting a key
revoked since its first attempt still receives its earlier outcome, since its key is
never judged; nothing is written.

Rejected: logging recorded retries with the key they presented, which needs a
middleware outside the core's wrapper and would name a key nothing verified, for no
write.

### D6 — The administrator key routes keep their lines; the bootstrap seed names its key

Minting and revoking a key keep their lines, which already name the key by id and name
(`[API_KEY] minted key id=… name=… scope=…`, `[API_KEY] revoked key id=… name=…`). The
bootstrap seed's line names the seeded key's id and name. The administrator routes are
authenticated by the one shared administrator key, so there is no caller to attribute.

Rejected: moving mint and revoke onto `core_registry.writes`, whose lines would carry
no principal, operation or request and would change lines an operator of 0.5.0 may
already read; changing nothing, which leaves the bootstrap key's id unlogged.

### D7 — `WriteAdmission` carries the key that granted the write

`WriteAdmission` gains `key`: the granting key's id and name, never its row, secret or
hash, and `None` unless a key granted the write. "Registry writes are admitted by a
fixed rule over write keys and authenticated accounts" returns it beside what granted
the write and the account. The admission table is unchanged.

Every caller does what it needs through the interface alone: the thirteen write routes
call `admit_write` and need nothing of its return value, the RFQ routes reading the
account from `admitted.account` as before; `listing.publish` and `rfq.create` report
the target they addressed or created through one helper; the middleware is the only
reader of the recorded judgement; the tests read the captured log record.

Rejected: recording the key only on the request's state, which hides from the rule's
result what the rule decided.

### D8 — The attribution is the logs'; a durable record stays on `dev`

No schema change: the registry's migrations form one line, which `dev` already
extends, and a revision here would fork it. The operator handbook gains "Attributing a
registry write to its key", beside the registry's other sections, giving:

1. which key wrote listing L: read the listing's `publication.request` principal and
   request id from `GET /listings/{id}`, and find the `[WRITE]` line with that pair, or
   query by `resource` for every write and attempt on it;
2. which writes key K made, by `key.id`; a 2xx line is a write that took effect — on
   the four routes answering a write already applied, now or before, the log
   narrowing its applying key to candidates as D1 says — a 4xx one a refusal, and a
   500 one an unknown outcome, resolved from state: for a listing, whether
   `GET /listings/{id}`'s `publication.request` carries the line's principal and
   request id, and otherwise by reading the target the line names (D1);
3. revocation by `DELETE /admin/api-keys/{id}`, after which a `revoked_key` WARNING
   names whoever still presents the key and the principal signing;
4. the limits: the answer lasts only as long as the deployment keeps the registry's
   logs — `kubectl logs` holds only the current and previous container, and the
   registry's `Recreate` upgrades replace its pod; admitted lines need `LOG_LEVEL` at
   `info` or below; a retry answered from its record leaves no line (D5).

The durable record of the admitting key is `dev`'s (Open Questions).

### D9 — The change lands on `main`, its registry bumped one patch

The change lands on `main`, where a fix ships in the next release, as
[the release handbook, "Cutting a release"](../../../../docs/release-handbook.md#cutting-a-release)
says; it cuts no release. `arkhai-core-registry` goes from 0.9.0 to 0.9.1, one patch
step, as `make check-version-bumps` holds: the change is compatible, adding log lines
and changing no wire, persistence or configuration. No other package and no chart file
changes, and no compatibility path is added, so no row joins "Compatibility to retire".

`main` is merged back into `dev` by the release procedure, not by this change's steps.
The conflicts it should expect, for the closeout to record: the registry's
`pyproject.toml` version line, where `dev`'s 0.10.1 is already higher and is kept; the
`arkhai-core-registry` entry of each `uv.lock` pinning it, which `make lock` rewrites;
and the rows of `openspec/changes/README.md` and `docs/development/ROADMAP.md`. The
route, admission and key files are the same on both branches, `dev`'s operator handbook
adds its sections away from the registry's, and `dev`'s registry-discovery
specification differs only in "Pushdown remains semantic rather than physical".

Rejected: a minor bump, which a compatible addition does not take and which would meet
`dev`'s line.

### D10 — Implementation cadence

One round, one session, then closeout: the judgement record and the key on
`WriteAdmission`, the lookup that ignores revocation, the middleware and its reasons,
the target report in publication and RFQ creation, the bootstrap line, the integration
tests, the operator handbook's section and registry discovery's "Write admission", and
the version bump with `make lock`. The work is one subsystem and the line's form is
settled, and its parts are proven together.

Rejected: two rounds — the rule and middleware, then the documents and version — which
puts a review between code and the documents that only describe it, and delays a
hotfix.

## Open Questions

### Q1 — A durable record of the admitting key

Whether stored listings, publishers and RFQ records keep the key that admitted their
latest write, so attribution outlives the logs. It needs a migration, which only `dev`
may add. `bind-registry-write-keys-to-principals`'s proposal on `dev` names it as open
for its design or a change of its own there; revisited when that design runs.

## Found during design

The workflow's skills check fails on `main` as it stands: `.agents/skills/engineering-guidance-intake`
is tracked there without its link of the same name in `.codex/skills/`, which `dev`
holds. It fails every step's `run pre-commit`, and it is small and understood, so
this change's implementation adds the link, the same symbolic link `dev` holds, which
the merge back then meets unchanged.

## Settled in implementation

What implementation settled within the decisions, kept here as the task notes were
compressed at closeout:

- The rule judges revocation before scope, so a revoked read-scoped key is refused as
  a revoked key, the 401 it already received. A refused line carries the
  authenticated account too, as D4's `account` is not limited to admitted writes, so a
  revoked key sent beside an account names both.
- `verify_api_key` is built on the lookup that ignores revocation, `find_api_key`,
  filtering a revoked row out of the same one query, so its other caller,
  `_verify_bearer`, behaves as before.
- The judgement record lives in `admission.py` (`WriteJudgement`, `JUDGEMENT_KEY`,
  `recorded_judgement`) and carries the request's operation, resource, principal,
  request id and `exact_retry` from `Admitted`, so the middleware needs nothing else
  of the core; `write_attribution` imports `admission`, never the reverse, which
  would cycle. The middleware is a pure ASGI middleware, added with
  `api.add_middleware`, so it sits inside Starlette's `ServerErrorMiddleware` and the
  core's wrapper.
- The bootstrap seed is `seed_bootstrap_key` in `api_key_auth.py`, beside
  `mint_api_key`, which owns key storage and `_hash_key`, rather than in `main.py`, so
  its line comes from the logger `core_registry.api.api_key_auth` as the mint and
  revoke lines do.
- A rotation's 503 while the registry's authority is unset is a write refused before
  writing; every write route's refusals were confirmed to precede its commit, in
  `listing_routes.py`, `publisher_routes.py`, `rfqs.py` and `rfq_responses.py`.
- The handbook resolves a listing's 500 from `publication.request` or an entry of
  `updates`, which keeps each field's latest update's signed request, a deletion by
  the listing no longer being found, and a missing pair settling nothing once a later
  write has replaced the evidence. Its `sed` pipelines strip the format's prefix with
  `^[^[]*`, which no key name can cut short, as a greedy `^.*` could.
- Declined from the fresh-context checks: driving the lifespan for the bootstrap
  case, since `SessionLocal` is bound at import to the configured database rather than
  the suite's, so the case calls `seed_bootstrap_key` over the migrated database;
  taking the ASGI type aliases from `starlette.types`, since the registry declares
  `arkhai-request-replay` and not Starlette; and a minor bump, which `versioning.md`
  gives new public API, for D9's patch.
- A stated gap in the tests: the 500 case is a route raising before its commit; a
  raise after RFQ creation's commit still naming the RFQ is not exercised.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — The line is written once the route has answered, its status saying what became of the write | [`registry-discovery/spec.md`, "Registry writes are attributed to their grant in the registry's logs"](../../../specs/registry-discovery/spec.md#requirement-registry-writes-are-attributed-to-their-grant-in-the-registrys-logs), written by the archive; [`registry-discovery/architecture.md`, "Attribution in the logs"](../../../specs/registry-discovery/architecture.md#attribution-in-the-logs) |
| D2 — Every write the rule admits logs a line | the same requirement and section |
| D3 — Every refusal the rule makes logs a line, a revoked key named | the same requirement and section; [`docs/operator-handbook.md`, "Attributing a registry write to its key"](../../../../docs/operator-handbook.md#attributing-a-registry-write-to-its-key), item 3 |
| D4 — The line's form: `core_registry.writes`, `[WRITE]` and one JSON object | [`registry-discovery/architecture.md`, "Attribution in the logs"](../../../specs/registry-discovery/architecture.md#attribution-in-the-logs), its field table; the handbook section's queries |
| D5 — An exact retry answered from its record writes no line | the requirement and "Attribution in the logs"; the handbook section's limits |
| D6 — The administrator key routes keep their lines; the bootstrap seed names its key | the requirement's last sentence; "Attribution in the logs"; the handbook section, item 3 |
| D7 — `WriteAdmission` carries the key that granted the write | [`registry-discovery/spec.md`, "Registry writes are admitted by a fixed rule over write keys and authenticated accounts"](../../../specs/registry-discovery/spec.md#requirement-registry-writes-are-admitted-by-a-fixed-rule-over-write-keys-and-authenticated-accounts), written by the archive; [`registry-discovery/architecture.md`, "Write admission"](../../../specs/registry-discovery/architecture.md#write-admission) |
| D8 — The attribution is the logs'; a durable record stays on `dev` | [`docs/operator-handbook.md`, "Attributing a registry write to its key"](../../../../docs/operator-handbook.md#attributing-a-registry-write-to-its-key); "Attribution in the logs", its last paragraph; the durable record (Q1) stays open in the change index's row |
| D9 — The change lands on `main`, its registry bumped one patch | none: this change's landing, recorded in its index row and here |
| D10 — Implementation cadence | none: this change's plan |
| Roadmap currency | none: `docs/development/ROADMAP.md` names no goal or gap this change serves; it serves the change index's "Lesser goal — Registry productionization" |
| Campaign index currency | the change's row in [`openspec/changes/README.md`](../../README.md), "Lesser goal — Registry productionization"; its campaign graph line unchanged |

## Verification

- **Integration** (`core/registry/tests/integration/test_write_admission.py`, the
  registry's fixtures, its log record captured): each grant's line, an admitted write
  its route refuses, an admitted write whose route fails logged with 500, each refusal
  reason with the answer unchanged, a publication's and an RFQ creation's resource, a
  refused publication's resource, a recorded retry writing no line and a re-run retry
  marked, no line carrying a key's secret or hash, and the bootstrap seed's line.
