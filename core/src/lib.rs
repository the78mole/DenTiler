//! Placement core of DenTiler.
//!
//! The Python plugin reads the board via the KiCad IPC API, passes it to this
//! core as JSON and gets the result back as JSON (see [`protocol`]). The core
//! does not know KiCad.
//!
//! Structure:
//! - [`protocol`]: requests and responses between plugin and core.
//!
//! The placement itself follows in modules of its own (see the requirements
//! with the prefix `PLA-`).
//!
//! @relation(ARCH-003, ARCH-007, scope=file)

pub mod protocol;

/// Version of the core, fixed at build time (see `build.rs`).
pub const VERSION: &str = env!("DENTILER_CORE_VERSION");
