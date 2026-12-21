//! Requests and responses between plugin and core.
//!
//! The plugin writes exactly one request as JSON to standard input:
//!
//! ```json
//! {"schema": 2, "command": "ping"}
//! {"schema": 2, "command": "place", "board": {...}, "settings": {...}}
//! ```
//!
//! ``place`` takes the board as described in [`crate::input`] and answers
//! with a [`crate::placer::PlaceResult`].
//!
//! While it works, ``place`` may write progress lines first (PLA-044):
//! `{"event": "progress", "phase": "start" | "optimise", "done": n,
//! "total": m, "seconds": s}`. The plugin skips lines with ``event``.
//!
//! The core answers with one line of JSON on standard output, either
//! `{"ok": true, "result": {...}}` or
//! `{"ok": false, "error": {"code": "...", "message": "..."}}`.
//!
//! @relation(ARCH-007, scope=file)

use crate::input::PlaceInput;
use crate::placer::{self, Progress};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

/// Protocol version, must match `SCHEMA` in `plugin/dentiler/core.py`.
pub const SCHEMA: u32 = 2;

/// Protocol level reported by `--version`. The plugin rejects a core that is
/// older than it needs (ARCH-009).
///
/// - 1: ``ping``
/// - 2: ``place``
/// - 3: ``place`` flips footprints (``flip``, ``preferred_side``, ``DT_Side``)
/// - 4: ``place`` reports its progress as event lines before the response
/// - 5: ``place`` reads the board in the format of digger-board (schema 2)
pub const PROTOCOL: u32 = 5;

/// A request from the plugin.
#[derive(Debug, Deserialize)]
pub struct Request {
    pub schema: u32,
    pub command: String,
}

/// Error of a request.
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Error {
    pub code: String,
    pub message: String,
}

/// Response of the core.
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

/// Answers a request that has already been parsed as JSON.
pub fn respond(value: Value) -> Response {
    respond_with_progress(value, &mut |_| {})
}

/// Answers a request and passes the progress of a placement to ``progress``.
pub fn respond_with_progress(value: Value, progress: &mut dyn FnMut(Progress)) -> Response {
    let request: Request = match Request::deserialize(&value) {
        Ok(request) => request,
        Err(error) => return invalid_request(&error),
    };
    if request.schema != SCHEMA {
        return Response::failure(
            "unsupported_schema",
            format!(
                "Schema {} is not supported, expected {SCHEMA}",
                request.schema
            ),
        );
    }
    match request.command.as_str() {
        "ping" => Response::success(json!({ "version": crate::VERSION, "protocol": PROTOCOL })),
        "place" => place(value, progress),
        other => Response::failure("unknown_command", format!("Unknown command: {other}")),
    }
}

/// Command ``place``: places the footprints of a board.
///
/// @relation(PLA-001, PLA-042, PLA-043, scope=function)
fn place(value: Value, progress: &mut dyn FnMut(Progress)) -> Response {
    let input: PlaceInput = match serde_json::from_value(value) {
        Ok(input) => input,
        Err(error) => return invalid_request(&error),
    };
    let request = match input.into_request() {
        Ok(request) => request,
        Err(error) => return Response::failure("invalid_board", error.message),
    };
    match placer::place_with_progress(&request, progress) {
        Ok(result) => Response::success(
            serde_json::to_value(result).expect("the result can be represented as JSON"),
        ),
        Err(error) => Response::failure(error.code, error.message),
    }
}

/// Answers a request given as text.
pub fn handle(input: &str) -> Response {
    handle_with_progress(input, &mut |_| {})
}

/// Answers a request given as text and passes the progress to ``progress``.
pub fn handle_with_progress(input: &str, progress: &mut dyn FnMut(Progress)) -> Response {
    if input.trim().is_empty() {
        return Response::failure("empty_request", "No request received");
    }
    match serde_json::from_str::<Value>(input) {
        Ok(value) => respond_with_progress(value, progress),
        Err(error) => invalid_request(&error),
    }
}

/// One progress line as the plugin reads it.
pub fn progress_line(progress: &Progress) -> String {
    let mut value = serde_json::to_value(progress).expect("progress can be represented as JSON");
    value["event"] = Value::from("progress");
    serde_json::to_string(&value).expect("progress can be represented as JSON")
}

/// Response to a request that is not valid JSON.
pub fn invalid_request(error: &serde_json::Error) -> Response {
    Response::failure("invalid_request", format!("Cannot read request: {error}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ping_reports_version_and_protocol() {
        let response = handle(r#"{"schema": 2, "command": "ping"}"#);
        assert!(response.ok);
        let result = response.result.unwrap();
        assert_eq!(result["version"], crate::VERSION);
        assert_eq!(result["protocol"], PROTOCOL);
    }

    #[test]
    fn unknown_command_is_rejected() {
        let response = handle(r#"{"schema": 2, "command": "fly"}"#);
        assert!(!response.ok);
        assert_eq!(response.error.unwrap().code, "unknown_command");
    }

    #[test]
    fn place_answers_with_placements() {
        let response = handle(
            r#"{"schema": 2, "command": "place",
                "board": {"layers": [{"name": "F.Cu"}, {"name": "B.Cu"}],
                          "outline": [{"points": [[0, 0], [20000000, 0], [20000000, 20000000],
                                                  [0, 20000000], [0, 0]], "width": 0}],
                          "footprints": [{"id": "a", "reference": "R1", "position": [30000000, 30000000],
                                          "side": "top", "courtyard": [[29000000, 29000000], [31000000, 31000000]]}]},
                "settings": {"scope": "unplaced", "seed": 3}}"#,
        );
        assert!(response.ok, "{:?}", response.error);
        let result = response.result.unwrap();
        assert_eq!(result["placements"][0]["id"], "a");
        assert_eq!(result["unplaced"].as_array().unwrap().len(), 0);
    }

    #[test]
    fn place_without_outline_fails() {
        let response =
            handle(r#"{"schema": 2, "command": "place", "board": {"layers": [{"name": "F.Cu"}]}}"#);
        assert_eq!(response.error.unwrap().code, "no_board_outline");
        let response = handle(r#"{"schema": 2, "command": "place"}"#);
        assert_eq!(response.error.unwrap().code, "invalid_request");
    }

    #[test]
    fn place_with_unknown_pad_fails() {
        let response = handle(
            r#"{"schema": 2, "command": "place",
                "board": {"layers": [{"name": "F.Cu"}],
                          "footprints": [{"id": "a", "position": [0, 0], "side": "top",
                                          "courtyard": [[0, 0], [1, 1]], "pads": ["x"]}]}}"#,
        );
        assert_eq!(response.error.unwrap().code, "invalid_board");
    }

    #[test]
    fn place_reports_progress() {
        let mut events = Vec::new();
        let mut pads = Vec::new();
        let footprints: Vec<String> = (0..5)
            .map(|k| {
                let x = (30 + 3 * k) * 1_000_000;
                pads.push(format!(
                    r#"{{"id": "p{k}", "net": "A", "position": [{x}, 50000000]}}"#
                ));
                format!(
                    r#"{{"id": "r{k}", "position": [{x}, 50000000], "side": "top",
                        "courtyard": [[{x0}, 49000000], [{x1}, 51000000]], "pads": ["p{k}"]}}"#,
                    x0 = x - 1_000_000,
                    x1 = x + 1_000_000
                )
            })
            .collect();
        let request = format!(
            r#"{{"schema": 2, "command": "place",
                "board": {{"layers": [{{"name": "F.Cu"}}],
                           "outline": [{{"points": [[0, 0], [20000000, 0], [20000000, 20000000],
                                                    [0, 20000000], [0, 0]], "width": 0}}],
                           "pads": [{}],
                           "footprints": [{}]}},
                "settings": {{"iterations": 3000}}}}"#,
            pads.join(","),
            footprints.join(",")
        );
        let response = handle_with_progress(&request, &mut |p| events.push(p));
        assert!(response.ok, "{:?}", response.error);
        assert!(events.iter().any(|p| p.phase == "start" && p.total == 5));
        assert!(events
            .iter()
            .any(|p| p.phase == "optimise" && p.total == 3000));
        let line: Value = serde_json::from_str(&progress_line(&events[0])).unwrap();
        assert_eq!(line["event"], "progress");
        assert_eq!(line["phase"], "start");
    }

    #[test]
    fn wrong_schema_is_rejected() {
        let response = handle(r#"{"schema": 99, "command": "ping"}"#);
        assert_eq!(response.error.unwrap().code, "unsupported_schema");
    }

    #[test]
    fn empty_and_broken_requests() {
        assert_eq!(handle("").error.unwrap().code, "empty_request");
        assert_eq!(handle("{").error.unwrap().code, "invalid_request");
        assert_eq!(
            handle(r#"{"command": "ping"}"#).error.unwrap().code,
            "invalid_request"
        );
    }
}
