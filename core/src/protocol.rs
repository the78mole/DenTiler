//! Anfragen und Antworten zwischen Plugin und Kern.
//!
//! Das Plugin schreibt genau eine Anfrage als JSON auf die Standardeingabe:
//!
//! ```json
//! {"schema": 1, "command": "ping"}
//! ```
//!
//! Der Kern antwortet mit einer Zeile JSON auf der Standardausgabe, entweder
//! `{"ok": true, "result": {...}}` oder
//! `{"ok": false, "error": {"code": "...", "message": "..."}}`.
//!
//! @relation(ARCH-007, scope=file)

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

/// Version des Protokolls, muss zu `SCHEMA` in `plugin/dentiler/core.py` passen.
pub const SCHEMA: u32 = 1;

/// Stand des Ablaufs, den `--version` nennt. Das Plugin lehnt einen Kern ab,
/// der älter ist, als es braucht (ARCH-009).
pub const PROTOCOL: u32 = 1;

/// Eine Anfrage des Plugins.
#[derive(Debug, Deserialize)]
pub struct Request {
    pub schema: u32,
    pub command: String,
}

/// Fehler einer Anfrage.
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Error {
    pub code: String,
    pub message: String,
}

/// Antwort des Kerns.
#[derive(Debug, Serialize)]
pub struct Response {
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<Error>,
}

impl Response {
    fn success(result: Value) -> Self {
        Self {
            ok: true,
            result: Some(result),
            error: None,
        }
    }

    fn failure(code: &str, message: impl Into<String>) -> Self {
        Self {
            ok: false,
            result: None,
            error: Some(Error {
                code: code.to_string(),
                message: message.into(),
            }),
        }
    }
}

/// Beantwortet eine Anfrage, die schon als JSON gelesen ist.
pub fn respond(request: Value) -> Response {
    let request: Request = match serde_json::from_value(request) {
        Ok(request) => request,
        Err(error) => return invalid_request(&error),
    };
    if request.schema != SCHEMA {
        return Response::failure(
            "unsupported_schema",
            format!(
                "Schema {} wird nicht unterstützt, erwartet {SCHEMA}",
                request.schema
            ),
        );
    }
    match request.command.as_str() {
        "ping" => Response::success(json!({ "version": crate::VERSION, "protocol": PROTOCOL })),
        other => Response::failure("unknown_command", format!("Unbekanntes Kommando: {other}")),
    }
}

/// Beantwortet eine Anfrage als Text.
pub fn handle(input: &str) -> Response {
    if input.trim().is_empty() {
        return Response::failure("empty_request", "Keine Anfrage erhalten");
    }
    match serde_json::from_str::<Value>(input) {
        Ok(value) => respond(value),
        Err(error) => invalid_request(&error),
    }
}

/// Antwort auf eine Anfrage, die kein gültiges JSON ist.
pub fn invalid_request(error: &serde_json::Error) -> Response {
    Response::failure("invalid_request", format!("Anfrage nicht lesbar: {error}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ping_nennt_version_und_protokoll() {
        let response = handle(r#"{"schema": 1, "command": "ping"}"#);
        assert!(response.ok);
        let result = response.result.unwrap();
        assert_eq!(result["version"], crate::VERSION);
        assert_eq!(result["protocol"], PROTOCOL);
    }

    #[test]
    fn unbekanntes_kommando_wird_abgelehnt() {
        let response = handle(r#"{"schema": 1, "command": "fliegen"}"#);
        assert!(!response.ok);
        assert_eq!(response.error.unwrap().code, "unknown_command");
    }

    #[test]
    fn falsches_schema_wird_abgelehnt() {
        let response = handle(r#"{"schema": 99, "command": "ping"}"#);
        assert_eq!(response.error.unwrap().code, "unsupported_schema");
    }

    #[test]
    fn leere_und_kaputte_anfragen() {
        assert_eq!(handle("").error.unwrap().code, "empty_request");
        assert_eq!(handle("{").error.unwrap().code, "invalid_request");
        assert_eq!(
            handle(r#"{"command": "ping"}"#).error.unwrap().code,
            "invalid_request"
        );
    }
}
