//! Takes the version from the environment variable `DENTILER_VERSION`.
//!
//! The build workflow sets it to the version computed by
//! paulhatch/semantic-version. Without the variable, the version from
//! `Cargo.toml` applies.

fn main() {
    println!("cargo:rerun-if-env-changed=DENTILER_VERSION");
    let version = std::env::var("DENTILER_VERSION")
        .ok()
        .filter(|v| !v.trim().is_empty())
        .unwrap_or_else(|| std::env::var("CARGO_PKG_VERSION").unwrap());
    println!("cargo:rustc-env=DENTILER_CORE_VERSION={}", version.trim());
}
