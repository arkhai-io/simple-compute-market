# Buyer quickstart

Install the `market` CLI, point it at a listing registry, find a listing, buy
compute, and SSH into the leased VM.

For the seller side see [`seller-quickstart.md`](./seller-quickstart.md).

## Supported settlement methods

The buyer supports Alkahest escrow and Arkhai payments when the listing advertises
a compatible option. The purchase example below uses Alkahest.

| Mechanism | Buyer payment choices | Buyer requirements |
|---|---|---|
| Alkahest (`alkahest.v1`) | The exact chain/asset/escrow option advertised by the listing | An EVM wallet, RPC-backed chain configuration, gas, and the advertised asset. |
| Arkhai payments (`arkhai.payments.v1`) | The configured service and asset advertised by the listing | A payer account, its API credential, and matching public service configuration. |


## Prerequisites

- Linux or macOS (Windows: WSL).
- Python 3.12+.
- A buyer profile containing a public marketplace identity and a reference to
  its matching signing material, created or selected below.
- An SSH keypair for leased VMs:

  ```bash
  ssh-keygen -t ed25519 -N "" -f ~/.ssh/mms_buyer_id_ed25519
  ```

  The pubkey gets injected into every VM you lease via cloud-init.
- For `alkahest.v1`, configure an EVM wallet, an RPC-backed chain, and the
  deployed Alkahest address file. Fund the wallet with gas and the advertised
  token.

## 1. Install

From PyPI, on any platform. The `market` console script ships in
`arkhai-core-buyer`; each buyer domain is a plugin it discovers, and
`arkhai-vms-buyer` adds VM compute (`arkhai-bare-metal-buyer` and
`arkhai-apicredits-buyer` add the others):

```bash
uv tool install arkhai-core-buyer --with arkhai-vms-buyer
```

To install a marketplace release exactly, pin each package to the version that
release's bill of materials records. The bill of materials is
`manifests/release-bom.cdx.json` at the release's `marketplace-v<semver>` tag, and
each wheel's version is on its `wheel/<distribution>` component:

```bash
uv tool install "arkhai-core-buyer==<version>" --with "arkhai-vms-buyer==<version>"
```

The release's binary, on linux/amd64. Each marketplace release's GitHub release
carries a `market` binary bundling the buyer CLI and every buyer domain the
release declares; it is the same program PyPI installs. Check its SHA-256 against
the `binary/market` component of the release's bill of materials before running
it:

```bash
sha256sum market   # compare with binary/market's SHA-256 in the bill of materials
chmod +x market && ./market plugins
```

Or from the root of a checkout of this repository, for development:

```bash
make init-buyer
export PATH="$PWD/domains/vms/buyer/.venv/bin:$PATH"
market --version
```

`make init-buyer` builds the repository's wheels and installs the VM buyer's
environment from them, `market` included.

## 2. Configure

`market` keeps public buyer configuration under `~/.config/arkhai` and durable
profile metadata under `$XDG_DATA_HOME/arkhai/buyer/profiles.json` (normally
`~/.local/share/arkhai/buyer/profiles.json`). Generate the role template, then
create or import one profile:

```bash
umask 077
market config init-user
# Desktop: generate Ed25519 material into the OS keyring.
market profile create personal --provider keyring.v1 \
  --reference arkhai/buyer/personal --scheme ed25519 --generate --select

# Headless alternative: generate into a new owner-only file.
buyer_secret_dir="${XDG_DATA_HOME:-$HOME/.local/share}/arkhai/buyer/credentials"
install -d -m 0700 "$buyer_secret_dir"
market profile create automation --provider secret_file.v1 \
  --reference "$buyer_secret_dir/automation.key" --scheme ed25519 --generate --select

# Alkahest users additionally render independent wallet/chain inputs:
market config init-user --include-evm-resources
```

`market profile list|show|select|rotate|retire|delete` manages only public
metadata and redacted references. There is no provider fallback: keyring,
strict file, and an explicitly named environment variable are distinct choices.
Set `[provisioning].ssh_public_key`, `[registry].urls`, and each signed registry
authority pin in public config. Never put a seed or marketplace private key in
TOML. The secret-file provider requires a current-user-owned regular file and
refuses to overwrite an existing file during generation.

Instead of generating a key, a person with an Arkhai account can sign in through the
account service, which holds the account's key and writes it back into a profile.
Name the account service in `[Account]`
([marketplace identity configuration, "Account login"](../openspec/specs/marketplace-identity/configuration.md#account-login)):

```toml
[Account]
issuer = "https://accounts.example.net"
client_id = "arkhai-market-cli"
```

```bash
# Sign in in the browser; the key and the session go to the OS keyring.
market login
# A machine with no browser: approve the printed code from another device.
market login --device --credential-file "$buyer_secret_dir/account.key"
```

The first login creates a profile named `account` (or `--profile NAME`) bound to the
account, holding its key, and selects it only if no profile is selected; otherwise it
names `market profile select account`. Logging in again renews the session and changes
nothing else. Login refuses a `--profile` that holds another key, and the environment
provider, which cannot store. While a registry's descriptor lists your account
service, every request to it carries your account certificate; when no fresh one can
be had the request is sent without it and `market` warns, naming `market login`.
`market logout` revokes the session at the account service and deletes it locally,
keeping the profile and its key; if the account service cannot be reached it changes
nothing, and `market logout --local` ends the session on this machine alone. An
account-bound profile cannot be rotated.

Settlement mechanisms are explicit and disabled by default.

For Arkhai payments, configure `[Settlement.arkhai_payments]` and the separate
`[vms].payer_account` as described in [settlement consumer configuration](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover).
The API key belongs in the environment variable named by `api_key_env`, not in
TOML. Use `livemode = false` for TEST receipts. This mechanism needs no EVM wallet
or RPC configuration.

An Alkahest buyer enables and prioritizes `alkahest.v1`, fills the generated
`[Wallet]` and `[Chains.<name>]` tables, and names an address book in
`[Settlement.alkahest.address_books]` for each chain whose Alkahest contracts are
not the SDK's built-in ones, such as a local Anvil: `anvil = "/path/to/book.json"`.
The retired `[Chains.<name>].alkahest_address_config_path` and
`[Settlement.alkahest].address_config_path` are refused; `market config migrate
--scope settlement` moves them. Enabling a mechanism does not make an incompatible
listing selectable; discovery still requires one advertised compatible option.

Import a legacy `[Identity]` explicitly before removing it. The credential must
derive the exact configured principal; preview validates every conflict without
writing, and an exact rerun converges:

```bash
market profile import ~/.config/arkhai/legacy-buyer.toml --name personal \
  --provider secret_file.v1 --reference /path/to/current-user-owned-credential --check
market profile import ~/.config/arkhai/legacy-buyer.toml --name personal \
  --provider secret_file.v1 --reference /path/to/current-user-owned-credential
market config migrate --scope settlement --check
market config migrate --scope settlement --write --backup
```

## 3. Browse and explain

The resource-query language is typed by each registry's active filter
specification. The settlement language is evaluated buyer-side over advertised
options. One `--settlement` occurrence is a conjunction over one option;
repeated occurrences are alternatives in command order.

```bash
market listing list
market listing list --resource 'gpu_model=H200 gpu_count>=1'
market listing list \
  --resource 'gpu_model=H200' \
  --settlement 'mechanism=alkahest.v1 alkahest.chain=base_sepolia'
market listing list --resource 'gpu_model=H200' --explain
market listing show <listing_id>
```

`list` queries the configured URLs in `[registry].urls` and
deduplicates by registry authority and listing ID. Endpoints of the same
authority share listing identity; independent authorities retain separate records.
Ordinary discovery can retain results when another endpoint is unavailable.
A resource query or `--explain` requires successful query preparation for every
selected registry. `--explain` reports canonical registry predicates,
local settlement constraints, survivor counts, and sanitized rejection
categories, then stops before negotiation or settlement.

## 4. Buy

```bash
market buy \
  --resource 'gpu_model=H200 gpu_count>=1' \
  --settlement 'mechanism=alkahest.v1 alkahest.chain=base_sepolia' \
  --duration-hours 1 \
  --settlement-timeout 1800 \
  --yes
```

The CLI filters resources first, selects one compatible advertised settlement
option, negotiates, persists the exact accepted option, starts that mechanism,
and polls until the seller returns `status: ready` with VM credentials.

Useful inputs:

- `--resource` — one filter-spec-typed conjunction. Unknown fields and
  unsupported operators fail before the listing query.
- repeatable `--settlement` — ordered pre-acceptance alternatives. It never
  enables a mechanism or authorizes recovery-time failover.
- `--initial-price` / `--max-price` — negotiation-policy rate bounds. Omit both
  to use the seller's advertised rate.
- `--settlement-timeout` — default 600s. Real cloud-init can take 5–10 minutes.

The terminal output includes a `Connection` block. Use the `host_ip`
field (the printed `ssh_command` references the inventory alias, not the
DNS name):

```bash
ssh -i ~/.ssh/mms_buyer_id_ed25519 -p <port> tenant<id>@<host_ip>
```

## 5. Resume an interrupted buy

Every `market buy` writes a JSONL run log at
`~/.local/state/arkhai/buy-runs/<run_id>.jsonl`:

```bash
market logs runs                  # list past runs + last status
market logs show <run_id>         # full event log for one run
market buy --from <run_id>        # resume from wherever the run stopped
```

`buy --from` reads `buyer_profile_id` and the canonical principal from run-log
version 3, then resolves that exact retained signer. Changing the selected
profile or rotating the primary affects only fresh work. A predecessor cannot
be retired while a recoverable run still needs it.
`market settle --from <run_id>` is the narrower accepted-settlement resume path;
it derives mechanism and chain/token metadata from the run.

If `buy` crashed after an accepted settlement was created, **always resume**.
Starting a new buy can create a second commercial commitment or lock more funds.

## 6. Service and reclaim

Run the mechanism-neutral service loop for heartbeats and expiry recovery:

```bash
market service --from <run_id>
```

Raw Alkahest inspection and mutation utilities are intentionally namespaced:

```bash
market settlement alkahest escrow show --escrow-uid <escrow_uid>
market settlement alkahest escrow reclaim --escrow-uid <escrow_uid>
market settlement alkahest chain check
```

## 7. On-demand and spot

A seller paid through Arkhai payments may offer a VM or a whole host by the period. An
on-demand option runs until you stop it, your balance runs out, or the agreed term
ends; a spot option may also be stopped by the seller, after a notice. Either is paid
period by period from your payer account's prepaid balance at the payments service.
An option may also price a setup charge, as whole hosts usually do. You pay it once,
at approval. The seller keeps it once the resource is delivered, however soon the deal
ends; it is returned when the deal's dispute authority rules the deal never delivered.

```bash
market buy \
  --resource 'gpu_model=H200 gpu_count>=1' \
  --settlement 'mechanism=arkhai.payments.v1 arkhai_payments.billing_kind=per_period early_termination.payee=false' \
  --duration-hours 24 \
  --yes
```

`early_termination.payee=true` selects spot instead. `--duration-hours` is the
longest the deal may run; omit it and the seller resolves that bound at the agreed
start. For a whole host, find the listing with `market bare-metal list`, read its
options with `market bare-metal show <listing-id>`, and buy one by its id:

```bash
market bare-metal buy <listing-id> \
  --option-id <option-id> \
  --duration-seconds 86400 \
  --ssh-public-key "$(cat ~/.ssh/id_ed25519.pub)"
```

What follows is the same for both, `market bare-metal` in place of `market` in each
command, but that a bare-metal `buy`, naming one option, reports that option's refusal
where `market buy` goes on to another. Before negotiating, `buy` shows the option's class, price per period, setup
charge, initial reserve, delivery deadline, each party's stop and its notice, the
treatment of a part-used period at each stop, the premature-stop penalty, the dispute
authority and window, and the rule system.

**The rule system** decides who rules a case on the deal: a named chain of
adjudicators at the dispute authority. The display names the one the option states, or
says "none named; the authority's default applies". To insist on one, state it as
`rule_system` in your own `[[Dispute]]` entry for the authority: `buy` then refuses an
option naming another or none, when it selects an option and again before it approves
([dispute authority preferences](../openspec/specs/settlement-configuration/configuration.md#dispute-authority-preferences)).

**Default refusals.** A default buyer refuses an option lacking any of four
protections. Each is waived alone, for one run:

| Refused | Waiver |
|---|---|
| No delivery deadline | `--allow-no-delivery-deadline` |
| An on-demand option with no positive premature-stop penalty | `--allow-no-penalty` |
| A seller's stop that does not return the period it falls in, charging or prorating it | `--allow-charged-preemption` |
| A term end that does not return the period it falls in, charging or prorating it | `--allow-charged-term-end` |

`--allow-unprotected-terms` waives all four. No waiver admits an option the payments
mechanism or your accepted dispute authorities refuse. When no option is left and
those checks refused any, `buy` prints each distinct reason they gave after "No
listings matched" and exits 2. The default refusals are not printed: a buy whose
options they alone ruled out prints only "No listings matched" and exits 0, and the
table above is what to weigh a waiver against.

**Funding.** Approval takes any setup charge and reserves the initial reserve from
your balance; when the balance cannot cover them the payments service refuses the
approval
(`insufficient_funds`) and nothing is bought. While the deal runs, the payments
service keeps reserving ahead from your balance. A top-up at the payments service
before the funded boundary keeps the deal running. Once the balance cannot reserve
the next period, the deal stops for good: a top-up cannot revive it, and you open a
new deal. `market delivery --from <run_id>` reads the deal, its funded boundary
(`funded_through`) among it, and after such a stop carries a `funding_stop` message
saying so.

**Ending.** `market end --from <run_id>` stops billing at the payment authority under
the agreed notice and keeps service until the stop takes effect;
`--end-now-regardless` gives the service up at once, and files the surrender as a
case (below). `market buy --watchdog` stays in
the foreground once the deal is available, probing whether the resource's SSH endpoint
accepts connections every `--watchdog-interval` seconds, and sends that stop after
`--watchdog-threshold` consecutive failed probes. Its bound is conditional: only
while the command runs, the endpoint's loss is detected within at most interval ×
threshold + probe timeout; the authority's acknowledgement and any notice come after
that, and billing continues until the stop lands.

**The premature-stop penalty.** A seller ending a deal it has no right to end — any
on-demand deal, or a spot deal without its notice — owes the option's premature-stop
penalty, which every on-demand option a default buyer accepts states and a spot
option may. The penalty is collectible only from the seller's earnings the payments
service still holds: what the deal has earned and not yet paid out, after refunds, a
delivered deal's setup charge included. In its first period that is the setup charge
alone, and nothing where the option prices none. It is a ceiling, not a guaranteed
payment.

**Disputes.** The remedy for a deal gone wrong is a case at the deal's dispute
authority, which the option names and the accepted Agreement fixes. A case filed
within the dispute window can hold the money it protects at the payments service;
money already paid out is not recovered. `market end --end-now-regardless` files one
case for you: the surrender it makes, at the instant the seller's signed receipt
records, where the Agreement names a dispute authority. Where the `case` it prints is
`pending` or `unknown`, the filing has no answer yet, or the authority's clock has not
reached the surrender: run the same command again until the case is filed, which
repeats the same stop and the same claim. `market` files no other case
on a running deal: file it through the dispute authority's own interface.


## 8. Request compute

A registry may offer RFQs, requests for quote: you publish the compute you need, sellers
who can supply it respond, and each response you select introduces you to that seller, each
of you reading the other's contact. Nothing is bought through the market: you and the seller
arrange the contract yourselves. Every `market rfq` command first reads the registry's
descriptor and refuses, signing nothing, when the registry offers no RFQs, then checks that a
buyer domain you have installed reads the registry's listing schema. On a registry whose
writes need a grant, `market login` lets you post and respond without an operator's key.
With several registries configured, name one with `--registry`.

**Post an RFQ.** Every field is optional; state what you need in the registry's listing
vocabulary (`--requirement name=value`, typed by its RFQ declaration) and the request's own
terms, or give a JSON file with `--file`, the options replacing its fields:

```bash
market rfq create \
  --requirement gpu_model=B300 --requirement gpu_count=8 \
  --node-count 100 --region DE --region 150 \
  --start-earliest 2027-01-15T00:00:00Z --start-latest 2027-02-01T00:00:00Z \
  --term-seconds 15552000 \
  --target-rate 20.00 --target-rate-asset USD --target-rate-period hour \
  --note "30% deposit, balance monthly."
```

A requirement is a per-node minimum or one exact value; a region is a country (`DE`), a UN
M49 area (`150`, Western Europe) or a provider's own region name, which matches only
itself; the term is in seconds and the rate per node per hour. The deadline defaults to 30
days and can be moved, never past the latest deadline the registry fixed at creation, with
`market rfq extend <rfq_id> --respond-by <instant>`. Any other change is a close and a
repost: `market rfq close <rfq_id> --replacement <new_rfq_id>` points your respondents at the
new RFQ. The note is shown only in the RFQ's detail, never in a list. `create` reports the
request's ID; if you cannot tell whether a create applied, `market rfq list`, your own RFQs
in every state, shows each one's request ID.

**Find and answer RFQs, as a seller.** Search in your own direction — `gpu_count=8` finds
RFQs your eight-GPU nodes satisfy, `target_rate=18.00` buyers paying at least your floor
(with `target_rate_asset` and `target_rate_period`), `start_from` RFQs whose latest start is
on or after when you can start:

```bash
market rfq search --query 'region=DE start_from>=2027-01-20T00:00:00Z'
market rfq show <rfq_id>
market rfq respond <rfq_id> --node-count 40
```

An RFQ that does not state a field fails a search filtering on it, so browse without the
filter to find open-ended RFQs. `respond` shows the RFQ's buyer reference, the introduction
retention the registry discloses, the latest deadline and the contact you will share, and
asks you to confirm; you may offer fewer nodes than asked, or, to an RFQ stating none, any
count or none. `market rfq responses` lists your responses, and `market rfq withdraw <rfq_id>
<reference>` withdraws a pending one, discarding its contact.

**Select responses, as the buyer.** `market rfq show <rfq_id>` lists the responses to your
RFQ, each by its respondent reference. `market rfq select <rfq_id> --counterparty
<reference>` previews that reference, the retention and your contact, and asks to confirm;
selecting completes the introduction, and you may select several respondents while the RFQ
stays open. `market rfq dismiss <rfq_id> <reference>` turns a response down.

**Read an introduction.** Each of the pair reads the other's contact, with the retention
disclosure, until either ends it or the window passes; the buyer reads as `buyer`, the
seller as `seller`:

```bash
market rfq introduction show <introduction_id> --role buyer
market rfq introduction end <introduction_id> --role seller
```

**Without a terminal.** An agent, or a script, answers what the preview asks with explicit
inputs: `--counterparty` (the buyer reference, or the respondent reference you select),
`--contact-file` (a JSON file holding the contact), and `--consent`. A command missing one
sends nothing and names it; `--json` answers in JSON, echoing the disclosure the command
read. If the registry's retention, the RFQ's latest deadline or the counterparty changed
since you read them, the registry refuses, and the command says which.

## Common pitfalls

- **Resource and settlement constraints are different layers.** A successful
  registry resource query can still produce zero compatible settlement
  options; `--explain` distinguishes the two outcomes.
- **Every settlement predicate in one clause matches one option.** Fields from
  separate settlement options are never combined to satisfy a clause.
- **Accepted settlement never follows current priority.** Resume the existing
  run; changing `[Settlement].priority` does not redirect it.
- **Prices on the CLI are human asset units.** Publication normalizes each
  mechanism's explicit asset-scoped rate exactly once. Negotiation logs retain
  canonical values required by the accepted plan.
- **VM SSH uses `host_ip`, not the alias** the `ssh_command` field
  prints (`tenant<id>@kvm1` etc. — the host name is the seller's
  inventory alias, not DNS).
- **The tenant user has no sudo password.** Cloud-init only injects
  your SSH pubkey.
- **`[registry.auth]` keys must match `[registry] urls` exactly** —
  scheme, host, port, no trailing slash. Mismatch silently sends
  unauthenticated requests, you get 401s.
- **Do not restore `[Identity]` after import.** Buyer commands reject it; select
  a durable profile and recover forward with retained principal history.
