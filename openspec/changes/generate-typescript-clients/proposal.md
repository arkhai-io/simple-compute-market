# Ship TypeScript clients generated from the services' specifications

## Why

A TypeScript program cannot call this market today without writing its own client: its
routes, its signing and its checks of an answer. `establish-shared-sdk-contract` gives each
service a specification and compiles a TypeScript client from each one in CI, so the routes
and types come free. What is missing is what makes such a client usable: signing requests,
verifying answers, proof against running services, and a package to install.

## What Changes

- **A TypeScript signing transport**, given to a generated client as its `fetch`. It signs
  the operation and resource the specification declares, verifies the answer before the
  client reads it, repeats a request's identity on an exact retry, and raises one refusal
  error, as the Python transport in `kit/signed-http` does.
- **It is held to the same signed examples** as the Python one, and the same examples of
  deriving a signed resource, so the two cannot disagree about a byte.
- **Tests against running services**: a TypeScript client reads the registry, and opens and
  settles a deal at a storefront.
- **Packages**, one for each client worth shipping and one for the transport, built from the
  same wheels' specifications. The build tool `establish-shared-sdk-contract` makes writes the
  clients, as a new output table in its settings; today it generates a TypeScript client only
  to compile it.

Four things found while the generator was tried are this change's to solve:

- The generated client parses JSON with the language's own numbers, so an integer above
  2^53 loses digits. A `fetch` that parses losslessly worked for answers; requests were not
  tried.
- Fields a specification does not name are dropped from an answer.
- An error the transport raises reaches the caller wrapped in the generator's `FetchError`.
- `encodeURIComponent` leaves `!`, `*`, `'`, `(` and `)` unencoded, which a signed resource
  must encode.

Its design settles:

- which services' clients ship, and whether in one package or several;
- where a private key comes from in a browser and in Node, and which signature schemes are
  supported first;
- how large integers are typed;
- what a TypeScript client owes of what `service-api-contracts` asks of the Python clients:
  the signing transport's behaviour and the form of a refusal;
- the package names, the npm organisation, and who publishes;
- whether a client runs in the browser at all, given what the services' CORS answers allow.

## Capabilities

### Modified Capabilities

Expected: `service-api-contracts`, for what a client in a second language owes.
`.openspec.yaml` sets `skip_specs` until its design adds deltas.

### New Capabilities

None expected.

## Non-Goals

- Changing a specification for TypeScript's sake beyond what its compile check already asks.
- The API-credit middleware's TypeScript and Rust signing:
  `sign-multi-language-credits-middleware`, whose TypeScript half reuses this transport.
- Clients in other languages.

## Dependencies and Related Changes

- **Waits for `establish-shared-sdk-contract`**, which builds the specifications, the
  generator's setup and the shared signed examples.
- **`sign-multi-language-credits-middleware` waits for this change's transport.**
- `configure-pypi-trusted-publishing` settles how this repository publishes Python packages;
  publishing to npm raises the same questions of ownership and credentials.

## Impact

A new TypeScript package tree, its CI job and its release entry. No service, Python package,
wire form or stored state changes.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

To be determined at design completion.
