//! Working model of the placement and the settings of a placement.
//!
//! The plugin sends the board in the format of the shared board model
//! digger-board; [`crate::input`] translates it into this model. All
//! lengths are millimetres, angles degrees as in KiCad. Positions of pads and
//! the courtyard of a footprint are relative to the footprint origin with
//! the rotation of the footprint taken out ("local" coordinates), so the
//! placement can rotate them itself.
//!
//! @relation(ARCH-003, ARCH-007, scope=file)

use crate::geometry::{Point, Polygon, Rect};
use serde::Deserialize;
use std::collections::HashMap;

/// Side of the board.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Deserialize, serde::Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Side {
    Top,
    Bottom,
}

impl Side {
    /// The other side of the board.
    pub fn other(self) -> Side {
        match self {
            Side::Top => Side::Bottom,
            Side::Bottom => Side::Top,
        }
    }
}

/// Sides the user allows for one footprint (PLA-027), from the field ``DT_Side``.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, serde::Serialize)]
#[serde(rename_all = "lowercase")]
pub enum SideRule {
    Top,
    Bottom,
    Both,
}

/// The board with everything the placement needs.
#[derive(Debug, Clone)]
pub struct Board {
    /// Closed loops of the board outline (layer Edge.Cuts). The core works
    /// out which loops are boards and which are cut-outs.
    pub outlines: Vec<Polygon>,
    pub footprints: Vec<Footprint>,
    /// Rule areas of KiCad: placement areas and keep-out areas.
    pub rule_areas: Vec<RuleArea>,
    /// Areas with a maximum component height (PLA-025).
    pub height_areas: Vec<HeightArea>,
    /// Properties of nets by name. Nets that are missing get weight 1.
    pub nets: HashMap<String, NetInfo>,
}

/// A footprint on the board.
#[derive(Debug, Clone)]
pub struct Footprint {
    /// KIID of the footprint, returned unchanged in the result.
    pub id: String,
    pub reference: String,
    /// Position of the origin on the board.
    pub position: Point,
    /// Orientation in degrees.
    pub rotation: f64,
    pub side: Side,
    pub locked: bool,
    /// Through-hole footprint or mounting hole: occupies both sides (PLA-013).
    pub tht: bool,
    /// Bounding box of the courtyard in local coordinates.
    pub courtyard: Rect,
    pub pads: Vec<Pad>,
    /// Hierarchical sheet path in the schematic, e.g. ``/Power/``.
    pub sheet: Option<String>,
    /// Names of the KiCad groups the footprint belongs to.
    pub groups: Vec<String>,
    /// Height from the field ``DT_Height`` in mm, missing if not readable (PLA-026).
    pub height: Option<f64>,
    /// Tracks or vias end at a pad of this footprint (PLA-005).
    pub routed: bool,
    /// Sides the user allows for this footprint (PLA-027). Overrides the
    /// default of the settings, also for through-hole footprints.
    pub side_rule: Option<SideRule>,
}

/// A pad of a footprint.
#[derive(Debug, Clone)]
pub struct Pad {
    /// Position in local coordinates of the footprint.
    pub position: Point,
    pub net: Option<String>,
}

/// Where the footprints of a placement rule area come from.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceKind {
    Sheet,
    Group,
    ComponentClass,
    DesignBlock,
}

/// Placement rule of a rule area (PLA-020).
#[derive(Debug, Clone, Deserialize)]
pub struct Placement {
    pub kind: SourceKind,
    pub source: String,
}

/// A rule area of KiCad.
#[derive(Debug, Clone)]
pub struct RuleArea {
    pub name: String,
    pub polygon: Polygon,
    /// Sides on which the area applies (its copper layers).
    pub sides: Vec<Side>,
    /// The area excludes footprints (PLA-012).
    pub keepout_footprints: bool,
    pub placement: Option<Placement>,
}

/// An area with a maximum component height (PLA-025).
#[derive(Debug, Clone)]
pub struct HeightArea {
    pub polygon: Polygon,
    pub side: Side,
    pub max_height: f64,
}

/// Properties of a net.
#[derive(Debug, Clone)]
pub struct NetInfo {
    /// Weight of the net for the wire length (PLA-033).
    pub weight: f64,
}

/// Which footprints the plugin places (PLA-001).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Scope {
    /// The footprints selected in the PCB editor.
    Selection,
    /// All footprints not yet placed (PLA-002).
    Unplaced,
    /// All unlocked footprints of the board.
    Unlocked,
    /// All unlocked footprints, each on its own board (PLA-007).
    UnlockedOwnBoard,
}

/// What happens to footprints with tracks (PLA-005).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RoutedPolicy {
    /// Leave them where they are.
    #[default]
    Keep,
    /// Move them; the plugin removes their tracks afterwards.
    Move,
}

/// Weights of the goals (PLA-036).
#[derive(Debug, Clone, Deserialize)]
#[serde(default)]
pub struct Weights {
    /// Wire length of the nets (PLA-030).
    pub wirelength: f64,
    /// Footprints of a sheet or group close together (PLA-034).
    pub grouping: f64,
    /// Cost of one footprint on the side that is not preferred, in mm of
    /// wire length (PLA-029).
    pub side: f64,
}

impl Default for Weights {
    fn default() -> Self {
        Self {
            wirelength: 1.0,
            grouping: 0.3,
            side: 10.0,
        }
    }
}

/// Settings of a placement.
#[derive(Debug, Clone, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub scope: Scope,
    /// KIIDs of the selected footprints for scope ``selection``.
    pub selection: Vec<String>,
    /// Grid for the origin in mm (PLA-023).
    pub grid: f64,
    /// Rotation step in degrees, 0 forbids rotating (PLA-022).
    pub rotation_step: f64,
    /// Free room between courtyards in mm, the reserve for tracks (PLA-011, PLA-032).
    pub spacing: f64,
    /// Start value of the random generator (PLA-037).
    pub seed: u64,
    /// Upper limit of the computing time in seconds.
    pub time_limit: f64,
    /// Number of optimisation steps; by default it follows the number of footprints.
    pub iterations: Option<u64>,
    pub weights: Weights,
    pub routed: RoutedPolicy,
    /// SMD footprints may be flipped to the other side (PLA-021). Off by default.
    pub flip: bool,
    /// The plugin can flip footprints at all (KiCad 10.0.6 and later). If not,
    /// every footprint stays on its side, whatever the rules allow.
    pub can_flip: bool,
    /// Side footprints that may lie on both sides should go to (PLA-029).
    pub preferred_side: Option<Side>,
    /// How far the leads of a through-hole footprint stick out on the other
    /// side, in mm. They must fit under the height areas there (PLA-026).
    pub lead_length: f64,
    /// Weight for the wire length of nets connected through a copper zone,
    /// such as GND (PLA-033). The core finds them in the zones of the board.
    pub zone_net_weight: f64,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            scope: Scope::Unplaced,
            selection: Vec::new(),
            grid: 0.5,
            rotation_step: 90.0,
            spacing: 0.5,
            seed: 1,
            time_limit: 10.0,
            iterations: None,
            weights: Weights::default(),
            routed: RoutedPolicy::Keep,
            flip: false,
            can_flip: true,
            preferred_side: Some(Side::Top),
            lead_length: 1.5,
            zone_net_weight: 0.2,
        }
    }
}

/// The request of the command ``place`` in the working model (see
/// [`crate::input::PlaceInput`] for what the plugin sends).
#[derive(Debug, Clone)]
pub struct PlaceRequest {
    pub board: Board,
    pub settings: Settings,
}
