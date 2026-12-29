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
#[derive(Clone, Copy, Debug)]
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

/// Entrée du moteur "pns" (R17) : port Rust du push-and-shove KiCad en entiers nm.
/// Non encore implémenté — retournera une erreur explicite par net.
pub fn route_net_pns(_state: &serde_json::Value, net: &str) -> Result<(serde_json::Value, serde_json::Value), String> {
    Err(format!("pns engine: port Rust en cours (rust/src/pns.rs), net {} non routé", net))
}
