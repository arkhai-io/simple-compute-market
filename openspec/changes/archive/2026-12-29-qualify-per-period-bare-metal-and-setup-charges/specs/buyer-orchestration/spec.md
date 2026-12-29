## MODIFIED Requirements

### Requirement: Buyers approve explicit compute price and end terms

Both compute buyers MUST display the derived product class, quote with unit,
separate setup once charge, initial reserve, maximum term/end, selected horizon,
the delivery deadline as seconds after approval within which the resource is available to the buyer,
payer/payee entitlements, notices, per-stopper and term-end `settles_through`, premature-stop penalty amount/asset/cap, adjudication/retention terms, and the
rule system the option names, or that it names none and the authority's default applies,
before approval.

#### Scenario: On-demand approval

- **WHEN** a buyer approves a payer-only recurring option with a setup once part
- **THEN** the display says on-demand, separately shows setup and recurring charge, and states payer notice and started-period treatment without granting the payee an entitled reclaim right; the display does not claim the mandate enforces that the seller will not preempt, since on-demand gives the seller no stop entry and the buyer's remedy is the penalty and a case over held money
- **AND** it explains stop-then-hint with service through the effective stop, receipt-only immediate surrender, that the storefront cannot stop billing and the buyer's journaled, retried authority stop does, and the optional delivery_end case, automatic with matching receipt concurrence and guards, otherwise triaged

#### Scenario: Payee treatment is displayed faithfully

- **WHEN** a buyer selects an interim spot option with `settles_through: started_period` for both parties
- **THEN** the display says both stops charge the started period, not that seller preemption returns it
- **AND** the display states that the setup charge is owed from approval, not reversed by a payment stop alone, and returned iff delivered=false for either cause in a qualified delivery_end claim

#### Scenario: The rule system is shown

- **WHEN** a buyer is shown an option that names a rule system, and another that names none
- **THEN** the first display's rule system is the name, and the second's says none is named and the authority's default applies

### Requirement: Payment approval applies the run's terms policy
Both compute buyers MUST pass the run's terms policy, with its per-term waivers, to payment approval, and a resumed run's policy MUST carry the waivers the run recorded. Approval of a rate mandate MUST refuse each term a default buyer refuses that the run did not waive, naming it, and MUST NOT refuse a term the run waived. With no policy supplied, approval MUST refuse every term a default buyer refuses.

Every payment buyer's approval MUST hold the accepted dispute terms to the authorities the buyer accepts for the listing's registry, as selection does, and MUST refuse terms they do not admit. It MUST NOT refuse for them a mandate the payments service already holds this buyer's approval of; when the service does not say whether it does, the buyer MUST approve nothing.

#### Scenario: A run waives a charged term end
- **GIVEN** an accepted rate option whose term end charges its started period and whose payee stop returns
- **WHEN** a buyer whose run waived the charged term end approves its mandate
- **THEN** approval admits it

#### Scenario: A run waives a different term
- **GIVEN** an accepted rate option whose payee stop and term end both charge their started period
- **WHEN** a buyer whose run waived only the charged term end approves its mandate
- **THEN** approval refuses it, naming the charged payee stop

#### Scenario: The entry changes before an accepted deal is approved
- **WHEN** a run is resumed whose payment was never approved, and the buyer's entry for the option's authority now states another `rule_system`
- **THEN** approval refuses it, naming both rule systems, and nothing is paid

#### Scenario: The entry changes after an approval whose acknowledgement was lost
- **WHEN** a run is resumed whose payment the service holds as approved, and the buyer's entry now states another `rule_system`
- **THEN** the buyer reuses the same mandate and transaction and the purchase completes
