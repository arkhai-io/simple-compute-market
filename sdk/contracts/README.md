# The market's client contracts

| Path | Holds |
|---|---|
| [`discovery/`](discovery/README.md) | The contract of the registry's discovery reads, which client and server bindings are generated from |
| `coverage.json` | Every route the market's applications serve, and which client bindings support it |

## The coverage inventory

Every public operation has a client binding or a row saying that it has none.
`coverage.json` names the client languages with a binding in `bindings`, and
has one row in `routes` for each method and path of each application:

| Field | Value |
|---|---|
| `application`, `method`, `path` | The route, by the application that serves it |
| `signed_operations` | The operations its requests are signed for: none for a route outside the request signature, and more than one where its query tells them apart |
| `configuration` | The optional configuration that alone mounts it, such as `rfqs`, or null for a route always mounted |
| `consumers` | Who calls it: the caller roles it admits, `admin` for a route behind an administrator key, or `anyone` |
| `status` | For each language, `supported`, `pending` or `excluded` |
| `exclusion` | Why an excluded route is not public. Present on excluded rows alone |

- **`supported`**: the discovery contract describes the route, and the language's
  binding is generated from it.
- **`pending`**: the route is public and has no binding. No contract describes it,
  so no generated client offers it.
- **`excluded`**: the route is internal, and no binding offers it.
  `documentation` is a page or document describing the application itself.
  `test-control` is a route mounted only by a configuration for tests and local stacks:
  injected time, or the provisioning service's mock profile. Nothing else is internal: a
  route an operator or another service calls is public.

`make check-sdk-coverage` imports each application in each configuration and refuses an
inventory that disagrees with what it mounts. A new route therefore fails the check until
its row records its status for each language. The applications and their optional
configurations are listed in `scripts/sdk_coverage.py`; a new one is added there.
