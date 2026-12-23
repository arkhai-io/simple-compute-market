## ADDED Requirements

### Requirement: A held fee quote is verified live across a scheduled rate change

`e2e_vm_live_fee_quote` MUST extend the VM lane's fee-quote scenario in the live verification form, through one assertion the two share, against the real payments service in test mode. It MUST be in no lane and run by a deployment against a prepared topology isolating both services from every other deployment, with mock provisioning, `livemode` false and no live funds. The run's settings MUST name the instant of a rate change between two synthetic rates, which the topology schedules at the payments service, and the scenario MUST wait for no other instant than that and those its own deals fix. It MUST report five observations, each made, failed or unproven: a checkout quoted before the change is approved after it, before its deadline, at the quoted fee with one approval in effect; the same request re-sent under its key returns that approval; a new checkout on the same storefront, configuration and listing is quoted at the new rate; every signed quote, receipt and snapshot verifies under the vendored contract; and, before that first checkout's valid approval, approvals naming its quote with no statement, with an altered signature and with another key's signature are each refused and leave the payer no transaction, after which the valid approval succeeds. The refusals MUST be provoked with requests the scenario builds itself, from the topology's own test accounts, and asserted through one assertion the lane scenario shares. The assertion MUST compare exactly, for each checkout, the fee its quote, mandate, receipt and snapshot carry, its terms hash, transaction ID, attested instants and deadline. Its evidence MUST be labelled live, and recorded as a sanitized summary naming the SCM revision and the contract pin, and no host, account or private build. An acceptance that rests on the observations MUST rest on ones made at the SCM revision and contract pin it accepts.

#### Scenario: A quote is held across the change

- **WHEN** a checkout is quoted at the first rate, the scheduled change takes effect, and the buyer approves before the quote's deadline
- **THEN** the quote, mandate, receipt and snapshot all carry the first rate, and the transaction has one approval

#### Scenario: A bad signature is refused by the real service

- **WHEN** an approval naming the quote with no statement, an altered signature or another key's signature is sent to the payments service before the valid one
- **THEN** each is refused, the payer's transaction read finds nothing, and the valid approval then succeeds once

#### Scenario: A new checkout follows the change

- **WHEN** the same storefront, configuration and listing accept a checkout after the scheduled change
- **THEN** its quote and mandate carry the second rate, and the first checkout's fee is unchanged

#### Scenario: The topology schedules no change

- **WHEN** the run's settings name no instant, or the payments service still quotes the first rate at the bound after it
- **THEN** each observation needing the change is unproven or failed, naming it, and is never reported made

#### Scenario: The target is a live service

- **WHEN** the payments target is configured in live mode, or is a lane's own double
- **THEN** the scenario buys nothing and is a blocked skip naming the requirement
