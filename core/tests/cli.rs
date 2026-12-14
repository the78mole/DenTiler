//! Startet das Programm `dentiler-core` wie das Plugin.

use std::io::Write;
use std::process::{Command, Stdio};

fn core() -> Command {
    Command::new(env!("CARGO_BIN_EXE_dentiler-core"))
}

/// @relation(ARCH-009, scope=function)
#[test]
fn version_ist_json_mit_plattform() {
    let output = core().arg("--version").output().unwrap();
    assert!(output.status.success());
    let info: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(info["name"], "dentiler-core");
    assert_eq!(info["version"], dentiler_core::VERSION);
    assert_eq!(info["os"], std::env::consts::OS);
}

/// @relation(ARCH-007, scope=function)
#[test]
fn run_beantwortet_eine_anfrage() {
    let mut child = core()
        .arg("run")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(br#"{"schema": 1, "command": "ping"}"#)
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success());
    let response: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(response["ok"], true);
    assert_eq!(response["result"]["version"], dentiler_core::VERSION);
}

#[test]
fn ohne_argument_endet_mit_fehler() {
    let output = core().output().unwrap();
    assert_eq!(output.status.code(), Some(2));
}
