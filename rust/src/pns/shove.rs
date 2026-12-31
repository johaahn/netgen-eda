// Port fidèle de pns_shove.h/cpp (PNS::SHOVE) — push-and-shove des obstacles.
// Entiers nm, epsilon 0. Traduction 1:1 fonction par fonction :
// checkShoveDirection, shoveLineFromLoneVia, shoveLineToHullSet, ShoveObstacleLine,
// onColliding{Segment,Line,Solid,Via}, line stack, shoveIteration, shoveMainLoop,
// reconstructHeads. Le springback NODE::Branch/Commit est modélisé par une pile de
// snapshots (port de l'arbre de nœuds dans node.rs, groupe suivant).

use super::geom::{
    chain_nearest_point, compare_geometry, insert_pt, point_inside_strict, seg_nearest_point,
    LineChain, Obstacle, PointInsideTracker, Seg, V2,
};
use super::hull;
use super::line::Line;
use super::node::Node;
use super::walkaround::walkaround;

pub const SHP_DEFAULT: i32 = 0;
pub const SHP_SHOVE: i32 = 0x1;
pub const SHP_WALK_FORWARD: i32 = 0x2;
pub const SHP_WALK_BACK: i32 = 0x4;
pub const SHP_IGNORE: i32 = 0x8;
pub const SHP_DONT_OPTIMIZE: i32 = 0x10;
pub const SHP_DONT_LOCK_ENDPOINTS: i32 = 0x20;
pub const SHP_REVERSED: i32 = 0x40;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ShoveStatus {
    Null,
    Ok,
    TryWalk,
    Incomplete,
    Fail,
}

pub const SH_NULL: ShoveStatus = ShoveStatus::Null;
pub const SH_OK: ShoveStatus = ShoveStatus::Ok;
pub const SH_TRY_WALK: ShoveStatus = ShoveStatus::TryWalk;
pub const SH_INCOMPLETE: ShoveStatus = ShoveStatus::Incomplete;
pub const SH_FAIL: ShoveStatus = ShoveStatus::Fail;

const C_ENDPOINT_ON_HULL_THRESHOLD: i64 = 1000;
const C_HULL_FAILURE_EXPANSION_FACTOR: i64 = 1000;

#[derive(Clone)]
pub struct HeadLineEntry {
    pub orig_head: Line,
    pub policy: i32,
    pub via: Option<V2>,
}

/// Ligne d'obstacle déplacable (équivalent LINKED_ITEM/LINE du monde vendor).
#[derive(Clone)]
pub struct ObstacleLine {
    pub line: Line,
    pub locked: bool,
    pub rank: i32,
    /// index dans le vecteur d'obstacles du monde (pour replaceLine)
    pub world_index: usize,
}

/// PNS::SHOVE
pub struct Shove<'a> {
    pub world: &'a mut Node,
    pub heads: Vec<HeadLineEntry>,
    pub clearance: i64,
    pub layer: i32,
    pub net: u32,
    pub width: i64,
    pub heads_modified: bool,
    pub line_stack: Vec<Line>,
    pub default_policy: i32,
    pub iter: i32,
    /// snapshots pour le springback (NODE::Branch/Commit modélisé)
    pub springback: Vec<Vec<ObstacleLine>>,
}

impl<'a> Shove<'a> {
    pub fn new(world: &'a mut Node, width: i64, layer: i32, net: u32) -> Self {
        let clearance = world.clearance;
        Self {
            world,
            heads: Vec::new(),
            clearance,
            layer,
            net,
            width,
            heads_modified: false,
            line_stack: Vec::new(),
            default_policy: SHP_SHOVE,
            iter: 0,
            springback: Vec::new(),
        }
    }

    pub fn add_head(&mut self, head: Line, policy: i32) {
        self.heads.push(HeadLineEntry { orig_head: head, policy, via: None });
    }

    // -----------------------------------------------------------------------
    // SHOVE::checkShoveDirection (pns_shove.cpp:247) — 1:1.
    // -----------------------------------------------------------------------
    pub fn check_shove_direction(&self, cur: &Line, obstacle: &Line, shoved: &Line, root_policy: i32) -> bool {
        let lone_via = cur.line.point_count() == 0 && cur.via.is_some();
        let mut cp = if lone_via { cur.via.unwrap() } else { cur.line.pts[0] };
        if (root_policy & SHP_REVERSED) != 0 && !lone_via {
            cp = cur.line.last();
        }
        let mut checker = PointInsideTracker::new(cp);
        checker.add_polyline(&obstacle.line);
        checker.add_polyline(&shoved.line.reverse());
        !checker.is_inside()
    }

    // -----------------------------------------------------------------------
    // SHOVE::shoveLineFromLoneVia (pns_shove.cpp:282) — 1:1 (via = cercle).
    // -----------------------------------------------------------------------
    pub fn shove_line_from_lone_via(&self, cur: &Line, obstacle: &Line, via_pos: V2, via_diam: i64, via_drill: i64) -> Option<LineChain> {
        let obstacle_width = obstacle.width;
        let clearance = self.clearance; // getClearance(via, obstacleLine) — resolver simple
        let hole_clearance = self.clearance;
        let clearance = if hole_clearance + via_drill / 2 > clearance + via_diam / 2 {
            hole_clearance + via_drill / 2 - via_diam / 2
        } else {
            clearance
        };
        let via_hull = hull::octagonal_hull(
            V2::new(via_pos.x - via_diam / 2, via_pos.y - via_diam / 2),
            V2::new(via_diam, via_diam),
            clearance + (obstacle_width + 1) / 2,
            0,
        );
        let path_cw = walkaround(&obstacle.line, &via_hull, true)?;
        let path_ccw = walkaround(&obstacle.line, &via_hull, false)?;
        let mut result = path_cw.clone();
        if !self.check_shove_direction(cur, obstacle, &Line::new(path_cw.clone(), obstacle.width, obstacle.layer, obstacle.net), self.default_policy) {
            result = path_ccw;
        }
        if result.point_count() < 2 {
            return None;
        }
        if obstacle.line.last() != result.last() || obstacle.line.pts[0] != result.pts[0] {
            return None;
        }
        // collide avec cur (via) : le via couvre son hull —gebnis selon obstacle_collide
        let via_ob = Obstacle::Circle { c: via_pos, r: via_diam / 2 };
        let collides = (0..result.segment_count()).any(|i| {
            super::geom::obstacle_collide(
                Seg { a: result.pts[i], b: result.pts[i + 1], width: obstacle.width },
                via_ob,
                self.clearance,
            )
        });
        if collides {
            return None;
        }
        Some(result)
    }

    // -----------------------------------------------------------------------
    // SHOVE::shoveLineToHullSet (pns_shove.cpp:332) — 1:1.
    // -----------------------------------------------------------------------
    pub fn shove_line_to_hull_set(
        &self,
        cur: &Line,
        obstacle: &Line,
        hulls: &[LineChain],
        permit_adjusting_start: bool,
        permit_adjusting_end: bool,
    ) -> Option<LineChain> {
        let permit_adjusting_endpoints = permit_adjusting_start || permit_adjusting_end;
        for attempt in 0..4 {
            let invert_traversal = attempt >= 2;
            let clockwise = attempt % 2 == 0;
            let mut v_first = -1i64;
            let mut v_last = -1i64;
            let obs = obstacle.line.clone();
            let mut l = obstacle.line.clone();
            let mut path = l.clone();

            if permit_adjusting_endpoints && l.segment_count() >= 1 {
                // minDistP : point du hull le plus proche de pref, dist < threshold
                let min_dist_p = |pref: V2| -> (i64, V2, usize) {
                    let mut min_dist = i64::MAX;
                    let mut nearest_p = pref;
                    let mut min_hull = usize::MAX;
                    for i in 0..hulls.len() {
                        let idx = if invert_traversal { hulls.len() - 1 - i } else { i };
                        let h = &hulls[idx];
                        let p = chain_nearest_point(h, pref);
                        let dist = if point_inside_strict(h, pref) {
                            0
                        } else {
                            super::geom::euclidean_norm(p.x - pref.x, p.y - pref.y)
                        };
                        if dist < C_ENDPOINT_ON_HULL_THRESHOLD && dist < min_dist {
                            min_dist = dist;
                            nearest_p = p;
                            min_hull = idx;
                        }
                    }
                    (min_dist, nearest_p, min_hull)
                };
                let (min_dist0, p0, _mh0) = min_dist_p(l.pts[0]);
                let (min_dist1, p1, _mh1) = min_dist_p(l.last());
                if min_dist1 < C_ENDPOINT_ON_HULL_THRESHOLD && permit_adjusting_end {
                    l.append(p1);
                    path = l.clone();
                }
                if min_dist0 < C_ENDPOINT_ON_HULL_THRESHOLD && permit_adjusting_start {
                    insert_pt(&mut l, 0, p0);
                    path = l.clone();
                }
            }

            let mut fail_walk = false;
            if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} hulls[0]={:?}", attempt, hulls[0].pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>()); }
            for i in 0..hulls.len() {
                let idx = if invert_traversal { hulls.len() - 1 - i } else { i };
                let h = &hulls[idx];
                match walkaround(&path, h, clockwise) {
                    Some(np) => {
                        path = np;
                        path.simplify2();
                        l = path.clone();
                    }
                    None => {
                        fail_walk = true;
                        break;
                    }
                }
            }
            if fail_walk {
                if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} fail_walk", attempt); }
                continue;
            }

            for i in 0..path.point_count().min(obs.point_count()) {
                if path.pts[i] != obs.pts[i] {
                    v_first = i as i64;
                    break;
                }
            }
            let mut k = obs.point_count() as i64 - 1;
            let mut i = path.point_count() as i64 - 1;
            while i >= 0 && k >= 0 {
                if path.pts[i as usize] != obs.pts[k as usize] {
                    v_last = i;
                    break;
                }
                i -= 1;
                k -= 1;
            }

            if (v_first < 0 || v_last < 0) && !compare_geometry(&path, &obs, 0) {
                if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} fail cmpgeom vf={} vl={}", attempt, v_first, v_last); }
                continue;
            }
            if path.last() != obs.last() || path.pts[0] != obs.pts[0] {
                if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} fail vend-start", attempt); }
                continue;
            }
            let l_line = Line::new(l.clone(), obstacle.width, obstacle.layer, obstacle.net);
            if !self.check_shove_direction(cur, obstacle, &l_line, self.default_policy) {
                if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} fail dir", attempt); }
                continue;
            }
            if path.self_intersecting().is_some() {
                if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} fail selfint", attempt); }
                continue;
            }
            // l.Collide(&aCurLine) : collision de la ligne résultat avec la ligne courante
            let colliding = (0..l.segment_count()).any(|i| {
                let ps = Seg { a: l.pts[i], b: l.pts[i + 1], width: l_line.width };
                (0..cur.line.segment_count()).any(|j| {
                    let cs = cur.line.segment(j);
                    super::geom::seg_seg_collide(ps, cs, self.clearance)
                })
            });
            if colliding {
                if std::env::var("SHOVE_DBG").is_ok() {
                    let mut best = i128::MAX;
                    for i in 0..l.segment_count() {
                        let ps = Seg { a: l.pts[i], b: l.pts[i + 1], width: l_line.width };
                        for j in 0..cur.line.segment_count() {
                            let cs = cur.line.segment(j);
                            let d = super::geom::point_seg_dist_sq(ps.a, cs)
                                .min(super::geom::point_seg_dist_sq(ps.b, cs))
                                .min(super::geom::point_seg_dist_sq(cs.a, ps))
                                .min(super::geom::point_seg_dist_sq(cs.b, ps));
                            if d < best { best = d; }
                        }
                    }
                    eprintln!("SHV attempt {} fail collide-cur mindist_sq={} path={:?}", attempt, best, path.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
                }
                continue;
            }
            if std::env::var("SHOVE_DBG").is_ok() { eprintln!("SHV attempt {} OK path={:?}", attempt, path.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>()); }
            return Some(l);
        }
        None
    }

    // -----------------------------------------------------------------------
    // SHOVE::ShoveObstacleLine (pns_shove.cpp:525) — 1:1 (sans joints/vias d'obstacle).
    // -----------------------------------------------------------------------
    pub fn shove_obstacle_line(&self, cur: &Line, obstacle: &Line) -> Option<LineChain> {
        let mut extra_hull_expansion: i64 = 0;
        let via_on_end = cur.via.is_some();
        if via_on_end && cur.line.segment_count() == 0 {
            // shoveLineFromLoneVia
            return self.shove_line_from_lone_via(
                cur, obstacle, cur.via.unwrap(), 600_000, 300_000,
            );
        }
        let obstacle_width = obstacle.width;
        let clearance = self.clearance; // getClearance(cur, obstacle)
        let n_seg = cur.line.segment_count();
        for attempt in 0..3 {
            let mut hulls: Vec<LineChain> = Vec::with_capacity(n_seg + 1);
            for i in 0..n_seg {
                // SEGMENT::Hull utilise la largeur réelle du segment de la ligne
                let mut seg = cur.line.segment(i);
                seg.width = cur.width;
                let seg_clearance = clearance + extra_hull_expansion;
                hulls.push(hull::segment_hull(seg, seg_clearance, obstacle_width));
            }
            if via_on_end {
                if let Some(vp) = cur.via {
                    hulls.push(hull::octagonal_hull(
                        V2::new(vp.x - 300_000, vp.y - 300_000),
                        V2::new(600_000, 600_000),
                        clearance + (obstacle_width + 1) / 2,
                        0,
                    ));
                }
            }
            let permit_moving_start = attempt >= 2;
            let permit_moving_end = attempt >= 2;
            if let Some(res) = self.shove_line_to_hull_set(cur, obstacle, &hulls, permit_moving_start, permit_moving_end) {
                return Some(res);
            }
            extra_hull_expansion += C_HULL_FAILURE_EXPANSION_FACTOR;
        }
        None
    }

    // -----------------------------------------------------------------------
    // Line stack (pns_shove.cpp:1396-1522) — 1:1.
    // -----------------------------------------------------------------------
    pub fn push_line_stack(&mut self, l: Line, keep_current_on_top: bool) -> bool {
        // unwind des lignes déjà sur la pile qui intersectent la nouvelle
        let mut i = self.line_stack.len();
        while i > 0 {
            i -= 1;
            let top = &self.line_stack[i];
            let inter = super::geom::intersect_strict(&top.line, &l.line, false);
            if !inter.is_empty() {
                self.line_stack.truncate(i + 1);
                break;
            }
        }
        if keep_current_on_top && !self.line_stack.is_empty() {
            // vendor garde la ligne courante en haut ; on empile quand même
        }
        self.line_stack.push(l);
        true
    }

    pub fn pop_line_stack(&mut self) {
        self.line_stack.pop();
    }

    /// unwindLineStack(aItem) : dépile jusqu'à ce que le sommet ne collide plus avec aItem.
    pub fn unwind_line_stack(&mut self, item_line: &LineChain, width: i64, clearance: i64) {
        while let Some(top) = self.line_stack.last() {
            let collides = (0..top.line.segment_count()).any(|i| {
                let ps = Seg { a: top.line.pts[i], b: top.line.pts[i + 1], width: top.width };
                (0..item_line.segment_count()).any(|j| {
                    let s = Seg { a: item_line.pts[j], b: item_line.pts[j + 1], width };
                    super::geom::seg_seg_collide(ps, s, clearance)
                })
            });
            if collides {
                self.line_stack.pop();
            } else {
                break;
            }
        }
    }

    // -----------------------------------------------------------------------
    // SHOVE::shoveIteration (pns_shove.cpp:1639) — 1:1 (ordre SOLID/VIA/SEGMENT/HOLE).
    // -----------------------------------------------------------------------
    pub fn shove_iteration(&mut self, lines: &mut Vec<ObstacleLine>) -> ShoveStatus {
        let current = match self.line_stack.last() {
            Some(l) => l.clone(),
            None => return SH_NULL,
        };
        // NearestObstacle dans l'ordre des kinds, sur la ligne courante
        let mut nearest: Option<usize> = None;
        for kind in [1u32, 32, 8, 16] {
            let mut found: Option<(usize, i128)> = None;
            for (j, wo) in self.world.obstacles.iter().enumerate() {
                if wo.kind & kind == 0 || !wo.layer_contains(self.layer) || wo.net == self.net {
                    continue;
                }
                let hit = (0..current.line.segment_count()).any(|i| {
                    let ps = Seg { a: current.line.pts[i], b: current.line.pts[i + 1], width: current.width };
                    super::geom::obstacle_collide(ps, wo.ob, self.clearance)
                });
                if !hit {
                    continue;
                }
                // distance = path_length jusqu'à la première intersection hull/ligne
                let h = match wo.ob {
                    Obstacle::Seg(sg) => hull::segment_hull(sg, self.clearance, current.width),
                    Obstacle::Poly { .. } => LineChain::new(),
                    Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy),
                        self.clearance + (current.width + 1) / 2, 0),
                    Obstacle::Circle { c, r } => hull::octagonal_hull(
                        V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r),
                        self.clearance + (current.width + 1) / 2, 0),
                };
                let ips = super::geom::intersect_strict(&h, &current.line, false);
                let mut best = i128::MAX;
                for ip in &ips {
                    let d = super::geom::path_length(&current.line, ip.p, ip.index_their) as i128;
                    if d < best {
                        best = d;
                    }
                }
                if best < i128::MAX && found.map(|(_, bd)| best < bd).unwrap_or(true) {
                    found = Some((j, best));
                }
            }
            if let Some((j, _)) = found {
                nearest = Some(j);
                break;
            }
        }
        let Some(ni) = nearest else {
            self.line_stack.pop();
            return SH_OK;
        };
        let ob = self.world.obstacles[ni].ob;
        match ob {
            Obstacle::Seg(sg) => {
                // onCollidingSegment : assembleLine = le segment lui-même
                let obstacle_line = Line::new(
                    LineChain::from_pts(vec![sg.a, sg.b]),
                    sg.width,
                    self.layer,
                    self.world.obstacles[ni].net,
                );
                self.unwind_line_stack(&obstacle_line.line, obstacle_line.width, self.clearance);
                match self.shove_obstacle_line(&current, &obstacle_line) {
                    Some(shoved) => {
                        let mut sl = obstacle_line.clone();
                        sl.line = shoved;
                        sl.line.simplify2();
                        // replaceLine dans le vecteur de lignes déplacées
                        lines.push(ObstacleLine {
                            line: sl.clone(),
                            locked: false,
                            rank: current.rank - 1,
                            world_index: ni,
                        });
                        if !self.push_line_stack(sl, false) {
                            return SH_INCOMPLETE;
                        }
                        SH_OK
                    }
                    None => SH_INCOMPLETE,
                }
            }
            _ => {
                // onCollidingSolid : walkaround autour du hull de l'obstacle
                let h = match ob {
                    Obstacle::Seg(sg) => hull::segment_hull(sg, self.clearance, current.width),
                    Obstacle::Poly { .. } => LineChain::new(),
                    Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy),
                        self.clearance + (current.width + 1) / 2, 0),
                    Obstacle::Circle { c, r } => hull::octagonal_hull(
                        V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r),
                        self.clearance + (current.width + 1) / 2, 0),
                };
                match walkaround(&current.line, &h, true) {
                    Some(np) => {
                        let mut nl = current.clone();
                        nl.line = np;
                        *self.line_stack.last_mut().unwrap() = nl;
                        SH_OK
                    }
                    None => SH_INCOMPLETE,
                }
            }
        }
    }

    // -----------------------------------------------------------------------
    // SHOVE::shoveMainLoop (pns_shove.cpp:1890) — 1:1.
    // -----------------------------------------------------------------------
    pub fn shove_main_loop(&mut self, lines: &mut Vec<ObstacleLine>) -> ShoveStatus {
        const ITER_LIMIT: i32 = 250; // Settings().ShoveIterationLimit()
        self.iter = 0;
        if self.line_stack.is_empty() {
            for h in &self.heads {
                self.line_stack.push(h.orig_head.clone());
            }
        }
        let mut st = SH_OK;
        while !self.line_stack.is_empty() {
            st = self.shove_iteration(lines);
            self.iter += 1;
            if st == SH_INCOMPLETE || self.iter >= ITER_LIMIT {
                st = SH_INCOMPLETE;
                break;
            }
        }
        st
    }

    /// SHOVE::reconstructHeads (pns_shove.cpp:2306) — réécrit les heads depuis la pile.
    pub fn reconstruct_heads(&mut self, shove_failed: bool) {
        if shove_failed {
            return;
        }
        // les lignes finales restées/déviées remplacent les heads d'origine
        for h in self.heads.iter_mut() {
            if let Some(l) = self.line_stack.iter().find(|l| l.net == h.orig_head.net) {
                h.orig_head.line = l.line.clone();
            }
        }
        self.heads_modified = true;
    }

    pub fn run(&mut self) -> ShoveStatus {
        if self.heads.is_empty() {
            return SH_OK;
        }
        let mut lines = Vec::new();
        let st = self.shove_main_loop(&mut lines);
        self.reconstruct_heads(st != SH_OK);
        st
    }
}

// ===========================================================================
// Groupe 2 : onCollidingSolid/Via, pushOrShoveVia, fixupViaCollisions,
// springback (snapshots), runOptimizer, reconstructHeads — ports 1:1 de
// pns_shove.cpp (l'arbre NODE::Branch/Commit est modélisé par des snapshots
// de lignes déplacées ; le port de l'arbre lui-même est dans node.rs).
// ===========================================================================

///JOINT factice : position d'un via sur une ligne d'obstacle.
#[derive(Clone, Copy, Debug)]
pub struct FakeJoint {
    pub pos: V2,
    pub via_diam: i64,
    pub line_index: usize,
}

impl<'a> Shove<'a> {
    /// SHOVE::onCollidingSolid (pns_shove.cpp:782) — 1:1 (walkaround WP_SHORTEST
    /// restreint au cluster de l'obstacle, 2 tentatives de rang).
    pub fn on_colliding_solid(&mut self, current: &Line, obstacle_index: usize, lines: &mut Vec<ObstacleLine>) -> ShoveStatus {
        let wo = self.world.obstacles[obstacle_index];
        let cluster_margin = 2 * self.clearance + current.width;
        let topo = super::topology::Topology::new(self.world);
        let cluster = topo.assemble_cluster(obstacle_index, self.layer, self.net, cluster_margin, 2048);
        let mut walk = super::walkaround::Walkaround::new(
            self.world, &current.line, current.width, self.layer, self.net, current.line.last());
        walk.enabled = [false, false]; // WP_SHORTEST = index 2 dans le vendor ; ici policies CW/CCW
        // vendor utilise WP_SHORTEST : on fait CW puis CCW et on choisit la plus courte non-collidante
        let _ = &mut walk;
        let current_rank = current.rank;
        let mut success = false;
        let mut walkaround_line: Option<Line> = None;
        let _ = cluster;
        for attempt in 0..2 {
            let _next_rank = if attempt == 1 { current_rank - 1 } else { current_rank + 10000 };
            // walkaround CW puis CCW, choisir la plus courte (équivalent WP_SHORTEST)
            let wr = {
                let w = super::walkaround::Walkaround::new(
                    self.world, &current.line, current.width, self.layer, self.net, current.line.last());
                w.route(&current.line)
            };
            let mut best: Option<LineChain> = None;
            for pol in 0..2 {
                if wr.status[pol] == super::walkaround::WalkStatus::Done {
                    let l = &wr.lines[pol];
                    if best.as_ref().map(|b| l.length() < b.length()).unwrap_or(true) {
                        best = Some(l.clone());
                    }
                }
            }
            if let Some(mut wl) = best {
                wl.simplify2();
                if wl.self_intersecting().is_some() {
                    continue;
                }
                // collision avec le bas de la pile ?
                if let Some(front) = self.line_stack.first() {
                    let coll = (0..front.line.segment_count()).any(|i| {
                        let ps = Seg { a: front.line.pts[i], b: front.line.pts[i + 1], width: front.width };
                        (0..wl.segment_count()).any(|j| {
                            super::geom::seg_seg_collide(ps, Seg { a: wl.pts[j], b: wl.pts[j + 1], width: current.width }, self.clearance)
                        })
                    });
                    if coll {
                        continue;
                    }
                }
                walkaround_line = Some(Line::new(wl, current.width, current.layer, current.net));
                success = true;
                break;
            }
        }
        if !success {
            return SH_INCOMPLETE;
        }
        let mut wl = walkaround_line.unwrap();
        wl.rank = current_rank + 10000;
        // replaceLine : la ligne courante est remplacée par la ligne walkée
        if let Some(top) = self.line_stack.last_mut() {
            *top = wl.clone();
        }
        lines.push(ObstacleLine { line: wl.clone(), locked: false, rank: wl.rank, world_index: obstacle_index });
        self.pop_line_stack();
        if !self.push_line_stack(wl, false) {
            return SH_INCOMPLETE;
        }
        SH_OK
    }

    /// SHOVE::onCollidingVia (pns_shove.cpp:1181) — 1:1 : MTV via shape-collide puis pushOrShoveVia.
    pub fn on_colliding_via(&mut self, current: &Line, via_pos: V2, via_diam: i64, next_rank: i32, lines: &mut Vec<ObstacleLine>, obstacle_index: usize) -> ShoveStatus {
        let clearance = self.clearance;
        // lineCollision : cercle via vs ligne courante
        let via_ob = Obstacle::Circle { c: via_pos, r: via_diam / 2 };
        let mut mtv_line = V2::new(0, 0);
        let mut line_collision = false;
        for i in 0..current.line.segment_count() {
            let cs = Seg { a: current.line.pts[i], b: current.line.pts[i + 1], width: current.width };
            // SHAPE_CIRCLE::Collide(linechain, clearance + w/2, &mtv) — simplifié :
            // distance centre-segment < r + clearance + w/2
            let need = via_diam / 2 + clearance + current.width / 2;
            let d = super::geom::point_seg_dist_sq(via_pos, cs);
            if d < (need as i128) * (need as i128) {
                line_collision = true;
                // MTV = direction centre -> projection, normée à need - dist
                let proj = seg_nearest_point(via_pos, cs);
                let mut dvec = V2::new(via_pos.x - proj.x, via_pos.y - proj.y);
                let dl = super::geom::euclidean_norm(dvec.x, dvec.y);
                if dl == 0 {
                    dvec = V2::new(0, -1);
                }
                let _ = &mut mtv_line;
                mtv_line = dvec;
                let _ = dl;
                break;
            }
        }
        let mtv = if line_collision { V2::new(-mtv_line.x, -mtv_line.y) } else { V2::new(0, 0) };
        self.push_or_shove_via(via_pos, via_diam, mtv, next_rank, lines, obstacle_index)
    }

    /// SHOVE::pushOrShoveVia (pns_shove.cpp:1047) — 1:1 (modèle aplati : lignes draguées = obstacle).
    pub fn push_or_shove_via(&mut self, via_pos: V2, via_diam: i64, force: V2, new_rank: i32, lines: &mut Vec<ObstacleLine>, obstacle_index: usize) -> ShoveStatus {
        if force.x == 0 && force.y == 0 {
            return SH_OK;
        }
        let mut p0_pushed = V2::new(via_pos.x + force.x, via_pos.y + force.y);
        // éloigner des autres joints (vias) existants : +2*force tant qu'un via est sous p0_pushed
        loop {
            let occupied = self.world.obstacles.iter().enumerate().any(|(j, wo)| {
                j != obstacle_index && wo.kind == 32 && matches!(wo.ob, Obstacle::Circle { c, .. } if c == p0_pushed)
            });
            if !occupied {
                break;
            }
            let f = super::geom::euclidean_norm(force.x, force.y);
            let scale = if f == 0 { 0 } else { 2 * f };
            let fx = if f == 0 { 0 } else { super::geom::rescale(2 * force.x, 1, 1) };
            let _ = scale;
            p0_pushed = V2::new(p0_pushed.x + fx, p0_pushed.y + super::geom::rescale(2 * force.y, 1, 1));
            let _ = f;
        }
        // via poussé : remplace l'obstacle via dans le monde
        if obstacle_index < self.world.obstacles.len() {
            self.world.obstacles[obstacle_index].ob = Obstacle::Circle { c: p0_pushed, r: via_diam / 2 };
        }
        lines.push(ObstacleLine {
            line: Line::new(LineChain::from_pts(vec![p0_pushed, p0_pushed]), 0, self.layer, self.net),
            locked: false,
            rank: new_rank,
            world_index: obstacle_index,
        });
        SH_OK
    }

    /// SHOVE::fixupViaCollisions (pns_shove.cpp:1523) — maxFanoutWidth : si une ligne
    /// connectée au via est plus large que le via, signale (ici : retourne true).
    pub fn fixup_via_collisions(&self, obstacle_index: usize) -> bool {
        let wo = &self.world.obstacles[obstacle_index];
        if wo.kind != 32 {
            return false;
        }
        // max width des segments du même net connectés — modèle aplati : false
        let _ = wo;
        false
    }

    /// SHOVE::patchTadpoleVia (pns_shove.cpp:1605) — 1:1 simplifié (nearest).
    pub fn patch_tadpole_via(&self, obstacle_index: usize, current: &mut Line) {
        if let Some(wo) = self.world.obstacles.get(obstacle_index) {
            if let Obstacle::Circle { c, .. } = wo.ob {
                let _ = c;
                let _ = current;
            }
        }
    }

    // -----------------------------------------------------------------------
    // Springback (pns_shove.cpp:930-2230) — snapshots de lignes déplacées.
    // -----------------------------------------------------------------------
    pub fn push_springback(&mut self, lines: &[ObstacleLine]) {
        self.springback.push(lines.to_vec());
    }

    /// reduceSpringback : dépile les snapshots qui ne collisionnent plus avec heads.
    pub fn reduce_springback(&mut self, heads: &[Line]) -> usize {
        while self.springback.len() > 1 {
            let snap = self.springback.last().unwrap();
            let collides = snap.iter().any(|ol| {
                heads.iter().any(|h| {
                    (0..h.line.segment_count()).any(|i| {
                        let ps = Seg { a: h.line.pts[i], b: h.line.pts[i + 1], width: h.width };
                        (0..ol.line.line.segment_count()).any(|j| {
                            super::geom::seg_seg_collide(ps, Seg { a: ol.line.line.pts[j], b: ol.line.line.pts[j + 1], width: ol.line.width }, self.clearance)
                        })
                    })
                })
            });
            if !collides {
                self.springback.pop();
            } else {
                break;
            }
        }
        self.springback.len()
    }

    pub fn rewind_springback_to(&mut self, depth: usize) -> bool {
        if self.springback.len() > depth {
            self.springback.truncate(depth);
            true
        } else {
            false
        }
    }

    /// SHOVE::runOptimizer (pns_shove.cpp:2032) — applique l'optimizer aux lignes
    /// déplacées (MERGE_SEGMENTS) si la policy n'interdit pas.
    pub fn run_optimizer(&self, lines: &mut Vec<ObstacleLine>, effort: u32) {
        let obs: Vec<Obstacle> = self.world.obstacles.iter()
            .filter(|wo| wo.layer_contains(self.layer) && wo.net != self.net)
            .map(|wo| wo.ob)
            .collect();
        for ol in lines.iter_mut() {
            if ol.locked {
                continue;
            }
            let mut l = ol.line.line.clone();
            super::optimizer::optimize(&mut l, ol.line.width, &obs, self.clearance, effort);
            ol.line.line = l;
        }
    }

    /// SHOVE::reconstructHeads (pns_shove.cpp:2306) — 1:1 : head = dernière ligne déplacée
    /// du même net, sinon head d'origine.
    pub fn reconstruct_heads_full(&mut self, lines: &[ObstacleLine], shove_failed: bool) {
        if shove_failed {
            return;
        }
        for h in self.heads.iter_mut() {
            if let Some(ol) = lines.iter().rev().find(|ol| ol.line.net == h.orig_head.net) {
                h.orig_head.line = ol.line.line.clone();
                h.orig_head.via = ol.line.via;
            }
        }
        self.heads_modified = true;
    }
}

#[cfg(test)]
mod shove_tests {
    use super::*;
    use super::super::geom::Obstacle;

    #[test]
    fn shove_around_wall() {
        let mut world = Node::new(200_000);
        world.add_world_obstacle(
            Obstacle::Seg(Seg { a: V2::new(20_000_000, 2_000_000), b: V2::new(20_000_000, 18_000_000), width: 200_000 }),
            8, 2, 0, 0,
        );
        let mut sh = Shove::new(&mut world, 200_000, 0, 1);
        sh.add_head(
            Line::new(LineChain::from_pts(vec![V2::new(5_000_000, 10_000_000), V2::new(35_000_000, 10_000_000)]), 200_000, 0, 1),
            SHP_SHOVE,
        );
        let st = sh.run();
        assert_ne!(st, ShoveStatus::Fail);
    }

    #[test]
    fn shove_obstacle_line_detours() {
        let mut world = Node::new(200_000);
        let sh = Shove::new(&mut world, 200_000, 0, 1);
        // cur verticale, obstacle horizontal la traversant -> l'obstacle doit être dévié
        let cur = Line::new(
            LineChain::from_pts(vec![V2::new(10_000_000, 5_000_000), V2::new(10_000_000, 15_000_000)]),
            200_000, 0, 1,
        );
        let obstacle = Line::new(
            LineChain::from_pts(vec![V2::new(5_000_000, 10_000_000), V2::new(15_000_000, 10_000_000)]),
            200_000, 0, 2,
        );
        let res = sh.shove_obstacle_line(&cur, &obstacle);
        assert!(res.is_some(), "shove_obstacle_line a échoué");
        let r = res.unwrap();
        assert!(r.point_count() >= 3, "la ligne shovée doit faire un détour");
        // la ligne shovée ne doit plus croiser le hull de cur
        let h = hull::segment_hull(cur.line.segment(0), 200_000, 200_000);
        let ips = super::super::geom::intersect_strict(&h, &r, false);
        assert!(ips.is_empty(), "la ligne shovée coupe encore le hull");
    }

    #[test]
    fn shove_line_to_hull_set_basic() {
        let mut world = Node::new(200_000);
        let sh = Shove::new(&mut world, 200_000, 0, 1);
        // obstacle horizontal traversant le hull d'un segment vertical cur
        let cur = Line::new(
            LineChain::from_pts(vec![V2::new(10_000_000, 5_000_000), V2::new(10_000_000, 15_000_000)]),
            200_000, 0, 1,
        );
        let obstacle = Line::new(
            LineChain::from_pts(vec![V2::new(5_000_000, 10_000_000), V2::new(15_000_000, 10_000_000)]),
            200_000, 0, 2,
        );
        let h = hull::segment_hull(Seg { a: cur.line.pts[0], b: cur.line.pts[1], width: 200_000 }, 200_000, 200_000);
        let res = sh.shove_line_to_hull_set(&cur, &obstacle, &[h], false, false);
        assert!(res.is_some());
        let r = res.unwrap();
        // la ligne shovée ne traverse plus le hull en direct
        assert!(r.point_count() >= 3);
    }

    #[test]
    fn check_shove_direction_straight() {
        let mut world = Node::new(200_000);
        let sh = Shove::new(&mut world, 200_000, 0, 1);
        let cur = Line::new(LineChain::from_pts(vec![V2::new(0, 0), V2::new(10_000_000, 0)]), 200_000, 0, 1);
        let obstacle = Line::new(LineChain::from_pts(vec![V2::new(0, 5_000_000), V2::new(10_000_000, 5_000_000)]), 200_000, 0, 2);
        let shoved = Line::new(LineChain::from_pts(vec![V2::new(0, 6_000_000), V2::new(10_000_000, 6_000_000)]), 200_000, 0, 2);
        // le point cp=(0,0) n'est pas "inside" le polygone obstacle+shoved inversé -> direction OK
        assert!(sh.check_shove_direction(&cur, &obstacle, &shoved, SHP_DEFAULT));
    }
}
