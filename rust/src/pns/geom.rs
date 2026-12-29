// PNS (push-and-shove) vectoriel, portage de l'architecture KiCad (GPL).
// Cœur en coordonnées ENTIÈRES nanomètres (i64), comme VECTOR2I de KiCad :
// bit-exact avec l'oracle C++ visé. Conversion f64 mm <-> i64 nm UNIQUEMENT
// à la frontière (entrées/sorties pyfunction).

pub const NM_PER_MM: f64 = 1_000_000.0;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Default)]
pub struct V2 {
    pub x: i64,
    pub y: i64,
} // nanomètres

impl V2 {
    pub const fn new(x: i64, y: i64) -> Self {
        V2 { x, y }
    }
    pub fn from_mm(x: f64, y: f64) -> Self {
        V2 {
            x: (x * NM_PER_MM).round() as i64,
            y: (y * NM_PER_MM).round() as i64,
        }
    }
    pub fn to_mm(self) -> (f64, f64) {
        (self.x as f64 / NM_PER_MM, self.y as f64 / NM_PER_MM)
    }
    pub fn dot(self, o: V2) -> i128 {
        self.x as i128 * o.x as i128 + self.y as i128 * o.y as i128
    }
    pub fn cross(self, o: V2) -> i128 {
        self.x as i128 * o.y as i128 - self.y as i128 * o.x as i128
    }
    pub fn squared_distance(self, o: V2) -> i128 {
        let dx = self.x as i128 - o.x as i128;
        let dy = self.y as i128 - o.y as i128;
        dx * dx + dy * dy
    }
    pub fn distance(self, o: V2) -> f64 {
        (self.squared_distance(o) as f64).sqrt()
    }
}

impl std::ops::Sub for V2 {
    type Output = V2;
    fn sub(self, o: V2) -> V2 {
        V2::new(self.x - o.x, self.y - o.y)
    }
}
impl std::ops::Add for V2 {
    type Output = V2;
    fn add(self, o: V2) -> V2 {
        V2::new(self.x + o.x, self.y + o.y)
    }
}

/// Segment vectoriel, largeur en nm entiers (comme SHAPE_SEGMENT de KiCad).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Seg {
    pub a: V2,
    pub b: V2,
    pub width: i64, // nm
}

/// Intersection exacte de deux segments (arithmétique entière, comme KiCad).
/// Retourne Some((t_num, t_den, u_num, u_den)) si intersection propre.
pub fn seg_seg_intersect_exact(a: Seg, b: Seg) -> Option<(i128, i128, i128, i128)> {
    let r = a.b - a.a;
    let s = b.b - b.a;
    let den = r.cross(s);
    let qp = b.a - a.a;
    if den == 0 {
        // parallèles : colinéaires ?
        if qp.cross(r) != 0 {
            return None;
        }
        return Some((0, 1, 0, 1)); // colinéaires (chevauchement géré par l'appelant)
    }
    let t = qp.cross(s);
    let u = qp.cross(r);
    if (0..=den).contains(&t) && (0..=den).contains(&u) || (den..=0).contains(&t) && (den..=0).contains(&u) {
        return Some((t, den, u, den));
    }
    None
}

/// Distance point -> segment en nm (double, comme les helpers de KiCad).
pub fn point_seg_dist(p: V2, s: Seg) -> f64 {
    let d = s.b - s.a;
    let l2 = d.squared_distance(V2::new(0, 0));
    let t = if l2 <= 0 {
        0.0
    } else {
        ((p - s.a).dot(d) as f64 / l2 as f64).clamp(0.0, 1.0)
    };
    let proj = (s.a.x as f64 + t * d.x as f64, s.a.y as f64 + t * d.y as f64);
    ((p.x as f64 - proj.0).hypot(p.y as f64 - proj.1))
}

/// Distance segment -> segment en nm.
pub fn seg_seg_dist(a: Seg, b: Seg) -> f64 {
    if seg_seg_intersect_exact(a, b).is_some() {
        return 0.0;
    }
    point_seg_dist(a.a, b)
        .min(point_seg_dist(a.b, b))
        .min(point_seg_dist(b.a, a))
        .min(point_seg_dist(b.b, a))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn v2_mm_roundtrip() {
        let v = V2::from_mm(0.127, 2.5);
        assert_eq!(v, V2::new(127000, 2_500_000));
        assert_eq!(v.to_mm(), (0.127, 2.5));
    }

    #[test]
    fn seg_intersect_cross() {
        let a = Seg { a: V2::new(0, 0), b: V2::new(1000, 1000), width: 200 };
        let b = Seg { a: V2::new(0, 1000), b: V2::new(1000, 0), width: 200 };
        assert!(seg_seg_intersect_exact(a, b).is_some());
        assert_eq!(seg_seg_dist(a, b), 0.0);
    }

    #[test]
    fn seg_dist_parallel() {
        let a = Seg { a: V2::new(0, 0), b: V2::new(1000, 0), width: 200 };
        let b = Seg { a: V2::new(0, 500), b: V2::new(1000, 500), width: 200 };
        assert!((seg_seg_dist(a, b) - 500.0).abs() < 1e-6);
    }
}

// ---- Collision exacte SEG<->SEG avec clearance (miroir de pns_item.cpp SEGMENT::Collide).
// Entiers nm : distance au carré en i128, seuil (clearance + w1/2 + w2/2)^2.

/// distance au carré point-segment en entiers (i128), exacte.
pub fn point_seg_dist_sq(p: V2, s: Seg) -> i128 {
    let abx = s.b.x - s.a.x;
    let aby = s.b.y - s.a.y;
    let apx = p.x - s.a.x;
    let apy = p.y - s.a.y;
    let len_sq = abx as i128 * abx as i128 + aby as i128 * aby as i128;
    let t = if len_sq == 0 { 0 } else { (apx as i128 * abx as i128 + apy as i128 * aby as i128).clamp(0, len_sq) };
    let cx = s.a.x as i128 + (abx as i128 * t) / len_sq.max(1);
    let cy = s.a.y as i128 + (aby as i128 * t) / len_sq.max(1);
    let dx = p.x as i128 - cx;
    let dy = p.y as i128 - cy;
    dx * dx + dy * dy
}

/// Obstacle : segment (piste/mur) ou rectangle plein (pad/via), comme les
/// SHAPE_SEGMENT / SHAPE_RECT de KiCad PNS.
#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub enum Obstacle {
    Seg(Seg),
    Rect { c: V2, hx: i64, hy: i64 }, // centre + demi-tailles
}

/// distance au carré segment-rectangle (0 si intersection).
pub fn seg_rect_dist_sq(s: Seg, c: V2, hx: i64, hy: i64) -> i128 {
    // clamp du segment sur le rect, distance min point-seg / point-rect
    let x0 = c.x - hx;
    let x1 = c.x + hx;
    let y0 = c.y - hy;
    let y1 = c.y + hy;
    let inside = |p: V2| p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1;
    if inside(s.a) || inside(s.b) {
        return 0;
    }
    // distance segment [a,b] au contour du rect : min des distances
    // point-seg entre les extrémités du segment et chaque bord du rect
    let borders = [
        Seg { a: V2::new(x0, y0), b: V2::new(x1, y0), width: 0 },
        Seg { a: V2::new(x1, y0), b: V2::new(x1, y1), width: 0 },
        Seg { a: V2::new(x1, y1), b: V2::new(x0, y1), width: 0 },
        Seg { a: V2::new(x0, y1), b: V2::new(x0, y0), width: 0 },
    ];
    let mut best = i128::MAX;
    for bd in borders {
        best = best
            .min(point_seg_dist_sq(bd.a, s))
            .min(point_seg_dist_sq(bd.b, s))
            .min(point_seg_dist_sq(s.a, bd))
            .min(point_seg_dist_sq(s.b, bd));
    }
    // cas segment traversant le rect sans toucher les bords (seg vertical au milieu)
    if best > 0 {
        // test d'intersection seg-rect via les milieux projetés
        let mid = V2::new((s.a.x + s.b.x) / 2, (s.a.y + s.b.y) / 2);
        if inside(mid) {
            return 0;
        }
        // balayage : si le segment coupe deux bords opposés
        let hits = borders.iter().filter(|bd| seg_seg_intersect_exact(s, **bd).is_some()).count();
        if hits >= 2 {
            return 0;
        }
    }
    best
}

pub fn obstacle_collide(ps: Seg, ob: Obstacle, clearance: i64) -> bool {
    match ob {
        Obstacle::Seg(b) => seg_seg_collide(ps, b, clearance),
        Obstacle::Rect { c, hx, hy } => {
            let need = clearance + ps.width / 2;
            seg_rect_dist_sq(ps, c, hx, hy) < (need as i128) * (need as i128)
        }
    }
}

/// true si les deux segments (avec leurs demi-largeurs) sont à moins de `clearance`.
pub fn seg_seg_collide(a: Seg, b: Seg, clearance: i64) -> bool {
    let need = clearance + a.width / 2 + b.width / 2;
    let need_sq = (need as i128) * (need as i128);
    // distance seg-seg au carré (min des 4 combinaisons point-seg + intersection)
    if seg_seg_intersect_exact(a, b).is_some() {
        return true;
    }
    let d = point_seg_dist_sq(a.a, b)
        .min(point_seg_dist_sq(a.b, b))
        .min(point_seg_dist_sq(b.a, a))
        .min(point_seg_dist_sq(b.b, a));
    d < need_sq
}

#[cfg(test)]
mod collide_tests {
    use super::*;

    #[test]
    fn parallel_gap() {
        let a = Seg { a: V2::new(0, 0), b: V2::new(1_000_000, 0), width: 200_000 };
        let b = Seg { a: V2::new(0, 500_000), b: V2::new(1_000_000, 500_000), width: 200_000 };
        // gap cuivre = 500000 - 100000 - 100000 = 300000 ; clearance 200000 -> OK
        assert!(!seg_seg_collide(a, b, 200_000));
        // clearance 300001 -> collision
        assert!(seg_seg_collide(a, b, 300_001));
    }

    #[test]
    fn crossing() {
        let a = Seg { a: V2::new(0, 0), b: V2::new(1_000_000, 0), width: 200_000 };
        let b = Seg { a: V2::new(500_000, -1_000_000), b: V2::new(500_000, 1_000_000), width: 200_000 };
        assert!(seg_seg_collide(a, b, 0));
    }
}

// ---- SHAPE_LINE_CHAIN minimal (miroir des opérations utilisées par Walkaround).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct LineChain {
    pub pts: Vec<V2>,
    pub closed: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct Intersection {
    pub p: V2,
    pub index_a: usize,
    pub index_b: usize,
}

impl LineChain {
    pub fn new() -> Self { Self { pts: Vec::new(), closed: false } }
    pub fn from_pts(pts: Vec<V2>) -> Self { Self { pts, closed: false } }
    pub fn closed(pts: Vec<V2>) -> Self { Self { pts, closed: true } }
    pub fn point_count(&self) -> usize { self.pts.len() }
    pub fn segment_count(&self) -> usize {
        if self.pts.is_empty() { 0 } else if self.closed { self.pts.len() } else { self.pts.len() - 1 }
    }
    pub fn point(&self, i: usize) -> V2 { self.pts[i % self.pts.len()] }
    pub fn last(&self) -> V2 { *self.pts.last().unwrap() }
    pub fn append(&mut self, p: V2) { self.pts.push(p); }
    pub fn append_chain(&mut self, o: &LineChain) { for p in &o.pts { self.pts.push(*p); } }
    pub fn segment(&self, i: usize) -> Seg {
        let n = self.segment_count();
        let j = if self.closed { (i + 1) % self.pts.len() } else { i + 1 };
        let _ = n;
        Seg { a: self.pts[i % self.pts.len()], b: self.pts[j], width: 0 }
    }
    pub fn find(&self, p: V2, tol: i64) -> i64 {
        for (i, q) in self.pts.iter().enumerate() {
            if (q.x - p.x).abs() <= tol && (q.y - p.y).abs() <= tol {
                return i as i64;
            }
        }
        -1
    }
    /// split au point p (insère p dans le segment contenant p), retourne l'index de p
    pub fn split(&mut self, p: V2) -> usize {
        let fi = self.find(p, 0);
        if fi >= 0 {
            return fi as usize;
        }
        for i in 0..self.segment_count() {
            let s = self.segment(i);
            if point_on_seg(p, s) {
                self.pts.insert(i + 1, p);
                return i + 1;
            }
        }
        self.pts.push(p);
        self.pts.len() - 1
    }
    pub fn point_on_edge(&self, p: V2) -> bool {
        (0..self.segment_count()).any(|i| point_on_seg(p, self.segment(i)))
    }
    pub fn point_inside(&self, p: V2) -> bool {
        // ray casting, entiers
        let mut inside = false;
        let n = self.pts.len();
        if n < 3 { return false; }
        let mut j = n - 1;
        for i in 0..n {
            let (xi, yi) = (self.pts[i].x as i128, self.pts[i].y as i128);
            let (xj, yj) = (self.pts[j].x as i128, self.pts[j].y as i128);
            if ((yi > p.y as i128) != (yj > p.y as i128))
                && ((p.x as i128) < (xj - xi) * (p.y as i128 - yi) / (yj - yi) + xi)
            {
                inside = !inside;
            }
            j = i;
        }
        inside
    }
    pub fn reverse(&self) -> Self {
        let mut c = self.clone();
        c.pts.reverse();
        c
    }
    /// intersections segment-segment entre self et other
    pub fn hull_intersection(&self, other: &LineChain) -> Vec<Intersection> {
        let mut out = Vec::new();
        for i in 0..self.segment_count() {
            let a = self.segment(i);
            for j in 0..other.segment_count() {
                let b = other.segment(j);
                if seg_seg_intersect_exact(a, b).is_some() {
                    // point d'intersection approximé : intersection des droites
                    if let Some(p) = seg_intersect_point(a, b) {
                        out.push(Intersection { p, index_a: i, index_b: j });
                    }
                }
            }
        }
        out
    }
    pub fn self_intersecting(&self) -> Option<Intersection> {
        for i in 0..self.segment_count() {
            for j in (i + 2)..self.segment_count() {
                if seg_seg_intersect_exact(self.segment(i), self.segment(j)).is_some() {
                    if let Some(p) = seg_intersect_point(self.segment(i), self.segment(j)) {
                        return Some(Intersection { p, index_a: i, index_b: j });
                    }
                }
            }
        }
        None
    }
    /// longueur totale (arrondie, comme SHAPE_LINE_CHAIN::Length)
    pub fn length(&self) -> i64 {
        let mut l: i128 = 0;
        for i in 0..self.segment_count() {
            let s = self.segment(i);
            let dx = (s.b.x - s.a.x) as i128;
            let dy = (s.b.y - s.a.y) as i128;
            l += ((dx * dx + dy * dy) as f64).sqrt() as i128;
        }
        l as i64
    }
    /// Simplify2(false) : supprime les points dupliqués/colinéaires
    pub fn simplify2(&mut self) {
        if self.pts.len() < 3 { return; }
        let mut out = vec![self.pts[0]];
        for k in 1..self.pts.len() {
            let a = *out.last().unwrap();
            let b = self.pts[k];
            if a == b { continue; }
            if out.len() >= 2 {
                let p0 = out[out.len() - 2];
                let cross = (a.x - p0.x) as i128 * (b.y - a.y) as i128
                          - (a.y - p0.y) as i128 * (b.x - a.x) as i128;
                if cross == 0 { out.pop(); }
            }
            out.push(b);
        }
        self.pts = out;
    }
}

pub fn point_on_seg(p: V2, s: Seg) -> bool {
    let cross = (s.b.x - s.a.x) as i128 * (p.y - s.a.y) as i128
              - (s.b.y - s.a.y) as i128 * (p.x - s.a.x) as i128;
    if cross != 0 { return false; }
    let dot = (p.x - s.a.x) as i128 * (s.b.x - s.a.x) as i128
            + (p.y - s.a.y) as i128 * (s.b.y - s.a.y) as i128;
    if dot < 0 { return false; }
    let len_sq = (s.b.x - s.a.x) as i128 * (s.b.x - s.a.x) as i128
               + (s.b.y - s.a.y) as i128 * (s.b.y - s.a.y) as i128;
    dot <= len_sq
}

/// point d'intersection de deux segments (entiers, arrondi) — pour hull_intersection
pub fn seg_intersect_point(a: Seg, b: Seg) -> Option<V2> {
    let d1x = (a.b.x - a.a.x) as i128;
    let d1y = (a.b.y - a.a.y) as i128;
    let d2x = (b.b.x - b.a.x) as i128;
    let d2y = (b.b.y - b.a.y) as i128;
    let denom = d1x * d2y - d1y * d2x;
    if denom == 0 { return None; }
    let t_num = (b.a.x - a.a.x) as i128 * d2y - (b.a.y - a.a.y) as i128 * d2x;
    // division entière avec arrondi au plus proche
    let div_r = |num: i128, den: i128| -> i128 {
        let q = num / den;
        let r = num % den;
        if 2 * r.abs() >= den.abs() { if (r >= 0) == (den >= 0) { q + 1 } else { q - 1 } } else { q }
    };
    let x = div_r(a.a.x as i128 * denom + d1x * t_num, denom);
    let y = div_r(a.a.y as i128 * denom + d1y * t_num, denom);
    Some(V2::new(x as i64, y as i64))
}

/// Hull d'un segment : rectangle autour du segment, élargi de clearance + épaisseur du marcheur.
/// Miroir de SegmentHull (pns_item.cpp) pour un segment axis-aligned/diagonal quelconque :
/// on approxime par le BBox du segment élargi (comme le fait le mode 90° de KiCad).
pub fn segment_hull(s: Seg, clearance: i64, walk_thickness: i64) -> LineChain {
    let m = clearance + walk_thickness / 2 + s.width / 2;
    let x0 = s.a.x.min(s.b.x) - m;
    let x1 = s.a.x.max(s.b.x) + m;
    let y0 = s.a.y.min(s.b.y) - m;
    let y1 = s.a.y.max(s.b.y) + m;
    LineChain::closed(vec![
        V2::new(x0, y0),
        V2::new(x1, y0),
        V2::new(x1, y1),
        V2::new(x0, y1),
    ])
}
