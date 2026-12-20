//! Plane geometry for the placement: points, rectangles and polygons.
//!
//! All lengths are millimetres. The coordinate system is the one of KiCad:
//! x to the right, y downwards, angles in degrees counter-clockwise as shown
//! on screen.
//!
//! @relation(PLA-010, PLA-011, PLA-012, PLA-020, scope=file)

use serde::Deserialize;

/// Tolerance for comparisons of lengths (1 nm).
pub const EPS: f64 = 1e-6;

/// A point or vector.
#[derive(Debug, Clone, Copy, PartialEq, Deserialize)]
#[serde(from = "[f64; 2]")]
pub struct Point {
    pub x: f64,
    pub y: f64,
}

impl From<[f64; 2]> for Point {
    fn from([x, y]: [f64; 2]) -> Self {
        Self { x, y }
    }
}

impl Point {
    pub const fn new(x: f64, y: f64) -> Self {
        Self { x, y }
    }

    pub fn distance(self, other: Point) -> f64 {
        (self.x - other.x).hypot(self.y - other.y)
    }

    /// Rotates around the origin like KiCad does (``VECTOR2::Rotate``).
    pub fn rotate(self, degrees: f64) -> Point {
        let (sin, cos) = sin_cos(degrees);
        Point {
            x: self.y * sin + self.x * cos,
            y: self.y * cos - self.x * sin,
        }
    }

    /// Mirrors at the x axis. Local coordinates of a footprint flipped to the
    /// other side of the board, whichever direction KiCad flips it in: the
    /// direction only changes the orientation.
    pub fn mirror_y(self) -> Point {
        Point::new(self.x, -self.y)
    }
}

impl std::ops::Add for Point {
    type Output = Point;
    fn add(self, other: Point) -> Point {
        Point::new(self.x + other.x, self.y + other.y)
    }
}

impl std::ops::Sub for Point {
    type Output = Point;
    fn sub(self, other: Point) -> Point {
        Point::new(self.x - other.x, self.y - other.y)
    }
}

/// Sine and cosine, exact for multiples of 90 degrees.
fn sin_cos(degrees: f64) -> (f64, f64) {
    let normalized = degrees.rem_euclid(360.0);
    for (angle, sin, cos) in [
        (0.0, 0.0, 1.0),
        (90.0, 1.0, 0.0),
        (180.0, 0.0, -1.0),
        (270.0, -1.0, 0.0),
        (360.0, 0.0, 1.0),
    ] {
        if (normalized - angle).abs() < 1e-9 {
            return (sin, cos);
        }
    }
    normalized.to_radians().sin_cos()
}

/// Normalises an angle to the range (-180, 180] as KiCad shows it.
pub fn normalize_angle(degrees: f64) -> f64 {
    let mut angle = degrees.rem_euclid(360.0);
    if angle > 180.0 + 1e-9 {
        angle -= 360.0;
    }
    if angle.abs() < 1e-9 {
        0.0
    } else {
        angle
    }
}

/// Axis-aligned rectangle.
#[derive(Debug, Clone, Copy, PartialEq, Deserialize)]
pub struct Rect {
    pub min: Point,
    pub max: Point,
}

impl Rect {
    pub fn new(min: Point, max: Point) -> Self {
        Self {
            min: Point::new(min.x.min(max.x), min.y.min(max.y)),
            max: Point::new(min.x.max(max.x), min.y.max(max.y)),
        }
    }

    pub fn width(&self) -> f64 {
        self.max.x - self.min.x
    }

    pub fn height(&self) -> f64 {
        self.max.y - self.min.y
    }

    pub fn area(&self) -> f64 {
        self.width() * self.height()
    }

    pub fn center(&self) -> Point {
        Point::new(
            (self.min.x + self.max.x) / 2.0,
            (self.min.y + self.max.y) / 2.0,
        )
    }

    pub fn corners(&self) -> [Point; 4] {
        [
            self.min,
            Point::new(self.max.x, self.min.y),
            self.max,
            Point::new(self.min.x, self.max.y),
        ]
    }

    /// Grows the rectangle on every side.
    pub fn inflate(&self, by: f64) -> Rect {
        Rect {
            min: Point::new(self.min.x - by, self.min.y - by),
            max: Point::new(self.max.x + by, self.max.y + by),
        }
    }

    /// Do the interiors of both rectangles overlap? Touching edges do not count.
    pub fn overlaps(&self, other: &Rect) -> bool {
        self.min.x < other.max.x - EPS
            && other.min.x < self.max.x - EPS
            && self.min.y < other.max.y - EPS
            && other.min.y < self.max.y - EPS
    }

    pub fn contains(&self, point: Point) -> bool {
        point.x >= self.min.x - EPS
            && point.x <= self.max.x + EPS
            && point.y >= self.min.y - EPS
            && point.y <= self.max.y + EPS
    }

    /// The rectangle mirrored at the x axis (see [`Point::mirror_y`]).
    pub fn mirror_y(&self) -> Rect {
        Rect::new(self.min.mirror_y(), self.max.mirror_y())
    }

    /// Bounding box of this rectangle after rotating it around the origin and
    /// moving it to ``origin``.
    pub fn transformed(&self, origin: Point, degrees: f64) -> Rect {
        let corners = self.corners().map(|corner| origin + corner.rotate(degrees));
        Rect::bounding(&corners).expect("four corners")
    }

    /// Bounding box of some points.
    pub fn bounding(points: &[Point]) -> Option<Rect> {
        let first = *points.first()?;
        let mut rect = Rect {
            min: first,
            max: first,
        };
        for point in &points[1..] {
            rect.min.x = rect.min.x.min(point.x);
            rect.min.y = rect.min.y.min(point.y);
            rect.max.x = rect.max.x.max(point.x);
            rect.max.y = rect.max.y.max(point.y);
        }
        Some(rect)
    }
}

/// A simple closed polygon given by its corners.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(from = "Vec<Point>")]
pub struct Polygon {
    pub points: Vec<Point>,
    pub bbox: Rect,
}

impl From<Vec<Point>> for Polygon {
    fn from(points: Vec<Point>) -> Self {
        Polygon::new(points)
    }
}

impl Polygon {
    pub fn new(points: Vec<Point>) -> Self {
        let bbox = Rect::bounding(&points).unwrap_or(Rect {
            min: Point::new(0.0, 0.0),
            max: Point::new(0.0, 0.0),
        });
        Self { points, bbox }
    }

    pub fn from_rect(rect: Rect) -> Self {
        Self::new(rect.corners().to_vec())
    }

    pub fn is_valid(&self) -> bool {
        self.points.len() >= 3 && self.area().abs() > EPS
    }

    /// Signed area (shoelace formula).
    pub fn area(&self) -> f64 {
        let n = self.points.len();
        (0..n)
            .map(|i| {
                let a = self.points[i];
                let b = self.points[(i + 1) % n];
                a.x * b.y - b.x * a.y
            })
            .sum::<f64>()
            / 2.0
    }

    /// Centre of gravity of the area, or of the corners for a degenerate polygon.
    pub fn centroid(&self) -> Point {
        let area = self.area();
        let n = self.points.len();
        if area.abs() < EPS || n < 3 {
            return self.bbox.center();
        }
        let (mut x, mut y) = (0.0, 0.0);
        for i in 0..n {
            let a = self.points[i];
            let b = self.points[(i + 1) % n];
            let cross = a.x * b.y - b.x * a.y;
            x += (a.x + b.x) * cross;
            y += (a.y + b.y) * cross;
        }
        Point::new(x / (6.0 * area), y / (6.0 * area))
    }

    fn edges(&self) -> impl Iterator<Item = (Point, Point)> + '_ {
        let n = self.points.len();
        (0..n).map(move |i| (self.points[i], self.points[(i + 1) % n]))
    }

    /// Is the point inside the polygon? Points on the edge count as inside.
    pub fn contains(&self, point: Point) -> bool {
        if !self.bbox.contains(point) {
            return false;
        }
        let mut inside = false;
        for (a, b) in self.edges() {
            if point_on_segment(point, a, b) {
                return true;
            }
            if (a.y > point.y) != (b.y > point.y) {
                let x = a.x + (point.y - a.y) * (b.x - a.x) / (b.y - a.y);
                if point.x < x {
                    inside = !inside;
                }
            }
        }
        inside
    }

    /// Does the rectangle lie completely inside the polygon?
    pub fn contains_rect(&self, rect: &Rect) -> bool {
        if rect.min.x < self.bbox.min.x - EPS
            || rect.min.y < self.bbox.min.y - EPS
            || rect.max.x > self.bbox.max.x + EPS
            || rect.max.y > self.bbox.max.y + EPS
        {
            return false;
        }
        if !rect.corners().iter().all(|corner| self.contains(*corner)) {
            return false;
        }
        // An edge running through the open interior cuts a piece out of the
        // rectangle, also a notch whose corners lie on the rectangle's edge.
        // Edges along the rectangle's edge do not count.
        !self.edge_enters(rect)
    }

    /// Do the interiors of the polygon and the rectangle overlap?
    pub fn overlaps_rect(&self, rect: &Rect) -> bool {
        if !self.bbox.overlaps(rect) {
            return false;
        }
        let inner = rect.inflate(-EPS);
        if inner.width() <= 0.0 || inner.height() <= 0.0 {
            return false;
        }
        self.contains(inner.center()) || self.edge_enters(rect)
    }

    /// Does an edge of the polygon touch the open interior of the rectangle?
    fn edge_enters(&self, rect: &Rect) -> bool {
        let inner = rect.inflate(-EPS);
        if inner.width() <= 0.0 || inner.height() <= 0.0 {
            return false;
        }
        self.edges().any(|(a, b)| segment_meets_rect(a, b, &inner))
    }

    /// Does this polygon lie completely inside the other one?
    pub fn inside(&self, other: &Polygon) -> bool {
        self.points.iter().all(|point| other.contains(*point))
    }
}

fn cross(o: Point, a: Point, b: Point) -> f64 {
    (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
}

fn point_on_segment(p: Point, a: Point, b: Point) -> bool {
    let length = a.distance(b);
    if length < EPS {
        return p.distance(a) < EPS;
    }
    (cross(a, b, p) / length).abs() < EPS
        && p.x >= a.x.min(b.x) - EPS
        && p.x <= a.x.max(b.x) + EPS
        && p.y >= a.y.min(b.y) - EPS
        && p.y <= a.y.max(b.y) + EPS
}

/// Does the segment touch the closed rectangle (Liang-Barsky clipping)?
fn segment_meets_rect(a: Point, b: Point, rect: &Rect) -> bool {
    let (dx, dy) = (b.x - a.x, b.y - a.y);
    let mut t0: f64 = 0.0;
    let mut t1: f64 = 1.0;
    for (p, q) in [
        (-dx, a.x - rect.min.x),
        (dx, rect.max.x - a.x),
        (-dy, a.y - rect.min.y),
        (dy, rect.max.y - a.y),
    ] {
        if p == 0.0 {
            if q < 0.0 {
                return false;
            }
        } else {
            let t = q / p;
            if p < 0.0 {
                t0 = t0.max(t);
            } else {
                t1 = t1.min(t);
            }
            if t0 > t1 {
                return false;
            }
        }
    }
    true
}

/// Do two segments cross each other at a point inside both of them?
/// Touching at an end point or running along each other does not count.
pub fn segments_cross_properly(a: Point, b: Point, c: Point, d: Point) -> bool {
    let d1 = cross(c, d, a);
    let d2 = cross(c, d, b);
    let d3 = cross(a, b, c);
    let d4 = cross(a, b, d);
    let scale = (a.distance(b) * c.distance(d)).max(EPS);
    let tol = EPS * scale.sqrt();
    ((d1 > tol && d2 < -tol) || (d1 < -tol && d2 > tol))
        && ((d3 > tol && d4 < -tol) || (d3 < -tol && d4 > tol))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn square(size: f64) -> Polygon {
        Polygon::new(vec![
            Point::new(0.0, 0.0),
            Point::new(size, 0.0),
            Point::new(size, size),
            Point::new(0.0, size),
        ])
    }

    /// An L-shaped board: a 10x10 square without its upper right quarter.
    fn l_shape() -> Polygon {
        Polygon::new(vec![
            Point::new(0.0, 0.0),
            Point::new(5.0, 0.0),
            Point::new(5.0, 5.0),
            Point::new(10.0, 5.0),
            Point::new(10.0, 10.0),
            Point::new(0.0, 10.0),
        ])
    }

    #[test]
    fn rotation_follows_kicad() {
        // KiCad: a point to the right of the origin ends up above it (y
        // negative) after rotating by 90 degrees.
        let p = Point::new(1.0, 0.0).rotate(90.0);
        assert_eq!(p, Point::new(0.0, -1.0));
        let q = Point::new(1.0, 2.0).rotate(-90.0).rotate(90.0);
        assert!(q.distance(Point::new(1.0, 2.0)) < 1e-12);
    }

    #[test]
    fn angles_are_normalized() {
        assert_eq!(normalize_angle(270.0), -90.0);
        assert_eq!(normalize_angle(-180.0), 180.0);
        assert_eq!(normalize_angle(360.0), 0.0);
    }

    #[test]
    fn rectangle_overlap_ignores_touching() {
        let a = Rect::new(Point::new(0.0, 0.0), Point::new(1.0, 1.0));
        let b = Rect::new(Point::new(1.0, 0.0), Point::new(2.0, 1.0));
        let c = Rect::new(Point::new(0.5, 0.5), Point::new(2.0, 2.0));
        assert!(!a.overlaps(&b));
        assert!(a.overlaps(&c));
    }

    #[test]
    fn transformed_rect_swaps_sides() {
        let r = Rect::new(Point::new(-2.0, -1.0), Point::new(2.0, 1.0));
        let t = r.transformed(Point::new(10.0, 10.0), 90.0);
        assert!((t.width() - 2.0).abs() < 1e-12);
        assert!((t.height() - 4.0).abs() < 1e-12);
        assert_eq!(t.center(), Point::new(10.0, 10.0));
    }

    #[test]
    fn point_in_polygon() {
        let l = l_shape();
        assert!(l.contains(Point::new(2.0, 2.0)));
        assert!(l.contains(Point::new(0.0, 0.0)));
        assert!(!l.contains(Point::new(7.0, 2.0)));
        assert!(l.contains(Point::new(7.0, 7.0)));
    }

    #[test]
    fn rect_inside_concave_polygon() {
        let l = l_shape();
        let inside = Rect::new(Point::new(1.0, 6.0), Point::new(9.0, 9.0));
        let across_notch = Rect::new(Point::new(4.0, 4.0), Point::new(6.0, 6.0));
        let all_corners_inside = Rect::new(Point::new(1.0, 1.0), Point::new(9.0, 9.0));
        assert!(l.contains_rect(&inside));
        assert!(!l.contains_rect(&across_notch));
        // All four corners lie inside, but the notch cuts the rectangle.
        assert!(!l.contains_rect(&all_corners_inside));
        assert!(
            square(10.0).contains_rect(&Rect::new(Point::new(0.0, 0.0), Point::new(10.0, 10.0)))
        );
    }

    #[test]
    fn rect_overlapping_polygon() {
        let s = square(4.0);
        assert!(s.overlaps_rect(&Rect::new(Point::new(3.0, 3.0), Point::new(5.0, 5.0))));
        assert!(s.overlaps_rect(&Rect::new(Point::new(-1.0, -1.0), Point::new(5.0, 5.0))));
        assert!(s.overlaps_rect(&Rect::new(Point::new(1.0, 1.0), Point::new(2.0, 2.0))));
        assert!(!s.overlaps_rect(&Rect::new(Point::new(4.0, 0.0), Point::new(5.0, 4.0))));
        assert!(!s.overlaps_rect(&Rect::new(Point::new(6.0, 6.0), Point::new(7.0, 7.0))));
        // A thin bar crossing the polygon with no corner inside it.
        let bar = Rect::new(Point::new(-1.0, 1.0), Point::new(5.0, 2.0));
        assert!(s.overlaps_rect(&bar));
    }

    #[test]
    fn centroid_and_area() {
        let s = square(2.0);
        assert!((s.area().abs() - 4.0).abs() < 1e-12);
        assert_eq!(s.centroid(), Point::new(1.0, 1.0));
    }

    #[test]
    fn crossing_segments() {
        let o = Point::new(0.0, 0.0);
        assert!(segments_cross_properly(
            o,
            Point::new(2.0, 2.0),
            Point::new(0.0, 2.0),
            Point::new(2.0, 0.0)
        ));
        // Shared end point is not a crossing.
        assert!(!segments_cross_properly(
            o,
            Point::new(2.0, 2.0),
            o,
            Point::new(2.0, 0.0)
        ));
        // Parallel segments do not cross.
        assert!(!segments_cross_properly(
            o,
            Point::new(2.0, 0.0),
            Point::new(0.0, 1.0),
            Point::new(2.0, 1.0)
        ));
    }
}
