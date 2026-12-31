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
        // segment a dégénéré (point) : intersecte ssi le point est sur b
        if r.x == 0 && r.y == 0 {
            return if point_on_seg(a.a, b) { Some((0, 1, 0, 1)) } else { None };
        }
        // segment b dégénéré (point) : intersecte ssi le point est sur a
        if s.x == 0 && s.y == 0 {
            return if point_on_seg(b.a, a) { Some((0, 1, 0, 1)) } else { None };
        }
        // parallèles : colinéaires ? (chevauchement = intersection des projections sur a)
        if qp.cross(r) != 0 {
            return None;
        }
        let r2 = r.x * r.x + r.y * r.y;
        let t1 = (b.a.x - a.a.x) * r.x + (b.a.y - a.a.y) * r.y;
        let t2 = (b.b.x - a.a.x) * r.x + (b.b.y - a.a.y) * r.y;
        let (lo, hi) = (t1.min(t2), t1.max(t2));
        if lo <= r2 && hi >= 0 {
            return Some((0, 1, 0, 1)); // colinéaires avec chevauchement (y compris contact)
        }
        return None;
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
    Circle { c: V2, r: i64 },        // ancre pad (oracle : SHAPE_CIRCLE r=500000 nm)
    Poly { pts: [V2; 4], c: V2 },    // pad OBB tourné (oracle : SHAPE_POLY_SET) : 4 coins + centre (Anchor)
}

pub fn poly_bbox(pts: &[V2]) -> (i64, i64, i64, i64) {
    let mut x0 = i64::MAX; let mut y0 = i64::MAX; let mut x1 = i64::MIN; let mut y1 = i64::MIN;
    for p in pts {
        x0 = x0.min(p.x); y0 = y0.min(p.y); x1 = x1.max(p.x); y1 = y1.max(p.y);
    }
    (x0, y0, x1, y1)
}

/// distance au carré segment -> polygone (convexe) : 0 si intersection ou contenu,
/// sinon min des distances segment-bord.
pub fn seg_poly_dist_sq(s: Seg, poly: &[V2]) -> i128 {
    let n = poly.len();
    let inside = |p: V2| -> bool {
        // ray-cast
        let mut inside = false;
        let mut j = n - 1;
        for i in 0..n {
            let (xi, yi) = (poly[i].x, poly[i].y);
            let (xj, yj) = (poly[j].x, poly[j].y);
            if (yi > p.y) != (yj > p.y) && p.x < (xj - xi) * (p.y - yi) / (yj - yi) + xi {
                inside = !inside;
            }
            j = i;
        }
        inside
    };
    if inside(s.a) || inside(s.b) {
        return 0;
    }
    let mut best = i128::MAX;
    let mut j = n - 1;
    for i in 0..n {
        let e = Seg { a: poly[j], b: poly[i], width: 0 };
        if seg_seg_intersect_exact(s, e).is_some() {
            return 0;
        }
        let d = point_seg_dist_sq(s.a, e)
            .min(point_seg_dist_sq(s.b, e))
            .min(point_seg_dist_sq(e.a, s))
            .min(point_seg_dist_sq(e.b, s));
        best = best.min(d);
        j = i;
    }
    best
}

/// distance au carré point -> polygone convexe.
pub fn point_poly_dist_sq(p: V2, poly: &[V2]) -> i128 {
    seg_poly_dist_sq(Seg { a: p, b: p, width: 0 }, poly)
}

/// distance au carré cercle -> polygone convexe.
pub fn circle_poly_dist_sq(c: V2, r: i64, poly: &[V2]) -> i128 {
    let d = seg_poly_dist_sq(Seg { a: c, b: c, width: 0 }, poly);
    let dd = isqrt128(d) - r as i128;
    if dd <= 0 { 0 } else { dd * dd }
}

/// distance au carré point -> rect (AABB).
pub fn point_rect_dist_sq(p: V2, c: V2, hx: i64, hy: i64) -> i128 {
    let x0 = c.x - hx; let x1 = c.x + hx; let y0 = c.y - hy; let y1 = c.y + hy;
    let dx = (x0 - p.x).max(0).max(p.x - x1) as i128;
    let dy = (y0 - p.y).max(0).max(p.y - y1) as i128;
    dx * dx + dy * dy
}

/// distance au carré rect (AABB) -> polygone convexe (distance exacte : 0 si intersection,
/// sinon min des distances sommet->forme dans les deux sens).
pub fn rect_poly_dist_sq(c: V2, hx: i64, hy: i64, poly: &[V2]) -> i128 {
    // distance AABB-polygone : 0 si le centre du rect est dans le poly ou un coin du poly
    // dans le rect ou une arête croise ; sinon min distance point-poly des 4 coins + centre-poly
    let x0 = c.x - hx; let x1 = c.x + hx; let y0 = c.y - hy; let y1 = c.y + hy;
    let corners = [V2::new(x0, y0), V2::new(x1, y0), V2::new(x1, y1), V2::new(x0, y1)];
    let in_poly = |p: V2| -> bool {
        let n = poly.len();
        let mut ins = false;
        let mut j = n - 1;
        for i in 0..n {
            let (xi, yi) = (poly[i].x, poly[i].y);
            let (xj, yj) = (poly[j].x, poly[j].y);
            if (yi > p.y) != (yj > p.y) && p.x < (xj - xi) * (p.y - yi) / (yj - yi) + xi {
                ins = !ins;
            }
            j = i;
        }
        ins
    };
    // coin du poly dans le rect ?
    for p in poly {
        if p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1 {
            return 0;
        }
    }
    if in_poly(c) {
        return 0;
    }
    // arêtes du poly croisent le rect ?
    let n = poly.len();
    let mut j = n - 1;
    for i in 0..n {
        let e = Seg { a: poly[j], b: poly[i], width: 0 };
        let rseg = [
            Seg { a: V2::new(x0, y0), b: V2::new(x1, y0), width: 0 },
            Seg { a: V2::new(x1, y0), b: V2::new(x1, y1), width: 0 },
            Seg { a: V2::new(x1, y1), b: V2::new(x0, y1), width: 0 },
            Seg { a: V2::new(x0, y1), b: V2::new(x0, y0), width: 0 },
        ];
        for rs in &rseg {
            if seg_seg_intersect_exact(e, *rs).is_some() {
                return 0;
            }
        }
        j = i;
    }
    // sinon min des distances sommet->forme dans les deux sens
    let mut best = point_poly_dist_sq(c, poly);
    for cn in &corners {
        best = best.min(point_poly_dist_sq(*cn, poly));
    }
    for p in poly {
        best = best.min(point_rect_dist_sq(*p, c, hx, hy));
    }
    best
}

pub fn obstacle_bbox(o: &Obstacle, pad: i64) -> (i64, i64, i64, i64) {
    match o {
        Obstacle::Seg(s) => (
            s.a.x.min(s.b.x) - s.width / 2 - pad,
            s.a.y.min(s.b.y) - s.width / 2 - pad,
            s.a.x.max(s.b.x) + s.width / 2 + pad,
            s.a.y.max(s.b.y) + s.width / 2 + pad,
        ),
        Obstacle::Rect { c, hx, hy } => (c.x - hx - pad, c.y - hy - pad, c.x + hx + pad, c.y + hy + pad),
        Obstacle::Circle { c, r } => (c.x - r - pad, c.y - r - pad, c.x + r + pad, c.y + r + pad),
        Obstacle::Poly { pts, .. } => {
            let (x0, y0, x1, y1) = poly_bbox(&pts[..]);
            (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        }
    }
}

/// distance au carré segment-cercle.
pub fn seg_circle_dist_sq(s: Seg, c: V2, r: i64) -> i128 {
    let d = point_seg_dist_sq(c, s);
    let rr = r as i128;
    let dd = isqrt128(d);
    let diff = dd - rr;
    if diff <= 0 { 0 } else { diff * diff }
}

pub fn isqrt128(x: i128) -> i128 {
    if x <= 0 { return 0; }
    let mut r = (x as f64).sqrt() as i128;
    while r * r > x { r -= 1; }
    while (r + 1) * (r + 1) <= x { r += 1; }
    r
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
    // ITEM::collideSimple : collide si dist < clearance + lineWidthH + lineWidthI - 1
    // (SHAPE_SEGMENT ajoute sa propre width/2 ; SEG/RECT::Collide : dist_sq < aClearance^2 strict)
    match ob {
        Obstacle::Seg(b) => {
            let need = clearance + ps.width / 2 + b.width / 2 - 1;
            if need < 0 {
                return false;
            }
            // vraie distance seg-seg : 0 si intersection propre ou chevauchement
            // colinéaire, sinon min des 4 distances point-segment
            let intersects = seg_intersect_strict(ps, b).is_some()
                || (seg_collinear(ps, b)
                    && (seg_contains(ps, b.a) || seg_contains(ps, b.b)
                        || seg_contains(b, ps.a) || seg_contains(b, ps.b)));
            if intersects {
                return true;
            }
            let d = point_seg_dist_sq(ps.a, b)
                .min(point_seg_dist_sq(ps.b, b))
                .min(point_seg_dist_sq(b.a, ps))
                .min(point_seg_dist_sq(b.b, ps));
            d < (need as i128) * (need as i128)
        }
        Obstacle::Rect { c, hx, hy } => {
            let need = clearance + ps.width / 2 - 1;
            if need < 0 {
                return false;
            }
            seg_rect_dist_sq(ps, c, hx, hy) < (need as i128) * (need as i128)
        }
        Obstacle::Circle { c, r } => {
            // KiCad SHAPE_CIRCLE::Collide : SquaredDistance(centre) < (r + clearance + w/2 - 1)^2
            // (comparaison au carré, sans racine — bit-exact)
            let need = clearance + ps.width / 2 + r - 1;
            if need < 0 {
                return false;
            }
            point_seg_dist_sq(c, ps) < (need as i128) * (need as i128)
        }
        Obstacle::Poly { pts, .. } => {
            let need = clearance + ps.width / 2 - 1;
            if need < 0 {
                return false;
            }
            seg_poly_dist_sq(ps, &pts[..]) < (need as i128) * (need as i128)
        }
    }
}


// ===========================================================================
// Traduction stricte (1:1) de kimath : math/util.h rescale, SHAPE_LINE_CHAIN
// Find/Split/PointInside/PointOnEdge/Simplify2/Intersect/SelfIntersecting.
// ===========================================================================

/// rescale<int64_t> (math/util.cpp:96, spécialisation explicite préférée au template) :
/// (num*val ± den/2)/den en __int128 — arrondi au plus proche, half away from zero.
pub fn rescale(num: i64, val: i64, den: i64) -> i64 {
    let n = (num as i128) * (val as i128);
    let d = den as i128;
    if (n < 0) ^ (d < 0) {
        ((n - d / 2) / d) as i64
    } else {
        ((n + d / 2) / d) as i64
    }
}

/// SEG::SquaredDistance exact (ecoord i128).
pub fn seg_squared_distance(s: Seg, p: V2) -> i128 {
    point_seg_dist_sq(p, s)
}

/// SHAPE_LINE_CHAIN_BASE::EdgeContainingPoint (accuracy par défaut 0).
pub fn edge_containing_point(chain: &LineChain, pt: V2, accuracy: i64) -> i64 {
    let threshold = accuracy + 1;
    let threshold_sq = (threshold as i128) * (threshold as i128);
    let pc = chain.point_count();
    if pc == 0 {
        return -1;
    }
    if pc == 1 {
        return if chain.pts[0].squared_distance(pt) <= threshold_sq { 0 } else { -1 };
    }
    let sc = chain.segment_count();
    for i in 0..sc {
        let s = chain.segment(i);
        if s.a == pt || s.b == pt {
            return i as i64;
        }
        if seg_squared_distance(s, pt) <= threshold_sq {
            return i as i64;
        }
    }
    -1
}

/// SHAPE_LINE_CHAIN_BASE::PointOnEdge(pt, 0) = EdgeContainingPoint >= 0.
pub fn point_on_edge_strict(chain: &LineChain, pt: V2) -> bool {
    edge_containing_point(chain, pt, 0) >= 0
}

/// SHAPE_LINE_CHAIN::PointInside (accuracy 0) — ray casting avec rescale.
pub fn point_inside_strict(chain: &LineChain, pt: V2) -> bool {
    let pc = chain.point_count();
    if !chain.closed || pc < 3 {
        return false;
    }
    let mut inside = false;
    let mut i = 0;
    while i < pc {
        let p1 = chain.pts[i];
        i += 1;
        let p2 = chain.pts[if i == pc { 0 } else { i }];
        let dx = p2.x - p1.x;
        let dy = p2.y - p1.y;
        if dy == 0 {
            continue;
        }
        let d = rescale(dx, pt.y - p1.y, dy);
        if ((p1.y >= pt.y) != (p2.y >= pt.y)) && (pt.x - p1.x < d) {
            inside = !inside;
        }
    }
    inside
}

/// SHAPE_LINE_CHAIN::Find (aThreshold) — EuclideanNorm <= threshold.
pub fn find_strict(chain: &LineChain, p: V2, threshold: i64) -> i64 {
    for i in 0..chain.point_count() {
        if threshold == 0 {
            if chain.pts[i] == p {
                return i as i64;
            }
        } else if euclidean_norm(chain.pts[i].x - p.x, chain.pts[i].y - p.y) <= threshold {
            // SHAPE_LINE_CHAIN::Find(aP, aThreshold>0) : EuclideanNorm() (arrondi) <= seuil
            return i as i64;
        }
    }
    -1
}

/// SHAPE_LINE_CHAIN::Split(aP, aExact=false) — règle min_dist=2 du vendor.
pub fn split_strict(chain: &mut LineChain, p: V2) -> i64 {
    let mut ii: i64 = -1;
    let mut min_dist: i64 = 2;
    let found_index = find_strict(chain, p, 0);
    // aExact=false : on ne retourne pas found_index directement
    for s in 0..chain.segment_count() {
        let seg = chain.segment(s);
        let d = seg_dist_point_exact(seg, p);
        if d < min_dist && seg.a != p && seg.b != p {
            min_dist = d;
            if found_index < 0 {
                ii = s as i64;
            } else if (s as i64) < found_index {
                ii = s as i64;
            }
        }
    }
    if ii < 0 {
        ii = found_index;
    }
    if ii >= 0 {
        if chain.pts[ii as usize] == p {
            return ii;
        }
        let new_index = ii as usize + 1;
        chain.pts.insert(new_index, p);
        return new_index as i64;
    }
    -1
}

/// SEG::Distance(aP) fidèle : isqrt(SquaredDistance(aP)) avec SquaredDistance
/// en double (g = cross²/f, KiROUND = llround half-away) comme seg.cpp.
fn seg_dist_point_exact(s: Seg, p: V2) -> i64 {
    if p == s.a || p == s.b {
        return 0;
    }
    let abx = (s.b.x - s.a.x) as i128;
    let aby = (s.b.y - s.a.y) as i128;
    let apx = (p.x - s.a.x) as i128;
    let apy = (p.y - s.a.y) as i128;
    let dist_sq: i128 = if aby == 0 {
        let dx = if p.x <= s.a.x.min(s.b.x) {
            if s.a.x <= s.b.x { apx } else { (p.x - s.b.x) as i128 }
        } else if p.x >= s.a.x.max(s.b.x) {
            if s.a.x >= s.b.x { apx } else { (p.x - s.b.x) as i128 }
        } else { 0 };
        dx * dx + apy * apy
    } else if abx == 0 {
        let dy = if p.y <= s.a.y.min(s.b.y) {
            if s.a.y <= s.b.y { apy } else { (p.y - s.b.y) as i128 }
        } else if p.y >= s.a.y.max(s.b.y) {
            if s.a.y >= s.b.y { apy } else { (p.y - s.b.y) as i128 }
        } else { 0 };
        apx * apx + dy * dy
    } else {
        let e = apx * abx + apy * aby;
        if e <= 0 {
            apx * apx + apy * apy
        } else {
            let f = abx * abx + aby * aby;
            if e >= f {
                let bpx = (p.x - s.b.x) as i128;
                let bpy = (p.y - s.b.y) as i128;
                bpx * bpx + bpy * bpy
            } else {
                let cross = abx * apy - aby * apx;
                if cross == 0 {
                    0
                } else {
                    let g = (cross as f64) * (cross as f64) / (f as f64);
                    if !(g >= 0.0) || g > i64::MAX as f64 {
                        0
                    } else {
                        g.round() as i128 // llround : half away from zero
                    }
                }
            }
        }
    };
    isqrt128(dist_sq) as i64
}

/// SHAPE_LINE_CHAIN::PathLength(aP, aIndex) — traduction 1:1 (longueur le long
/// de la chaîne jusqu'au point d'index aIndex, ou jusqu'à aP sur ce segment).
/// VECTOR2I::EuclideanNorm() — KiROUND(hypot(x,y)) avec les cas particuliers 45°/axes (kimath).
/// VECTOR2I::EuclideanNorm (vector2d.h) — RoundedHypot en ENTIERS, bit-exact :
/// f = isqrt(n) ; retourne f + (n - f*f > f)  [round half up]
pub fn euclidean_norm(dx: i64, dy: i64) -> i64 {
    let ax = dx.unsigned_abs();
    let ay = dy.unsigned_abs();
    // VECTOR2I (T=int) -> toujours RoundedHypot (vector2d.h, branche is_integral)
    let n = ax as u128 * ax as u128 + ay as u128 * ay as u128;
    let f = isqrt128(n as i128) as u128;
    (f + ((n - f * f) > f) as u128) as i64
}

pub fn path_length(chain: &LineChain, p: V2, a_index: i64) -> i64 {
    let sc = chain.segment_count();
    let mut sum: i128 = 0;
    for i in 0..sc {
        let seg = chain.segment(i);
        let index_match = if a_index >= 0 {
            if a_index == sc as i64 {
                i == sc - 1
            } else {
                i as i64 == a_index
            }
        } else {
            seg_contains(seg, p)
        };
        if index_match {
            let d = (p.x - seg.a.x) as i128 * (p.x - seg.a.x) as i128
                + (p.y - seg.a.y) as i128 * (p.y - seg.a.y) as i128;
            sum += euclidean_norm(p.x - seg.a.x, p.y - seg.a.y) as i128;
            return sum as i64;
        } else {
            sum += euclidean_norm(seg.b.x - seg.a.x, seg.b.y - seg.a.y) as i128;
        }
    }
    -1
}

/// SHAPE_LINE_CHAIN::Simplify2(aRemoveColinear=false) — stage 1 dedup uniquement.
pub fn simplify2_strict(chain: &mut LineChain, remove_colinear: bool) {
    let np = chain.point_count();
    if np < 3 {
        return;
    }
    if np == 3 {
        if chain.pts[0] == chain.pts[1] || chain.pts[1] == chain.pts[2] {
            chain.pts.remove(1);
        }
        return;
    }
    // stage 1 : élimine les sommets dupliqués consécutifs
    let mut unique: Vec<V2> = Vec::with_capacity(np);
    let mut i = 0;
    while i < np {
        let mut j = i + 1;
        while j < np && chain.pts[i] == chain.pts[j] {
            j += 1;
        }
        unique.push(chain.pts[i]);
        i = j;
    }
    let mut np2 = unique.len();
    // stage 2 : colinéaire (seulement si remove_colinear) — traduction 1:1 de
    // SHAPE_LINE_CHAIN::Simplify2 stage 2 (shape_line_chain.cpp:3175) :
    // SEG(p0, pts[n+2]).LineDistance(pts[n+1]) <= 1 || .Collinear(SEG(p0, pts[n+1]))
    if remove_colinear {
        let mut out: Vec<V2> = Vec::with_capacity(np2);
        let mut i = 0usize;
        while i < np2 - 2 {
            let p0 = unique[i];
            let mut n = i;
            while n < np2 - 2
                && (seg_line_distance(V2::new(p0.x, p0.y), unique[n + 2], unique[n + 1]) <= 1
                    || seg_collinear_le1(unique[n + 2], p0, unique[n + 1]))
            {
                n += 1;
            }
            out.push(p0);
            if n > i {
                i = n;
            }
            if n == np2 - 2 {
                out.push(unique[np2 - 1]);
                chain.pts = out;
                return;
            }
            i += 1;
        }
        if np2 > 1 {
            out.push(unique[np2 - 2]);
        }
        out.push(unique[np2 - 1]);
        chain.pts = out;
        return;
    }
    chain.pts = unique;
}

/// SEG::LineDistance (seg.cpp:756) : rescale(det,det,l) puis isqrt, en i128.
fn seg_line_distance(a: V2, b: V2, p: V2) -> i64 {
    let qa = (a.y - b.y) as i128;
    let qb = (b.x - a.x) as i128;
    let qc = -qa * a.x as i128 - qb * a.y as i128;
    let l = qa * qa + qb * qb;
    let det = qa * p.x as i128 + qb * p.y as i128 + qc;
    let dist_sq = if l > 0 { rescale128(det, det, l) } else { 0 };
    isqrt128(dist_sq).abs() as i64
}

/// SEG::Collinear (seg.h:283) : |det| <= 1 pour les deux extrémités de aSeg
/// évaluées avec les coefs canoniques de la droite (p0 -> p2).
fn seg_collinear_le1(p2: V2, p0: V2, p1: V2) -> bool {
    let qa = (p0.y - p2.y) as i128;
    let qb = (p2.x - p0.x) as i128;
    let qc = -qa * p0.x as i128 - qb * p0.y as i128;
    let d1 = (p0.x as i128 * qa + p0.y as i128 * qb + qc).abs();
    let d2 = (p1.x as i128 * qa + p1.y as i128 * qb + qc).abs();
    d1 <= 1 && d2 <= 1
}

/// rescale<int64_t> (math/util.cpp:96) en i128 : arrondi au plus proche, half away from zero.
pub fn rescale128(num: i128, val: i128, den: i128) -> i128 {
    let numerator = num * val;
    if (numerator < 0) ^ (den < 0) {
        (numerator - den / 2) / den
    } else {
        (numerator + den / 2) / den
    }
}

/// SEG::checkCollinearOverlap(aSeg, useXAxis, aIgnoreEndpoints=false, &pt) —
/// traduction 1:1 (src/geometry/seg.cpp:175). Retourne le milieu de la zone de
/// chevauchement projetée sur l'axe dominant.
fn check_collinear_overlap(a: Seg, b: Seg, use_x: bool) -> Option<V2> {
    let (s1s, s1e, s2s, s2e, c1s, c1e) = if use_x {
        (a.a.x, a.b.x, b.a.x, b.b.x, a.a.y, a.b.y)
    } else {
        (a.a.y, a.b.y, b.a.y, b.b.y, a.a.x, a.b.x)
    };
    let s1min = s1s.min(s1e);
    let s1max = s1s.max(s1e);
    let s2min = s2s.min(s2e);
    let s2max = s2s.max(s2e);
    if !(s1max >= s2min && s2max >= s1min) {
        return None;
    }
    let ov_start = s1min.max(s2min);
    let ov_end = s1max.min(s2max);
    let proj = ((ov_start as i128 + ov_end as i128) / 2) as i64;
    let other = if s1e != s1s {
        c1s as i128 + rescale128((proj - s1s) as i128, (c1e - c1s) as i128, (s1e - s1s) as i128)
    } else {
        c1s as i128
    };
    Some(if use_x { V2::new(proj, other as i64) } else { V2::new(other as i64, proj) })
}

/// SEG::Intersect(aSeg) — traduction 1:1 stricte de SEG::intersects(aSeg, false,
/// false, &pt) (src/geometry/seg.cpp:267) : rejet bbox, points dégénérés via
/// SEG::Contains (seuil au carré 3), cas colinéaire via checkCollinearOverlap,
/// paramètres t,s dans [0,1] bornes incluses, point = aSeg.A +
/// rescale(param1_num, dir2, determinant) (arrondi kimath half-away-from-zero).
pub fn seg_intersect_strict(a: Seg, b: Seg) -> Option<V2> {
    let (amin_x, amax_x) = (a.a.x.min(a.b.x), a.a.x.max(a.b.x));
    let (amin_y, amax_y) = (a.a.y.min(a.b.y), a.a.y.max(a.b.y));
    let (bmin_x, bmax_x) = (b.a.x.min(b.b.x), b.a.x.max(b.b.x));
    let (bmin_y, bmax_y) = (b.a.y.min(b.b.y), b.a.y.max(b.b.y));
    if amax_x < bmin_x || bmax_x < amin_x || amax_y < bmin_y || bmax_y < amin_y {
        return None;
    }
    // SEG::Contains(aP) : SquaredDistance(aP) <= 3 (seuil par défaut)
    let contains = |s: Seg, p: V2| point_seg_dist_sq(p, s) <= 3;
    if b.a == b.b && a.a == a.b && a.a != b.a {
        return None;
    }
    if b.a == b.b && !contains(a, b.a) {
        return None;
    }
    if a.a == a.b && !contains(b, a.a) {
        return None;
    }
    let d1x = (a.b.x - a.a.x) as i128;
    let d1y = (a.b.y - a.a.y) as i128;
    let d2x = (b.b.x - b.a.x) as i128;
    let d2y = (b.b.y - b.a.y) as i128;
    let offx = (b.a.x - a.a.x) as i128;
    let offy = (b.a.y - a.a.y) as i128;
    let det = d2x * d1y - d2y * d1x; // dir2.Cross(dir1)
    if det == 0 {
        let collinear_test = d1x * offy - d1y * offx; // dir1.Cross(offset)
        if collinear_test != 0 {
            return None; // parallèle non colinéaire
        }
        let (dirx, diry) = if a.a == a.b { (d2x, d2y) } else { (d1x, d1y) };
        let use_x = dirx.abs() >= diry.abs();
        return check_collinear_overlap(a, b, use_x);
    }
    let param2_num = d2x * offy - d2y * offx; // dir2.Cross(offset)
    let param1_num = d1x * offy - d1y * offx; // dir1.Cross(offset)
    if det > 0 {
        if param1_num < 0 || param1_num > det || param2_num < 0 || param2_num > det {
            return None;
        }
    } else if param1_num > 0 || param1_num < det || param2_num > 0 || param2_num < det {
        return None;
    }
    let px = b.a.x as i128 + rescale128(param1_num, d2x, det);
    let py = b.a.y as i128 + rescale128(param1_num, d2y, det);
    Some(V2::new(px as i64, py as i64))
}

/// SEG::Collinear (mêmes droites) — utilisé par Intersect.
pub fn seg_collinear(a: Seg, b: Seg) -> bool {
    let cross = (a.b.x - a.a.x) as i128 * (b.b.y - b.a.y) as i128
        - (a.b.y - a.a.y) as i128 * (b.b.x - b.a.x) as i128;
    if cross != 0 {
        return false;
    }
    // même droite : (b.A - a.A) colinéaire à a
    let cross2 = (b.a.x - a.a.x) as i128 * (a.b.y - a.a.y) as i128
        - (b.a.y - a.a.y) as i128 * (a.b.x - a.a.x) as i128;
    cross2 == 0
}

/// SEG::Contains — point sur le segment (bornes incluses).
pub fn seg_contains(s: Seg, p: V2) -> bool {
    point_on_seg(p, s)
}

/// INTERSECTION (SHAPE_LINE_CHAIN::INTERSECTION).
#[derive(Clone, Copy, Debug)]
pub struct IntersectionX {
    pub p: V2,
    pub index_our: i64,
    pub index_their: i64,
    pub is_corner_our: bool,
    pub is_corner_their: bool,
}

/// SHAPE_LINE_CHAIN::Intersect(aChain) — traduction 1:1 (sans arcs, sans bbox cache).
pub fn intersect_strict(chain: &LineChain, other: &LineChain, exclude_colinear: bool) -> Vec<IntersectionX> {
    let mut out = Vec::new();
    let our_sc = chain.segment_count();
    let their_sc = other.segment_count();
    if our_sc == 0 || their_sc == 0 {
        return out;
    }
    for s1 in 0..our_sc {
        let a = chain.segment(s1);
        for s2 in 0..their_sc {
            let b = other.segment(s2);
            let mut is = IntersectionX {
                p: V2::new(0, 0),
                index_our: s1 as i64,
                index_their: s2 as i64,
                is_corner_our: false,
                is_corner_their: false,
            };
            if !exclude_colinear && seg_collinear(a, b) {
                // SEG::Contains(p) oracle = SquaredDistance(p) <= 3 (seuil par défaut, seg.h:384)
                if seg_squared_distance(a, b.a) <= 3 {
                    out.push(IntersectionX { p: b.a, index_our: s1 as i64, index_their: s2 as i64, is_corner_our: false, is_corner_their: true });
                }
                if seg_squared_distance(a, b.b) <= 3 {
                    out.push(IntersectionX { p: b.b, index_our: s1 as i64, index_their: s2 as i64 + 1, is_corner_our: false, is_corner_their: true });
                }
                if seg_squared_distance(b, a.a) <= 3 {
                    out.push(IntersectionX { p: a.a, index_our: s1 as i64, index_their: s2 as i64, is_corner_our: true, is_corner_their: false });
                }
                if seg_squared_distance(b, a.b) <= 3 {
                    out.push(IntersectionX { p: a.b, index_our: s1 as i64 + 1, index_their: s2 as i64, is_corner_our: true, is_corner_their: false });
                }
            } else if let Some(p) = seg_intersect_strict(a, b) {
                is.p = p;
                if p == a.a {
                    is.is_corner_our = true;
                }
                if p == a.b {
                    is.is_corner_our = true;
                    is.index_our += 1;
                }
                if p == b.a {
                    is.is_corner_their = true;
                }
                if p == b.b {
                    is.is_corner_their = true;
                    is.index_their += 1;
                }
                out.push(is);
            }
        }
    }
    out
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
    /// SHAPE_LINE_CHAIN::Slice(aStart, aEnd) — aEnd négatif = depuis la fin.
    pub fn slice(&self, a_start: i64, a_end: i64) -> LineChain {
        // SHAPE_LINE_CHAIN::Slice — indices inclusifs des deux côtés (shape_line_chain.cpp)
        let n = self.pts.len() as i64;
        let s = if a_start < 0 { n + a_start } else { a_start };
        let e = if a_end < 0 { n + a_end } else { a_end };
        let s = s.clamp(0, n - 1).max(0) as usize;
        let e = e.clamp(s as i64, n - 1) as usize;
        LineChain::from_pts(self.pts[s..=e].to_vec())
    }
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
            l += euclidean_norm(s.b.x - s.a.x, s.b.y - s.a.y) as i128;
        }
        l as i64
    }
    /// Simplify2(false) : supprime les points dupliqués/colinéaires.
    /// Chaîne fermée : le point de fermeture dupliqué est retiré avant (l'anneau reste implicite).
    pub fn simplify2(&mut self) {
        if self.closed && self.pts.len() >= 2 && self.pts.last() == self.pts.first() {
            self.pts.pop();
        }
        simplify2_strict(self, true);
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

/// SEG::intersects(aSeg, false, false, &pt) — point d'intersection exact (seg.cpp) :
/// determinant = dir2.Cross(dir1); param1_num = dir1.Cross(offset);
/// pt = aSeg.A + rescale(param1_num, dir2, determinant) avec rescale<int64_t> arrondi
/// half away from zero (spécialisation util.cpp:96).
pub fn seg_intersect_point(a: Seg, b: Seg) -> Option<V2> {
    let e_x = (a.b.x - a.a.x) as i128;
    let e_y = (a.b.y - a.a.y) as i128;
    let f_x = (b.b.x - b.a.x) as i128;
    let f_y = (b.b.y - b.a.y) as i128;
    let ac_x = (b.a.x - a.a.x) as i128;
    let ac_y = (b.a.y - a.a.y) as i128;
    let determinant = f_x * e_y - f_y * e_x;
    if determinant == 0 { return None; }
    let param1_num = e_x * ac_y - e_y * ac_x;
    let sx = rescale128(param1_num, f_x, determinant);
    let sy = rescale128(param1_num, f_y, determinant);
    Some(V2::new((b.a.x as i128 + sx) as i64, (b.a.y as i128 + sy) as i64))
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


// ===========================================================================
// Primitives kimath pour le shove (pns_shove.cpp) — ports 1:1 de seg.cpp /
// shape_line_chain.cpp / trigo.cpp.
// ===========================================================================

/// SEG::NearestPoint (seg.cpp:610) : projection avec rescale arrondi (i64).
pub fn seg_nearest_point(p: V2, s: Seg) -> V2 {
    let dx = (s.b.x - s.a.x) as i128;
    let dy = (s.b.y - s.a.y) as i128;
    let l_sq = dx * dx + dy * dy;
    if l_sq == 0 {
        return s.a;
    }
    let pax = (p.x - s.a.x) as i128;
    let pay = (p.y - s.a.y) as i128;
    let t = dx * pax + dy * pay;
    if t < 0 {
        return s.a;
    } else if t > l_sq {
        return s.b;
    }
    V2::new(
        s.a.x + rescale128(t, dx, l_sq) as i64,
        s.a.y + rescale128(t, dy, l_sq) as i64,
    )
}

/// SEG::SquaredDistance (seg.cpp:691) : avec identité de Lagrange (i128).
pub fn seg_sqdist_kimath(s: Seg, p: V2) -> i128 {
    if p == s.a || p == s.b {
        return 0;
    }
    let abx = (s.b.x - s.a.x) as i128;
    let aby = (s.b.y - s.a.y) as i128;
    let apx = (p.x - s.a.x) as i128;
    let apy = (p.y - s.a.y) as i128;
    if aby == 0 {
        let dx = if p.x <= s.a.x.min(s.b.x) {
            if s.a.x <= s.b.x { apx } else { (p.x - s.b.x) as i128 }
        } else if p.x >= s.a.x.max(s.b.x) {
            if s.a.x >= s.b.x { apx } else { (p.x - s.b.x) as i128 }
        } else {
            0
        };
        return dx * dx + apy * apy;
    }
    if abx == 0 {
        let dy = if p.y <= s.a.y.min(s.b.y) {
            if s.a.y <= s.b.y { apy } else { (p.y - s.b.y) as i128 }
        } else if p.y >= s.a.y.max(s.b.y) {
            if s.a.y >= s.b.y { apy } else { (p.y - s.b.y) as i128 }
        } else {
            0
        };
        return apx * apx + dy * dy;
    }
    let e = apx * abx + apy * aby;
    if e <= 0 {
        return apx * apx + apy * apy;
    }
    let f = abx * abx + aby * aby;
    if e >= f {
        let bpx = (p.x - s.b.x) as i128;
        let bpy = (p.y - s.b.y) as i128;
        return bpx * bpx + bpy * bpy;
    }
    let cross = abx * apy - aby * apx; // CrossWide
    rescale128(cross, cross, f)
}

/// SEG::Distance (seg.cpp) : isqrt(SquaredDistance) en entier.
pub fn seg_distance(s: Seg, p: V2) -> i64 {
    isqrt128(seg_sqdist_kimath(s, p)) as i64
}

/// SHAPE_LINE_CHAIN::NearestPoint (shape_line_chain.cpp:2612), sans arcs :
/// min sur les segments de SEG::Distance, puis SEG::NearestPoint.
pub fn chain_nearest_point(chain: &LineChain, p: V2) -> V2 {
    if chain.point_count() == 0 {
        return V2::new(0, 0);
    }
    let mut min_d = i64::MAX;
    let mut nearest = 0usize;
    for i in 0..chain.segment_count() {
        let d = seg_distance(chain.segment(i), p);
        if d < min_d {
            min_d = d;
            nearest = i;
        }
    }
    seg_nearest_point(p, chain.segment(nearest))
}

/// SHAPE_LINE_CHAIN::POINT_INSIDE_TRACKER (shape_line_chain.cpp:3343) — 1:1.
pub struct PointInsideTracker {
    point: V2,
    last_point: V2,
    first_point: V2,
    finished: bool,
    state: i32,
    count: i64,
}

impl PointInsideTracker {
    pub fn new(p: V2) -> Self {
        Self { point: p, last_point: V2::new(0, 0), first_point: V2::new(0, 0), finished: false, state: 0, count: 0 }
    }
    fn process_vertex(&mut self, ip: V2, ip_next: V2) -> bool {
        if ip_next.y == self.point.y
            && (ip_next.x == self.point.x
                || (ip.y == self.point.y && ((ip_next.x > self.point.x) == (ip.x < self.point.x))))
        {
            self.finished = true;
            self.state = -1;
            return false;
        }
        if (ip.y < self.point.y) != (ip_next.y < self.point.y) {
            if ip.x >= self.point.x {
                if ip_next.x > self.point.x {
                    self.state = 1 - self.state;
                } else {
                    let d = (ip.x - self.point.x) as f64 * (ip_next.y - self.point.y) as f64
                        - (ip_next.x - self.point.x) as f64 * (ip.y - self.point.y) as f64;
                    if d == 0.0 {
                        self.finished = true;
                        self.state = -1;
                        return false;
                    }
                    if (d > 0.0) == (ip_next.y > ip.y) {
                        self.state = 1 - self.state;
                    }
                }
            } else if ip_next.x > self.point.x {
                let d = (ip.x - self.point.x) as f64 * (ip_next.y - self.point.y) as f64
                    - (ip_next.x - self.point.x) as f64 * (ip.y - self.point.y) as f64;
                if d == 0.0 {
                    self.finished = true;
                    self.state = -1;
                    return false;
                }
                if (d > 0.0) == (ip_next.y > ip.y) {
                    self.state = 1 - self.state;
                }
            }
        }
        true
    }
    pub fn add_polyline(&mut self, poly: &LineChain) {
        if self.count == 0 {
            self.last_point = poly.point(0);
            self.first_point = poly.point(0);
        }
        self.count += poly.point_count() as i64;
        for i in 1..poly.point_count() {
            let p = poly.point(i);
            if !self.process_vertex(self.last_point, p) {
                return;
            }
            self.last_point = p;
        }
    }
    pub fn is_inside(&mut self) -> bool {
        self.process_vertex(self.last_point, self.first_point);
        self.state > 0
    }
}

/// TestSegmentHit (trigo.cpp:173) — 1:1, entiers.
pub fn test_segment_hit(ref_p: V2, start: V2, end: V2, dist: i64) -> bool {
    let xmin = start.x.min(end.x);
    let xmax = start.x.max(end.x);
    let ymin = start.y.min(end.y);
    let ymax = start.y.max(end.y);
    let dx = start.x - ref_p.x;
    let dy = start.y - ref_p.y;
    if ymin - ref_p.y > dist || ref_p.y - ymax > dist {
        return false;
    }
    if xmin - ref_p.x > dist || ref_p.x - xmax > dist {
        return false;
    }
    if start.x == end.x && ref_p.y > ymin && ref_p.y < ymax {
        return dx.abs() <= dist;
    }
    if start.y == end.y && ref_p.x > xmin && ref_p.x < xmax {
        return dy.abs() <= dist;
    }
    let seg = Seg { a: start, b: end, width: 0 };
    seg_sqdist_kimath(seg, ref_p) < ((dist + 1) as i128) * ((dist + 1) as i128)
}

/// SHAPE_LINE_CHAIN::Simplify (shape_line_chain.cpp:2995), chaîne ouverte sans arcs.
pub fn simplify_tol(chain: &mut LineChain, tol: i64) {
    let n = chain.pts.len();
    if n < 3 || chain.closed {
        return;
    }
    let mut new_points: Vec<V2> = Vec::with_capacity(n);
    let mut start_idx = 0usize;
    while start_idx < n {
        new_points.push(chain.pts[start_idx]);
        if start_idx == n - 2 {
            break;
        }
        let mut end_idx = (start_idx + 2) % n;
        let mut can_simplify = true;
        while can_simplify && end_idx != start_idx && end_idx > start_idx {
            let mut test_idx = (start_idx + 1) % n;
            while test_idx != end_idx {
                if !test_segment_hit(chain.pts[test_idx], chain.pts[start_idx], chain.pts[end_idx], tol) {
                    can_simplify = false;
                    break;
                }
                test_idx = (test_idx + 1) % n;
            }
            if can_simplify {
                end_idx = (end_idx + 1) % n;
            }
        }
        if end_idx == (start_idx + 2) % n {
            start_idx += 1;
        } else {
            start_idx = (end_idx + n - 1) % n;
            if start_idx >= n {
                break;
            }
        }
    }
    chain.pts = new_points;
}

/// SHAPE_LINE_CHAIN::CompareGeometry (shape_line_chain.cpp:2745), non cyclique.
pub fn compare_geometry(a: &LineChain, b: &LineChain, epsilon: i64) -> bool {
    let mut a = a.clone();
    let mut b = b.clone();
    simplify_tol(&mut a, 0);
    simplify_tol(&mut b, 0);
    if a.pts.len() != b.pts.len() {
        return false;
    }
    for i in 0..a.pts.len() {
        if (a.pts[i].x - b.pts[i].x).abs() > epsilon || (a.pts[i].y - b.pts[i].y).abs() > epsilon {
            return false;
        }
    }
    true
}

/// SHAPE_LINE_CHAIN::Insert (point, sans arcs) : insère aP à l'index aVertex.
pub fn insert_pt(chain: &mut LineChain, vertex: usize, p: V2) {
    if vertex >= chain.pts.len() {
        chain.pts.push(p);
    } else {
        chain.pts.insert(vertex, p);
    }
}

/// SHAPE_LINE_CHAIN::Area (shape_line_chain.cpp:2910) — chaîne fermée, aire signée * -0.5.
pub fn polygon_area(chain: &LineChain) -> f64 {
    if !chain.closed {
        return 0.0;
    }
    let n = chain.pts.len();
    let mut area = 0.0f64;
    let mut j = n - 1;
    for i in 0..n {
        area += (chain.pts[j].x as f64 + chain.pts[i].x as f64)
            * (chain.pts[j].y as f64 - chain.pts[i].y as f64);
        j = i;
    }
    -area * 0.5
}

/// SEG::IntersectLines = Intersect(aSeg, false, true) : intersection de droites (non bornée).
/// Même formule de point que SEG::intersects (seg.cpp) : aSeg.A + rescale(param1_num, dir2, det).
pub fn seg_intersect_lines(a: Seg, b: Seg) -> Option<V2> {
    seg_intersect_point(a, b)
}

#[cfg(test)]
mod inside_dbg {
    use super::*;
    #[test]
    fn inside_rect_da2() {
        let clr = 127000 + 203200 / 2;
        let h = crate::pns::hull::octagonal_hull(
            V2::new(46345400 - 140050, 60788200 - 450050), V2::new(2 * 140050, 2 * 450050), clr, 0);
        eprintln!("hull={:?}", h.pts.iter().map(|q| (q.x, q.y)).collect::<Vec<_>>());
        eprintln!("inside={} onedge={}", point_inside_strict(&h, V2::new(46345400, 61288200)),
            point_on_edge_strict(&h, V2::new(46345400, 61288200)));
        assert!(point_inside_strict(&h, V2::new(46345400, 61288200)));
    }
}


/// distance au carré polygone convexe -> polygone convexe : 0 si intersection,
/// sinon min des distances sommet->autre dans les deux sens.
pub fn poly_poly_dist_sq(a: &[V2], b: &[V2]) -> i128 {
    let in_poly = |p: V2, poly: &[V2]| -> bool {
        let n = poly.len();
        let mut ins = false;
        let mut j = n - 1;
        for i in 0..n {
            let (xi, yi) = (poly[i].x, poly[i].y);
            let (xj, yj) = (poly[j].x, poly[j].y);
            if (yi > p.y) != (yj > p.y) && p.x < (xj - xi) * (p.y - yi) / (yj - yi) + xi {
                ins = !ins;
            }
            j = i;
        }
        ins
    };
    for p in a { if in_poly(*p, b) { return 0; } }
    for p in b { if in_poly(*p, a) { return 0; } }
    let n = a.len();
    let mut j = n - 1;
    for i in 0..n {
        let e = Seg { a: a[j], b: a[i], width: 0 };
        let m = b.len();
        let mut k = m - 1;
        for l in 0..m {
            let e2 = Seg { a: b[k], b: b[l], width: 0 };
            if seg_seg_intersect_exact(e, e2).is_some() { return 0; }
            k = l;
        }
        j = i;
    }
    let mut best = i128::MAX;
    for p in a { best = best.min(point_poly_dist_sq(*p, b)); }
    for p in b { best = best.min(point_poly_dist_sq(*p, a)); }
    best
}
