//! Platzierungs-Kern von DenTiler.
//!
//! Das Python-Plugin liest die Platine über die IPC-API von KiCad, übergibt
//! sie als JSON an diesen Kern und bekommt das Ergebnis als JSON zurück
//! (siehe [`protocol`]). Der Kern kennt KiCad nicht.
//!
//! Aufbau:
//! - [`protocol`]: Anfragen und Antworten zwischen Plugin und Kern.
//!
//! Die Platzierung selbst folgt in eigenen Modulen (siehe die Anforderungen
//! mit dem Präfix `PLA-`).
//!
//! @relation(ARCH-003, ARCH-007, scope=file)

pub mod protocol;

/// Version des Kerns, beim Bauen festgelegt (siehe `build.rs`).
pub const VERSION: &str = env!("DENTILER_CORE_VERSION");
