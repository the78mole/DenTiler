//! Placement core of DenTiler.
//!
//! The Python plugin reads the board via the KiCad IPC API, passes it to this
//! core as JSON and gets the result back as JSON (see [`protocol`]). The core
//! does not know KiCad.
//!
//! Structure:
//! - [`protocol`]: requests and responses between plugin and core.
//! - [`input`]: the board as the plugin sends it, in the format of the
//!   shared board model digger-board (ARCH-003), and its translation into
//!   the working model.
//! - [`model`]: working model and settings of the placement.
//! - [`geometry`]: points, rectangles and polygons.
//! - [`placer`]: start placement and optimisation (requirements `PLA-`).
//! - [`metrics`]: wire length and ratsnest crossings before and after.
//!
//! @relation(ARCH-003, ARCH-007, scope=file)

pub mod geometry;
pub mod input;
pub mod metrics;
pub mod model;
pub mod placer;
pub mod protocol;

/// Version of the core, fixed at build time (see `build.rs`).
pub const VERSION: &str = env!("DENTILER_CORE_VERSION");
