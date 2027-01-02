---
tags: [engineering, testing]
---

# Application integration tests

Rules for application integration tests, which drive a service's real application
in process ([Test levels](test-levels.md), "Integration tests").

## No raw calls: the typed client is the contract

Integration tests call a service through the client generated from its API specification
([Implementation, "A service's specification is its API contract"](implementation.md#a-services-specification-is-its-api-contract)),
directly against the in-process application, not raw HTTP. Route strings, request body
shapes, and response parsing are the client's; happy-path tests do not construct requests
by hand. A field renamed in the specification changes the client, and the test that used
it fails at once — a test that builds its own request will not catch that, which is
exactly the kind of interservice mismatch that unit tests against a doubled boundary
cannot catch either. This is the most important rule for the level where real bugs are
most often found in review: an integration test that bypasses the client to make
assertions easier has quietly stopped testing what callers send at all.

A service without a generated client has one canonical typed client, and its tests call
the service through that in the same way.

Two narrow exceptions are permitted:

1. **Rejection-path tests** — testing the server's validation of inputs the typed
   client deliberately refuses to construct, such as asserting a 422 on a malformed
   body the client's own request model would reject before it reached the HTTP
   layer. These prove the server's validation boundary, not the client's; they
   assert on the status code and, where the contract defines one, the error code
   the refusal carries, and on no other field of the body, and are commented as
   rejection-path tests.
2. **Service-internal state setup** — inserting database rows directly to establish
   a precondition no API can express. This is not an HTTP call at all but ordinary
   test setup, preferred only when the state genuinely is not reachable through an
   API; where it is, the test creates it through the API, so the tests stay honest
   about what the API contract supports.

Any other raw HTTP call in an integration test is a gap: either add a method to the
canonical client, or restructure the test. A comment such as "not yet a client
method" marks deferred debt, not a permanent exemption.

## Every answer is held to the specification

Calling through the client shows that the service admits what callers send. It does not
show that the service answers what its specification says: a client may read an answer
missing a required field as one whose field is null. So each answer a test receives is
held to the specification whole: its status is one the operation declares, each required
header is present, and its body satisfies the schema.

One check does this for every test. It sits in the test's connection to the application,
beneath the client and beneath a raw request alike, so a test cannot omit it, and it fails
the test naming the operation and the field. A rejection-path test, whose answer may be one
the framework gives and the operation does not declare, states the status and error code it
expects in place of the check.

An orders service, for example, answers a page of ten orders without the total its
specification requires. The client gives the test ten orders and no total; the check fails.

## Sync and async client parity

When a client package offers both asynchronous and synchronous variants, their public
method names and signatures are compared, and a method is added to both at once. Who
compares them follows from who writes them:

- **A generator** writes every pair alike, so its own tests, or those of the tool that
  drives it, compare the whole signature of every form once, over a sample service. No
  service repeats it.
- **A pair written by hand** is compared by a small contract test in the owning service's
  unit suite, because the service owns the contract-validation boundary.

Neither substitutes for integration tests that exercise the methods through the real
routes.
