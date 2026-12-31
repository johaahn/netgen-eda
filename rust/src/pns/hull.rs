// Miroir de pns_utils.cpp : SegmentHull / OctagonalHull (hull 45° mitré), entiers nm.

use super::geom::{LineChain, Seg, V2};

pub fn kiround_pub(x: f64) -> i64 {
    kiround(x)
}

/// KiROUND(f64) = std::llround : half AWAY from zero (pas round() = half-to-even)
fn kiround(x: f64) -> i64 {
    if x >= 0.0 { (x + 0.5).floor() as i64 } else { (x - 0.5).ceil() as i64 }
}

fn sgn(v: i64) -> i64 {
    if v > 0 { 1 } else if v < 0 { -1 } else { 0 }
}

/// VECTOR2I::Perpendicular : (-y, x)
fn perpendicular(v: V2) -> V2 {
    V2::new(-v.y, v.x)
}

/// VECTOR2I::Resize(d) — chemin exact du vendor (vector2d.h:406) :
/// newX = sqrt( rescale(d*d, x*x, x*x+y*y) ) en entier (division tronquée),
/// puis KiROUND(newX) avec signe, le tout * sign(d).
fn resize(v: V2, d: i64) -> V2 {
    if v.x == 0 && v.y == 0 {
        return V2::new(0, 0);
    }
    let (new_x, new_y) = if v.x.abs() == v.y.abs() {
        let m = d.unsigned_abs() as f64 * std::f64::consts::FRAC_1_SQRT_2;
        (m, m)
    } else {
        let x_sq = v.x as i128 * v.x as i128;
        let y_sq = v.y as i128 * v.y as i128;
        let l_sq = x_sq + y_sq;
        let nl_sq = d as i128 * d as i128;
        // rescale<int64_t> (util.cpp:96) : arrondi half away from zero
        let rx = super::geom::rescale128(nl_sq, x_sq, l_sq);
        let ry = super::geom::rescale128(nl_sq, y_sq, l_sq);
        ((rx as f64).sqrt(), (ry as f64).sqrt())
    };
    let sx = if v.x < 0 { -kiround(new_x) } else { kiround(new_x) };
    let sy = if v.y < 0 { -kiround(new_y) } else { kiround(new_y) };
    if d < 0 {
        V2::new(-sx, -sy)
    } else {
        V2::new(sx, sy)
    }
}

/// SEG::Side(p) : signe du produit vectoriel (b-a) x (p-a)
fn side(s: Seg, p: V2) -> i64 {
    let cross = (s.b.x - s.a.x) as i128 * (p.y - s.a.y) as i128
        - (s.b.y - s.a.y) as i128 * (p.x - s.a.x) as i128;
    sgn(cross as i64)
}

fn is_segment_45_degree(s: Seg) -> bool {
    let dx = (s.b.x - s.a.x).abs();
    let dy = (s.b.y - s.a.y).abs();
    if dx <= 1 || dy <= 1 {
        return true;
    }
    let delta = dx - dy;
    (-1..=1).contains(&delta)
}

pub fn segment_hull_uses_normal_branch(s: Seg, clearance: i64) -> bool {
    // vendor : seg.A != seg.B && seg.Length() > aClearance/10, Length() = EuclideanNorm = RoundedHypot
    s.a != s.b && super::geom::euclidean_norm(s.b.x - s.a.x, s.b.y - s.a.y) > clearance / 10
}

/// OctagonalHull (pns_utils.cpp)
pub fn octagonal_hull(p0: V2, size: V2, clearance: i64, chamfer: i64) -> LineChain {
    let mut s = LineChain::closed(Vec::new());
    let (x0, y0) = (p0.x, p0.y);
    let (w, h) = (size.x, size.y);
    let c = clearance;
    let ch = chamfer;
    s.append(V2::new(x0 - c, y0 - c + ch));
    if ch != 0 {
        s.append(V2::new(x0 - c + ch, y0 - c));
    }
    s.append(V2::new(x0 + w + c - ch, y0 - c));
    if ch != 0 {
        s.append(V2::new(x0 + w + c, y0 - c + ch));
    }
    s.append(V2::new(x0 + w + c, y0 + h + c - ch));
    if ch != 0 {
        s.append(V2::new(x0 + w + c - ch, y0 + h + c));
    }
    s.append(V2::new(x0 - c + ch, y0 + h + c));
    if ch != 0 {
        s.append(V2::new(x0 - c, y0 + h + c - ch));
    }
    s
}


/// chamfer KiCad pour SH_CIRCLE : 2*(1 - 1/sqrt(2))*(r+cl) (pns_utils.cpp BuildHullForPrimitiveShape)
pub fn circle_hull_chamfer(r: i64, cl: i64) -> i64 {
    (2.0 * (1.0 - std::f64::consts::FRAC_1_SQRT_2) * (r + cl) as f64) as i64
}

/// SegmentHull (pns_utils.cpp) — hull 45° d'un segment.
pub fn segment_hull(s: Seg, clearance: i64, walkaround_thickness: i64) -> LineChain {
    let cl = clearance + walkaround_thickness / 2;
    let d = s.width as f64 / 2.0 + cl as f64;
    let x = 2.0 / (1.0 + std::f64::consts::SQRT_2) * d;
    let dr = kiround(d);
    let xr2 = kiround(x / 2.0);
    if std::env::var("PNS_DEBUG2").is_ok() {
        eprintln!("DBG seghull a=({},{}) b=({},{}) w={} cl={} d={} dr={} xr2={}",
            s.a.x, s.a.y, s.b.x, s.b.y, s.width, cl, d, dr, xr2);
    }

    let mut a = s.a;
    let mut b = s.b;
    let normal_branch = segment_hull_uses_normal_branch(s, clearance);
    let mut w = b.x - a.x;
    let mut h = b.y - a.y;
    let mut cl = cl;

    if a != b {
        if !is_segment_45_degree(s) {
            // pas 45° : si branche non normale, on diagonalise b = a + (sgn(w)*ll, sgn(h)*ll)
            if !normal_branch {
                let ll = w.abs().max(h.abs());
                b = V2::new(a.x + sgn(w) * ll, a.y + sgn(h) * ll);
            }
        } else {
            // 45° (ou quasi) : branche non normale -> ajustements de w/h et cl++
            if !normal_branch {
                let delta45 = (w.abs() - h.abs()).abs();
                if w.abs() <= 1 {
                    w = 0;
                    cl += 1;
                } else if h.abs() <= 1 {
                    h = 0;
                    cl += 1;
                } else if delta45 <= 2 {
                    let m = w.abs().max(h.abs());
                    w = sgn(w) * m;
                    h = sgn(h) * m;
                    cl += 2;
                }
                b = V2::new(a.x + w, a.y + h);
            }
        }
    }

    if a == b {
        let xx2 = kiround(2.0 * (1.0 - std::f64::consts::FRAC_1_SQRT_2) * d);
        return octagonal_hull(
            V2::new(a.x - s.width / 2, a.y - s.width / 2),
            V2::new(s.width, s.width),
            cl,
            xx2,
        );
    }

    let dir = V2::new(b.x - a.x, b.y - a.y);
    let p0 = resize(perpendicular(dir), dr);
    let ds = resize(perpendicular(dir), xr2);
    let pd = resize(dir, xr2);
    let dp = resize(dir, dr);

    let mut out = LineChain::closed(Vec::new());
    let add = |out: &mut LineChain, v: V2| out.append(v);
    add(&mut out, V2::new(b.x + p0.x + pd.x, b.y + p0.y + pd.y));
    add(&mut out, V2::new(b.x + dp.x + ds.x, b.y + dp.y + ds.y));
    add(&mut out, V2::new(b.x + dp.x - ds.x, b.y + dp.y - ds.y));
    add(&mut out, V2::new(b.x - p0.x + pd.x, b.y - p0.y + pd.y));
    add(&mut out, V2::new(a.x - p0.x - pd.x, a.y - p0.y - pd.y));
    add(&mut out, V2::new(a.x - dp.x - ds.x, a.y - dp.y - ds.y));
    add(&mut out, V2::new(a.x - dp.x + ds.x, a.y - dp.y + ds.y));
    add(&mut out, V2::new(a.x + p0.x - pd.x, a.y + p0.y - pd.y));

    // le hull doit être horaire (CW) : si le 1er segment a `a` à gauche, reverse
    if side(out.segment(0), a) < 0 {
        out = out.reverse();
        out.closed = true;
    }
    out
}

#[cfg(test)]
mod hull_tests {
    use super::*;

    #[test]
    fn vertical_wall_hull() {
        // mur x=20mm, y 2..18mm, width 0.2mm, clearance 0.2, walk 0.2
        let wall = Seg {
            a: V2::new(20_000_000, 2_000_000),
            b: V2::new(20_000_000, 18_000_000),
            width: 200_000,
        };
        let hull = segment_hull(wall, 200_000, 200_000);
        println!("hull: {:?}", hull.pts);
        assert_eq!(hull.point_count(), 8);
        // le hull doit englober le mur avec la marge
        assert!(hull.point_inside(V2::new(20_000_000, 10_000_000)));
    }
}

