# openapi-build

Builds from a repository's OpenAPI 3.1 specifications: refuses one that no client can be
made from, generates Python classes and clients, refuses an incompatible difference that a
specification's version hides, and compiles a TypeScript client of each. A repository says
what it wants in one file, `openapi-build.toml`.

The distribution is `arkhai-openapi-build`, its import `openapi_build`, on Python 3.11.4
or later. `check` needs `openapi-spec-validator`; every other command runs on the standard
library.

## Settings

Each command reads `openapi-build.toml` in its working directory, or the file `--settings`
names. Every path in the file is relative to the folder it is in. A repository with one
service, written in any language, states:

```toml
[compare]
branch = "main"
release-tags = "v{version}"

[[services]]
name = "orders"
specification = "services/orders/openapi.json"
```

One that generates Python from it, and has rules of its own, states more:

```toml
[compare]
branch = "main"
release-tags = "v{version}"

[rules]
module = "shop_rules"

[[services]]
name = "orders"
specification = "services/orders/src/orders/openapi.json"

[services.python-classes]
folder  = "services/orders/src/orders/generated"
mapping = "services/orders/src/orders/classes.toml"

[services.python-client]
folder = "clients/orders/src/orders_client/generated"

[[test-clients]]
name = "prices"
specification = "clients/orders/tests/prices.json"

[test-clients.python-client]
folder = "clients/orders/tests/prices_client/generated"
```

| Key | States |
|---|---|
| `compare.branch` | The branch a change lands on, which `compare` reads |
| `compare.release-tags` | A release's tag, with `{version}` where its `MAJOR.MINOR.PATCH` stands |
| `rules.module` | Optional: the import path of the repository's [own rules](#a-repositorys-own-rules) |
| `services` | One table for each service: its `name`, its `specification`, and a table for each output it wants, or none |
| `services.python-classes` | A pydantic class for each schema, in the module `models` of `folder`; `mapping`, optional, names a file of classes to use instead |
| `services.python-client` | A client over `httpx` in `folder`, with an asynchronous and a synchronous form of every operation, and a copy of the specification as `openapi.json` |
| `test-clients` | A client for the repository's own tests, of a specification that is generated from and neither checked, compared nor compiled. Its one output is `python-client`, which it must state |

A key or an output that this version does not know is refused, naming it. An output's folder is
replaced whole, so one that holds a file the settings name, or another output, is refused. So is one whose name
is no Python package's.

A specification is a JSON file. A generated package's import path is read from the tree: its
folder's name, after the name of each folder above it, up to the settings file's, that holds an
`__init__.py`. Above,
`clients/orders/src/orders_client/__init__.py` makes the client's `orders_client.generated`.

A mapping names, for a schema, the class that stands in for it, which the generated module
imports:

```toml
[classes]
Line = "orders.lines.Line"
```

## Commands

| Command | Does |
|---|---|
| `openapi-build check` | Refuses a specification that is not valid OpenAPI 3.1; an operation with no `operationId`, or one not in snake case; two operations a client would give one method; and a mapping that cannot be read, or that names a schema there is not |
| `openapi-build generate [--within <folder>]` | Makes each generated folder current, or those beneath one folder |
| `openapi-build compare [--base <branch>]` | Refuses an incompatible difference whose version does not say so |
| `openapi-build compile-typescript` | Refuses a specification whose TypeScript client does not compile under strict checking |
| `openapi-build install` | Downloads and verifies the client generator and the Java runtime it runs on |

A command that succeeds prints one line beginning `OK:` on standard output and exits 0. Every
note and refusal goes to standard error, and a refusal exits with another status. No command
needs a credential.

**An `operationId` is in snake case**, such as `place_order`. It names a Python
client's method, which the generator writes with `call_` before a few names it keeps for
itself, such as `json`, and the check that two operations do not give a client one method rests on
that form.

### Python classes

The classes need pydantic 2.14 or later, and the program that imports them installs it.

- A class refuses a field its schema does not name where the schema states
  `additionalProperties: false` or `unevaluatedProperties: false`. Where the schema is open it
  keeps the field and writes it back.
- A member that may be left out and may not be null refuses null. Left out, a member that has no
  default reads as pydantic's `MISSING`, and is not written back.
- `MISSING` is true in a condition and has no length, so compare a member with it before reading
  one: `if change.status is not MISSING:`.
- A value is not converted to its schema's type, so text is no number, and a format is not
  checked.

### Generated folders

A generated folder holds a stamp, `stamp.json`: the digest of what determined it (the
specification, the mapping, the generator and its settings, and the tool's own files that run
it) and the digest of its files. A folder that matches its stamp is left alone, and with every
folder current `generate` runs nothing and needs no network. Any other folder is replaced
whole, so an edit made by hand is lost. Keep the folders out of version control, and generate
them before a wheel or an image is built from them.

### Versions

`compare` reads each specification where the checkout left the landing branch, and at the
newest release tag that holds it. The branch is looked for locally and on every remote, and
the newest commit in common is used, so a checkout needs its branch and its tags fetched. An
incompatible difference takes a major version of `info.version`, or a minor one before 1.0.0.
Where neither the branch nor a release holds a specification, or one holds a file that is no
valid specification, the command says so and compares nothing with it.

## A repository's own rules

A repository with rules the tool does not have names a module with two functions. Each gives
sentences, which are reported beside the tool's own:

```python
def problems(document):
    """What is wrong with one specification."""
    return [f"operation {stated['operationId']}: states no owner"
            for item in document["paths"].values() for stated in item.values()
            if "operationId" in stated and "x-owner" not in stated]


def differences(old, new):
    """What differs incompatibly between two versions of one."""
    return []
```

`check` and `compare` import the module from the environment they run in. The tool neither
installs it nor looks for it in a folder. The other commands do not load it. `check` gives a
module every specification that is valid OpenAPI, whatever else it refuses of it.

## Using it in another repository

Take the published wheel by its version and its SHA-256, and install it, beside the package
of the repository's own rules, in an environment a lock fixes. A small project that builds no
wheel holds that lock. The version is in the project, and the SHA-256 in the `uv.lock` that `uv
lock` writes beside it, to which `--locked` holds every install:

```toml
[project]
name = "build-checks"
version = "0"
requires-python = ">=3.11.4"
dependencies = ["arkhai-openapi-build==0.1.0", "shop-rules"]

[tool.uv]
package = false
```

```
uv run --locked --project build-checks openapi-build check
```

## What the machine supplies

The tool pins, by version and SHA-256, the programs it downloads: the OpenAPI Generator and a
Java runtime for it, oasdiff, and TypeScript. It carries the lock of the generator of Python
classes. A download that does not match its pin is refused. A pin, or a setting given to one of
these programs, moves only with a new version of the tool.

| Command | Needs on the machine |
|---|---|
| `generate`, for `python-classes` | [`uv`](https://docs.astral.sh/uv/), and the network the first time, to install the locked generator |
| `generate`, for `python-client`; `install` | The network the first time |
| `compare` | `git`, and the network the first time |
| `compile-typescript` | `node`, and the network the first time |

It runs on Linux and macOS, on x64 and arm64. Downloads and generated folders are kept in
`~/.cache/openapi-build`, or under `$XDG_CACHE_HOME`, each named by its content, so any number
of repositories share them.

## Development

- `make test` type-checks the package and runs its tests. One whose program the machine has
  not got skips; `API_GENERATORS_REQUIRED=1` installs the client generator and fails in place
  of a skip.
- `make build` builds the wheel into `dist/`, or into `DIST_DIR`.
- From source, with nothing installed: `PYTHONPATH=src python3 -m openapi_build generate`.
