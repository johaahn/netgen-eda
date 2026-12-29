// Miroir de pns_optimizer.cpp : mergeFull/mergeStep + COST_ESTIMATOR::CornerCost.
// Entiers nm. Collision check via un callback (Node) — ici simplifié : on teste
// contre les obstacles fournis (segments des autres nets) avec clearance.

use super::direction45::{build_initial_trace, CornerMode};
use super::geom::{seg_seg_collide, LineChain, Seg, V2};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Angle {
    Obtuse,
    Straight,
    Acute,
    Right,
    HalfFull,
    Other,
}

/// direction d'un segment en "45°" : horizontal/vertical/diagonale.
fn dir45(s: Seg) -> (i64, i64) {
    let dx = s.b.x - s.a.x;
    let dy = s.b.y - s.a.y;
    let sx = dx.signum();
    let sy = dy.signum();
    if dx.abs() > dy.abs() * 2 {
        (sx, 0)
    } else if dy.abs() > dx.abs() * 2 {
        (0, sy)
    } else if dx.abs() == dy.abs() {
        (sx, sy)
    } else if dx.abs() > dy.abs() {
        (sx, 0)
    } else {
        (0, sy)
    }
}

pub fn angle_between(a: Seg, b: Seg) -> Angle {
    let da = dir45(a);
    let db = dir45(b);
    if da == db {
        return Angle::Straight;
    }
    // angle entre directions (unités 45°)
    let dot = da.0 * db.0 + da.1 * db.1; // -1..2
    if dot == 2 {
        Angle::Straight
    } else if dot == 1 {
        Angle::Right
    } else if dot == 0 {
        Angle::HalfFull
    } else if dot == -1 {
        Angle::Obtuse
    } else {
        // dx=-1,dy=-1 vs... produit -2 impossible sauf vecteurs opposés déjà géré
        Angle::Acute
    }
}

pub fn corner_cost(a: Seg, b: Seg) -> i64 {
    match angle_between(a, b) {
        Angle::Obtuse => 10,
        Angle::Straight => 5,
        Angle::Acute => 50,
        Angle::Right => 30,
        Angle::HalfFull => 60,
        Angle::Other => 100,
    }
}

pub fn corner_cost_line(line: &LineChain) -> i64 {
    let mut total = 0i64;
    for i in 0..line.segment_count().saturating_sub(1) {
        total += corner_cost(line.segment(i), line.segment(i + 1));
    }
    total
}

/// obstacles pour le check de collision du bypass (segments autres nets)
pub type Obstacles = Vec<Seg>;

fn collides(path: &LineChain, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    // distance segment-segment < clearance + demi-largeurs - epsilon (contact OK)
    const EPS: i64 = 2000; // 2 µm : marge d'arrondi, comme le clearance epsilon de KiCad
    for i in 0..path.segment_count() {
        let s = Seg { a: path.pts[i], b: path.pts[i + 1], width };
        for ob in obstacles {
            let need = (clearance + s.width / 2 + ob.width / 2 - EPS).max(1);
            if super::geom::seg_seg_dist(s, *ob) < need as f64 {
                return true;
            }
        }
    }
    false
}

fn replace_range(path: &mut LineChain, i0: usize, i1: usize, bypass: &LineChain) {
    // Replace(s1.Index(), s2.Index(), bypass) : remplace les points i0..=i1 par bypass
    // Replace(s1.Index()=i0, s2.Index()=i1, bypass) : bypass contient déjà les
    // deux extrémités (s1.A = pts[i0], s2.B = pts[i1+1]).
    let mut np = path.pts[..i0].to_vec();
    np.extend_from_slice(&bypass.pts);
    if i1 + 1 < path.pts.len() {
        np.extend_from_slice(&path.pts[i1 + 2..]);
    }
    path.pts = np;
}

/// mergeStep (pns_optimizer.cpp) — une passe avec le pas `step`.
pub fn merge_step(path: &mut LineChain, step: usize, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    let n_segs = path.segment_count();
    let cost_orig = corner_cost_line(path);
    if n_segs < 2 {
        return false;
    }
    let mut n = 0usize;
    while n + step < n_segs {
        let s1 = path.segment(n);
        let s2 = path.segment(n + step);
        let mut c0 = i64::MAX;
        let mut c1 = i64::MAX;
        let mut p0: Option<LineChain> = None;
        let mut p1: Option<LineChain> = None;
        for i in 0..2 {
            let bypass = build_initial_trace(s1.a, s2.b, i == 1, CornerMode::Mitered45);
            let mut cand = path.clone();
            replace_range(&mut cand, n, n + step, &bypass);
            cand.simplify2();
            if !collides(&cand, width, obstacles, clearance) {
                let c = corner_cost_line(&cand);
                if i == 0 { c0 = c; p0 = Some(cand); } else { c1 = c; p1 = Some(cand); }
            }
        }
        if std::env::var("OPT_DBG").is_ok() {
            eprintln!("step n={} n_segs={} cost_orig={} c0={} c1={} coll0={} coll1={}",
                n, n_segs, cost_orig, c0, c1,
                collides(&build_initial_trace(s1.a, s2.b, false, CornerMode::Mitered45), width, obstacles, clearance),
                collides(&build_initial_trace(s1.a, s2.b, true, CornerMode::Mitered45), width, obstacles, clearance));
        }
        let chosen = if c0 < cost_orig && c0 < c1 {
            p0
        } else if c1 < cost_orig {
            p1
        } else {
            None
        };
        if let Some(c) = chosen {
            *path = c;
            return true;
        }
        n += 1;
    }
    false
}

/// mergeFull (pns_optimizer.cpp)
pub fn merge_full(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    let segs_pre = path.segment_count();
    path.simplify2();
    let mut step = path.segment_count().checked_sub(1).unwrap_or(0);
    loop {
        let n_segs = path.segment_count();
        let max_step = n_segs.saturating_sub(2);
        if step > max_step {
            step = max_step;
        }
        if step < 1 {
            break;
        }
        if !merge_step(path, step, width, obstacles, clearance) {
            step -= 1;
        }
        if step == 0 {
            break;
        }
    }
    path.segment_count() < segs_pre
}

#[cfg(test)]
mod opt_tests {
    use super::*;
    use crate::pns::geom::{LineChain, Seg, V2};

    #[test]
    fn merge_wall_hug_to_chamfer() {
        // chemin walkaround autour du mur (hull hug)
        let path_pts = vec![
            V2::new(4_000_000, 10_000_000),
            V2::new(19_600_000, 10_000_000),
            V2::new(19_600_000, 1_834_315),
            V2::new(19_834_315, 1_600_000),
            V2::new(20_165_685, 1_600_000),
            V2::new(20_400_000, 1_834_315),
            V2::new(20_400_000, 10_000_000),
            V2::new(34_000_000, 10_000_000),
        ];
        let mut path = LineChain::from_pts(path_pts);
        let wall = Seg {
            a: V2::new(20_000_000, 2_000_000),
            b: V2::new(20_000_000, 18_000_000),
            width: 200_000,
        };
        let obstacles = vec![wall];
        let before = path.clone();
        merge_full(&mut path, 200_000, &obstacles, 200_000);
        println!("before: {:?}", before.pts);
        println!("after:  {:?}", path.pts);
    }
}

#[cfg(test)]
mod dbg2 {
    use super::*;
    use crate::pns::geom::{LineChain, Seg, V2};
    #[test]
    fn collides_orig() {
        let path = LineChain::from_pts(vec![
            V2::new(4_000_000, 10_000_000), V2::new(19_600_000, 10_000_000),
            V2::new(19_600_000, 1_834_315), V2::new(19_834_315, 1_600_000),
            V2::new(20_165_685, 1_600_000), V2::new(20_400_000, 1_834_315),
            V2::new(20_400_000, 10_000_000), V2::new(34_000_000, 10_000_000),
        ]);
        let wall = Seg { a: V2::new(20_000_000, 2_000_000), b: V2::new(20_000_000, 18_000_000), width: 200_000 };
        for i in 0..path.segment_count() {
            let s = Seg { a: path.pts[i], b: path.pts[i+1], width: 200_000 };
            println!("seg {} collide={}", i, seg_seg_collide(s, wall, 200_000));
        }
    }
}
