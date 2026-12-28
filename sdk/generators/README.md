# The bindings' generators

`make generate-sdk-bindings` generates each binding of the
[discovery contract](../contracts/discovery/README.md) with the OpenAPI Generator release
`scripts/openapi-generator-pins.toml` pins, from these local templates alone:

| Directory | Holds | Generates |
|---|---|---|
| `python-client/` | The Python operations: each builds one request and hands it to a transport the caller supplies | `core/registry/tests/contract_bindings/discovery_client/` |
| `python-fastapi/` | The FastAPI routes: each is admitted by a dependency the caller supplies and answered by a handler of its own interface | `core/registry/tests/contract_bindings/discovery_server/` |
| `python-models/` | The templates both share: the models, the operation declarations, and the contract version and digest a tree records | |

`config.json` in a binding's directory selects the stock generator, the package name, and
the files it writes. Where a template of these directories has the name of a stock one, it
replaces it.

The models check that a required field is present, each field's type, bounds and listed
values, and refuse a null the contract does not allow. They do not check a field's
`pattern`, that a list's entries are unique, or a rule relating one field to another, such
as `acquisitionPointer` being present exactly when a registry is `key-gated`.
