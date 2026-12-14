//! Übernimmt die Version aus der Umgebungsvariablen `DENTILER_VERSION`.
//!
//! Der Build-Workflow setzt sie auf die Version, die paulhatch/semantic-version
//! berechnet hat. Ohne die Variable gilt die Version aus `Cargo.toml`.

fn main() {
    println!("cargo:rerun-if-env-changed=DENTILER_VERSION");
    let version = std::env::var("DENTILER_VERSION")
        .ok()
        .filter(|v| !v.trim().is_empty())
        .unwrap_or_else(|| std::env::var("CARGO_PKG_VERSION").unwrap());
    println!("cargo:rustc-env=DENTILER_CORE_VERSION={}", version.trim());
}
