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
//! @relation(PLA-001, PLA-002, PLA-003, PLA-004, PLA-005, PLA-007, PLA-011, PLA-012, PLA-013, PLA-020, PLA-021, PLA-022, PLA-023, PLA-025, PLA-026, PLA-030, PLA-034, PLA-036, PLA-037, PLA-042, PLA-043, scope=file)

use crate::geometry::{normalize_angle, Point, Polygon, Rect, EPS};
use crate::metrics::{self, Figures};
use crate::model::{
    Board, Footprint, PlaceRequest, RoutedPolicy, Scope, Settings, Side, SourceKind,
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
}

/// A footprint of the scope that the core did not move, and why.
#[derive(Debug, Clone, Serialize)]
pub struct Skipped {
    pub id: String,
    pub reference: String,
    /// ``no_space``: no position keeps all rules (PLA-042).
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
    boards: Vec<Polygon>,
    role: Vec<Role>,
    /// Board the footprint must stay on (PLA-007), ``None`` for any board.
    bound: Vec<Option<usize>>,
    /// Rule areas the footprint must lie in, one of them is enough (PLA-020).
    areas: Vec<Vec<usize>>,
    keepouts: Vec<usize>,
    rotations: Vec<Vec<f64>>,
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
    step: f64,
}

/// Places the footprints of a request.
pub fn place(request: &PlaceRequest) -> Result<PlaceResult, PlaceError> {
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
    if scope.is_empty() {
        notes.push(Note {
            code: "nothing_to_place".into(),
            detail: String::new(),
        });
    }
    let unplaced_ids = placer.start_placement(&scope);
    let placed: Vec<usize> = scope
        .iter()
        .copied()
        .filter(|i| !unplaced_ids.contains(i))
        .collect();
    let deadline = started + Duration::from_secs_f64(settings.time_limit.max(0.0));
    let iterations = placer.anneal(&placed, deadline);

    let placements = placed
        .iter()
        .filter(|&&i| {
            placer.state[i].position.distance(original[i].position) > EPS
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
                side: fp.side,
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
        unplaced: skipped(&unplaced_ids, "no_space"),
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
    Ok(())
}

/// The separate boards: loops of the outline that are not cut-outs of another loop.
pub fn boards_of(board: &Board) -> Vec<Polygon> {
    let loops: Vec<&Polygon> = board.outlines.iter().filter(|p| p.is_valid()).collect();
    loops
        .iter()
        .enumerate()
        .filter(|(i, polygon)| {
            let depth = loops
                .iter()
                .enumerate()
                .filter(|(j, other)| {
                    j != i && other.area().abs() > polygon.area().abs() && polygon.inside(other)
                })
                .count();
            depth % 2 == 0
        })
        .map(|(_, polygon)| (*polygon).clone())
        .collect()
}

fn figures_of(board: &Board, states: &[State]) -> Figures {
    let mut nets: HashMap<&str, Vec<Point>> = HashMap::new();
    for (fp, state) in board.footprints.iter().zip(states) {
        for pad in &fp.pads {
            if let Some(net) = pad.net.as_deref().filter(|n| !n.is_empty()) {
                nets.entry(net)
                    .or_default()
                    .push(state.position + pad.position.rotate(state.rotation));
            }
        }
    }
    let mut names: Vec<&&str> = nets.keys().collect();
    names.sort();
    let lists: Vec<Vec<Point>> = names.iter().map(|name| nets[**name].clone()).collect();
    metrics::figures(&lists)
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
        boards: Vec<Polygon>,
        original: &[State],
    ) -> Self {
        let fps = board.footprints.as_slice();
        let n = fps.len();
        let rects = fps
            .iter()
            .zip(original)
            .map(|(fp, s)| fp.courtyard.transformed(s.position, s.rotation))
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
            rotations: Vec::with_capacity(n),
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
            step,
        };
        for fp in fps {
            placer
                .rotations
                .push(rotations(fp.rotation, settings.rotation_step));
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
    }

    /// Does the footprint count for the costs of the others right now?
    fn pulls(&self, i: usize) -> bool {
        self.active[i] && !self.failed[i]
    }

    fn pad_position(&self, i: usize, pad: usize) -> Point {
        let s = self.state[i];
        s.position + self.fps[i].pads[pad].position.rotate(s.rotation)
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
        delta
    }

    fn set_state(&mut self, i: usize, state: State) {
        self.state[i] = state;
        self.rects[i] = self.fps[i]
            .courtyard
            .transformed(state.position, state.rotation);
    }

    /// Do two footprints compete for the same room? THT footprints occupy
    /// both sides (PLA-013).
    fn share_side(&self, i: usize, j: usize) -> bool {
        let (a, b) = (&self.fps[i], &self.fps[j]);
        a.side == b.side || a.tht || b.tht
    }

    /// Does footprint ``i`` keep all rules at its current state? Footprints in
    /// ``ignore`` do not count as obstacles.
    fn legal(&self, i: usize, ignore: &[usize]) -> bool {
        let fp = &self.fps[i];
        let rect = self.rects[i];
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
            let applies = fp.tht || area.sides.contains(&fp.side);
            if applies && area.polygon.overlaps_rect(&rect) {
                return false;
            }
        }
        // Not higher than the height areas of its side allow (PLA-025, PLA-026).
        for area in &self.board.height_areas {
            if area.side == fp.side && area.polygon.overlaps_rect(&rect) {
                match fp.height {
                    Some(height) if height <= area.max_height + EPS => {}
                    _ => return false,
                }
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
        if let Some(&k) = self.areas[i].first() {
            let area = self.board.rule_areas[k].polygon.bbox;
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
            .max_by(|a, b| a.area().abs().total_cmp(&b.area().abs()))
            .expect("at least one board");
        largest.centroid()
    }

    /// Start placement. Returns the footprints without a legal position.
    fn start_placement(&mut self, scope: &[usize]) -> Vec<usize> {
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
        let mut failed = Vec::new();
        for i in rest {
            if self.search(i) {
                self.active[i] = true;
            } else {
                failed.push(i);
            }
        }
        // Footprints without a place stay where they were and keep their room.
        for &i in &failed {
            self.active[i] = true;
            self.failed[i] = true;
        }
        failed
    }

    /// Searches the best free position in rings around the target point.
    fn search(&mut self, i: usize) -> bool {
        let original = self.state[i];
        let grid = self.settings.grid;
        let step = self.step;
        let region = self.region(i);
        if region.width() < 0.0 || region.height() < 0.0 {
            return false;
        }
        let target = self.target(i);
        let center = Point::new(snap(target.x, grid), snap(target.y, grid));
        let reach = region
            .corners()
            .iter()
            .map(|c| (c.x - center.x).abs().max((c.y - center.y).abs()))
            .fold(0.0, f64::max);
        let rings = (reach / step).ceil() as i64 + 1;
        let rotations = self.rotations[i].clone();
        let mut best: Option<(f64, State)> = None;
        let mut found_at = None;
        // Counts for the costs of its nets while it is being tried.
        self.active[i] = true;
        let extent = self.fps[i].courtyard;
        let half = extent.width().max(extent.height());
        for ring in 0..=rings {
            if let Some(found) = found_at {
                if ring > found + 2 {
                    break;
                }
            }
            for (dx, dy) in ring_offsets(ring) {
                let position = Point::new(
                    snap(center.x + dx as f64 * step, grid),
                    snap(center.y + dy as f64 * step, grid),
                );
                if !region.inflate(half).contains(position) {
                    continue;
                }
                for &rotation in &rotations {
                    self.set_state(i, State { position, rotation });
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
                true
            }
            None => {
                self.set_state(i, original);
                self.active[i] = false;
                self.update_costs(&[i]);
                false
            }
        }
    }

    /// Simulated annealing over the placed footprints. Returns the number of steps.
    fn anneal(&mut self, placed: &[usize], deadline: Instant) -> u64 {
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
        let mut temperature = self.start_temperature(placed, &mut rng, span);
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
            if step % 128 == 0 && Instant::now() >= deadline {
                break;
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
                    rotation: previous[0].rotation,
                },
            );
            self.set_state(
                j,
                State {
                    position: previous[0].position,
                    rotation: previous[1].rotation,
                },
            );
            let fits = self.legal(i, &[j]) && self.legal(j, &[i]) && !self.collide(i, j);
            if !fits {
                self.set_state(i, previous[0]);
                self.set_state(j, previous[1]);
                return None;
            }
        } else if kind < 0.4 && self.rotations[i].len() > 1 {
            let options = &self.rotations[i];
            let rotation = options[rng.below(options.len())];
            previous = vec![self.state[i]];
            moved = vec![i];
            self.set_state(
                i,
                State {
                    position: previous[0].position,
                    rotation,
                },
            );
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
                    rotation: previous[0].rotation,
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
    let count = (360.0 / step).round().max(1.0) as usize;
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
