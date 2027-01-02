# OpenAPI Build

## Purpose

This specification defines the standalone tool `arkhai-openapi-build` under `tools/openapi-build/`, which a repository runs over its services' OpenAPI specifications: the settings file naming them, the refusal of a specification no client can be made from, the Python classes and clients it generates and keeps current by digest, the comparison that refuses a break its version hides, the TypeScript client it compiles, and the programs it pins. The tool's [README](../../../tools/openapi-build/README.md) says how a repository uses it. What this market's specifications state, and what is held to them, is [service API contracts](../service-api-contracts/spec.md).

## Requirements

### Requirement: The build tool stands alone

The distribution `arkhai-openapi-build`, import `openapi_build`, in `tools/openapi-build/`, MUST depend on no internal package and name no market concept, and its generation and installation MUST need Python's standard library alone. A structure test MUST hold all three. It MUST NOT be a release component: its own Makefile builds its wheel, no root target builds it into the wheelhouse, and this repository MUST NOT push it to a store or name one for it. The built wheel MUST run every command with no checkout of this repository.

#### Scenario: The tool imports an internal package

- **WHEN** a module of the tool imports or declares a distribution this repository builds
- **THEN** its structure test fails, naming the module and the distribution

#### Scenario: Generation gains a dependency

- **WHEN** a module that `generate` or `install` loads imports a third-party distribution
- **THEN** the structure test fails, naming the module

#### Scenario: Code is generated before any wheel is built

- **WHEN** `generate` runs from the tool's source under a plain `python3`, with no environment made and no wheel built
- **THEN** every generated folder is made current

#### Scenario: Another repository's CI installs the wheel

- **WHEN** the built wheel is installed where there is no checkout of this repository, and `check` and `compare` run in another repository with its own settings file
- **THEN** each gives its verdict on that repository's specifications

### Requirement: A settings file supplies the services

The tool MUST take the services it works on from `openapi-build.toml` in its working directory, or from the file `--settings` names. The file states the branch and the release tags a comparison reads, an optional rules module, and each service by its name, its specification and one table for each output it wants. An output MUST name its folder, and one of Python classes MAY name a class mapping. A test client MUST state a `python-client` table. A test client MUST be generated, and MUST NOT be checked, compared or compiled. The tool MUST refuse a key or an output it does not know, naming it, and MUST read a generated package's import path from the folders above it that are Python packages.

#### Scenario: A repository has one service written in TypeScript

- **WHEN** a settings file states one service with a name and a specification, and no output
- **THEN** the specification is checked and compared, its TypeScript client is compiled, and nothing is generated into the tree

#### Scenario: A settings file names an output the tool does not know

- **WHEN** a service states a table `ruby-client`, which this version of the tool does not write
- **THEN** every command refuses the file, naming the service and `ruby-client`

#### Scenario: A test client states no output

- **WHEN** a settings file lists the test client `prices` with a name and a specification alone
- **THEN** every command refuses the file, naming `prices` and `python-client`

#### Scenario: A client's folder is not under `src`

- **WHEN** a client's folder is `tests/shelf_client/generated`, and `shelf_client` is a Python package and `tests` is not
- **THEN** the generated modules import one another under `shelf_client.generated`

### Requirement: A specification no client can be made from is refused

`openapi-build check` MUST refuse a service's specification that is not valid OpenAPI 3.1; an operation with no `operationId`, or with one not in snake case; two operations a client would give one method; and a class mapping that names a schema the specification does not have. It MUST name the specification and what it refuses.

#### Scenario: Two operations give a client one method

- **WHEN** a specification declares two operations whose names a generated client writes as one method
- **THEN** the check fails, naming both operations

#### Scenario: A mapping outlives its schema

- **WHEN** a class mapping names `OrderDraft` and the specification has no schema of that name
- **THEN** the check fails, naming the mapping and `OrderDraft`

### Requirement: A repository's own rules are a module it names

Where the settings name a rules module, `check` MUST report each problem its `problems(document)` gives for a specification, and `compare` each difference its `differences(old, new)` gives as an incompatible one, beside the tool's own. The tool MUST import the module from the environment it runs in, and MUST NOT install it or look for it in a folder. A module that cannot be imported, or that lacks either function, MUST be refused, naming it. `generate` and `install` MUST NOT load it.

#### Scenario: A rules module refuses a specification

- **WHEN** the rules module gives the problem `operation place_order: states no owner` for a valid specification
- **THEN** the check fails, reporting that sentence under the specification's name

#### Scenario: Another repository installs its rules beside the tool

- **WHEN** a repository installs the tool's wheel and its own rules package in one environment, neither from a folder named `.dist`, and runs `check` and `compare` there
- **THEN** both report what that rules module gives

#### Scenario: The rules module is not installed

- **WHEN** the settings name the rules module `shop_rules` and the environment `check` runs in does not have it
- **THEN** the check fails, naming `shop_rules`

#### Scenario: No rules module is named

- **WHEN** the settings state no rules module
- **THEN** `check` and `compare` apply the tool's own rules alone

#### Scenario: Code is generated where the module is not installed

- **WHEN** `generate` runs where the rules module cannot be imported
- **THEN** it makes every folder current

### Requirement: Generated folders are made current by digest

`openapi-build generate` MUST compare each folder with the stamp it holds: the digest of its inputs, which are the specification, the class mapping, the pinned generator and its settings, and the tool's own files that generate, and the digest of the folder's files. It MUST leave a folder that matches as it is, and otherwise replace the whole folder, from the user's cache where that holds the same inputs, or by generating it. With every folder current it MUST start no generator and need no network. `--within` limits it to the folders beneath one path.

#### Scenario: Nothing changed

- **WHEN** `generate` runs with every input and every file unchanged, on a machine with no network
- **THEN** it succeeds, no generator starts, and no file is written

#### Scenario: A generated file was edited by hand

- **WHEN** a file in a generated folder differs from its stamp
- **THEN** the folder is replaced whole

#### Scenario: Generation fails

- **WHEN** the generator fails on a changed specification
- **THEN** `generate` exits non-zero with the generator's message, and the folder is not left partly written

### Requirement: A generated class keeps its schema's closed and null rules

A generated Python class MUST refuse a field its schema does not name where the schema states `additionalProperties: false` or `unevaluatedProperties: false`, and MUST keep the field and write it back where the schema is open. For a member that may be left out and may not be null, it MUST refuse null, MUST read an omitted member that has no default as pydantic's `MISSING`, and MUST NOT write the omitted member back.

#### Scenario: A closed schema is given an unknown field

- **WHEN** a body holding the field `colour` is read by the class of a closed schema that names no `colour`
- **THEN** the class refuses it, naming the field

#### Scenario: An open schema is given an unknown field

- **WHEN** the same body is read by the class of an open schema
- **THEN** the class admits it, and writes `colour` back with the value it had

#### Scenario: A member is left out

- **WHEN** the body `{}` is read by the class of a schema whose `status` may be left out and may not be null
- **THEN** `status` reads as `MISSING`, and the class writes `{}`

#### Scenario: A member that may not be null is null

- **WHEN** the body `{"status": null}` is read by the same class
- **THEN** the class refuses it, naming `status`

### Requirement: An incompatible difference without its version is refused

`openapi-build compare` MUST compare each service's specification with the same file where the checkout left the landing branch, and at the newest release tag that holds it. It MUST look for the branch locally and on every remote the checkout has, and use the newest common commit. It MUST refuse an incompatible difference whose `info.version` does not take a major version, or a minor one before 1.0.0, naming the operation and the difference. Where neither the branch nor a release holds the specification, or one holds a file that is no valid specification, it MUST say so, compare nothing with it, and not fail. A branch it cannot find MUST be refused.

#### Scenario: A required answer field is removed under a patch version

- **WHEN** a specification at `0.3.0` on the landing branch loses a required answer field and is versioned `0.3.1`
- **THEN** the comparison fails, naming the operation, the field, and `0.4.0` as the version it takes

#### Scenario: The landing branch is on another remote

- **WHEN** the checkout has no local landing branch and no remote named `origin`, and its remote `upstream` has the branch
- **THEN** the comparison reads the specification where the checkout left `upstream`'s branch

#### Scenario: No release holds the specification

- **WHEN** no tag matching the settings' pattern holds the specification
- **THEN** it is compared with the landing branch alone, and the command says so

### Requirement: A specification's TypeScript client compiles

`openapi-build compile-typescript` MUST generate a TypeScript client from each service's specification and compile it under strict type checking, and MUST refuse a specification whose client does not compile, naming it and giving the compiler's messages. It MUST leave nothing in the tree.

#### Scenario: A specification's client does not compile

- **WHEN** a specification uses a form whose TypeScript client the compiler refuses
- **THEN** the command fails, naming the specification

### Requirement: The programs the tool runs are pinned with it

The tool MUST ship the version and the SHA-256 of each program it downloads, and the lock of the Python class generator, and MUST run no other version of them. It MUST verify each download before using it, and refuse bytes that do not match. It MUST take a new version of its own when a pin, or a setting it gives a program, changes.

#### Scenario: A download does not match its pin

- **WHEN** the archive fetched for the client generator has another SHA-256 than its pin
- **THEN** the command refuses it, naming the archive, and installs and runs nothing of it

#### Scenario: The machine's platform has no pin

- **WHEN** the tool runs on a platform a program's pins do not name
- **THEN** it refuses, naming the platform and those it pins

### Requirement: The tool's commands report in one form

Each command MUST print one line beginning `OK:` on standard output and exit 0 when it succeeds. It MUST write each refusal and each note to standard error, and exit non-zero when it refuses anything. No command may need a credential.

#### Scenario: Two specifications are refused

- **WHEN** `check` refuses two of three specifications
- **THEN** each refusal is on standard error naming its specification, standard output holds no `OK:` line, and the exit status is not 0
