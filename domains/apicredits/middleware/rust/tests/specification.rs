//! The client's requests, and the answers it reads, held to the credits
//! service's specification: each call of `../conformance/calls.json`, and the
//! scripted answers of `session.json`. Beside them, a copy of the
//! specification with one thing changed must be told apart from it.
//!
//! Drives the real `TokensClient` over real HTTP, mirroring the Python
//! `test_specification.py`.

use std::sync::{Arc, Mutex};

use arkhai_apicredits_middleware::client::{ConsumeItem, ConsumeResult, TokensApi, TokensClient};
use axum::body::Bytes;
use axum::extract::State;
use axum::http::{Method, StatusCode, Uri};
use axum::{Json, Router};
use serde_json::{json, Value};

const SPECIFICATION: &str = include_str!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../service/src/apicredits_service/openapi.json"
));
const CALLS: &str = include_str!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../conformance/calls.json"
));
const SESSION: &str = include_str!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../conformance/session.json"
));

fn read(text: &str) -> Value {
    serde_json::from_str(text).expect("a JSON document")
}

/// The operation of `document` a POST to `path` reaches: of the templates that
/// match it, the one with the most literal segments.
fn operation_at<'a>(document: &'a Value, path: &str) -> Result<&'a Value, String> {
    let sent: Vec<&str> = path.split('/').collect();
    let is_parameter = |part: &str| part.starts_with('{');
    document["paths"]
        .as_object()
        .expect("paths")
        .iter()
        .filter(|(template, stated)| {
            let parts: Vec<&str> = template.split('/').collect();
            stated.get("post").is_some()
                && parts.len() == sent.len()
                && parts
                    .iter()
                    .zip(&sent)
                    .all(|(part, given)| is_parameter(part) || part == given)
        })
        .max_by_key(|(template, _)| {
            template
                .split('/')
                .filter(|part| !is_parameter(part))
                .count()
        })
        .map(|(_, stated)| &stated["post"])
        .ok_or_else(|| format!("no operation is served at POST {path}"))
}

/// Hold `value` to `schema`, reading the keywords the middleware's operations use;
/// any other is an error, so none goes unheld.
fn hold(document: &Value, schema: &Value, value: &Value, at: &str) -> Result<(), String> {
    for (keyword, stated) in schema.as_object().expect("a schema") {
        let satisfied = match keyword.as_str() {
            "description" | "default" | "examples" => true,
            "$ref" => {
                let reference = stated.as_str().unwrap().trim_start_matches('#');
                hold(
                    document,
                    document.pointer(reference).expect("a component"),
                    value,
                    at,
                )?;
                true
            }
            "type" => match stated.as_array() {
                Some(kinds) => kinds.iter().any(|kind| is_of(kind, value)),
                None => is_of(stated, value),
            },
            "const" => stated == value,
            "enum" => stated.as_array().unwrap().contains(value),
            "minLength" => value
                .as_str()
                .is_none_or(|text| text.chars().count() as u64 >= stated.as_u64().unwrap()),
            "maxLength" => value
                .as_str()
                .is_none_or(|text| text.chars().count() as u64 <= stated.as_u64().unwrap()),
            "minimum" => value
                .as_f64()
                .is_none_or(|number| number >= stated.as_f64().unwrap()),
            "minItems" => value
                .as_array()
                .is_none_or(|items| items.len() as u64 >= stated.as_u64().unwrap()),
            "required" => value.as_object().is_none_or(|members| {
                stated
                    .as_array()
                    .unwrap()
                    .iter()
                    .all(|name| members.contains_key(name.as_str().unwrap()))
            }),
            "properties" => {
                for (name, member) in stated.as_object().unwrap() {
                    if let Some(given) = value.get(name) {
                        hold(document, member, given, &format!("{at}.{name}"))?;
                    }
                }
                true
            }
            "items" => {
                for (index, item) in value.as_array().into_iter().flatten().enumerate() {
                    hold(document, stated, item, &format!("{at}.{index}"))?;
                }
                true
            }
            "anyOf" => stated
                .as_array()
                .unwrap()
                .iter()
                .any(|each| hold(document, each, value, at).is_ok()),
            unread => {
                return Err(format!(
                    "{at}: this check does not read the keyword {unread}"
                ))
            }
        };
        if !satisfied {
            return Err(format!("{at}: {value} is not of {keyword} {stated}"));
        }
    }
    Ok(())
}

fn is_of(kind: &Value, value: &Value) -> bool {
    match kind.as_str().unwrap() {
        "object" => value.is_object(),
        "array" => value.is_array(),
        "string" => value.is_string(),
        "boolean" => value.is_boolean(),
        "integer" => value.is_i64() || value.is_u64(),
        "number" => value.is_number(),
        "null" => value.is_null(),
        other => panic!("{other} is not a JSON type"),
    }
}

fn hold_answer(
    document: &Value,
    operation: &Value,
    status: u64,
    body: &Value,
) -> Result<(), String> {
    let stated = &operation["responses"][status.to_string()];
    let stated = match stated["$ref"].as_str() {
        Some(reference) => document
            .pointer(reference.trim_start_matches('#'))
            .expect("a component"),
        None => stated,
    };
    if stated.is_null() {
        return Err(format!("{} declares no {status}", operation["operationId"]));
    }
    let schema = &stated["content"]["application/json"]["schema"];
    hold(
        document,
        schema,
        body,
        &format!("{} answers {status}", operation["operationId"]),
    )
}

/// The credits service giving `call` its answer, holding both to `document`.
struct Service {
    document: Value,
    call: Value,
    held: Mutex<Option<Result<(), String>>>,
}

impl Service {
    fn hold(&self, method: &Method, path: &str, body: &[u8]) -> Result<(), String> {
        if method != Method::POST {
            return Err(format!("sent as {method}"));
        }
        let operation = operation_at(&self.document, path)?;
        if operation["operationId"] != self.call["operation"] {
            return Err(format!("reached {}", operation["operationId"]));
        }
        let sent = serde_json::from_slice(body).map_err(|error| error.to_string())?;
        let schema = &operation["requestBody"]["content"]["application/json"]["schema"];
        hold(&self.document, schema, &sent, "the request")?;
        let answer = &self.call["answer"];
        hold_answer(
            &self.document,
            operation,
            answer["status"].as_u64().unwrap(),
            &answer["body"],
        )
    }
}

async fn answer(
    State(service): State<Arc<Service>>,
    method: Method,
    uri: Uri,
    body: Bytes,
) -> (StatusCode, Json<Value>) {
    *service.held.lock().unwrap() = Some(service.hold(&method, uri.path(), &body));
    let answer = &service.call["answer"];
    let status = StatusCode::from_u16(answer["status"].as_u64().unwrap() as u16).unwrap();
    (status, Json(answer["body"].clone()))
}

fn consumed(result: &ConsumeResult) -> Value {
    json!({
        "ok": result.ok,
        "balance": result.balance,
        "consumed": result.consumed,
        "duplicate": result.duplicate,
        "reason": result.reason,
    })
}

/// What the client makes of `call`, or how its request or answer differs from
/// `document`.
async fn make(call: &Value, document: &Value) -> Result<Value, String> {
    let service = Arc::new(Service {
        document: document.clone(),
        call: call.clone(),
        held: Mutex::new(None),
    });
    let app = Router::new().fallback(answer).with_state(service.clone());
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    let serving = tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });

    let client = TokensClient::new(&url, "admin-key-fixture", 10.0);
    let given = &call["arguments"];
    let text = |value: &Value| value.as_str().expect("text").to_string();
    let result = match call["operation"].as_str().unwrap() {
        "verify" => {
            let result = client
                .verify(&text(&given["key_id"]), &text(&given["secret"]))
                .await;
            json!({ "valid": result.valid, "status": result.status, "balance": result.balance })
        }
        "consume" => {
            let amount = given["amount"].as_i64().unwrap();
            let idempotency_key = text(&given["idempotency_key"]);
            consumed(
                &client
                    .consume(&text(&given["key_id"]), amount, Some(&idempotency_key))
                    .await,
            )
        }
        _ => {
            let items: Vec<ConsumeItem> = given["items"]
                .as_array()
                .unwrap()
                .iter()
                .map(|item| ConsumeItem {
                    key_id: text(&item["key_id"]),
                    amount: item["amount"].as_i64().unwrap(),
                    idempotency_key: text(&item["idempotency_key"]),
                })
                .collect();
            client
                .consume_batch(&items)
                .await
                .iter()
                .map(consumed)
                .collect()
        }
    };
    serving.abort();
    let held = service.held.lock().unwrap().take();
    held.expect("the client reached the service")
        .map(|()| result)
}

#[tokio::test]
async fn each_call_and_its_answer_are_the_specifications() {
    let specification = read(SPECIFICATION);
    for call in read(CALLS)["calls"].as_array().unwrap() {
        assert_eq!(
            make(call, &specification).await,
            Ok(call["result"].clone()),
            "{}",
            call["name"]
        );
    }
}

#[test]
fn the_answers_the_session_scripts_are_the_specifications() {
    let specification = read(SPECIFICATION);
    let session = read(SESSION);
    let scripted = |operation: &str| -> Vec<Value> {
        let answers = session["service"][operation].as_object().unwrap().values();
        answers
            .flat_map(|each| each.as_array().unwrap().clone())
            .collect()
    };
    let verify = operation_at(&specification, "/api/v1/keys/key-1/verify").unwrap();
    for body in scripted("verify") {
        assert_eq!(hold_answer(&specification, verify, 200, &body), Ok(()));
    }
    let consume = operation_at(&specification, "/api/v1/keys/key-1/consume").unwrap();
    for each in scripted("consume") {
        let status = each["status"].as_u64().unwrap();
        assert_eq!(
            hold_answer(&specification, consume, status, &each["body"]),
            Ok(())
        );
    }
}

/// `SPECIFICATION`, asking for `member` in each schema of `names`.
fn requiring(names: [&str; 3], member: &str) -> Value {
    let mut changed = read(SPECIFICATION);
    for name in names {
        let required = &mut changed["components"]["schemas"][name]["required"];
        required.as_array_mut().unwrap().push(json!(member));
    }
    changed
}

#[tokio::test]
async fn a_changed_specification_is_told_apart() {
    let mut another_path = read(SPECIFICATION);
    another_path["paths"] = another_path["paths"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(path, stated)| (path.replace("/keys", "/api-keys"), stated.clone()))
        .collect();
    let another_body = requiring(
        ["VerifyRequest", "ConsumeRequest", "ConsumeBatchItem"],
        "purpose",
    );
    let another_answer = requiring(
        ["KeyVerification", "Consumption", "ConsumeOutcome"],
        "remaining",
    );

    let calls = read(CALLS)["calls"].as_array().unwrap().clone();
    for (what, changed, expected) in [
        ("path", another_path, "no operation is served at"),
        ("body", another_body, "purpose"),
        ("answer", another_answer, "remaining"),
    ] {
        for operation in ["verify", "consume", "consume_batch"] {
            let call = calls
                .iter()
                .find(|call| call["operation"] == operation)
                .unwrap();
            let told = make(call, &changed)
                .await
                .expect_err("a changed specification is told apart");
            assert!(
                told.contains(expected),
                "another {what} of {operation}: {told}"
            );
        }
    }
}
