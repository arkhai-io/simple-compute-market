## MODIFIED Requirements

### Requirement: Capacity-definition import has a thin typed client

The capacity-definition import the provisioning service hosts MUST be callable through the
provisioning service's generated client, from the operation its specification declares,
so a caller installs no persistence package to import definitions.

#### Scenario: An operator imports capacity definitions

- **WHEN** an operator imports a capacity-definition document through the provisioning client
- **THEN** the request is signed as the service's specification declares it, and the
  caller's environment holds no persistence package

### Requirement: A site authority answers an unroutable request by what failed to match

A service hosting the site authority MUST answer a request no operation of its
specification serves with 404 when none names its path, 405 naming the allowed methods
when one names its path under another method, and 400 naming the field when its
operation's resource cannot be bound from the body, signed or unsigned as
[marketplace-identity](../../../../specs/marketplace-identity/spec.md#requirement-a-public-operation-is-answered-signed-without-request-authentication)
requires. The client of a service hosting it MUST report an answer carrying no
response authentication as unauthenticated, with its status, and the report MUST contain
no part of the response body, no header value, and no credential.

#### Scenario: A known path is requested with another method

- **WHEN** a signed request uses a method no operation declares on a path the
  specification names
- **THEN** the authority answers 405 whose `Allow` names the declared methods

#### Scenario: The site client receives an unauthenticated answer

- **WHEN** the client of a service hosting the site authority receives an answer with no response authentication
- **THEN** it fails closed and reports the status and that the answer was unauthenticated

### Requirement: A site authority admits the administrator on every route

A site authority MUST admit the `admin` role on every signed operation it serves, beside any other role the operation admits, since every reservation, declaration and ledger entry it holds is its operator's. Each operation's declaration MUST state the role, alone where the administrator alone may call it. The administrator's role MUST be held by the operator's own principals; a service component calls under its own role.

#### Scenario: The administrator calls a seller route

- **WHEN** a request signed under the `admin` role by an active administrator principal calls a capacity route that admits `seller` and `admin`
- **THEN** it is authorized

#### Scenario: A route the administrator alone may call

- **WHEN** a request signed under the `seller` role calls the capacity definitions import, which admits `admin` alone
- **THEN** it is refused, and the same request under the `admin` role is authorized
