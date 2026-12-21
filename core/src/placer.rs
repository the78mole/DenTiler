//! Placement of footprints.
//!
//! The placement runs in two phases:
//!
//! 1. **Start placement:** Footprints of the scope that already lie at a
//!    position that keeps all rules stay there (snapped to the grid). All
//!    others are put one after the other at the free position closest to
//!    their connections, searched in rings around that point.
//! 2. **Optimisation:** Simulated annealing moves, rotates and swaps the
//!    placed footprints. It only accepts states that keep all rules and
//!    weighs the goals as costs (PLA-036): wire length of the nets as half
//!    perimeter of their pads (PLA-030) and the distance of footprints of a
//!    sheet or group from their common centre (PLA-034).
//!
//! The rules (section "Rules" of the requirements) are never costs: every
//! state the optimisation sees keeps them.
//!
//! A footprint may change sides only if the settings or its field
//! ``DT_Side`` allow it (PLA-021, PLA-027). Its courtyard and pads are then
//! mirrored at the local x axis, and the optimisation also tries flipping it
//! in place. A footprint on the side that is not preferred costs
//! ``weights.side`` (PLA-029).
//!
//! @relation(PLA-001, PLA-002, PLA-003, PLA-004, PLA-005, PLA-007, PLA-011, PLA-012, PLA-013, PLA-020, PLA-021, PLA-022, PLA-023, PLA-025, PLA-026, PLA-027, PLA-029, PLA-030, PLA-034, PLA-036, PLA-037, PLA-042, PLA-043, scope=file)

use crate::geometry::{normalize_angle, Point, Polygon, Rect, EPS};
use crate::metrics::{self, Figures};
use crate::model::{
    Board, Footprint, PlaceRequest, RoutedPolicy, Scope, Settings, Side, SideRule, SourceKind,
};
use serde::Serialize;
use std::collections::HashMap;
use std::time::{Duration, Instant};

/// A footprint at a new position.
#[derive(Debug, Clone, Serialize)]
pub struct Placement {
    pub id: String,
    pub reference: String,
    pub position: [f64; 2],
    pub rotation: f64,
    pub side: Side,
    /// The footprint ends on the other side; the plugin flips it first.
    pub flipped: bool,
}

/// A footprint of the scope that the core did not move, and why.
#[derive(Debug, Clone, Serialize)]
pub struct Skipped {
    pub id: String,
    pub reference: String,
    /// ``no_space``: no position keeps all rules (PLA-042).
    /// ``time_limit``: the time ran out before a position was found.
    /// ``routed``: tracks end at its pads and the user keeps such footprints (PLA-005).
    pub reason: String,
}

/// A notice for the user.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Note {
    pub code: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub detail: String,
}

/// Counters of a run.
#[derive(Debug, Clone, Serialize)]
pub struct Stats {
    /// Footprints the core was allowed to move.
    pub movable: usize,
    pub iterations: u64,
    pub seconds: f64,
}

/// Result of the command ``place``.
#[derive(Debug, Clone, Serialize)]
pub struct PlaceResult {
    pub placements: Vec<Placement>,
    pub unplaced: Vec<Skipped>,
    pub kept: Vec<Skipped>,
    pub before: Figures,
    pub after: Figures,
    pub notes: Vec<Note>,
    pub stats: Stats,
}

/// Progress of a running placement (PLA-044).
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Progress {
    /// ``start``: footprints get a first position; ``optimise``: annealing.
    pub phase: &'static str,
    pub done: u64,
    pub total: u64,
    /// Seconds since the start, to compare with the time limit.
    pub seconds: f64,
}

/// Receives the progress of a placement.
pub type ProgressSink<'a> = &'a mut dyn FnMut(Progress);

/// Why the core cannot place at all.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PlaceError {
    pub code: &'static str,
    pub message: String,
}

/// Small, fast random generator (SplitMix64). The seed comes from the
/// settings, so a run can be repeated exactly (PLA-037).
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    /// Uniform in [0, 1).
    fn unit(&mut self) -> f64 {
        (self.next() >> 11) as f64 / (1u64 << 53) as f64
    }

    fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct State {
    position: Point,
    rotation: f64,
    side: Side,
}

/// Outcome of the search for a free position.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Search {
    Found,
    NoSpace,
    Timeout,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Role {
    /// Stays where it is and blocks the room it takes.
    Fixed,
    /// May be moved by the core.
    Movable,
}

struct Net {
    weight: f64,
    /// (footprint, pad) pairs.
    pins: Vec<(usize, usize)>,
}

struct Placer<'a> {
    board: &'a Board,
    settings: &'a Settings,
    fps: &'a [Footprint],
    boards: Vec<BoardShape>,
    role: Vec<Role>,
    /// Board the footprint must stay on (PLA-007), ``None`` for any board.
    bound: Vec<Option<usize>>,
    /// Rule areas the footprint must lie in, one of them is enough (PLA-020).
    areas: Vec<Vec<usize>>,
    keepouts: Vec<usize>,
    /// Sides the footprint may end on, its own first (PLA-021, PLA-027).
    sides: Vec<Vec<Side>>,
    /// Allowed (side, rotation) pairs.
    options: Vec<Vec<(Side, f64)>>,
    state: Vec<State>,
    rects: Vec<Rect>,
    /// Takes part as an obstacle.
    active: Vec<bool>,
    /// Found no legal position: stays an obstacle but does not pull others.
    failed: Vec<bool>,
    nets: Vec<Net>,
    fp_nets: Vec<Vec<usize>>,
    net_cost: Vec<f64>,
    groups: Vec<Vec<usize>>,
    fp_groups: Vec<Vec<usize>>,
    group_cost: Vec<f64>,
    /// Cost of being on the side that is not preferred (PLA-029).
    side_cost: Vec<f64>,
    step: f64,
}

/// Places the footprints of a request.
pub fn place(request: &PlaceRequest) -> Result<PlaceResult, PlaceError> {
    place_with_progress(request, &mut |_| {})
}

/// Places the footprints of a request and reports the progress (PLA-044).
///
/// @relation(PLA-044, scope=function)
pub fn place_with_progress(
    request: &PlaceRequest,
    progress: ProgressSink,
) -> Result<PlaceResult, PlaceError> {
    let started = Instant::now();
    let board = &request.board;
    let settings = &request.settings;
    check_settings(settings)?;
    let boards = boards_of(board);
    if boards.is_empty() {
        return Err(PlaceError {
            code: "no_board_outline",
            message: "The board has no closed outline on Edge.Cuts".into(),
        });
    }
    let original: Vec<State> = board
        .footprints
        .iter()
        .map(|fp| State {
            position: fp.position,
            rotation: fp.rotation,
            side: fp.side,
        })
        .collect();
    let before = figures_of(board, &original);

    let mut notes = vec![Note {
        // PLA-032: the trial run with DiggerRouter is not part of this core yet.
        code: "routing_trial_skipped".into(),
        detail: String::new(),
    }];
    for area in &board.rule_areas {
        if let Some(placement) = &area.placement {
            if matches!(
                placement.kind,
                SourceKind::ComponentClass | SourceKind::DesignBlock
            ) {
                notes.push(Note {
                    code: "unsupported_area_source".into(),
                    detail: area_label(area.name.as_str(), &placement.source),
                });
            }
        }
    }

    let mut placer = Placer::new(board, settings, boards, &original);
    let (scope, kept) = placer.select_scope();
    // A footprint that must change sides while the plugin cannot flip (PLA-027).
    let stuck: Vec<&str> = scope
        .iter()
        .filter(|&&i| {
            !settings.can_flip && !rule_allows(&board.footprints[i], board.footprints[i].side)
        })
        .map(|&i| board.footprints[i].reference.as_str())
        .collect();
    if !stuck.is_empty() {
        notes.push(Note {
            code: "flip_unavailable".into(),
            detail: stuck.join(", "),
        });
    }
    if scope.is_empty() {
        notes.push(Note {
            code: "nothing_to_place".into(),
            detail: String::new(),
        });
    }
    // The time limit covers the start placement as well (it can take long on a crowded board).
    let deadline = started + Duration::from_secs_f64(settings.time_limit.max(0.0));
    let unplaced = placer.start_placement(&scope, deadline, started, progress);
    let placed: Vec<usize> = scope
        .iter()
        .copied()
        .filter(|i| !unplaced.iter().any(|(j, _)| j == i))
        .collect();
    let iterations = placer.anneal(&placed, deadline, started, progress);

    let placements = placed
        .iter()
        .filter(|&&i| {
            placer.state[i].position.distance(original[i].position) > EPS
                || placer.state[i].side != original[i].side
                || (normalize_angle(placer.state[i].rotation)
                    - normalize_angle(original[i].rotation))
                .abs()
                    > 1e-6
        })
        .map(|&i| {
            let fp = &board.footprints[i];
            let s = placer.state[i];
            Placement {
                id: fp.id.clone(),
                reference: fp.reference.clone(),
                position: [round_nm(s.position.x), round_nm(s.position.y)],
                rotation: normalize_angle(s.rotation),
                side: s.side,
                flipped: s.side != fp.side,
            }
        })
        .collect();
    let skipped = |indices: &[usize], reason: &str| -> Vec<Skipped> {
        indices
            .iter()
            .map(|&i| Skipped {
                id: board.footprints[i].id.clone(),
                reference: board.footprints[i].reference.clone(),
                reason: reason.to_string(),
            })
            .collect()
    };
    let after = figures_of(board, &placer.state);
    Ok(PlaceResult {
        placements,
        unplaced: unplaced
            .iter()
            .map(|&(i, reason)| Skipped {
                id: board.footprints[i].id.clone(),
                reference: board.footprints[i].reference.clone(),
                reason: reason.to_string(),
            })
            .collect(),
        kept: skipped(&kept, "routed"),
        before,
        after,
        notes,
        stats: Stats {
            movable: scope.len(),
            iterations,
            seconds: started.elapsed().as_secs_f64(),
        },
    })
}

fn area_label(name: &str, source: &str) -> String {
    if name.is_empty() {
        source.to_string()
    } else {
        format!("{name} ({source})")
    }
}

fn round_nm(value: f64) -> f64 {
    (value * 1e6).round() / 1e6
}

fn check_settings(settings: &Settings) -> Result<(), PlaceError> {
    let invalid = |message: &str| {
        Err(PlaceError {
            code: "invalid_settings",
            message: message.to_string(),
        })
    };
    if !(settings.grid.is_finite() && settings.grid > 0.0) {
        return invalid("The grid must be greater than 0");
    }
    if !(settings.rotation_step.is_finite() && (0.0..=360.0).contains(&settings.rotation_step)) {
        return invalid("The rotation step must lie between 0 and 360 degrees");
    }
    if !(settings.spacing.is_finite() && settings.spacing >= 0.0) {
        return invalid("The spacing must not be negative");
    }
    if !(settings.lead_length.is_finite() && settings.lead_length >= 0.0) {
        return invalid("The lead length must not be negative");
    }
    Ok(())
}

/// One board: its outer loop and the cut-outs in it.
#[derive(Debug, Clone)]
pub struct BoardShape {
    pub outer: Polygon,
    pub holes: Vec<Polygon>,
    pub bbox: Rect,
}

impl BoardShape {
    /// Is the point on the board, i.e. inside the outer loop and not in a cut-out?
    pub fn contains(&self, point: Point) -> bool {
        self.outer.contains(point)
            && !self
                .holes
                .iter()
                .any(|h| h.contains(point) && !on_outline(h, point))
    }

    /// Does the rectangle lie on the board? It may cover cut-outs partly
    /// (air gaps under a component, PLA-010), but not lie completely in one.
    pub fn contains_rect(&self, rect: &Rect) -> bool {
        self.outer.contains_rect(rect) && !self.holes.iter().any(|h| h.contains_rect(rect))
    }

    /// Does the rectangle touch the board at all?
    pub fn overlaps_rect(&self, rect: &Rect) -> bool {
        self.outer.overlaps_rect(rect) && !self.holes.iter().any(|h| h.contains_rect(rect))
    }

    pub fn area(&self) -> f64 {
        self.outer.area().abs() - self.holes.iter().map(|h| h.area().abs()).sum::<f64>()
    }

    pub fn centroid(&self) -> Point {
        self.outer.centroid()
    }
}

fn on_outline(polygon: &Polygon, point: Point) -> bool {
    let n = polygon.points.len();
    (0..n).any(|i| {
        let (a, b) = (polygon.points[i], polygon.points[(i + 1) % n]);
        let length = a.distance(b);
        length > EPS
            && ((b.x - a.x) * (point.y - a.y) - (b.y - a.y) * (point.x - a.x)).abs() / length < EPS
            && point.x >= a.x.min(b.x) - EPS
            && point.x <= a.x.max(b.x) + EPS
            && point.y >= a.y.min(b.y) - EPS
            && point.y <= a.y.max(b.y) + EPS
    })
}

/// The separate boards: loops of the outline at even nesting depth, each
/// with the loops directly inside it as cut-outs. An island in a cut-out is
/// a board of its own.
pub fn boards_of(board: &Board) -> Vec<BoardShape> {
    let loops: Vec<&Polygon> = board.outlines.iter().filter(|p| p.is_valid()).collect();
    let parents: Vec<Vec<usize>> = loops
        .iter()
        .enumerate()
        .map(|(i, polygon)| {
            loops
                .iter()
                .enumerate()
                .filter(|(j, other)| {
                    *j != i && other.area().abs() > polygon.area().abs() && polygon.inside(other)
                })
                .map(|(j, _)| j)
                .collect()
        })
        .collect();
    let depth = |i: usize| parents[i].len();
    (0..loops.len())
        .filter(|&i| depth(i) % 2 == 0)
        .map(|i| {
            let holes = (0..loops.len())
                .filter(|&j| depth(j) == depth(i) + 1 && parents[j].contains(&i))
                .map(|j| loops[j].clone())
                .collect();
            BoardShape {
                outer: loops[i].clone(),
                holes,
                bbox: loops[i].bbox,
            }
        })
        .collect()
}

fn figures_of(board: &Board, states: &[State]) -> Figures {
    let mut nets: HashMap<&str, Vec<Point>> = HashMap::new();
    for (fp, state) in board.footprints.iter().zip(states) {
        for pad in &fp.pads {
            if let Some(net) = pad.net.as_deref().filter(|n| !n.is_empty()) {
                let local = local_point(fp, pad.position, state.side);
                nets.entry(net)
                    .or_default()
                    .push(state.position + local.rotate(state.rotation));
            }
        }
    }
    let mut names: Vec<&&str> = nets.keys().collect();
    names.sort();
    let lists: Vec<Vec<Point>> = names.iter().map(|name| nets[**name].clone()).collect();
    metrics::figures(&lists)
}

/// A point in local coordinates of a footprint on ``side``: mirrored if that
/// is not the side the footprint was read on.
fn local_point(fp: &Footprint, point: Point, side: Side) -> Point {
    if side == fp.side {
        point
    } else {
        point.mirror_y()
    }
}

/// Courtyard in local coordinates of a footprint on ``side``.
fn local_courtyard(fp: &Footprint, side: Side) -> Rect {
    if side == fp.side {
        fp.courtyard
    } else {
        fp.courtyard.mirror_y()
    }
}

/// Orientation KiCad gives a footprint at ``rotation`` when it flips it left/right.
fn flipped_rotation(rotation: f64) -> f64 {
    normalize_angle(180.0 - rotation)
}

/// Does the field ``DT_Side`` allow the footprint on ``side``? Without the field, yes.
fn rule_allows(fp: &Footprint, side: Side) -> bool {
    match fp.side_rule {
        None | Some(SideRule::Both) => true,
        Some(SideRule::Top) => side == Side::Top,
        Some(SideRule::Bottom) => side == Side::Bottom,
    }
}

/// Sides a footprint may end on, its own first.
///
/// The field ``DT_Side`` decides if it is set, also for through-hole
/// footprints (PLA-027). Without it an SMD footprint may change sides only if
/// flipping is switched on; a through-hole footprint never (PLA-021).
fn allowed_sides(fp: &Footprint, settings: &Settings) -> Vec<Side> {
    let own = fp.side;
    if !settings.can_flip {
        return vec![own];
    }
    match fp.side_rule {
        Some(SideRule::Top) => vec![Side::Top],
        Some(SideRule::Bottom) => vec![Side::Bottom],
        Some(SideRule::Both) => vec![own, own.other()],
        None if settings.flip && !fp.tht => vec![own, own.other()],
        None => vec![own],
    }
}

fn snap(value: f64, grid: f64) -> f64 {
    (value / grid).round() * grid
}

fn normalized_path(path: &str) -> String {
    path.trim_matches('/').to_string()
}

/// Does the source of a placement rule name this footprint?
fn source_matches(fp: &Footprint, kind: SourceKind, source: &str) -> bool {
    match kind {
        SourceKind::Sheet => fp.sheet.as_deref().is_some_and(|sheet| {
            let sheet = normalized_path(sheet);
            let source = normalized_path(source);
            !source.is_empty()
                && (sheet == source || sheet.rsplit('/').next() == Some(source.as_str()))
        }),
        SourceKind::Group => fp.groups.iter().any(|group| group == source),
        SourceKind::ComponentClass | SourceKind::DesignBlock => false,
    }
}

impl<'a> Placer<'a> {
    fn new(
        board: &'a Board,
        settings: &'a Settings,
        boards: Vec<BoardShape>,
        original: &[State],
    ) -> Self {
        let fps = board.footprints.as_slice();
        let n = fps.len();
        let rects = fps
            .iter()
            .zip(original)
            .map(|(fp, s)| local_courtyard(fp, s.side).transformed(s.position, s.rotation))
            .collect();
        let step = settings.grid * (0.5 / settings.grid).ceil().max(1.0);
        let mut placer = Placer {
            board,
            settings,
            fps,
            boards,
            role: vec![Role::Fixed; n],
            bound: vec![None; n],
            areas: vec![Vec::new(); n],
            keepouts: board
                .rule_areas
                .iter()
                .enumerate()
                .filter(|(_, area)| area.keepout_footprints && area.polygon.is_valid())
                .map(|(i, _)| i)
                .collect(),
            sides: Vec::with_capacity(n),
            options: Vec::with_capacity(n),
            state: original.to_vec(),
            rects,
            active: vec![true; n],
            failed: vec![false; n],
            nets: Vec::new(),
            fp_nets: vec![Vec::new(); n],
            net_cost: Vec::new(),
            groups: Vec::new(),
            fp_groups: vec![Vec::new(); n],
            group_cost: Vec::new(),
            side_cost: vec![0.0; n],
            step,
        };
        for fp in fps {
            let sides = allowed_sides(fp, settings);
            let options = sides
                .iter()
                .flat_map(|&side| {
                    let start = if side == fp.side {
                        fp.rotation
                    } else {
                        flipped_rotation(fp.rotation)
                    };
                    rotations(start, settings.rotation_step)
                        .into_iter()
                        .map(move |rotation| (side, rotation))
                })
                .collect();
            placer.sides.push(sides);
            placer.options.push(options);
        }
        for (i, fp) in fps.iter().enumerate() {
            placer.bound[i] = placer.boards.iter().position(|b| b.contains(fp.position));
            placer.areas[i] = board
                .rule_areas
                .iter()
                .enumerate()
                .filter(|(_, area)| {
                    area.polygon.is_valid()
                        && area
                            .placement
                            .as_ref()
                            .is_some_and(|p| source_matches(fp, p.kind, &p.source))
                })
                .map(|(k, _)| k)
                .collect();
        }
        placer
    }

    /// Is the courtyard of the footprint completely outside every board (PLA-002)?
    fn is_unplaced(&self, i: usize) -> bool {
        !self.boards.iter().any(|b| b.overlaps_rect(&self.rects[i]))
    }

    /// Chooses the footprints to place (PLA-001) and those kept for their
    /// tracks (PLA-005). Marks them movable.
    fn select_scope(&mut self) -> (Vec<usize>, Vec<usize>) {
        let selection: std::collections::HashSet<&str> =
            self.settings.selection.iter().map(String::as_str).collect();
        let mut scope = Vec::new();
        let mut kept = Vec::new();
        for (i, fp) in self.fps.iter().enumerate() {
            if fp.locked {
                continue; // PLA-003
            }
            let wanted = match self.settings.scope {
                Scope::Selection => selection.contains(fp.id.as_str()),
                Scope::Unplaced => self.is_unplaced(i),
                Scope::Unlocked | Scope::UnlockedOwnBoard => true,
            };
            if !wanted {
                continue; // PLA-004
            }
            if fp.routed && self.settings.routed == RoutedPolicy::Keep {
                kept.push(i);
                continue;
            }
            scope.push(i);
        }
        for &i in &scope {
            self.role[i] = Role::Movable;
            self.active[i] = false;
        }
        self.build_costs();
        (scope, kept)
    }

    /// Footprints that count for the wire length: movable ones and those on a board.
    fn counts_for_cost(&self, i: usize) -> bool {
        self.role[i] == Role::Movable || !self.is_unplaced(i)
    }

    fn build_costs(&mut self) {
        let mut by_name: HashMap<&str, usize> = HashMap::new();
        let mut nets: Vec<Net> = Vec::new();
        for (i, fp) in self.fps.iter().enumerate() {
            if !self.counts_for_cost(i) {
                continue;
            }
            for (k, pad) in fp.pads.iter().enumerate() {
                let Some(name) = pad.net.as_deref().filter(|n| !n.is_empty()) else {
                    continue;
                };
                let index = *by_name.entry(name).or_insert_with(|| {
                    nets.push(Net {
                        weight: self.board.nets.get(name).map_or(1.0, |info| info.weight),
                        pins: Vec::new(),
                    });
                    nets.len() - 1
                });
                nets[index].pins.push((i, k));
            }
        }
        // Only nets that connect a movable footprint with another footprint matter.
        nets.retain(|net| {
            net.weight > 0.0
                && net.pins.iter().any(|(i, _)| self.role[*i] == Role::Movable)
                && net.pins.iter().any(|(i, _)| *i != net.pins[0].0)
        });
        for (index, net) in nets.iter().enumerate() {
            let mut members: Vec<usize> = net.pins.iter().map(|(i, _)| *i).collect();
            members.dedup();
            for i in members {
                if self.fp_nets[i].last() != Some(&index) {
                    self.fp_nets[i].push(index);
                }
            }
        }
        self.nets = nets;
        self.net_cost = (0..self.nets.len()).map(|k| self.hpwl(k)).collect();

        let mut groups: HashMap<String, Vec<usize>> = HashMap::new();
        for (i, fp) in self.fps.iter().enumerate() {
            if !self.counts_for_cost(i) {
                continue;
            }
            if let Some(sheet) = fp.sheet.as_deref().map(normalized_path) {
                if !sheet.is_empty() {
                    groups.entry(format!("sheet:{sheet}")).or_default().push(i);
                }
            }
            for group in &fp.groups {
                groups.entry(format!("group:{group}")).or_default().push(i);
            }
        }
        let mut keys: Vec<String> = groups.keys().cloned().collect();
        keys.sort();
        for key in keys {
            let members = &groups[&key];
            if members.len() >= 2 && members.iter().any(|&i| self.role[i] == Role::Movable) {
                let index = self.groups.len();
                for &i in members {
                    self.fp_groups[i].push(index);
                }
                self.groups.push(members.clone());
            }
        }
        self.group_cost = (0..self.groups.len()).map(|g| self.spread(g)).collect();
        self.side_cost = (0..self.fps.len()).map(|i| self.side_penalty(i)).collect();
    }

    /// Cost of the side the footprint is on (PLA-029). Only footprints that
    /// may choose their side pay it.
    fn side_penalty(&self, i: usize) -> f64 {
        match self.settings.preferred_side {
            Some(preferred)
                if self.role[i] == Role::Movable
                    && self.sides[i].len() > 1
                    && self.state[i].side != preferred =>
            {
                self.settings.weights.side
            }
            _ => 0.0,
        }
    }

    /// Does the footprint count for the costs of the others right now?
    fn pulls(&self, i: usize) -> bool {
        self.active[i] && !self.failed[i]
    }

    fn pad_position(&self, i: usize, pad: usize) -> Point {
        let s = self.state[i];
        let fp = &self.fps[i];
        s.position + local_point(fp, fp.pads[pad].position, s.side).rotate(s.rotation)
    }

    /// Half perimeter of the pads of a net, weighted.
    fn hpwl(&self, net: usize) -> f64 {
        let net = &self.nets[net];
        // Footprints not placed yet do not pull the others.
        let points: Vec<Point> = net
            .pins
            .iter()
            .filter(|&&(i, _)| self.pulls(i))
            .map(|&(i, k)| self.pad_position(i, k))
            .collect();
        Rect::bounding(&points).map_or(0.0, |r| net.weight * (r.width() + r.height()))
    }

    /// Sum of the distances of the members of a group from their centre.
    fn spread(&self, group: usize) -> f64 {
        let centers: Vec<Point> = self.groups[group]
            .iter()
            .filter(|&&i| self.pulls(i))
            .map(|&i| self.rects[i].center())
            .collect();
        if centers.len() < 2 {
            return 0.0;
        }
        let n = centers.len() as f64;
        let center = Point::new(
            centers.iter().map(|p| p.x).sum::<f64>() / n,
            centers.iter().map(|p| p.y).sum::<f64>() / n,
        );
        centers.iter().map(|p| p.distance(center)).sum()
    }

    fn total_cost(&self) -> f64 {
        let w = &self.settings.weights;
        w.wirelength * self.net_cost.iter().sum::<f64>()
            + w.grouping * self.group_cost.iter().sum::<f64>()
            + self.side_cost.iter().sum::<f64>()
    }

    /// Costs of the nets and groups of one footprint at its current state.
    fn local_cost(&self, i: usize) -> f64 {
        let w = &self.settings.weights;
        w.wirelength * self.fp_nets[i].iter().map(|&k| self.hpwl(k)).sum::<f64>()
            + w.grouping
                * self.fp_groups[i]
                    .iter()
                    .map(|&g| self.spread(g))
                    .sum::<f64>()
            + self.side_penalty(i)
    }

    /// Recomputes the costs that depend on some footprints and returns the change.
    fn update_costs(&mut self, moved: &[usize]) -> f64 {
        let w = &self.settings.weights;
        let mut nets: Vec<usize> = moved
            .iter()
            .flat_map(|&i| self.fp_nets[i].clone())
            .collect();
        nets.sort_unstable();
        nets.dedup();
        let mut groups: Vec<usize> = moved
            .iter()
            .flat_map(|&i| self.fp_groups[i].clone())
            .collect();
        groups.sort_unstable();
        groups.dedup();
        let mut delta = 0.0;
        for k in nets {
            let cost = self.hpwl(k);
            delta += w.wirelength * (cost - self.net_cost[k]);
            self.net_cost[k] = cost;
        }
        for g in groups {
            let cost = self.spread(g);
            delta += w.grouping * (cost - self.group_cost[g]);
            self.group_cost[g] = cost;
        }
        for &i in moved {
            let cost = self.side_penalty(i);
            delta += cost - self.side_cost[i];
            self.side_cost[i] = cost;
        }
        delta
    }

    fn set_state(&mut self, i: usize, state: State) {
        self.state[i] = state;
        self.rects[i] =
            local_courtyard(&self.fps[i], state.side).transformed(state.position, state.rotation);
    }

    /// Do two footprints compete for the same room? THT footprints occupy
    /// both sides (PLA-013).
    fn share_side(&self, i: usize, j: usize) -> bool {
        self.state[i].side == self.state[j].side || self.fps[i].tht || self.fps[j].tht
    }

    /// Does footprint ``i`` keep all rules at its current state? Footprints in
    /// ``ignore`` do not count as obstacles.
    fn legal(&self, i: usize, ignore: &[usize]) -> bool {
        let fp = &self.fps[i];
        let rect = self.rects[i];
        let side = self.state[i].side;
        // On a side it may lie on (PLA-021, PLA-027).
        if !self.sides[i].contains(&side) {
            return false;
        }
        // On its board (PLA-007), or on any board if it lies outside all.
        let on_board = match self.bound[i] {
            Some(b) => self.boards[b].contains_rect(&rect),
            None => self.boards.iter().any(|b| b.contains_rect(&rect)),
        };
        if !on_board {
            return false;
        }
        // In its placement area (PLA-020).
        if !self.areas[i].is_empty()
            && !self.areas[i]
                .iter()
                .any(|&k| self.board.rule_areas[k].polygon.contains_rect(&rect))
        {
            return false;
        }
        // Not in a keep-out area (PLA-012).
        for &k in &self.keepouts {
            let area = &self.board.rule_areas[k];
            let applies = fp.tht || area.sides.contains(&side);
            if applies && area.polygon.overlaps_rect(&rect) {
                return false;
            }
        }
        // Not higher than the height areas of its side allow (PLA-025, PLA-026).
        // The leads of a through-hole footprint must fit under the areas of
        // the other side.
        for area in &self.board.height_areas {
            if !area.polygon.overlaps_rect(&rect) {
                continue;
            }
            let height = if area.side == side {
                fp.height
            } else if fp.tht {
                Some(self.settings.lead_length)
            } else {
                continue;
            };
            match height {
                Some(height) if height <= area.max_height + EPS => {}
                _ => return false,
            }
        }
        // No overlap with other courtyards, keeping the spacing (PLA-011).
        let grown = rect.inflate(self.settings.spacing / 2.0);
        for j in 0..self.fps.len() {
            if j == i || !self.active[j] || ignore.contains(&j) || !self.share_side(i, j) {
                continue;
            }
            if grown.overlaps(&self.rects[j].inflate(self.settings.spacing / 2.0)) {
                return false;
            }
        }
        true
    }

    /// Region in which the footprint may end up.
    fn region(&self, i: usize) -> Rect {
        let mut region = match self.bound[i] {
            Some(b) => self.boards[b].bbox,
            None => {
                let corners: Vec<Point> = self
                    .boards
                    .iter()
                    .flat_map(|b| [b.bbox.min, b.bbox.max])
                    .collect();
                Rect::bounding(&corners).expect("at least one board")
            }
        };
        if !self.areas[i].is_empty() {
            // Any of the matching areas will do.
            let corners: Vec<Point> = self.areas[i]
                .iter()
                .flat_map(|&k| {
                    let b = self.board.rule_areas[k].polygon.bbox;
                    [b.min, b.max]
                })
                .collect();
            let area = Rect::bounding(&corners).expect("at least one area");
            region = Rect::new(
                Point::new(region.min.x.max(area.min.x), region.min.y.max(area.min.y)),
                Point::new(region.max.x.min(area.max.x), region.max.y.min(area.max.y)),
            );
        }
        region
    }

    /// Point the footprint should get close to.
    fn target(&self, i: usize) -> Point {
        if self.bound[i].is_some() {
            return self.fps[i].position;
        }
        let mut sum = Point::new(0.0, 0.0);
        let mut count = 0.0;
        for &k in &self.fp_nets[i] {
            for &(j, pad) in &self.nets[k].pins {
                if j != i && self.pulls(j) {
                    sum = sum + self.pad_position(j, pad);
                    count += 1.0;
                }
            }
        }
        if count > 0.0 {
            return Point::new(sum.x / count, sum.y / count);
        }
        if let Some(&k) = self.areas[i].first() {
            return self.board.rule_areas[k].polygon.centroid();
        }
        let largest = self
            .boards
            .iter()
            .max_by(|a, b| a.area().total_cmp(&b.area()))
            .expect("at least one board");
        largest.centroid()
    }

    /// Start placement. Returns the footprints without a legal position.
    fn start_placement(
        &mut self,
        scope: &[usize],
        deadline: Instant,
        started: Instant,
        progress: ProgressSink,
    ) -> Vec<(usize, &'static str)> {
        let grid = self.settings.grid;
        let mut order = scope.to_vec();
        // Footprints with an area first, then the big ones.
        order.sort_by(|&a, &b| {
            self.areas[a]
                .is_empty()
                .cmp(&self.areas[b].is_empty())
                .then(
                    self.fps[b]
                        .courtyard
                        .area()
                        .total_cmp(&self.fps[a].courtyard.area()),
                )
                .then(a.cmp(&b))
        });
        // Keep footprints that already lie at a legal position.
        let mut rest = Vec::new();
        for &i in &order {
            let original = self.state[i];
            let snapped = State {
                position: Point::new(
                    snap(original.position.x, grid),
                    snap(original.position.y, grid),
                ),
                rotation: original.rotation,
                side: original.side,
            };
            self.set_state(i, snapped);
            if self.legal(i, &[]) {
                self.active[i] = true;
                self.update_costs(&[i]);
            } else {
                self.set_state(i, original);
                rest.push(i);
            }
        }
        let mut failed: Vec<(usize, &'static str)> = Vec::new();
        let total = rest.len() as u64;
        for (done, i) in rest.into_iter().enumerate() {
            progress(Progress {
                phase: "start",
                done: done as u64,
                total,
                seconds: started.elapsed().as_secs_f64(),
            });
            match self.find_place(i, deadline) {
                Search::Found => self.active[i] = true,
                Search::NoSpace => failed.push((i, "no_space")),
                Search::Timeout => failed.push((i, "time_limit")),
            }
        }
        // Footprints without a place stay where they were and keep their room.
        for &(i, _) in &failed {
            self.mark_failed(i);
        }
        // Their room may collide with footprints placed before. Those search
        // again until every placed footprint keeps the rules.
        for _ in 0..=scope.len() {
            let mut changed = false;
            for &i in scope {
                if self.failed[i] || self.legal(i, &[]) {
                    continue;
                }
                changed = true;
                self.active[i] = false;
                self.update_costs(&[i]);
                let outcome = self.find_place(i, deadline);
                if outcome != Search::Found {
                    let original = self.fps[i].position;
                    self.set_state(
                        i,
                        State {
                            position: original,
                            rotation: self.fps[i].rotation,
                            side: self.fps[i].side,
                        },
                    );
                    self.mark_failed(i);
                    failed.push((
                        i,
                        if outcome == Search::Timeout {
                            "time_limit"
                        } else {
                            "no_space"
                        },
                    ));
                } else {
                    self.active[i] = true;
                }
            }
            if !changed {
                break;
            }
        }
        failed
    }

    fn mark_failed(&mut self, i: usize) {
        self.active[i] = true;
        self.failed[i] = true;
        self.update_costs(&[i]);
    }

    /// Searches with the coarse step first and with the full grid if that finds nothing.
    fn find_place(&mut self, i: usize, deadline: Instant) -> Search {
        let outcome = self.search(i, self.step, deadline);
        if outcome == Search::NoSpace && self.step > self.settings.grid + EPS {
            return self.search(i, self.settings.grid, deadline);
        }
        outcome
    }

    /// Searches the best free position in rings around the target point.
    fn search(&mut self, i: usize, step: f64, deadline: Instant) -> Search {
        let original = self.state[i];
        let grid = self.settings.grid;
        let region = self.region(i);
        if region.width() < 0.0 || region.height() < 0.0 {
            return Search::NoSpace;
        }
        let target = self.target(i);
        let center = Point::new(snap(target.x, grid), snap(target.y, grid));
        let reach = region
            .corners()
            .iter()
            .map(|c| (c.x - center.x).abs().max((c.y - center.y).abs()))
            .fold(0.0, f64::max);
        let rings = (reach / step).ceil() as i64 + 1;
        let options = self.options[i].clone();
        let mut best: Option<(f64, State)> = None;
        let mut found_at = None;
        // Counts for the costs of its nets while it is being tried.
        self.active[i] = true;
        let extent = self.fps[i].courtyard; // mirroring keeps its size
        let half = extent.width().max(extent.height());
        let mut timed_out = false;
        for ring in 0..=rings {
            if let Some(found) = found_at {
                if ring > found + 2 {
                    break;
                }
            }
            if Instant::now() >= deadline {
                timed_out = true;
                break;
            }
            for (dx, dy) in ring_offsets(ring) {
                let position = Point::new(
                    snap(center.x + dx as f64 * step, grid),
                    snap(center.y + dy as f64 * step, grid),
                );
                if !region.inflate(half).contains(position) {
                    continue;
                }
                for &(side, rotation) in &options {
                    self.set_state(
                        i,
                        State {
                            position,
                            rotation,
                            side,
                        },
                    );
                    if !self.legal(i, &[]) {
                        continue;
                    }
                    let cost = self.local_cost(i);
                    if best.as_ref().is_none_or(|(c, _)| cost < *c) {
                        best = Some((cost, self.state[i]));
                    }
                    found_at.get_or_insert(ring);
                }
            }
        }
        match best {
            Some((_, state)) => {
                self.set_state(i, state);
                self.update_costs(&[i]);
                Search::Found
            }
            None => {
                self.set_state(i, original);
                self.active[i] = false;
                self.update_costs(&[i]);
                if timed_out {
                    Search::Timeout
                } else {
                    Search::NoSpace
                }
            }
        }
    }

    /// Simulated annealing over the placed footprints. Returns the number of steps.
    fn anneal(
        &mut self,
        placed: &[usize],
        deadline: Instant,
        started: Instant,
        progress: ProgressSink,
    ) -> u64 {
        if placed.is_empty() {
            return 0;
        }
        let total = self
            .settings
            .iterations
            .unwrap_or_else(|| (placed.len() as u64 * 400).clamp(2_000, 200_000));
        if total == 0 {
            return 0;
        }
        let mut rng = Rng(self.settings.seed ^ 0xD1B5_4A32_D192_ED03);
        let span = self
            .boards
            .iter()
            .map(|b| b.bbox.width().max(b.bbox.height()))
            .fold(0.0, f64::max);
        // Sampling moves footprints; the start placement is restored afterwards.
        let start = self.state.clone();
        let mut temperature = self.start_temperature(placed, &mut rng, span);
        for &i in placed {
            self.set_state(i, start[i]);
        }
        self.update_costs(placed);
        if temperature <= 0.0 {
            return 0;
        }
        let start_temperature = temperature;
        let cooling = (1e-3f64).powf(1.0 / total as f64);
        let mut cost = self.total_cost();
        let mut best_cost = cost;
        let mut best = self.state.clone();
        let mut done = 0;
        for step in 0..total {
            if step % 128 == 0 {
                if Instant::now() >= deadline {
                    break;
                }
                if step % 1024 == 0 {
                    progress(Progress {
                        phase: "optimise",
                        done: step,
                        total,
                        seconds: started.elapsed().as_secs_f64(),
                    });
                }
            }
            done = step + 1;
            let reach = (span * temperature / start_temperature).max(self.settings.grid);
            if let Some(delta) = self.try_move(placed, &mut rng, reach, temperature) {
                cost += delta;
                if cost < best_cost - 1e-9 {
                    best_cost = cost;
                    best.clone_from(&self.state);
                }
            }
            temperature *= cooling;
        }
        if best != self.state {
            for &i in placed {
                self.set_state(i, best[i]);
            }
            self.update_costs(placed);
        }
        done
    }

    fn start_temperature(&mut self, placed: &[usize], rng: &mut Rng, span: f64) -> f64 {
        // Average rise of cost of some random moves, accepted all.
        let mut rises = Vec::new();
        for _ in 0..(placed.len() * 4).clamp(20, 200) {
            if let Some(delta) = self.try_move(placed, rng, span / 4.0, f64::INFINITY) {
                if delta > 0.0 {
                    rises.push(delta);
                }
            }
        }
        if rises.is_empty() {
            1.0
        } else {
            rises.iter().sum::<f64>() / rises.len() as f64
        }
    }

    /// One step: move, rotate or swap. Returns the change of cost if accepted.
    fn try_move(
        &mut self,
        placed: &[usize],
        rng: &mut Rng,
        reach: f64,
        temperature: f64,
    ) -> Option<f64> {
        let grid = self.settings.grid;
        let i = placed[rng.below(placed.len())];
        let kind = rng.unit();
        let moved: Vec<usize>;
        let previous: Vec<State>;
        if kind < 0.2 && placed.len() >= 2 {
            let j = placed[rng.below(placed.len())];
            if j == i {
                return None;
            }
            previous = vec![self.state[i], self.state[j]];
            moved = vec![i, j];
            self.set_state(
                i,
                State {
                    position: previous[1].position,
                    ..previous[0]
                },
            );
            self.set_state(
                j,
                State {
                    position: previous[0].position,
                    ..previous[1]
                },
            );
            let fits = self.legal(i, &[j]) && self.legal(j, &[i]) && !self.collide(i, j);
            if !fits {
                self.set_state(i, previous[0]);
                self.set_state(j, previous[1]);
                return None;
            }
        } else if kind < 0.4 && self.options[i].len() > self.sides[i].len() {
            // Rotate on the current side.
            let side = self.state[i].side;
            let options: Vec<f64> = self.options[i]
                .iter()
                .filter(|(s, _)| *s == side)
                .map(|&(_, r)| r)
                .collect();
            let rotation = options[rng.below(options.len())];
            previous = vec![self.state[i]];
            moved = vec![i];
            self.set_state(
                i,
                State {
                    rotation,
                    ..previous[0]
                },
            );
            if !self.legal(i, &[]) {
                self.set_state(i, previous[0]);
                return None;
            }
        } else if kind < 0.5 && self.sides[i].len() > 1 {
            // Flip in place, as KiCad does it left/right (PLA-021).
            let flipped = self.flipped_state(i)?;
            previous = vec![self.state[i]];
            moved = vec![i];
            self.set_state(i, flipped);
            if !self.legal(i, &[]) {
                self.set_state(i, previous[0]);
                return None;
            }
        } else {
            previous = vec![self.state[i]];
            moved = vec![i];
            let p = previous[0].position;
            let position = Point::new(
                snap(p.x + (rng.unit() * 2.0 - 1.0) * reach, grid),
                snap(p.y + (rng.unit() * 2.0 - 1.0) * reach, grid),
            );
            if position == p {
                return None;
            }
            self.set_state(
                i,
                State {
                    position,
                    ..previous[0]
                },
            );
            if !self.legal(i, &[]) {
                self.set_state(i, previous[0]);
                return None;
            }
        }
        let delta = self.update_costs(&moved);
        if delta <= 0.0 || rng.unit() < (-delta / temperature).exp() {
            Some(delta)
        } else {
            for (&k, &state) in moved.iter().zip(&previous) {
                self.set_state(k, state);
            }
            self.update_costs(&moved);
            None
        }
    }

    /// The footprint flipped in place, if the other side allows the angle
    /// the flip gives. With a rotation step that does not divide 360 it may not.
    fn flipped_state(&self, i: usize) -> Option<State> {
        let state = State {
            position: self.state[i].position,
            rotation: flipped_rotation(self.state[i].rotation),
            side: self.state[i].side.other(),
        };
        self.options[i]
            .iter()
            .any(|&(s, r)| s == state.side && (normalize_angle(r) - state.rotation).abs() < 1e-6)
            .then_some(state)
    }

    fn collide(&self, i: usize, j: usize) -> bool {
        let half = self.settings.spacing / 2.0;
        self.share_side(i, j)
            && self.rects[i]
                .inflate(half)
                .overlaps(&self.rects[j].inflate(half))
    }
}

/// Rotations a footprint may take: its own plus the steps (PLA-022).
fn rotations(current: f64, step: f64) -> Vec<f64> {
    if step <= 0.0 || step >= 360.0 {
        return vec![current];
    }
    let count = ((360.0 / step) - 1e-9).ceil().max(1.0) as usize;
    (0..count)
        .map(|k| normalize_angle(current + k as f64 * step))
        .collect()
}

/// Grid offsets on the square ring at Chebyshev distance ``ring``.
fn ring_offsets(ring: i64) -> Vec<(i64, i64)> {
    if ring == 0 {
        return vec![(0, 0)];
    }
    let mut offsets = Vec::with_capacity(8 * ring as usize);
    for k in -ring..ring {
        offsets.push((k, -ring));
        offsets.push((ring, k));
        offsets.push((-k, ring));
        offsets.push((-ring, -k));
    }
    // Closest points first.
    offsets.sort_by_key(|(x, y)| x * x + y * y);
    offsets
}

#[cfg(test)]
mod tests;
