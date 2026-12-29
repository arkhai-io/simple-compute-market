/**
 * The client's requests, and the answers it reads, held to the credits
 * service's specification: each call of `../conformance/calls.json`, and the
 * scripted answers of `session.json`. Beside them, a copy of the
 * specification with one thing changed must be told apart from it.
 *
 * Mirrors the Python `test_specification.py`.
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { Ajv2020 } from "ajv/dist/2020.js";

import { type ConsumeItem, TokensClient } from "../src/client.ts";
import { loadSession } from "./conformanceRunner.ts";

/** A JSON document, read as its reader expects it. */
type Json = any;

const read = (path: string): Json =>
  JSON.parse(readFileSync(new URL(path, import.meta.url), "utf-8"));
const SPECIFICATION = read(
  "../../../service/src/apicredits_service/openapi.json",
);
const CALLS: Json[] = read("../../conformance/calls.json").calls;

/** The one operation of `document` a request to `path` reaches, by its name. */
function operationAt(document: Json, method: string, path: string): Json {
  const literals = (template: string): number =>
    template.split("/").filter((part) => !part.startsWith("{")).length;
  const matching = Object.keys(document.paths)
    .filter((template) => {
      const pattern = template.replace(/\{[^}]+\}/g, "[^/]+");
      return document.paths[template][method] && new RegExp(`^${pattern}$`).test(path);
    })
    .sort((a, b) => literals(b) - literals(a));
  assert.ok(matching[0], `no operation is served at ${method} ${path}`);
  return document.paths[matching[0]][method];
}

function hold(document: Json, schema: Json, value: unknown, what: string): void {
  const validate = new Ajv2020({ strict: false, validateFormats: false }).compile({
    allOf: [schema],
    components: document.components,
  });
  assert.ok(validate(value), `${what}: ${JSON.stringify(validate.errors)}`);
}

function holdAnswer(document: Json, operation: Json, status: number, body: unknown): void {
  let stated = operation.responses[status];
  assert.ok(stated, `${operation.operationId} declares no ${status}`);
  if (stated.$ref) {
    stated = document.components.responses[stated.$ref.split("/").pop()];
  }
  const schema = stated.content["application/json"].schema;
  hold(document, schema, body, `${operation.operationId} answers ${status}`);
}

/** What the client makes of `call`, its request and answer held to `document`. */
async function make(call: Json, document: Json): Promise<unknown> {
  let disagreement: unknown;
  const service: typeof fetch = async (input, init) => {
    try {
      const { pathname } = new URL(String(input));
      const operation = operationAt(document, String(init?.method).toLowerCase(), pathname);
      assert.equal(operation.operationId, call.operation);
      const schema = operation.requestBody.content["application/json"].schema;
      const sent = JSON.parse(String(init?.body));
      hold(document, schema, sent, `${operation.operationId} is sent`);
      holdAnswer(document, operation, call.answer.status, call.answer.body);
    } catch (error) {
      disagreement = error;
    }
    return Response.json(call.answer.body, { status: call.answer.status });
  };
  const client = new TokensClient({
    serviceUrl: "http://credits-service",
    adminKey: "admin-key-fixture",
    fetchFn: service,
  });
  const given = call.arguments;
  const result =
    call.operation === "verify"
      ? await client.verify(given.key_id, given.secret)
      : call.operation === "consume"
        ? await client.consume(given.key_id, given.amount, given.idempotency_key)
        : await client.consumeBatch(given.items as ConsumeItem[]);
  if (disagreement) throw disagreement;
  return result;
}

for (const call of CALLS) {
  test(`the specification's: ${call.name}`, async () => {
    assert.deepEqual(await make(call, SPECIFICATION), call.result);
  });
}

test("the answers the session scripts are the specification's", () => {
  const { verify, consume } = loadSession().service as Json;
  const at = (operation: string): Json =>
    operationAt(SPECIFICATION, "post", `/api/v1/keys/key-1/${operation}`);
  for (const body of (Object.values(verify) as Json[]).flat()) {
    holdAnswer(SPECIFICATION, at("verify"), 200, body);
  }
  for (const { status, body } of (Object.values(consume) as Json[]).flat()) {
    holdAnswer(SPECIFICATION, at("consume"), status, body);
  }
});

const CHANGES: Record<string, (document: Json) => void> = {
  path: (document) => {
    document.paths = Object.fromEntries(
      Object.entries(document.paths).map(([path, stated]) => [path.replace("/keys", "/api-keys"), stated]),
    );
  },
  body: (document) => {
    for (const name of ["VerifyRequest", "ConsumeRequest", "ConsumeBatchItem"]) {
      document.components.schemas[name].required.push("purpose");
    }
  },
  answer: (document) => {
    for (const name of ["KeyVerification", "Consumption", "ConsumeOutcome"]) {
      document.components.schemas[name].required.push("remaining");
    }
  },
};

for (const [what, change] of Object.entries(CHANGES)) {
  test(`a specification with another ${what} is told apart`, async () => {
    const changed = structuredClone(SPECIFICATION);
    change(changed);
    for (const operation of ["verify", "consume", "consume_batch"]) {
      const call = CALLS.find((each) => each.operation === operation);
      await assert.rejects(make(call, changed), assert.AssertionError, operation);
    }
  });
}
