// Port fidèle de pns_line_placer.cpp (PNS::LINE_PLACER) — flux de routage head/tail.
// Entiers nm. Utilise walkaround.rs (LINE::Walkaround) et optimizer.rs.

use super::direction45::{build_initial_trace, CornerMode};
use super::geom::{LineChain, Seg, V2};
use super::line::Line;
use super::node::{CollisionSearchOptions, Node};
use super::optimizer;
use super::walkaround::walkaround;

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum PnsMode {
    Walkaround,
    Shove,
    MarkObstacles,
}

/// PNS::LINE_PLACER — placement d'une ligne head/tail vers un point.
pub struct LinePlacer<'a> {
    pub node: &'a mut Node,
    pub head: Line,
    pub tail: Line,
    pub current_start: V2,
    pub mode: PnsMode,
    pub width: i64,
    pub clearance: i64,
    pub layer: i32,
    pub net: u32,
}

impl<'a> LinePlacer<'a> {
    pub fn new(node: &'a mut Node, start: V2, end: V2, width: i64, layer: i32, net: u32) -> Self {
        let clearance = node.clearance;
        let head = Line::new(LineChain::from_pts(vec![start, end]), width, layer, net);
        Self {
            node,
            head,
            tail: Line::new(LineChain::new(), width, layer, net),
            current_start: start,
            mode: PnsMode::Walkaround,
            width,
            clearance,
            layer,
            net,
        }
    }

    /// Construit la ligne initiale mitrée 45° (buildInitialLine, RM_Walkaround).
    fn build_initial_line(&self, p: V2, round0: bool) -> Line {
        // sans tail, KiCad utilise guessedDir.BuildInitialTrace(p_start, p, false, MITERED_45)
        let mut l = build_initial_trace(self.current_start, p, false, CornerMode::Mitered45);
        if !round0 {
            // idem KiCad : pas de via en mode walkaround
        }
        Line::new(l, self.width, self.layer, self.net)
    }

    /// rhWalkBase : boucle walkaround CW/CCW (port simplifié fidèle au flux).
    fn rh_walk_base(&mut self, p: V2) -> Option<Line> {
        let mut best: Option<Line> = None;
        for cw in [true, false] {
            let l1 = self.build_initial_line(p, true);
            let mut init = self.tail.line.clone();
            init.append_chain(&l1.line);
            init.simplify2();
            // walkaround sur chaque obstacle en collision, comme WALKAROUND::Route
            // WALKAROUND::Route complet (port fidèle pns_walkaround.cpp)
            let wr = super::walkaround::Walkaround::new(self.node, &init, self.width, self.layer, self.net).route(&init);
            // sélection comme rhWalkBase : on ne garde que les policies ST_DONE
            let pol = if cw { super::walkaround::WP_CW } else { super::walkaround::WP_CCW };
            let mut path = if wr.status[pol] == super::walkaround::WalkStatus::Done {
                wr.lines[pol].clone()
            } else {
                init.clone()
            };
            // optimize merge
            let mut cand = Line::new(path.clone(), self.width, self.layer, self.net);
            let obs = self.node_obstacles_on_layer(self.layer);
            optimizer::optimize(&mut cand.line, self.width, &obs, self.clearance,
                                 optimizer::MERGE_SEGMENTS);
            if self.path_blocked(&cand.line) {
                // repli SHOVE (pns_shove.cpp) : pousse les obstacles bloquants
                let mut sh = super::shove::Shove::new(self.node, self.width, self.layer, self.net);
                sh.add_head(cand.clone(), super::shove::SHP_SHOVE);
                if sh.run() == super::shove::ShoveStatus::Ok && !sh.heads.is_empty() {
                    cand.line = sh.heads[0].orig_head.line.clone();
                }
            }
            // splitHeadTail : tronque au point le plus proche du but (le walkaround
            // peut dépasser sans atteindre exactement le but), puis on raccorde
            // au but exact par le dernier segment.
            if cand.line.pts.len() >= 2 {
                let (pos, _d) = cand.line.pts.iter().enumerate()
                    .map(|(i, q)| (i, q.squared_distance(p)))
                    .min_by_key(|(_, d)| *d)
                    .unwrap();
                if pos + 1 < cand.line.pts.len() {
                    cand.line.pts.truncate(pos + 1);
                }
                if let Some(last) = cand.line.pts.last_mut() {
                    if *last != p {
                        *last = p;
                    }
                }
            }
            if std::env::var("PNS_DEBUG").is_ok() && self.path_blocked(&cand.line) {
                for i in 0..cand.line.segment_count() {
                    let ps = Seg { a: cand.line.pts[i], b: cand.line.pts[i + 1], width: self.width };
                    let hits = self.node.query_colliding(ps, self.net, &CollisionSearchOptions { layer: self.layer, ..Default::default() });
                    if !hits.is_empty() {
                        eprintln!("DBG blocked seg {} ({},{})->({},{}) hits={:?}", i, ps.a.x, ps.a.y, ps.b.x, ps.b.y, hits.len());
                    }
                }
                eprintln!("DBG cand pts={:?}", cand.line.pts);
            }
            if !self.path_blocked(&cand.line) {
                let better = match &best {
                    None => true,
                    Some(b) => cand.line.length() < b.line.length(),
                };
                if better {
                    best = Some(cand);
                }
            }
        }
        best
    }

    fn node_obstacle_for(&self, ps: Seg, hits: &[super::node::ObstacleHit]) -> Option<LineChain> {
        use super::hull;
        for h in hits {
            if h.item_index == usize::MAX {
                // obstacle pur : retrouver sa forme
                for (ob, layer) in &self.node.obstacles {
                    if *layer as i32 == self.layer && super::geom::obstacle_collide(ps, *ob, self.clearance) {
                        return Some(match ob {
                            super::geom::Obstacle::Seg(s) => hull::segment_hull(*s, self.clearance, self.width),
                            super::geom::Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                                V2::new(c.x - hx, c.y - hy),
                                V2::new(2 * hx, 2 * hy),
                                self.clearance + (self.width + 1) / 2,
                                0,
                            ),
                        });
                    }
                }
            } else if let Some(it) = self.node.items.get(h.item_index) {
                return Some(it.hull(self.clearance, self.width, self.layer));
            }
        }
        None
    }

    fn node_obstacles_on_layer(&self, layer: i32) -> Vec<super::geom::Obstacle> {
        self.node
            .obstacles
            .iter()
            .filter(|(_, l)| *l as i32 == layer)
            .map(|(o, _)| *o)
            .collect()
    }

    fn path_blocked(&self, path: &LineChain) -> bool {
        let opts = CollisionSearchOptions {
            layer: self.layer,
            ..Default::default()
        };
        for i in 0..path.segment_count() {
            let ps = Seg { a: path.pts[i], b: path.pts[i + 1], width: self.width };
            if !self.node.query_colliding(ps, self.net, &opts).is_empty() {
                return true;
            }
        }
        false
    }

    /// LINE_PLACER::route — traduction 1:1 de la boucle routeStep.
    pub fn route(&mut self, p: V2) -> bool {
        let mut n_iter = 1i32;
        let mut go_back = false;
        let mut fail = false;
        let mut i = 0;
        while i < n_iter {
            let prev_tail = self.tail.clone();
            let prev_head = self.head.clone();
            match self.rh_walk_base(p) {
                Some(l) => {
                    self.head = l;
                    self.tail = Line::new(LineChain::new(), self.width, self.layer, self.net);
                }
                None => {
                    self.tail = prev_tail;
                    self.head = prev_head;
                    if self.tail.point_count() == 0 {
                        self.tail.line.pts.push(self.current_start);
                        self.tail.line.pts.push(self.current_start);
                    }
                    fail = true;
                }
            }
            if fail {
                break;
            }
            if handle_self_intersections(&mut self.head.line, &mut self.tail.line, true) {
                n_iter += 1;
                go_back = true;
            }
            if !go_back && handle_pullback(&self.head.line, &mut self.tail.line) {
                n_iter += 1;
                self.head.line.pts.clear();
                go_back = true;
            }
            go_back = false;
            i += 1;
        }
        let last = if self.head.point_count() > 0 {
            self.head.clast_point()
        } else {
            self.tail.clast_point()
        };
        !fail && last == p
    }
}

/// LINE_PLACER::splitHeadTail (pns_line_placer.cpp) — traduction 1:1.
/// a_new_line est le chemin walkaround complet ; on le recoupe en
/// newTail (partie avant) / newHead (partie après) par rapport à a_old_tail.
pub fn split_head_tail(new_line: &mut LineChain, old_tail: &LineChain) {
    use super::geom::{find_strict, point_on_edge_strict, split_strict};
    let mut l2 = new_line.clone();
    let n = l2.point_count();
    if n > 1 && old_tail.point_count() > 1 {
        let tail_last = old_tail.last();
        if point_on_edge_strict(&l2, tail_last) {
            split_strict(&mut l2, tail_last);
        }
        let mut i = 0i64;
        let mut found = false;
        for k in 0..old_tail.point_count() {
            if find_strict(&l2, old_tail.point(k), 0) < 0 {
                found = true;
                break;
            }
            i = k as i64;
        }
        if !found {
            i -= 1;
        }
        if i >= l2.point_count() as i64 {
            i = l2.point_count() as i64 - 1;
        }
        if i <= 0 {
            *new_line = l2;
        } else {
            // newTail = slice(0, i), newHead = slice(i, -1) ; ici tail vide -> head = slice(i,-1)
            *new_line = l2.slice(i, -1);
        }
    }
}

// ===========================================================================
// Traduction stricte 1:1 de pns_line_placer.cpp :
// clipAndCheckCollisions + cursorDistMinimum + sélection CW/CCW de rhWalkBase.
// ===========================================================================

/// VECTOR2I::EuclideanNorm (arrondi entier).
fn euclidean_norm(a: V2, b: V2) -> i64 {
    let dx = (a.x - b.x) as i128;
    let dy = (a.y - b.y) as i128;
    ((dx * dx + dy * dy) as f64).sqrt().round() as i64
}

/// SEG::NearestPoint (projection de p sur le segment).
fn nearest_point(p: V2, s: Seg) -> V2 {
    let abx = s.b.x - s.a.x;
    let aby = s.b.y - s.a.y;
    let len_sq = (abx as i128) * (abx as i128) + (aby as i128) * (aby as i128);
    if len_sq == 0 {
        return s.a;
    }
    let t = (((p.x - s.a.x) as i128 * abx as i128 + (p.y - s.a.y) as i128 * aby as i128).clamp(0, len_sq)) / len_sq;
    V2::new(s.a.x + (abx as i128 * t / len_sq) as i64, s.a.y + (aby as i128 * t / len_sq) as i64)
}

/// LINE_PLACER::clipAndCheckCollisions (pns_line_placer.cpp) — traduction 1:1.
pub fn clip_and_check_collisions(
    p: V2,
    l: &LineChain,
    node: &super::node::Node,
    head_width: i64,
    head_net: u32,
    layer: i32,
    threshold_dist: i64,
) -> Option<(LineChain, i64)> {
    use super::geom::{split_strict, Seg};
    let mut l = l.clone();
    let idx = split_strict(&mut l, p);
    if idx < 0 {
        return None;
    }
    let mut rv = true;
    let l2 = l.slice(0, idx);
    let dist = l2.length();
    if dist < threshold_dist {
        rv = false;
    }
    // CheckColliding(ctest) : collision du segment tronqué
    let blocked = (0..l2.segment_count()).any(|i| {
        let ps = Seg { a: l2.pts[i], b: l2.pts[i + 1], width: head_width };
        !node.query_colliding(ps, head_net, &super::node::CollisionSearchOptions { layer, ..Default::default() }).is_empty()
    });
    if blocked {
        rv = false;
    }
    if rv {
        Some((l2, dist))
    } else {
        None
    }
}

/// LINE_PLACER::cursorDistMinimum (pns_line_placer.cpp) — traduction 1:1.
pub fn cursor_dist_minimum(
    l: &LineChain,
    cursor: V2,
    length_threshold: i64,
    node: &super::node::Node,
    head_width: i64,
    head_net: u32,
    layer: i32,
) -> Option<LineChain> {
    let mut dists: Vec<i64> = Vec::new();
    let mut pts: Vec<V2> = Vec::new();
    if l.point_count() == 0 {
        return None;
    }
    let mut last_p = l.last();
    let mut accumulated = 0i64;
    for i in 0..l.segment_count() {
        let s = l.segment(i);
        dists.push(euclidean_norm(cursor, s.a));
        pts.push(s.a);
        let pn = nearest_point(cursor, s);
        if pn != s.a && pn != s.b {
            dists.push(euclidean_norm(pn, cursor));
            pts.push(pn);
        }
        accumulated += seg_length(s);
        if accumulated > length_threshold {
            last_p = s.b;
            break;
        }
    }
    dists.push(euclidean_norm(cursor, last_p));
    pts.push(last_p);

    let mut min_dist_glob = i64::MAX;
    let mut min_p_glob = -1i64;
    for (i, d) in dists.iter().enumerate() {
        if *d < min_dist_glob {
            min_dist_glob = *d;
            min_p_glob = i as i64;
        }
    }
    let mut min_dist_loc = i64::MAX;
    let mut min_p_loc: i64 = -1;
    if dists.len() >= 3 {
        for i in 0..dists.len() - 3 {
            if dists[i + 2] > dists[i + 1] && dists[i] > dists[i + 1] {
                let d = dists[i + 1];
                if d < min_dist_loc {
                    min_dist_loc = d;
                    min_p_loc = i as i64 + 1;
                }
            }
        }
        if *dists.last().unwrap() < min_dist_loc && min_p_loc >= 0 {
            min_dist_loc = *dists.last().unwrap();
            min_p_loc = dists.len() as i64 - 1;
        }
    } else {
        min_dist_loc = min_dist_glob;
        min_p_loc = min_p_glob;
    }
    // fixme du vendor : global preferred
    let preferred = min_p_glob;
    let mut threshold_dist = 0i64;
    if let Some((out, d)) = clip_and_check_collisions(pts[preferred as usize], l, node, head_width, head_net, layer, threshold_dist) {
        return Some(out);
    }
    threshold_dist = 0;
    let mut ok = None;
    for p in &pts {
        if let Some((out, d)) = clip_and_check_collisions(*p, l, node, head_width, head_net, layer, threshold_dist) {
            threshold_dist = d;
            ok = Some(out);
        }
    }
    ok
}

fn seg_length(s: Seg) -> i64 {
    let dx = (s.b.x - s.a.x) as i128;
    let dy = (s.b.y - s.a.y) as i128;
    ((dx * dx + dy * dy) as f64).sqrt().round() as i64
}

// ===========================================================================
// Traduction stricte 1:1 de pns_line_placer.cpp : handleSelfIntersections,
// handlePullback, mergeHead.
// ===========================================================================

/// LINE_PLACER::handleSelfIntersections — traduction 1:1.
pub fn handle_self_intersections(head: &mut LineChain, tail: &mut LineChain, initial_direction_set: bool) -> bool {
    use super::geom::intersect_strict;
    if tail.point_count() < 2 {
        return false;
    }
    if head.point_count() < 2 {
        return false;
    }
    if tail.pts[0] == head.pts[0] {
        tail.pts.clear();
        return true;
    }
    let ips = intersect_strict(tail, head, false);
    if ips.is_empty() {
        return false;
    }
    let mut n = i64::MAX;
    let mut ipoint = V2::new(0, 0);
    for i in &ips {
        if i.index_our < n {
            n = i.index_our;
            ipoint = i.p;
        }
    }
    if ipoint == head.pts[0] || ipoint == tail.last() {
        return false;
    }
    if n < 2 {
        tail.pts.clear();
        head.pts.clear();
        let _ = initial_direction_set;
        return true;
    } else {
        tail.pts.truncate(n as usize);
        return true;
    }
}

/// DIRECTION_45::Angle entre deux segments (ANG_RIGHT/ANG_ACUTE pour pullback).
fn dir45_angle(a: Seg, b: Seg) -> i32 {
    // simplifié fidèle : angle en unités 45°, 0=droit... on réutilise angle_between
    match super::optimizer::angle_between(a, b) {
        super::optimizer::Angle::Right => 0,   // ANG_RIGHT
        super::optimizer::Angle::Acute => 1,   // ANG_ACUTE
        _ => 2,
    }
}

/// LINE_PLACER::handlePullback — traduction 1:1 (sans arcs).
pub fn handle_pullback(head: &LineChain, tail: &mut LineChain) -> bool {
    if head.point_count() < 2 {
        return false;
    }
    let n = tail.point_count();
    if n == 0 {
        return false;
    } else if n == 1 {
        tail.pts.clear();
        return true;
    }
    let first_head = head.segment(0);
    let last_seg_idx = tail.point_count() - 2;
    let last_tail = tail.segment(last_seg_idx);
    let angle = dir45_angle(first_head, last_tail);
    let pullback_2 = angle == 0 || angle == 1; // RIGHT ou ACUTE
    if pullback_2 {
        tail.pts.truncate(tail.point_count() - 1);
        return true;
    }
    false
}
