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

/// COST_ESTIMATOR::CornerCost(aA, aB) — traduction 1:1 via DIRECTION_45::Angle strict.
pub fn corner_cost(a: Seg, b: Seg) -> i64 {
    use super::direction45::{angle_seg, AngleType};
    match angle_seg(a, b) {
        AngleType::AngObtuse => 10,
        AngleType::AngStraight => 5,
        AngleType::AngAcute => 50,
        AngleType::AngRight => 30,
        AngleType::AngHalfFull => 60,
        _ => 100,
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
pub type Obstacles = Vec<super::geom::Obstacle>;

fn collides(path: &LineChain, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    // distance segment-segment < clearance + demi-largeurs - epsilon (contact OK)
    const EPS: i64 = 2000; // 2 µm : marge d'arrondi, comme le clearance epsilon de KiCad
    for i in 0..path.segment_count() {
        let s = Seg { a: path.pts[i], b: path.pts[i + 1], width };
        for ob in obstacles {
            if super::geom::obstacle_collide(s, *ob, clearance - EPS) {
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
        let obstacles = vec![crate::pns::geom::Obstacle::Seg(wall)];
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

// ---------------------------------------------------------------------------
// Port fidèle de pns_optimizer.cpp : mergeObtuse, mergeColinear, Optimize.
// ---------------------------------------------------------------------------

/// DIRECTION_45::IsObtuse entre deux segments — version stricte (direction45).
pub fn is_obtuse(a: Seg, b: Seg) -> bool {
    super::direction45::is_obtuse(super::direction45::dir_of_seg(a), super::direction45::dir_of_seg(b))
}

/// intersection des droites portant s1 et s2 (comme SEG::IntersectLines).
pub fn intersect_lines(s1: Seg, s2: Seg) -> Option<V2> {
    super::geom::seg_intersect_point(s1, s2)
}

/// OPTIMIZER::mergeObtuse (pns_optimizer.cpp)
pub fn merge_obtuse(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    let segs_pre = path.segment_count();
    let mut step = path.point_count() as i64 - 3;
    if step < 0 {
        return false;
    }
    let mut current = path.clone();
    loop {
        let n_segs = current.segment_count() as i64;
        let max_step = n_segs - 2;
        if step > max_step {
            step = max_step;
        }
        if step < 2 {
            *path = current;
            return path.segment_count() < segs_pre;
        }
        let mut found = false;
        let mut n = 0i64;
        while n < n_segs - step {
            let s1 = current.segment(n as usize);
            let s2 = current.segment((n + step) as usize);
            if is_obtuse(s1, s2) {
                if let Some(ip) = intersect_lines(s1, s2) {
                    let s1opt = Seg { a: s1.a, b: ip, width: s1.width };
                    let s2opt = Seg { a: ip, b: s2.b, width: s2.width };
                    if is_obtuse(s1opt, s2opt) {
                        let mut opt = LineChain::from_pts(vec![s1opt.a, s1opt.b, s2opt.b]);
                        let opt_segs: Vec<Seg> = (0..opt.segment_count())
                            .map(|i| Seg { width, ..opt.segment(i) })
                            .collect();
                        let collides = opt_segs.iter().any(|ps| {
                            obstacles.iter().any(|ob| super::geom::obstacle_collide(*ps, *ob, clearance - 2000))
                        });
                        if !collides {
                            // Replace(s1.Index()+1, s2.Index(), ip)
                            let mut pts = current.pts.clone();
                            pts.truncate((n + 1) as usize);
                            pts.push(ip);
                            pts.extend_from_slice(&current.pts[((n + step) as usize + 1)..]);
                            current.pts = pts;
                            current.simplify2();
                            found = true;
                            break;
                        }
                    }
                }
            }
            n += 1;
        }
        if !found {
            if step <= 2 {
                *path = current;
                return path.segment_count() < segs_pre;
            }
            step -= 1;
        }
    }
}

/// OPTIMIZER::mergeColinear (pns_optimizer.cpp)
pub fn merge_colinear(path: &mut LineChain) -> bool {
    let n_segs = path.segment_count();
    let mut i = 0;
    while i + 1 < path.segment_count() {
        let s1 = path.segment(i);
        let s2 = path.segment(i + 1);
        let len1 = (s1.b.x - s1.a.x) as i128 * (s1.b.x - s1.a.x) as i128
            + (s1.b.y - s1.a.y) as i128 * (s1.b.y - s1.a.y) as i128;
        let len2 = (s2.b.x - s2.a.x) as i128 * (s2.b.x - s2.a.x) as i128
            + (s2.b.y - s2.a.y) as i128 * (s2.b.y - s2.a.y) as i128;
        if len1 == 0 || len2 == 0 {
            i += 1;
            continue;
        }
        // colinéaire : cross == 0 et dot > 0
        let cross = (s1.b.x - s1.a.x) as i128 * (s2.b.y - s2.a.y) as i128
            - (s1.b.y - s1.a.y) as i128 * (s2.b.x - s2.a.x) as i128;
        let dot = (s1.b.x - s1.a.x) as i128 * (s2.b.x - s2.a.x) as i128
            + (s1.b.y - s1.a.y) as i128 * (s2.b.y - s2.a.y) as i128;
        if cross == 0 && dot > 0 {
            path.pts.remove(i + 1);
        } else {
            i += 1;
        }
    }
    path.segment_count() < n_segs
}

pub const MERGE_SEGMENTS: u32 = 0x01;
pub const SMART_PADS: u32 = 0x02;
pub const MERGE_OBTUSE: u32 = 0x04;
pub const FANOUT_CLEANUP: u32 = 0x08;
pub const MERGE_COLINEAR: u32 = 0x80;

/// OPTIMIZER::Optimize (dispatch fidèle, sans fanout/smartPads pour l'instant).
pub fn optimize(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64, effort: u32) -> bool {
    let mut changed = false;
    if effort & MERGE_SEGMENTS != 0 {
        changed |= merge_full(path, width, obstacles, clearance);
    }
    if effort & MERGE_OBTUSE != 0 {
        changed |= merge_obtuse(path, width, obstacles, clearance);
    }
    if effort & MERGE_COLINEAR != 0 {
        changed |= merge_colinear(path);
    }
    changed
}
