//! Figures of a placement: minimum wire length and ratsnest crossings (PLA-043).
//!
//! The minimum length of a net is the length of the minimum spanning tree
//! over its pads, the same figure the ratsnest of KiCad shows (as in
//! DiggerRouter SIG-019).
//!
//! @relation(PLA-030, PLA-031, PLA-043, scope=file)

use crate::geometry::{segments_cross_properly, Point};
use serde::Serialize;

/// Figures of one state of the board.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Figures {
    /// Sum of the minimum lengths of all nets in mm.
    pub wirelength: f64,
    /// Number of crossing ratsnest lines of different nets.
    pub crossings: u64,
}

/// Edges of the minimum spanning tree over some points (Prim, O(n²)).
pub fn spanning_tree(points: &[Point]) -> Vec<(Point, Point)> {
    let n = points.len();
    if n < 2 {
        return Vec::new();
    }
    let mut in_tree = vec![false; n];
    let mut best = vec![f64::INFINITY; n];
    let mut parent = vec![0usize; n];
    let mut edges = Vec::with_capacity(n - 1);
    best[0] = 0.0;
    for _ in 0..n {
        let mut next = usize::MAX;
        for i in 0..n {
            if !in_tree[i] && (next == usize::MAX || best[i] < best[next]) {
                next = i;
            }
        }
        in_tree[next] = true;
        if next != 0 {
            edges.push((points[parent[next]], points[next]));
        }
        for i in 0..n {
            if !in_tree[i] {
                let d = points[next].distance(points[i]);
                if d < best[i] {
                    best[i] = d;
                    parent[i] = next;
                }
            }
        }
    }
    edges
}

/// Figures for nets given as lists of pad positions.
pub fn figures(nets: &[Vec<Point>]) -> Figures {
    let trees: Vec<Vec<(Point, Point)>> = nets.iter().map(|pads| spanning_tree(pads)).collect();
    let wirelength = trees.iter().flatten().map(|(a, b)| a.distance(*b)).sum();
    let mut edges: Vec<(usize, Point, Point)> = Vec::new();
    for (net, tree) in trees.iter().enumerate() {
        edges.extend(tree.iter().map(|(a, b)| (net, *a, *b)));
    }
    // Sweep along x so that only edges whose x ranges overlap are compared.
    edges.sort_by(|a, b| a.1.x.min(a.2.x).total_cmp(&b.1.x.min(b.2.x)));
    let mut crossings = 0;
    for i in 0..edges.len() {
        let (net_a, a1, a2) = edges[i];
        let max_x = a1.x.max(a2.x);
        for &(net_b, b1, b2) in &edges[i + 1..] {
            if b1.x.min(b2.x) > max_x {
                break;
            }
            if net_a != net_b && segments_cross_properly(a1, a2, b1, b2) {
                crossings += 1;
            }
        }
    }
    Figures {
        wirelength,
        crossings,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spanning_tree_of_a_square() {
        let points = [
            Point::new(0.0, 0.0),
            Point::new(1.0, 0.0),
            Point::new(1.0, 1.0),
            Point::new(0.0, 1.0),
        ];
        let tree = spanning_tree(&points);
        assert_eq!(tree.len(), 3);
        let length: f64 = tree.iter().map(|(a, b)| a.distance(*b)).sum();
        assert!((length - 3.0).abs() < 1e-12);
    }

    #[test]
    fn crossing_nets_are_counted() {
        let a = vec![Point::new(0.0, 0.0), Point::new(2.0, 2.0)];
        let b = vec![Point::new(0.0, 2.0), Point::new(2.0, 0.0)];
        let c = vec![Point::new(5.0, 0.0), Point::new(6.0, 0.0)];
        let f = figures(&[a, b, c]);
        assert_eq!(f.crossings, 1);
        assert!((f.wirelength - (2.0 * 8f64.sqrt() + 1.0)).abs() < 1e-9);
    }

    #[test]
    fn single_pads_have_no_length() {
        let f = figures(&[vec![Point::new(1.0, 1.0)], vec![]]);
        assert_eq!(f.wirelength, 0.0);
        assert_eq!(f.crossings, 0);
    }
}
