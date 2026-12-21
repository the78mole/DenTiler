//! The board as the plugin sends it, and its translation into the working
//! model of the placement ([`crate::model`]).
//!
//! The board is a board of the shared board model [`digger_board`]
//! (DiggerRouter, tag `digger-board/v0.1.0`, ARCH-003): stackup, net classes,
//! nets, pads, tracks, vias, copper zones, keepouts and the board edge, in
//! nanometres and in board coordinates. DenTiler reads it with the same
//! types as the routing core of DiggerRouter and builds nothing of it again.
//!
//! What only the placement needs and the board model does not (yet) know is
//! sent in the same JSON object next to it: the footprints with their
//! courtyard and placement fields, the placement rule areas and the height
//! areas. These fields also use nanometres and board coordinates.
//!
//! ```json
//! {"layers": [{"name": "F.Cu"}, {"name": "B.Cu"}],
//!  "outline": [{"points": [[0, 0], [20000000, 0], [20000000, 20000000], [0, 20000000], [0, 0]], "width": 0}],
//!  "pads": [{"id": "p1", "net": "GND", "component": "R1", "position": [30000000, 30000000]}],
//!  "zones": [{"id": "z1", "net": "GND"}],
//!  "footprints": [{"id": "f1", "reference": "R1", "position": [30000000, 30000000], "side": "top",
//!                  "courtyard": [[29000000, 29000000], [31000000, 31000000]], "pads": ["p1"]}]}
//! ```
//!
//! @relation(ARCH-003, ARCH-007, PLA-002, PLA-012, PLA-020, PLA-025, PLA-033, scope=file)

use crate::geometry::{Point, Polygon, Rect};
use crate::model::{
    Board, Footprint, HeightArea, NetInfo, Pad, PlaceRequest, Placement, RuleArea, Settings, Side,
    SideRule,
};
use digger_board::geom::Pt;
use serde::Deserialize;
use std::collections::{HashMap, HashSet};

/// Nanometres per millimetre.
const NM: f64 = 1_000_000.0;

/// Name of the top copper layer in KiCad.
const TOP_LAYER: &str = "F.Cu";
/// Name of the bottom copper layer in KiCad.
const BOTTOM_LAYER: &str = "B.Cu";

/// The request of the command ``place`` as the plugin sends it.
#[derive(Debug, Clone, Deserialize)]
pub struct PlaceInput {
    pub board: BoardInput,
    #[serde(default)]
    pub settings: Settings,
}

impl PlaceInput {
    /// The request in the working model of the placement.
    pub fn into_request(self) -> Result<PlaceRequest, InputError> {
        let board = self.board.to_model(&self.settings)?;
        Ok(PlaceRequest {
            board,
            settings: self.settings,
        })
    }
}

/// The board: a board of [`digger_board`] and the data only placement needs.
#[derive(Debug, Clone, Deserialize)]
pub struct BoardInput {
    /// Stackup, rules, net classes, nets, pads, copper, keepouts and the
    /// board edge (``outline``) in the format of digger-board.
    #[serde(flatten)]
    pub pcb: digger_board::model::Board,
    /// The footprints. Their pads are in ``pcb.pads``.
    #[serde(default)]
    pub footprints: Vec<FootprintInput>,
    /// Rule areas that keep footprints out or take the footprints of a sheet
    /// or group (PLA-012, PLA-020).
    #[serde(default)]
    pub rule_areas: Vec<RuleAreaInput>,
    /// Areas with a maximum component height (PLA-025).
    #[serde(default)]
    pub height_areas: Vec<HeightAreaInput>,
}

/// A footprint as far as digger-board does not describe it.
#[derive(Debug, Clone, Deserialize)]
pub struct FootprintInput {
    /// KIID of the footprint, returned unchanged in the result.
    pub id: String,
    #[serde(default)]
    pub reference: String,
    /// Position of the origin on the board.
    pub position: Pt,
    /// Orientation in degrees.
    #[serde(default)]
    pub rotation: f64,
    pub side: Side,
    #[serde(default)]
    pub locked: bool,
    /// Through-hole footprint or mounting hole: occupies both sides (PLA-013).
    #[serde(default)]
    pub tht: bool,
    /// Points of the courtyard on the board. The core uses their bounding box
    /// in the coordinates of the footprint.
    pub courtyard: Vec<Pt>,
    /// IDs of the pads of the footprint in ``pads`` of the board.
    #[serde(default)]
    pub pads: Vec<String>,
    /// Hierarchical sheet path in the schematic, e.g. ``/Power/``.
    #[serde(default)]
    pub sheet: Option<String>,
    /// Names of the KiCad groups the footprint belongs to.
    #[serde(default)]
    pub groups: Vec<String>,
    /// Height from the field ``DT_Height``, missing if not readable (PLA-026).
    #[serde(default)]
    pub height: Option<i64>,
    /// Tracks or vias end at a pad of this footprint (PLA-005).
    #[serde(default)]
    pub routed: bool,
    /// Sides the user allows for this footprint (PLA-027).
    #[serde(default)]
    pub side_rule: Option<SideRule>,
}

/// A rule area of KiCad with a placement rule or a footprint keepout.
#[derive(Debug, Clone, Deserialize)]
pub struct RuleAreaInput {
    #[serde(default)]
    pub name: String,
    /// Corners of the area on the board.
    pub polygon: Vec<Pt>,
    /// Copper layers of the area. Only ``F.Cu`` and ``B.Cu`` count, as the
    /// sides the area applies on. Missing means both sides.
    #[serde(default)]
    pub layers: Option<Vec<String>>,
    /// The area excludes footprints (PLA-012).
    #[serde(default)]
    pub keepout_footprints: bool,
    #[serde(default)]
    pub placement: Option<Placement>,
}

/// An area with a maximum component height (PLA-025).
#[derive(Debug, Clone, Deserialize)]
pub struct HeightAreaInput {
    pub polygon: Vec<Pt>,
    pub side: Side,
    pub max_height: i64,
}

/// A board that cannot be translated.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InputError {
    pub message: String,
}

fn mm(value: i64) -> f64 {
    value as f64 / NM
}

fn point(p: Pt) -> Point {
    Point::new(mm(p.x), mm(p.y))
}

fn polygon(points: &[Pt]) -> Polygon {
    let mut points: Vec<Point> = points.iter().map(|&p| point(p)).collect();
    // A closed polyline repeats its first point; the polygon closes by itself.
    if points.len() > 1 && points.first() == points.last() {
        points.pop();
    }
    Polygon::new(points)
}

/// A point of the board in the coordinates of a footprint at ``origin`` with
/// the orientation ``rotation``, in mm rounded to 1 nm.
fn local(p: Pt, origin: Pt, rotation: f64) -> Point {
    let offset = Point::new((p.x - origin.x) as f64, (p.y - origin.y) as f64);
    let turned = offset.rotate(-rotation);
    Point::new(turned.x.round() / NM + 0.0, turned.y.round() / NM + 0.0)
}

fn sides_of(layers: &Option<Vec<String>>) -> Vec<Side> {
    match layers {
        None => vec![Side::Top, Side::Bottom],
        Some(layers) => {
            let mut sides = Vec::new();
            if layers.iter().any(|layer| layer == TOP_LAYER) {
                sides.push(Side::Top);
            }
            if layers.iter().any(|layer| layer == BOTTOM_LAYER) {
                sides.push(Side::Bottom);
            }
            sides
        }
    }
}

impl BoardInput {
    /// The board in the working model of the placement (mm, footprint
    /// coordinates).
    pub fn to_model(&self, settings: &Settings) -> Result<Board, InputError> {
        let pads: HashMap<&str, &digger_board::model::Pad> = self
            .pcb
            .pads
            .iter()
            .map(|pad| (pad.id.as_str(), pad))
            .collect();
        let mut footprints = Vec::with_capacity(self.footprints.len());
        for fp in &self.footprints {
            footprints.push(self.footprint(fp, &pads)?);
        }
        Ok(Board {
            outlines: self.outlines(),
            footprints,
            rule_areas: self
                .rule_areas
                .iter()
                .map(|area| RuleArea {
                    name: area.name.clone(),
                    polygon: polygon(&area.polygon),
                    sides: sides_of(&area.layers),
                    keepout_footprints: area.keepout_footprints,
                    placement: area.placement.clone(),
                })
                .collect(),
            height_areas: self
                .height_areas
                .iter()
                .map(|area| HeightArea {
                    polygon: polygon(&area.polygon),
                    side: area.side,
                    max_height: mm(area.max_height),
                })
                .collect(),
            nets: self.net_weights(settings),
        })
    }

    /// Closed loops of the board edge. Open polylines are skipped: the
    /// plugin joins segments and arcs into loops before it sends them.
    fn outlines(&self) -> Vec<Polygon> {
        self.pcb
            .outline
            .iter()
            .filter(|stroke| {
                stroke.points.len() >= 4 && stroke.points.first() == stroke.points.last()
            })
            .map(|stroke| polygon(&stroke.points))
            .collect()
    }

    /// Nets connected through a copper zone get the weight
    /// ``zone_net_weight`` (PLA-033); all others keep weight 1.
    fn net_weights(&self, settings: &Settings) -> HashMap<String, NetInfo> {
        let zone_nets: HashSet<&str> = self
            .pcb
            .zones
            .iter()
            .map(|zone| zone.net.as_str())
            .filter(|net| !net.is_empty())
            .collect();
        zone_nets
            .into_iter()
            .map(|net| {
                (
                    net.to_string(),
                    NetInfo {
                        weight: settings.zone_net_weight,
                    },
                )
            })
            .collect()
    }

    fn footprint(
        &self,
        fp: &FootprintInput,
        pads: &HashMap<&str, &digger_board::model::Pad>,
    ) -> Result<Footprint, InputError> {
        let corners: Vec<Point> = fp
            .courtyard
            .iter()
            .map(|&p| local(p, fp.position, fp.rotation))
            .collect();
        let courtyard = Rect::bounding(&corners).ok_or_else(|| InputError {
            message: format!("Footprint {} has no courtyard.", fp.reference),
        })?;
        let mut local_pads = Vec::with_capacity(fp.pads.len());
        for id in &fp.pads {
            let pad = pads.get(id.as_str()).ok_or_else(|| InputError {
                message: format!("Footprint {} names the unknown pad {id}.", fp.reference),
            })?;
            local_pads.push(Pad {
                position: local(pad.position, fp.position, fp.rotation),
                net: (!pad.net.is_empty()).then(|| pad.net.clone()),
            });
        }
        Ok(Footprint {
            id: fp.id.clone(),
            reference: fp.reference.clone(),
            position: point(fp.position),
            rotation: fp.rotation,
            side: fp.side,
            locked: fp.locked,
            tht: fp.tht,
            courtyard,
            pads: local_pads,
            sheet: fp.sheet.clone(),
            groups: fp.groups.clone(),
            height: fp.height.map(mm),
            routed: fp.routed,
            side_rule: fp.side_rule,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(json: &str) -> PlaceInput {
        serde_json::from_str(json).expect("valid input")
    }

    #[test]
    fn board_of_digger_board_is_translated() {
        let request = input(
            r#"{"board": {
                "layers": [{"name": "F.Cu"}, {"name": "B.Cu"}],
                "outline": [{"points": [[0, 0], [20000000, 0], [20000000, 20000000], [0, 20000000], [0, 0]], "width": 0},
                            {"points": [[0, 0], [1000000, 0]], "width": 0}],
                "pads": [{"id": "p1", "net": "GND", "position": [31000000, 30000000]},
                         {"id": "p2", "position": [30000000, 32000000]}],
                "zones": [{"id": "z1", "net": "GND"}, {"id": "z2"}],
                "footprints": [{"id": "f1", "reference": "R1", "position": [30000000, 30000000],
                                "rotation": 90, "side": "top", "height": 1200000,
                                "courtyard": [[29000000, 28000000], [31500000, 31000000]],
                                "pads": ["p1", "p2"]}],
                "rule_areas": [{"name": "A", "polygon": [[0, 0], [5000000, 0], [5000000, 5000000]],
                                "layers": ["B.Cu"], "keepout_footprints": true}],
                "height_areas": [{"polygon": [[0, 0], [5000000, 0], [5000000, 5000000]],
                                  "side": "bottom", "max_height": 2500000}]},
              "settings": {"zone_net_weight": 0.4}}"#,
        )
        .into_request()
        .expect("translates");
        let board = &request.board;
        assert_eq!(board.outlines.len(), 1, "open polylines are no boards");
        assert_eq!(board.outlines[0].points.len(), 4);
        let fp = &board.footprints[0];
        assert_eq!(fp.position, Point::new(30.0, 30.0));
        assert_eq!(fp.height, Some(1.2));
        // Rotation 90: board offset (1, 0) is (0, 1) for the footprint.
        assert_eq!(fp.pads[0].position, Point::new(0.0, 1.0));
        assert_eq!(fp.pads[0].net.as_deref(), Some("GND"));
        assert_eq!(fp.pads[1].position, Point::new(-2.0, 0.0));
        assert_eq!(fp.pads[1].net, None);
        assert_eq!(
            fp.courtyard,
            Rect::new(Point::new(-1.0, -1.0), Point::new(2.0, 1.5))
        );
        assert_eq!(board.rule_areas[0].sides, vec![Side::Bottom]);
        assert_eq!(board.height_areas[0].max_height, 2.5);
        assert_eq!(board.nets.len(), 1);
        assert_eq!(board.nets["GND"].weight, 0.4);
    }

    #[test]
    fn rule_areas_without_layers_apply_on_both_sides() {
        let request = input(
            r#"{"board": {"layers": [{"name": "F.Cu"}],
                "rule_areas": [{"polygon": [[0, 0], [1, 0], [1, 1]]},
                               {"polygon": [[0, 0], [1, 0], [1, 1]], "layers": ["In1.Cu"]}]}}"#,
        )
        .into_request()
        .unwrap();
        assert_eq!(
            request.board.rule_areas[0].sides,
            vec![Side::Top, Side::Bottom]
        );
        assert!(request.board.rule_areas[1].sides.is_empty());
    }

    #[test]
    fn unknown_pads_are_rejected() {
        let error = input(
            r#"{"board": {"layers": [{"name": "F.Cu"}],
                "footprints": [{"id": "f", "reference": "R9", "position": [0, 0], "side": "top",
                                "courtyard": [[0, 0], [1, 1]], "pads": ["nope"]}]}}"#,
        )
        .into_request()
        .unwrap_err();
        assert!(error.message.contains("R9"));
    }
}
