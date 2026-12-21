//! Tests of the placement with small boards.

use super::*;
use crate::model::{HeightArea, Pad, Placement as AreaPlacement, RuleArea};

fn square(x: f64, y: f64, size: f64) -> Polygon {
    Polygon::new(vec![
        Point::new(x, y),
        Point::new(x + size, y),
        Point::new(x + size, y + size),
        Point::new(x, y + size),
    ])
}

fn fp(id: &str, x: f64, y: f64, w: f64, h: f64) -> Footprint {
    Footprint {
        id: id.into(),
        reference: id.to_uppercase(),
        position: Point::new(x, y),
        rotation: 0.0,
        side: Side::Top,
        locked: false,
        tht: false,
        courtyard: Rect::new(Point::new(-w / 2.0, -h / 2.0), Point::new(w / 2.0, h / 2.0)),
        pads: Vec::new(),
        sheet: None,
        groups: Vec::new(),
        height: None,
        routed: false,
        side_rule: None,
    }
}

fn pad(x: f64, y: f64, net: &str) -> Pad {
    Pad {
        position: Point::new(x, y),
        net: Some(net.into()),
    }
}

fn board(size: f64, footprints: Vec<Footprint>) -> Board {
    Board {
        outlines: vec![square(0.0, 0.0, size)],
        footprints,
        rule_areas: Vec::new(),
        height_areas: Vec::new(),
        nets: HashMap::new(),
    }
}

fn settings(scope: Scope) -> Settings {
    Settings {
        scope,
        iterations: Some(3_000),
        ..Settings::default()
    }
}

fn run(board: Board, settings: Settings) -> (PlaceRequest, PlaceResult) {
    let request = PlaceRequest { board, settings };
    let result = place(&request).expect("placement runs");
    (request, result)
}

/// Positions of all footprints after applying the result.
fn final_states(request: &PlaceRequest, result: &PlaceResult) -> Vec<State> {
    request
        .board
        .footprints
        .iter()
        .map(
            |fp| match result.placements.iter().find(|p| p.id == fp.id) {
                Some(p) => State {
                    position: Point::new(p.position[0], p.position[1]),
                    rotation: p.rotation,
                    side: p.side,
                },
                None => State {
                    position: fp.position,
                    rotation: fp.rotation,
                    side: fp.side,
                },
            },
        )
        .collect()
}

fn rect_of(request: &PlaceRequest, states: &[State], id: &str) -> Rect {
    let i = request
        .board
        .footprints
        .iter()
        .position(|f| f.id == id)
        .unwrap();
    local_courtyard(&request.board.footprints[i], states[i].side)
        .transformed(states[i].position, states[i].rotation)
}

/// Checks the rules for every placed footprint.
fn assert_rules(request: &PlaceRequest, result: &PlaceResult) {
    let states = final_states(request, result);
    let fps = &request.board.footprints;
    let spacing = request.settings.spacing;
    let boards = boards_of(&request.board);
    for p in &result.placements {
        let i = fps.iter().position(|f| f.id == p.id).unwrap();
        let rect = rect_of(request, &states, &p.id);
        assert!(
            boards.iter().any(|b| b.contains_rect(&rect)),
            "{} not on the board",
            p.reference
        );
        let grid = request.settings.grid;
        for value in p.position {
            assert!(
                ((value / grid).round() * grid - value).abs() < 1e-6,
                "{} off grid",
                p.reference
            );
        }
        for (j, other) in fps.iter().enumerate() {
            if j == i || !(states[j].side == states[i].side || other.tht || fps[i].tht) {
                continue;
            }
            let other_rect = rect_of(request, &states, &other.id);
            assert!(
                !rect
                    .inflate(spacing / 2.0)
                    .overlaps(&other_rect.inflate(spacing / 2.0)),
                "{} overlaps {}",
                p.reference,
                other.reference
            );
        }
    }
}

#[test]
fn unplaced_footprints_land_on_the_board() {
    let footprints = (0..6)
        .map(|k| fp(&format!("r{k}"), 50.0 + k as f64 * 3.0, 50.0, 2.0, 1.0))
        .collect();
    let (request, result) = run(board(20.0, footprints), settings(Scope::Unplaced));
    assert_eq!(result.placements.len(), 6);
    assert!(result.unplaced.is_empty());
    assert_rules(&request, &result);
    assert!(result
        .notes
        .iter()
        .any(|n| n.code == "routing_trial_skipped"));
}

#[test]
fn locked_and_other_footprints_stay() {
    let mut locked = fp("locked", 10.0, 10.0, 4.0, 4.0);
    locked.locked = true;
    let outside = fp("outside", 5.0, 5.0, 2.0, 2.0);
    let selected = fp("selected", 40.0, 40.0, 2.0, 2.0);
    let mut s = settings(Scope::Selection);
    s.selection = vec!["selected".into(), "locked".into()];
    let (request, result) = run(board(20.0, vec![locked, outside, selected]), s);
    let ids: Vec<&str> = result.placements.iter().map(|p| p.id.as_str()).collect();
    assert_eq!(ids, ["selected"]);
    assert_rules(&request, &result);
}

#[test]
fn already_placed_footprints_are_not_unplaced() {
    let on_board = fp("on", 10.0, 10.0, 2.0, 2.0);
    // Courtyard sticks over the edge: counts as placed (PLA-002).
    let over_edge = fp("edge", 20.0, 10.0, 2.0, 2.0);
    let (_, result) = run(
        board(20.0, vec![on_board, over_edge]),
        settings(Scope::Unplaced),
    );
    assert!(result.placements.is_empty());
    assert!(result.notes.iter().any(|n| n.code == "nothing_to_place"));
}

#[test]
fn keep_out_areas_stay_free() {
    let mut b = board(
        20.0,
        (0..4)
            .map(|k| fp(&format!("c{k}"), 40.0, k as f64 * 3.0, 2.0, 2.0))
            .collect(),
    );
    b.rule_areas.push(RuleArea {
        name: "keepout".into(),
        polygon: square(0.0, 0.0, 15.0),
        sides: vec![Side::Top],
        keepout_footprints: true,
        placement: None,
    });
    let (request, result) = run(b, settings(Scope::Unplaced));
    assert_eq!(result.placements.len(), 4);
    let states = final_states(&request, &result);
    for p in &result.placements {
        let rect = rect_of(&request, &states, &p.id);
        assert!(
            !square(0.0, 0.0, 15.0).overlaps_rect(&rect),
            "{} in the keep-out area",
            p.reference
        );
    }
    assert_rules(&request, &result);
}

#[test]
fn footprints_of_a_sheet_go_into_their_area() {
    let mut footprints = Vec::new();
    for k in 0..3 {
        let mut f = fp(&format!("p{k}"), 60.0, k as f64 * 3.0, 2.0, 2.0);
        f.sheet = Some("/Power/".into());
        footprints.push(f);
    }
    footprints.push(fp("other", 60.0, 20.0, 2.0, 2.0));
    let mut b = board(40.0, footprints);
    let area = square(25.0, 25.0, 12.0);
    b.rule_areas.push(RuleArea {
        name: "power".into(),
        polygon: area.clone(),
        sides: vec![Side::Top, Side::Bottom],
        keepout_footprints: false,
        placement: Some(AreaPlacement {
            kind: SourceKind::Sheet,
            source: "Power".into(),
        }),
    });
    let (request, result) = run(b, settings(Scope::Unplaced));
    let states = final_states(&request, &result);
    for k in 0..3 {
        assert!(area.contains_rect(&rect_of(&request, &states, &format!("p{k}"))));
    }
    assert_rules(&request, &result);
}

#[test]
fn footprints_stay_on_their_board() {
    let mut b = board(
        20.0,
        vec![fp("a", 35.0, 5.0, 2.0, 2.0), fp("b", 10.0, 10.0, 2.0, 2.0)],
    );
    b.outlines.push(square(30.0, 0.0, 10.0));
    // Connect both, so the optimisation would like them together.
    b.footprints[0].pads = vec![pad(0.0, 0.0, "N")];
    b.footprints[1].pads = vec![pad(0.0, 0.0, "N")];
    let (request, result) = run(b, settings(Scope::UnlockedOwnBoard));
    let states = final_states(&request, &result);
    assert!(square(30.0, 0.0, 10.0).contains_rect(&rect_of(&request, &states, "a")));
    assert!(square(0.0, 0.0, 20.0).contains_rect(&rect_of(&request, &states, "b")));
}

#[test]
fn cut_outs_are_not_boards() {
    let mut b = board(20.0, Vec::new());
    b.outlines.push(square(5.0, 5.0, 5.0));
    b.outlines.push(square(6.0, 6.0, 2.0));
    let boards = boards_of(&b);
    assert_eq!(boards.len(), 2, "outer board and island in the cut-out");
}

#[test]
fn height_areas_take_only_flat_footprints() {
    let mut tall = fp("tall", 50.0, 0.0, 2.0, 2.0);
    tall.height = Some(10.0);
    let mut flat = fp("flat", 50.0, 5.0, 2.0, 2.0);
    flat.height = Some(1.0);
    let unknown = fp("unknown", 50.0, 10.0, 2.0, 2.0);
    let mut b = board(20.0, vec![tall, flat, unknown]);
    // Only a strip on the right is free of the height limit.
    b.height_areas.push(HeightArea {
        polygon: square(0.0, 0.0, 14.0),
        side: Side::Top,
        max_height: 3.0,
    });
    let (request, result) = run(b, settings(Scope::Unplaced));
    let states = final_states(&request, &result);
    let limit = square(0.0, 0.0, 14.0);
    assert!(!limit.overlaps_rect(&rect_of(&request, &states, "tall")));
    assert!(!limit.overlaps_rect(&rect_of(&request, &states, "unknown")));
    assert_rules(&request, &result);
}

#[test]
fn through_hole_footprints_block_both_sides() {
    let mut tht = fp("tht", 5.0, 5.0, 8.0, 8.0);
    tht.locked = true;
    tht.tht = true;
    let mut bottom = fp("bottom", 30.0, 5.0, 4.0, 4.0);
    bottom.side = Side::Bottom;
    let (request, result) = run(board(10.0, vec![tht, bottom]), settings(Scope::Unplaced));
    // The board is 10 x 10, the THT part takes 8 x 8 plus spacing: no room left.
    assert_eq!(result.unplaced.len(), 1);
    assert_eq!(result.unplaced[0].reason, "no_space");
    assert!(final_states(&request, &result)[1].position == Point::new(30.0, 5.0));
}

#[test]
fn routed_footprints_are_kept() {
    let mut routed = fp("routed", 10.0, 10.0, 2.0, 2.0);
    routed.routed = true;
    let (_, result) = run(board(20.0, vec![routed]), settings(Scope::Unlocked));
    assert!(result.placements.is_empty());
    assert_eq!(result.kept.len(), 1);
    assert_eq!(result.kept[0].reason, "routed");
}

#[test]
fn connected_footprints_come_close() {
    // Two connected footprints at opposite corners of a big board.
    let mut a = fp("a", 5.0, 5.0, 2.0, 2.0);
    a.locked = true;
    a.pads = vec![pad(1.0, 0.0, "SIG")];
    let mut b = fp("b", 45.0, 45.0, 2.0, 2.0);
    b.pads = vec![pad(-1.0, 0.0, "SIG")];
    let (request, result) = run(board(50.0, vec![a, b]), settings(Scope::Unlocked));
    assert!(
        result.after.wirelength < result.before.wirelength / 4.0,
        "{:?}",
        result.after
    );
    assert_rules(&request, &result);
}

#[test]
fn crossings_are_resolved() {
    // Fixed anchors left and right, two movable parts connected across.
    let mut left_top = fp("lt", 2.0, 2.0, 2.0, 2.0);
    left_top.pads = vec![pad(0.0, 0.0, "A")];
    let mut left_bottom = fp("lb", 2.0, 18.0, 2.0, 2.0);
    left_bottom.pads = vec![pad(0.0, 0.0, "B")];
    for f in [&mut left_top, &mut left_bottom] {
        f.locked = true;
    }
    let mut a = fp("a", 15.0, 18.0, 2.0, 2.0);
    a.pads = vec![pad(0.0, 0.0, "A")];
    let mut b = fp("b", 15.0, 2.0, 2.0, 2.0);
    b.pads = vec![pad(0.0, 0.0, "B")];
    let (request, result) = run(
        board(20.0, vec![left_top, left_bottom, a, b]),
        settings(Scope::Unlocked),
    );
    assert_eq!(result.before.crossings, 1);
    assert_eq!(result.after.crossings, 0);
    assert_rules(&request, &result);
}

#[test]
fn same_seed_same_result() {
    let make = || {
        let mut footprints = Vec::new();
        for k in 0..8 {
            let mut f = fp(&format!("u{k}"), 60.0, k as f64 * 4.0, 3.0, 2.0);
            f.pads = vec![
                pad(-1.0, 0.0, &format!("N{}", k % 3)),
                pad(1.0, 0.0, &format!("N{}", (k + 1) % 3)),
            ];
            footprints.push(f);
        }
        board(30.0, footprints)
    };
    let (_, first) = run(make(), settings(Scope::Unplaced));
    let (_, second) = run(make(), settings(Scope::Unplaced));
    let positions = |r: &PlaceResult| {
        r.placements
            .iter()
            .map(|p| (p.id.clone(), p.position, p.rotation))
            .collect::<Vec<_>>()
    };
    assert_eq!(positions(&first), positions(&second));
}

#[test]
fn rotation_can_be_forbidden() {
    let mut footprints = Vec::new();
    for k in 0..5 {
        let mut f = fp(&format!("r{k}"), 60.0, k as f64 * 4.0, 4.0, 1.0);
        f.rotation = 90.0;
        f.pads = vec![pad(-1.5, 0.0, "X"), pad(1.5, 0.0, "Y")];
        footprints.push(f);
    }
    let mut s = settings(Scope::Unplaced);
    s.rotation_step = 0.0;
    let (_, result) = run(board(30.0, footprints), s);
    assert_eq!(result.placements.len(), 5);
    assert!(result.placements.iter().all(|p| p.rotation == 90.0));
}

#[test]
fn invalid_settings_are_rejected() {
    let mut s = settings(Scope::Unplaced);
    s.grid = 0.0;
    let request = PlaceRequest {
        board: board(10.0, Vec::new()),
        settings: s,
    };
    assert_eq!(place(&request).unwrap_err().code, "invalid_settings");
}

#[test]
fn ring_offsets_cover_the_ring() {
    assert_eq!(ring_offsets(0), vec![(0, 0)]);
    let ring = ring_offsets(2);
    assert_eq!(ring.len(), 16);
    assert!(ring.iter().all(|(x, y)| x.abs().max(y.abs()) == 2));
    assert_eq!(rotations(0.0, 90.0), vec![0.0, 90.0, 180.0, -90.0]);
}

#[test]
fn failed_footprints_keep_their_room() {
    // The big footprint fits nowhere and stays at (5, 5), covering the board.
    let big = fp("big", 5.0, 5.0, 20.0, 20.0);
    let small = fp("small", 0.0, 5.0, 2.0, 2.0);
    let (request, result) = run(board(10.0, vec![big, small]), settings(Scope::Unlocked));
    let unplaced: Vec<&str> = result.unplaced.iter().map(|u| u.id.as_str()).collect();
    assert!(unplaced.contains(&"big"));
    assert_rules(&request, &result);
}

#[test]
fn cut_outs_stay_free_and_islands_keep_their_footprints() {
    // A 20 x 20 board with a 10 x 10 cut-out and a 4 x 4 island inside it.
    let mut b = board(
        20.0,
        vec![
            fp("island", 10.0, 10.0, 1.0, 1.0),
            fp("new", 40.0, 40.0, 3.0, 3.0),
        ],
    );
    b.outlines.push(square(5.0, 5.0, 10.0));
    b.outlines.push(square(8.0, 8.0, 4.0));
    let boards = boards_of(&b);
    assert_eq!(boards.len(), 2);
    let (request, result) = run(b, settings(Scope::Unlocked));
    let states = final_states(&request, &result);
    assert!(square(8.0, 8.0, 4.0).contains_rect(&rect_of(&request, &states, "island")));
    // The new footprint cannot hide in the cut-out.
    let new = rect_of(&request, &states, "new");
    assert!(
        !square(5.0, 5.0, 10.0).contains_rect(&new) || square(8.0, 8.0, 4.0).contains_rect(&new)
    );
    assert_rules(&request, &result);
}

#[test]
fn fine_grid_is_searched_completely() {
    // Grid 0.25 mm on a 1 x 1 mm board; only x = 0.25 fits left of the keep-out.
    let mut b = board(1.0, vec![fp("tiny", 5.0, 5.0, 0.5, 0.5)]);
    b.rule_areas.push(RuleArea {
        name: String::new(),
        polygon: Polygon::new(vec![
            Point::new(0.55, -1.0),
            Point::new(2.0, -1.0),
            Point::new(2.0, 2.0),
            Point::new(0.55, 2.0),
        ]),
        sides: vec![Side::Top],
        keepout_footprints: true,
        placement: None,
    });
    let mut s = settings(Scope::Unplaced);
    s.grid = 0.25;
    s.spacing = 0.0;
    s.rotation_step = 0.0;
    let (_, result) = run(b, s);
    assert!(result.unplaced.is_empty(), "{:?}", result.unplaced);
    assert_eq!(result.placements[0].position[0], 0.25);
}

#[test]
fn every_matching_area_is_searched() {
    let mut big = fp("big", 60.0, 0.0, 4.0, 4.0);
    big.groups = vec!["G".into()];
    let mut b = board(40.0, vec![big]);
    for (x, size) in [(1.0, 2.0), (25.0, 10.0)] {
        b.rule_areas.push(RuleArea {
            name: String::new(),
            polygon: square(x, 1.0, size),
            sides: vec![Side::Top, Side::Bottom],
            keepout_footprints: false,
            placement: Some(AreaPlacement {
                kind: SourceKind::Group,
                source: "G".into(),
            }),
        });
    }
    let (request, result) = run(b, settings(Scope::Unplaced));
    assert!(result.unplaced.is_empty());
    let states = final_states(&request, &result);
    assert!(square(25.0, 1.0, 10.0).contains_rect(&rect_of(&request, &states, "big")));
}

#[test]
fn time_limit_is_reported() {
    let mut s = settings(Scope::Unplaced);
    s.time_limit = 0.0;
    let (_, result) = run(board(20.0, vec![fp("late", 40.0, 40.0, 2.0, 2.0)]), s);
    assert_eq!(result.unplaced[0].reason, "time_limit");
}

#[test]
fn odd_rotation_steps_keep_every_orientation() {
    assert_eq!(rotations(0.0, 270.0), vec![0.0, -90.0]);
    assert_eq!(rotations(0.0, 110.0).len(), 4);
}

/// Two footprints that only fit if one of them goes to the bottom side.
fn crowded_board(first: Footprint, second: Footprint) -> Board {
    board(10.0, vec![first, second])
}

fn big(id: &str) -> Footprint {
    fp(id, 40.0, 40.0, 8.0, 8.0)
}

#[test]
fn flipping_is_off_by_default() {
    let (_, result) = run(crowded_board(big("a"), big("b")), settings(Scope::Unplaced));
    assert_eq!(result.placements.len(), 1);
    assert_eq!(result.unplaced.len(), 1);
    assert!(result.placements.iter().all(|p| !p.flipped));
}

#[test]
fn smd_footprints_flip_when_allowed() {
    let mut s = settings(Scope::Unplaced);
    s.flip = true;
    let (request, result) = run(crowded_board(big("a"), big("b")), s);
    assert_eq!(result.placements.len(), 2, "{:?}", result.unplaced);
    let sides: Vec<Side> = result.placements.iter().map(|p| p.side).collect();
    assert!(sides.contains(&Side::Top) && sides.contains(&Side::Bottom));
    assert!(result.placements.iter().any(|p| p.flipped));
    assert_rules(&request, &result);
}

#[test]
fn through_hole_footprints_flip_only_with_their_own_permission() {
    let mut s = settings(Scope::Unplaced);
    s.flip = true;
    let mut a = big("a");
    a.tht = true;
    let mut b = big("b");
    b.tht = true;
    let (_, result) = run(crowded_board(a.clone(), b.clone()), s.clone());
    assert!(result.placements.iter().all(|p| !p.flipped));
    // DT_Side = bottom moves a THT footprint to the bottom side even with
    // flipping switched off (PLA-027).
    s.flip = false;
    a.side_rule = Some(SideRule::Bottom);
    let (_, result) = run(board(20.0, vec![a]), s);
    assert_eq!(result.placements.len(), 1);
    assert_eq!(result.placements[0].side, Side::Bottom);
    assert!(result.placements[0].flipped);
}

#[test]
fn side_rule_top_keeps_footprints_on_top() {
    let mut s = settings(Scope::Unplaced);
    s.flip = true;
    let mut a = big("a");
    a.side_rule = Some(SideRule::Top);
    let mut b = big("b");
    b.side_rule = Some(SideRule::Top);
    let (_, result) = run(crowded_board(a, b), s);
    assert_eq!(result.placements.len(), 1);
    assert_eq!(result.placements[0].side, Side::Top);
}

#[test]
/// @relation(PLA-029, scope=function)
fn preferred_side_wins_when_there_is_room() {
    let mut s = settings(Scope::Unplaced);
    s.flip = true;
    s.preferred_side = Some(Side::Bottom);
    let footprints = (0..3)
        .map(|k| fp(&format!("r{k}"), 50.0 + k as f64 * 3.0, 50.0, 2.0, 1.0))
        .collect();
    let (request, result) = run(board(20.0, footprints), s);
    assert_eq!(result.placements.len(), 3);
    assert!(result
        .placements
        .iter()
        .all(|p| p.side == Side::Bottom && p.flipped));
    assert_rules(&request, &result);
}

#[test]
fn flipped_pads_are_mirrored() {
    // Pad at local (0, 1) on top lies at (0, -1) after the flip.
    let mut a = fp("a", 40.0, 40.0, 2.0, 4.0);
    a.pads = vec![pad(0.0, 1.0, "N")];
    let f = &a;
    assert_eq!(
        local_point(f, f.pads[0].position, Side::Bottom),
        Point::new(0.0, -1.0)
    );
    let mirrored = local_courtyard(f, Side::Bottom);
    assert_eq!(
        mirrored,
        Rect::new(Point::new(-1.0, -2.0), Point::new(1.0, 2.0))
    );
    assert_eq!(flipped_rotation(30.0), 150.0);
}

#[test]
fn flip_unavailable_is_reported() {
    let mut s = settings(Scope::Unplaced);
    s.can_flip = false;
    let mut a = big("a");
    a.side_rule = Some(SideRule::Bottom);
    let (_, result) = run(board(20.0, vec![a]), s);
    assert!(result.placements.iter().all(|p| !p.flipped));
    assert!(result
        .notes
        .iter()
        .any(|n| n.code == "flip_unavailable" && n.detail == "A"));
}

#[test]
fn leads_of_through_hole_footprints_respect_the_other_side() {
    let mut s = settings(Scope::Unplaced);
    s.lead_length = 1.5;
    let mut b = board(20.0, vec![]);
    // The whole bottom side allows only 1 mm: no room for the leads.
    b.height_areas.push(HeightArea {
        polygon: square(0.0, 0.0, 20.0),
        side: Side::Bottom,
        max_height: 1.0,
    });
    let mut t = fp("t", 40.0, 40.0, 2.0, 2.0);
    t.tht = true;
    t.height = Some(5.0);
    b.footprints.push(t);
    let mut smd = fp("s", 45.0, 40.0, 2.0, 2.0);
    smd.height = Some(5.0);
    b.footprints.push(smd);
    let (_, result) = run(b.clone(), s.clone());
    let placed: Vec<&str> = result.placements.iter().map(|p| p.id.as_str()).collect();
    assert_eq!(placed, ["s"]);
    s.lead_length = 0.8;
    let (_, result) = run(b, s);
    assert_eq!(result.placements.len(), 2);
}

#[test]
fn negative_lead_length_is_rejected() {
    let mut s = settings(Scope::Unplaced);
    s.lead_length = -1.0;
    let error = place(&PlaceRequest {
        board: board(20.0, vec![]),
        settings: s,
    })
    .unwrap_err();
    assert_eq!(error.code, "invalid_settings");
}

#[test]
fn flipped_angles_stay_in_the_options_of_their_side() {
    // A step of 270 degrees does not divide 360: top allows 0 and 270,
    // bottom 180 and 90. Flipping 270 would give 270 on the bottom side.
    let mut s = settings(Scope::Unplaced);
    s.flip = true;
    s.rotation_step = 270.0;
    let b = board(20.0, vec![fp("a", 10.0, 10.0, 2.0, 1.0)]);
    let original = vec![State {
        position: Point::new(10.0, 10.0),
        rotation: 0.0,
        side: Side::Top,
    }];
    let boards = boards_of(&b);
    let mut placer = Placer::new(&b, &s, boards, &original);
    let flipped = placer.flipped_state(0).expect("0 degrees flips to 180");
    assert_eq!((flipped.side, flipped.rotation), (Side::Bottom, 180.0));
    placer.set_state(
        0,
        State {
            rotation: 270.0,
            ..original[0]
        },
    );
    assert_eq!(placer.flipped_state(0), None);
}
