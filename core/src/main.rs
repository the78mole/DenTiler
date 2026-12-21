//! Program `dentiler-core`: the placement core as a separate process.
//!
//! - `dentiler-core --version` reports version and platform. The plugin uses
//!   it to check whether the core is present and matches the plugin version.
//! - `dentiler-core run` answers one request from standard input
//!   (see `dentiler_core::protocol`).
//!
//! @relation(ARCH-003, ARCH-007, PLA-044, scope=file)

use dentiler_core::{protocol, VERSION};
use std::io::{Read, Write};
use std::process::ExitCode;
use std::time::{Duration, Instant};

/// Version, protocol level and platform of the core (ARCH-009).
///
/// @relation(ARCH-009, scope=function)
fn version_json() -> String {
    format!(
        "{{\"name\":\"dentiler-core\",\"version\":\"{}\",\"protocol\":{},\"os\":\"{}\",\"arch\":\"{}\"}}",
        VERSION,
        protocol::PROTOCOL,
        std::env::consts::OS,
        std::env::consts::ARCH
    )
}

/// Reads a request from standard input and writes the response.
fn run() -> ExitCode {
    let mut input = String::new();
    if let Err(error) = std::io::stdin().read_to_string(&mut input) {
        eprintln!("dentiler-core: cannot read standard input: {error}");
        return ExitCode::from(2);
    }
    // Progress at most ten times a second (PLA-044). A plugin that has gone
    // away must not stop the placement, so write errors are ignored here.
    let mut last: Option<Instant> = None;
    let response = protocol::handle_with_progress(&input, &mut |progress| {
        if last.is_some_and(|t| t.elapsed() < Duration::from_millis(100)) {
            return;
        }
        last = Some(Instant::now());
        let mut stdout = std::io::stdout().lock();
        let _ =
            writeln!(stdout, "{}", protocol::progress_line(&progress)).and_then(|_| stdout.flush());
    });
    let text = serde_json::to_string(&response).expect("the response can be represented as JSON");
    let mut stdout = std::io::stdout().lock();
    if writeln!(stdout, "{text}")
        .and_then(|_| stdout.flush())
        .is_err()
    {
        return ExitCode::from(2);
    }
    if response.ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("--version") | Some("-V") => {
            println!("{}", version_json());
            ExitCode::SUCCESS
        }
        Some("run") => run(),
        _ => {
            eprintln!("dentiler-core {VERSION}");
            eprintln!("Usage: dentiler-core --version | run");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn version_json_reports_the_version() {
        let json = version_json();
        assert!(json.starts_with('{') && json.ends_with('}'));
        assert!(json.contains(&format!("\"version\":\"{VERSION}\"")));
    }
}
