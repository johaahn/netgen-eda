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
    // OPTIMIZER::checkColliding -> CheckColliding -> collideSimple (clearance + w/2 - 1, strict)
    for i in 0..path.segment_count() {
        let s = Seg { a: path.pts[i], b: path.pts[i + 1], width };
        for ob in obstacles {
            if super::geom::obstacle_collide(s, *ob, clearance) {
                if std::env::var("OPT_DBG").is_ok() {
                    eprintln!("OPT collide seg=({},{})->({},{}) ob={:?}", s.a.x, s.a.y, s.b.x, s.b.y, ob);
                }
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
            // vendor: checkColliding(aLine, bypass) — collision du BYPASS seul
            if collides(&bypass, width, obstacles, clearance) {
                continue;
            }
            let mut cand = path.clone();
            replace_range(&mut cand, n, n + step, &bypass);
            cand.simplify2();
            let c = corner_cost_line(&cand);
            if i == 0 { c0 = c; p0 = Some(cand); } else { c1 = c; p1 = Some(cand); }
        }
        if std::env::var("OPT_DBG").is_ok() {
            eprintln!("OPT n={} step={} cost_orig={} c0={} c1={} s1=({},{})->({},{}) s2b=({},{})",
                n, step, cost_orig, c0, c1, s1.a.x, s1.a.y, s1.b.x, s1.b.y, s2.b.x, s2.b.y);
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
pub const REQUIRE_OBTUSE_ANGLES: u32 = 0x10;
pub const LIMIT_CORNER_COUNT: u32 = 0x20;
pub const MERGE_COLINEAR: u32 = 0x80;

/// Contexte pour les passes nécessitant le monde (SMART_PADS / FANOUT_CLEANUP).
pub struct OptCtx<'a> {
    pub node: &'a super::node::Node,
    pub layer: i32,
    pub net: u32,
}

// ===========================================================================
// OPTIMIZER::mergeObtuse (pns_optimizer.cpp:542) + dragFixCorner(s) (776-890) + cache.
// ===========================================================================

/// OPTIMIZER::mergeObtuse — 1:1.
pub fn merge_obtuse(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    use super::geom::{seg_intersect_lines, polygon_area};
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
                if let Some(ip) = seg_intersect_lines(s1, s2) {
                    let s1opt = Seg { a: s1.a, b: ip, width: s1.width };
                    let s2opt = Seg { a: ip, b: s2.b, width: s2.width };
                    if is_obtuse(s1opt, s2opt) {
                        let mut opt_path = LineChain::from_pts(vec![s1opt.a, ip, s2opt.b]);
                        // checkColliding sur le chemin opt
                        if !collides(&opt_path, width, obstacles, clearance) {
                            let mut cand = current.clone();
                            replace_range(&mut cand, n as usize, (n + step) as usize, &opt_path);
                            cand.simplify2();
                            current = cand;
                            found = true;
                            break;
                        }
                    }
                }
            }
            n += 1;
        }
        if !found {
            step -= 1;
        }
        if step == 0 {
            break;
        }
    }
    *path = current;
    path.segment_count() < segs_pre
}

fn is_obtuse(s1: Seg, s2: Seg) -> bool {
    use super::direction45::{angle_seg, AngleType};
    matches!(angle_seg(s1, s2), AngleType::AngObtuse)
}

/// OPTIMIZER::dragFixCorner (pns_optimizer.cpp:776) — 1:1 (sans arcs).
pub fn drag_fix_corner(path: &mut LineChain, v_idx: i64, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    use super::direction45::{angle_seg, AngleType};
    use super::geom::polygon_area;
    if v_idx <= 0 || v_idx >= path.point_count() as i64 - 1 {
        return false;
    }
    let s1 = path.segment((v_idx - 1) as usize);
    let s2 = path.segment(v_idx as usize);
    let ang = angle_seg(s1, s2);
    if !matches!(ang, AngleType::AngRight | AngleType::AngAcute | AngleType::AngHalfFull) {
        return false;
    }
    let mut best_bypass: Option<LineChain> = None;
    let mut best_area = f64::MAX;
    for posture in 0..2 {
        let bypass = super::direction45::build_initial_trace(s1.a, s2.b, posture == 1, super::direction45::CornerMode::Mitered45);
        if bypass.segment_count() < 1 {
            continue;
        }
        if collides(&bypass, width, obstacles, clearance) {
            continue;
        }
        // boucle s1.A -> vertex -> s2.B -> bypass inversé, aire absolue
        let mut lp = LineChain::from_pts(vec![s1.a, path.pts[v_idx as usize], s2.b]);
        for j in (0..bypass.point_count()).rev() {
            lp.append(bypass.pts[j]);
        }
        lp.closed = true;
        let area = polygon_area(&lp).abs();
        if area < best_area {
            best_area = area;
            best_bypass = Some(bypass);
        }
    }
    let Some(bb) = best_bypass else { return false };
    replace_range(path, (v_idx - 1) as usize, v_idx as usize, &bb);
    path.simplify2();
    true
}

/// OPTIMIZER::dragFixCorners (pns_optimizer.cpp:839) — 1:1 (anchor = dernier point).
pub fn drag_fix_corners(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64) -> bool {
    use super::direction45::{angle_seg, AngleType};
    if path.segment_count() == 0 {
        return false;
    }
    let anchor = path.last();
    let mut anchor_idx = path.find(anchor, 0);
    if anchor_idx <= 0 {
        return false;
    }
    let mut changed = false;
    if anchor_idx >= path.point_count() as i64 - 1 {
        if anchor_idx > 0 {
            changed = drag_fix_corner(path, anchor_idx - 1, width, obstacles, clearance);
        }
        return changed;
    }
    let ang = angle_seg(path.segment((anchor_idx - 1) as usize), path.segment(anchor_idx as usize));
    if ang == AngleType::AngStraight {
        changed |= drag_fix_corner(path, anchor_idx - 1, width, obstacles, clearance);
        super::geom::split_strict(path, anchor);
        anchor_idx = path.find(anchor, 0);
        if anchor_idx > 0 && anchor_idx < path.point_count() as i64 - 1 {
            changed |= drag_fix_corner(path, anchor_idx + 1, width, obstacles, clearance);
        }
    } else {
        changed = drag_fix_corner(path, anchor_idx, width, obstacles, clearance);
    }
    changed
}

// ===========================================================================
// OPTIMIZER cache (pns_optimizer.cpp:160-210) — structurelle (perf uniquement).
// ===========================================================================

#[derive(Default)]
pub struct OptCache {
    pub static_items: Vec<usize>,
    pub dynamic_items: Vec<usize>,
}

impl OptCache {
    /// OPTIMIZER::cacheAdd.
    pub fn cache_add(&mut self, item: usize, is_static: bool) {
        if is_static {
            self.static_items.push(item);
        } else {
            self.dynamic_items.push(item);
        }
    }
    /// OPTIMIZER::ClearCache.
    pub fn clear_cache(&mut self, static_only: bool) {
        if static_only {
            self.static_items.clear();
        } else {
            self.static_items.clear();
            self.dynamic_items.clear();
        }
    }
}

/// OPTIMIZER::Optimize (dispatch fidèle pns_optimizer.cpp:684).
pub fn optimize(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64, effort: u32) -> bool {
    optimize_ctx(path, width, obstacles, clearance, effort, None)
}

pub fn optimize_ctx(path: &mut LineChain, width: i64, obstacles: &Obstacles, clearance: i64, effort: u32, ctx: Option<OptCtx>) -> bool {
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
    if effort & REQUIRE_OBTUSE_ANGLES != 0 {
        changed |= drag_fix_corners(path, width, obstacles, clearance);
    }
    if let Some(c) = ctx {
        if effort & SMART_PADS != 0 {
            changed |= run_smart_pads(path, width, c.node, c.layer, c.net, obstacles, clearance);
        }
    }
    changed
}

// ===========================================================================
// Traduction stricte de OPTIMIZER::runSmartPads / smartPadsSingle /
// computeBreakouts / rectBreakouts (pns_optimizer.cpp).
// ===========================================================================

use super::direction45::{angle, angle_seg, dir_of_seg, AngleType};
use super::geom::{point_seg_dist_sq, seg_circle_dist_sq, seg_rect_dist_sq, Obstacle};
use super::node::{CollisionSearchOptions, Node};

/// Valeurs numériques de DIRECTION_45::AngleType (direction45.h).
fn angle_val(a: AngleType) -> u32 {
    match a {
        AngleType::AngObtuse => 0x01,
        AngleType::AngRight => 0x02,
        AngleType::AngAcute => 0x04,
        AngleType::AngStraight => 0x08,
        AngleType::AngHalfFull => 0x10,
        AngleType::AngUndefined => 0x20,
    }
}

fn count_corners(line: &LineChain, forbidden_mask: u32) -> i64 {
    let mut cc = 0i64;
    for i in 0..line.segment_count().saturating_sub(1) {
        if angle_val(angle_seg(line.segment(i), line.segment(i + 1))) & forbidden_mask != 0 {
            cc += 1;
        }
    }
    cc
}

fn chain2(a: V2, b: V2) -> LineChain {
    LineChain::from_pts(vec![a, b])
}

fn chain3(a: V2, b: V2, c: V2) -> LineChain {
    LineChain::from_pts(vec![a, b, c])
}

/// OPTIMIZER::rectBreakouts — traduction 1:1 (c = centre, sx/sy = pleine taille).
fn rect_breakouts(width: i64, c: V2, sx: i64, sy: i64, permit_diagonal: bool) -> Vec<LineChain> {
    let mut breakouts: Vec<LineChain> = Vec::with_capacity(12);
    let mut d_offset = V2::new(0, 0);
    if sx > sy {
        d_offset.x = (sx - sy) / 2;
    } else if sx < sy {
        d_offset.y = (sy - sx) / 2;
    }
    let d_vert = V2::new(0, sy / 2 + width);
    let d_horiz = V2::new(sx / 2 + width, 0);
    breakouts.push(chain2(c, V2::new(c.x + d_horiz.x, c.y + d_horiz.y)));
    breakouts.push(chain2(c, V2::new(c.x - d_horiz.x, c.y - d_horiz.y)));
    breakouts.push(chain2(c, V2::new(c.x + d_vert.x, c.y + d_vert.y)));
    breakouts.push(chain2(c, V2::new(c.x - d_vert.x, c.y - d_vert.y)));
    if permit_diagonal {
        let l = width + sx.min(sy) / 2;
        if sx >= sy {
            breakouts.push(chain3(c, V2::new(c.x + d_offset.x, c.y + d_offset.y), V2::new(c.x + d_offset.x + l, c.y + d_offset.y + l)));
            breakouts.push(chain3(c, V2::new(c.x + d_offset.x, c.y + d_offset.y), V2::new(c.x + d_offset.x + l, c.y + d_offset.y - l)));
            breakouts.push(chain3(c, V2::new(c.x - d_offset.x, c.y - d_offset.y), V2::new(c.x - d_offset.x - l, c.y - d_offset.y + l)));
            breakouts.push(chain3(c, V2::new(c.x - d_offset.x, c.y - d_offset.y), V2::new(c.x - d_offset.x - l, c.y - d_offset.y - l)));
        } else {
            breakouts.push(chain3(c, V2::new(c.x + d_offset.x, c.y + d_offset.y), V2::new(c.x + d_offset.x + l, c.y + d_offset.y + l)));
            breakouts.push(chain3(c, V2::new(c.x - d_offset.x, c.y - d_offset.y), V2::new(c.x - d_offset.x + l, c.y - d_offset.y - l)));
            breakouts.push(chain3(c, V2::new(c.x + d_offset.x, c.y + d_offset.y), V2::new(c.x + d_offset.x - l, c.y + d_offset.y + l)));
            breakouts.push(chain3(c, V2::new(c.x - d_offset.x, c.y - d_offset.y), V2::new(c.x - d_offset.x - l, c.y - d_offset.y - l)));
        }
    }
    breakouts
}

/// OPTIMIZER::computeBreakouts — dispatch (formes supportées : Rect, Seg approximé).
/// OPTIMIZER::circleBreakouts — traduction 1:1 (8 directions, v0 = (r*sqrt2, 0) tourné de -angle).
fn circle_breakouts(width: i64, c: V2, r: i64, _permit_diagonal: bool) -> Vec<LineChain> {
    let mut breakouts = Vec::with_capacity(8);
    let v0x = kiround(r as f64 * std::f64::consts::SQRT_2);
    for k in 0..8 {
        let angle = -(k as f64) * 45.0_f64.to_radians();
        let (ca, sa) = (angle.cos(), angle.sin());
        let vx = kiround(v0x as f64 * ca);
        let vy = kiround(v0x as f64 * sa);
        breakouts.push(chain2(c, V2::new(c.x + vx, c.y + vy)));
    }
    let _ = width;
    breakouts
}

fn kiround(x: f64) -> i64 {
    (if x >= 0.0 { x + 0.5 } else { x - 0.5 }).floor() as i64
}

fn compute_breakouts(width: i64, ob: &Obstacle, permit_diagonal: bool) -> Vec<LineChain> {
    match ob {
        Obstacle::Circle { c, r } => circle_breakouts(width, *c, *r, permit_diagonal),
        Obstacle::Rect { c, hx, hy } => rect_breakouts(width, *c, 2 * hx, 2 * hy, permit_diagonal),
        Obstacle::Poly { pts, c } => {
            let (x0, y0, x1, y1) = super::geom::poly_bbox(&pts[..]);
            rect_breakouts(width, *c, x1 - x0, y1 - y0, permit_diagonal)
        }
        Obstacle::Seg(s) => {
            // ApproximateSegmentAsRect
            let mx = (s.a.x + s.b.x) / 2;
            let my = (s.a.y + s.b.y) / 2;
            let dx = (s.b.x - s.a.x).abs();
            let dy = (s.b.y - s.a.y).abs();
            let (hx, hy) = if dx > dy { (dx / 2 + s.width / 2, s.width / 2) } else { (s.width / 2, dy / 2 + s.width / 2) };
            rect_breakouts(width, V2::new(mx, my), 2 * hx, 2 * hy, permit_diagonal)
        }
    }
}

/// OPTIMIZER::smartPadsSingle — traduction 1:1. Retourne p_best ou -1.
fn smart_pads_single(
    path: &mut LineChain,
    pad: &Obstacle,
    a_end: bool,
    a_end_vertex: i64,
    width: i64,
    node: &Node,
    layer: i32,
    net: u32,
    obstacles: &Obstacles,
    clearance: i64,
) -> i64 {
    const FORBIDDEN: u32 = 0x04 | 0x02 | 0x10 | 0x20; // ACUTE|RIGHT|HALF_FULL|UNDEFINED
    let breakouts = compute_breakouts(width, pad, true);
    let line = if a_end { path.reverse() } else { path.clone() };
    let p_end = a_end_vertex.min(3).min(line.point_count() as i64 - 1);
    let mut variants: Vec<(i64, i64, LineChain)> = Vec::new();

    for p in 1..=p_end {
        match pad {
            Obstacle::Poly { .. } => {}
            Obstacle::Rect { c, hx, hy } => {
                let seg = Seg { a: line.pts[0], b: line.pts[p as usize], width: 0 };
                // SHAPE_RECT::Collide(seg, width/2) == false -> skip
                if seg_rect_dist_sq(seg, *c, *hx, *hy) >= ((width / 2) as i128) * ((width / 2) as i128) {
                    continue;
                }
            }
            Obstacle::Circle { c, r } => {
                let seg = Seg { a: line.pts[0], b: line.pts[p as usize], width: 0 };
                if seg_circle_dist_sq(seg, *c, *r) >= ((width / 2) as i128) * ((width / 2) as i128) {
                    continue;
                }
            }
            Obstacle::Seg(_) => {}
        }
        for bk in &breakouts {
            for diag in 0..2 {
                let connect = build_initial_trace(bk.last(), line.pts[p as usize], diag == 0, CornerMode::Mitered45);
                if connect.segment_count() == 0 {
                    continue;
                }
                let dir_bkout = dir_of_seg(bk.segment(bk.segment_count() - 1));
                let ang1 = angle_val(angle(dir_bkout, dir_of_seg(connect.segment(0))));
                if ang1 & FORBIDDEN != 0 {
                    continue;
                }
                if bk.length() > line.length() {
                    continue;
                }
                let mut v = bk.clone();
                v.append_chain(&connect);
                for i in (p as usize + 1)..line.point_count() {
                    v.pts.push(line.pts[i]);
                }
                if count_corners(&v, FORBIDDEN) == 0 {
                    let mut vv = if a_end { v.reverse() } else { v };
                    vv.simplify2();
                    variants.push((p, bk.length(), vv));
                }
            }
        }
    }

    let mut min_cost = corner_cost_line(path);
    let mut max_length: i64 = 0;
    let mut found = false;
    let mut p_best: i64 = -1;
    let mut l_best = LineChain::new();

    for (p, len, vp) in &variants {
        let cost = corner_cost_line(vp);
        let blocked = (0..vp.segment_count()).any(|i| {
            let ps = Seg { a: vp.pts[i], b: vp.pts[i + 1], width };
            !node.query_colliding(ps, net, &CollisionSearchOptions { layer, ..Default::default() }).is_empty()
        });
        let _ = (obstacles, clearance);
        if !blocked {
            if cost < min_cost || (cost == min_cost && *len > max_length) {
                l_best = vp.clone();
                p_best = *p;
                found = true;
                if cost <= min_cost {
                    max_length = max_length.max(*len);
                }
                min_cost = min_cost.min(cost);
            }
        }
    }

    if found {
        *path = l_best;
        return p_best;
    }
    -1
}

/// OPTIMIZER::runSmartPads — traduction 1:1.
pub fn run_smart_pads(path: &mut LineChain, width: i64, node: &Node, layer: i32, net: u32, obstacles: &Obstacles, clearance: i64) -> bool {
    if path.point_count() < 3 {
        return false;
    }
    let p_start = path.pts[0];
    let p_end = path.last();
    let start_pad = node.find_pad_or_via(layer, net, p_start);
    let end_pad = node.find_pad_or_via(layer, net, p_end);
    let mut vtx: i64 = -1;
    if let Some((ob, _, _)) = start_pad {
        vtx = smart_pads_single(path, &ob, false, 3, width, node, layer, net, obstacles, clearance);
    }
    if let Some((ob, _, _)) = end_pad {
        let pc = path.point_count() as i64;
        let aev = if vtx < 0 { pc - 1 } else { pc - 1 - vtx };
        smart_pads_single(path, &ob, true, aev, width, node, layer, net, obstacles, clearance);
    }
    path.simplify2();
    true
}

#[cfg(test)]
mod hug_opt_dbg {
    use crate::pns::geom::{LineChain, V2};
    use crate::pns::optimizer;
    #[test]
    fn hug_opt_da3() {
        let mut l = LineChain::from_pts(vec![V2::new(46345400,61288200),V2::new(49976569,61288200),V2::new(50187069,61077700),V2::new(50622150,61077700),V2::new(50622150,59842350),V2::new(51181000,59842350),V2::new(51181000,58856226),V2::new(53325027,56712200),V2::new(56621174,56712200),V2::new(57060594,57151620)]);
        let obs: Vec<crate::pns::geom::Obstacle> = vec![
            crate::pns::geom::Obstacle::Circle { c: V2::new(50502700, 61839700), r: 533400 }, // via GND
            crate::pns::geom::Obstacle::Rect { c: V2::new(51485800, 60706000), hx: 635050, hy: 635050 }, // pad P65
            crate::pns::geom::Obstacle::Rect { c: V2::new(46345400, 60788200), hx: 140050, hy: 450050 }, // pad DA2
        ];
        optimizer::optimize_ctx(&mut l, 203200, &obs, 127000, optimizer::MERGE_SEGMENTS | optimizer::SMART_PADS, None);
        eprintln!("opt -> {:?}", l.pts.iter().map(|q| (q.x, q.y)).collect::<Vec<_>>());
        // attendu kicad: [(46345400, 61288200), (48749027, 61288200), (53325027, 56712200), (56621174, 56712200), (57060594, 57151620)]
    }
}
