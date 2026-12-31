## ADDED Requirements

### Requirement: The credits service without an identity admits by its shared key

The API-credits service MUST admit requests through the admission core when it has a site signing credential and at least one trusted principal. Without either, it MUST build the same routes from its specification, install no admission core, and gate them by its shared admin key: with a key configured, a request without that key in `X-Admin-Key` MUST be refused `401`, `/health` and the pages documenting the API excepted; with none configured, the gate is open. The service MUST log at startup that it runs in this mode. The declarations of its specification MUST describe the signed mode alone, and the specification's introduction MUST state this one: when it applies, the header it takes, what is open with a key configured and with none, and that its answers are unsigned. An answer to a request this mode admits MUST have a status and a body its operation declares.

#### Scenario: A middleware that does not sign calls a service with no identity

- **WHEN** a credits service holding a shared key and no signing credential receives a key verification carrying that key in `X-Admin-Key`
- **THEN** it answers it, unsigned, with a status and a body the operation's specification declares

#### Scenario: A request without the key reaches a service with no identity

- **WHEN** a credits service holding a shared key and no signing credential receives, without `X-Admin-Key`, a key verification, a request for `/api/v1/system/version` and one for `/health`
- **THEN** the first two are refused `401`, and `/health` is answered

#### Scenario: The shared key is sent to a service with an identity

- **WHEN** a credits service with a signing credential and a trusted principal receives an unsigned request carrying its shared key
- **THEN** it is refused, and no handler runs

### Requirement: The API-credit storefront signs every request to its credits service

The API-credit storefront MUST sign every request it sends its credits service and verify every answer against the principals `credits.expected_authorities` names. It MUST refuse to start without them, naming the setting, and MUST NOT send a shared key.

#### Scenario: No authority is configured

- **WHEN** an API-credit storefront starts with `credits.service_url` stated and `credits.expected_authorities` unset
- **THEN** it refuses to start, naming `credits.expected_authorities`

#### Scenario: The credits service answers unsigned

- **WHEN** a credits service with no identity answers the storefront's issuance request
- **THEN** the storefront refuses the answer as unauthenticated

## MODIFIED Requirements

### Requirement: The credits service's site authority admits the administrator on every route

The API-credits service's site authority, serving the credits ledger and capacity routes, MUST admit the `admin` role on every signed operation beside any other role it admits, as every site authority does, since the keys, balances, grants and ledger it holds are its operator's. Its system status and time routes MUST admit the `admin` role alone.

#### Scenario: The administrator reads a credits route

- **WHEN** a request signed under the `admin` role by an active administrator principal calls a credits route that admits another role too
- **THEN** it is authorized

#### Scenario: Another role reads system status

- **WHEN** a request signed under a role other than `admin` calls the credits service's system status
- **THEN** it is refused

### Requirement: Credits service time is configured and set by its administrator

The API-credits service MUST install its process time source from `time.source`, `"wall"` by default or `"injected"`. It MUST serve `GET /api/v1/system/status`, a signed route admitting the `admin` role, carrying the time section, in either mode. Under injected time it MUST serve `POST /api/v1/system/time`, a signed route admitting only the `admin` role, taking `{"now": <Unix seconds>}`, answering `{"source": "injected", "now": <Unix seconds>}`, refusing an earlier instant with `409 time_moves_forward` and an invalid body with `422 invalid_time`. Both MUST be operations of the service's specification. Its key consumption, verification, issuance and the site ledger it hosts MUST read the process time source for every instant they record or compare. The credits service's client MUST offer the setting call and the status read.

#### Scenario: The lane sets the credits service's time

- **WHEN** the administrator sets an injected credits service at 1794822300 to 1794823200
- **THEN** it answers source `injected` and now 1794823200, signed at 1794823200, and its status reports the same

#### Scenario: A gated service tries to set the time

- **WHEN** a request signed in the `service` role reaches `POST /api/v1/system/time`
- **THEN** it is refused as unauthorized and the service's time is unchanged
