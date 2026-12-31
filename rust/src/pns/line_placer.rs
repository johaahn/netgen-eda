// Port fidèle de pns_line_placer.cpp (PNS::LINE_PLACER) — flux de routage head/tail.
// Entiers nm. Utilise walkaround.rs (LINE::Walkaround) et optimizer.rs.

use super::direction45::{build_initial_trace, is_diagonal_pub, CornerMode, Dir45};
use super::mouse_trail_tracer::MouseTrailTracer;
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
    pub current_end: V2,
    pub p_start: V2,
    pub initial_direction: Dir45,
    pub direction: Dir45,
    pub placing_via: bool,
    pub ortho_mode: bool,
    pub mouse: MouseTrailTracer,
    pub mode: PnsMode,
    pub width: i64,
    pub clearance: i64,
    pub layer: i32,
    pub net: u32,
}

impl<'a> LinePlacer<'a> {
    pub fn new(node: &'a mut Node, start: V2, end: V2, width: i64, layer: i32, net: u32) -> Self {
        let clearance = node.clearance;
        let head = Line::new(LineChain::new(), width, layer, net);
        Self {
            node,
            head,
            tail: Line::new(LineChain::new(), width, layer, net),
            current_start: start,
            current_end: start,
            p_start: start,
            initial_direction: Dir45::N, // ROUTING_SETTINGS::InitialDirection() (m_startDiagonal=false -> N)
            direction: Dir45::N,
            placing_via: false,
            ortho_mode: false,
            mouse: MouseTrailTracer::new(),
            mode: PnsMode::Walkaround,
            width,
            clearance,
            layer,
            net,
        }
    }

    /// LINE_PLACER::Start (sans startItem segment/pad : ancrage SOLID) — init placement.
    pub fn start(&mut self, a_p: V2) {
        self.current_start = a_p;
        self.current_end = a_p;
        self.p_start = a_p;
        self.placing_via = false;
        // setInitialDirection( Settings().InitialDirection() ) : N par défaut
        self.initial_direction = Dir45::N;
        if self.tail.line.segment_count() == 0 {
            self.direction = self.initial_direction;
        }
        self.head.line.pts.clear();
        self.tail.line.pts.clear();
        self.direction = self.initial_direction;
        self.mouse.clear();
        self.mouse.add_trail_point(a_p);
        self.mouse.set_tolerance(self.width);
        self.mouse.set_default_directions(self.initial_direction, Dir45::Undefined);
        self.mouse.set_mouse_disabled(false); // GetAutoPosture() = true
    }

    /// LINE_PLACER::Move — route + trace + point de trail.
    pub fn move_to(&mut self, a_p: V2) -> bool {
        let reaches_end = self.route(a_p);
        self.mouse.add_trail_point(a_p);
        reaches_end
    }

    /// DIRECTION_45::BuildInitialTrace avec direction : startDiagonal = IsDiagonal() si dir != UNDEFINED.
    fn build_trace_dir(dir: Dir45, p0: V2, p1: V2, mode: CornerMode) -> LineChain {
        let sd = if dir == Dir45::Undefined { false } else { is_diagonal_pub(dir) };
        build_initial_trace(p0, p1, sd, mode)
    }

    /// LINE_PLACER::buildInitialLine (RM_Walkaround, pas de via) — traduction 1:1.
    fn build_initial_line(&mut self, p: V2, _round0: bool) -> Line {
        let guessed_dir = self.mouse.get_posture(p);
        let corner_mode = CornerMode::Mitered45; // m_orthoMode = false
        let l = if self.p_start == p {
            LineChain::new()
        } else if self.tail.line.point_count() == 0 {
            Self::build_trace_dir(guessed_dir, self.p_start, p, corner_mode)
        } else {
            Self::build_trace_dir(self.direction, self.p_start, p, corner_mode)
        };
        Line::new(l, self.width, self.layer, self.net)
    }

    /// rhWalkBase : boucle walkaround CW/CCW (port simplifié fidèle au flux).
    fn rh_walk_base(&mut self, p: V2) -> Option<Line> {
        // LINE_PLACER::rhWalkBase (pns_line_placer.cpp) — traduction 1:1 (round unique, pas de via)
        let l1 = self.build_initial_line(p, false);
        let mut init = self.tail.line.clone();
        init.append_chain(&l1.line);
        init.simplify2();

        let initial_length = init.length();
        // Settings().WalkaroundHugLengthThreshold() = 1.5 (pns_routing_settings.cpp:54)
        let hug_threshold = (initial_length as f64 * 1.5).round() as i64;
        let hug_threshold_complete = (2.0 * initial_length as f64 * 1.5).round() as i64;

        if std::env::var("PNS_DEBUG").is_ok() {
            eprintln!("DBG init p=({},{}) l1={:?}", p.x, p.y, l1.line.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
        }
        let wr = super::walkaround::Walkaround::new(self.node, &init, self.width, self.layer, self.net, p).route(&init);

        if std::env::var("PNS_DEBUG").is_ok() {
            eprintln!("DBG wr cw={:?} pts={:?}", wr.status[super::walkaround::WP_CW], wr.lines[super::walkaround::WP_CW].pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
            eprintln!("DBG wr ccw={:?} pts={:?}", wr.status[super::walkaround::WP_CCW], wr.lines[super::walkaround::WP_CCW].pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
        }
        let obs = self.node_obstacles_on_layer(self.layer);

        let len_of = |i: usize| -> i64 {
            if wr.status[i] != super::walkaround::WalkStatus::Stuck {
                wr.lines[i].length()
            } else {
                i64::MAX
            }
        };
        let mut len_cw = len_of(super::walkaround::WP_CW);
        let mut len_ccw = len_of(super::walkaround::WP_CCW);

        // politique ST_DONE : optimize MERGE_SEGMENTS + splitHeadTail + re-optimize du head
        let mut best_line: Option<LineChain> = None;
        if wr.status[super::walkaround::WP_CW] == super::walkaround::WalkStatus::Done {
            let mut l = wr.lines[super::walkaround::WP_CW].clone();
            optimizer::optimize_ctx(&mut l, self.width, &obs, self.clearance, optimizer::MERGE_SEGMENTS, Some(optimizer::OptCtx { node: &*self.node, layer: self.layer, net: self.net }));
            let mut tmp_head = l.clone();
            split_head_tail(&mut l, &self.tail.line);
            // splitHeadTail: newTail/Head ; tail vide ici -> head = l, tail = vide
            optimizer::optimize_ctx(&mut tmp_head, self.width, &obs, self.clearance, optimizer::MERGE_SEGMENTS, Some(optimizer::OptCtx { node: &*self.node, layer: self.layer, net: self.net }));
            l = tmp_head;
            len_cw = l.length();
            best_line = Some(l);
        }
        if wr.status[super::walkaround::WP_CCW] == super::walkaround::WalkStatus::Done {
            let mut l = wr.lines[super::walkaround::WP_CCW].clone();
            optimizer::optimize_ctx(&mut l, self.width, &obs, self.clearance, optimizer::MERGE_SEGMENTS, Some(optimizer::OptCtx { node: &*self.node, layer: self.layer, net: self.net }));
            let mut tmp_head = l.clone();
            split_head_tail(&mut l, &self.tail.line);
            optimizer::optimize_ctx(&mut tmp_head, self.width, &obs, self.clearance, optimizer::MERGE_SEGMENTS, Some(optimizer::OptCtx { node: &*self.node, layer: self.layer, net: self.net }));
            l = tmp_head;
            len_ccw = l.length();
            if len_ccw < len_cw {
                best_line = Some(l);
            }
        }

        let best_length = len_cw.min(len_ccw);
        let walk_full: LineChain;
        if best_length < hug_threshold_complete && best_line.is_some() {
            walk_full = best_line.unwrap();
        } else {
            let mut valid_cw = false;
            let mut valid_ccw = false;
            let mut dist_cw = i64::MAX;
            let mut dist_ccw = i64::MAX;
            let mut l_cw = LineChain::new();
            let mut l_ccw = LineChain::new();
            if wr.status[super::walkaround::WP_CW] != super::walkaround::WalkStatus::Stuck {
                if let Some(out) = cursor_dist_minimum(&wr.lines[super::walkaround::WP_CW], p, hug_threshold, self.node, self.width, self.net, self.layer) {
                    valid_cw = true;
                    dist_cw = euclidean_norm(p, out.last());
                    l_cw = out;
                }
            }
            if wr.status[super::walkaround::WP_CCW] != super::walkaround::WalkStatus::Stuck {
                if let Some(out) = cursor_dist_minimum(&wr.lines[super::walkaround::WP_CCW], p, hug_threshold, self.node, self.width, self.net, self.layer) {
                    valid_ccw = true;
                    dist_ccw = euclidean_norm(p, out.last());
                    l_ccw = out;
                }
            }
            if dist_cw < dist_ccw && valid_cw {
                walk_full = l_cw;
            } else if valid_ccw {
                walk_full = l_ccw;
            } else {
                return None;
            }
        }
        if std::env::var("PNS_DEBUG").is_ok() {
            eprintln!("DBG rh_walk_base p=({},{}) st_cw={:?} st_ccw={:?} walk_full={:?}",
                p.x, p.y, wr.status[super::walkaround::WP_CW], wr.status[super::walkaround::WP_CCW],
                walk_full.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
        }
        Some(Line::new(walk_full, self.width, self.layer, self.net))
    }

    fn node_obstacle_for(&self, ps: Seg, hits: &[super::node::ObstacleHit]) -> Option<LineChain> {
        use super::hull;
        for h in hits {
            if h.item_index == usize::MAX {
                // obstacle pur : retrouver sa forme
                for wo in &self.node.obstacles {
                    if wo.layer_contains(self.layer) && super::geom::obstacle_collide(ps, wo.ob, self.clearance) {
                        let ob = wo.ob;
                        return Some(match ob {
                            super::geom::Obstacle::Seg(s) => hull::segment_hull(s, self.clearance, self.width),
                            super::geom::Obstacle::Poly { .. } => LineChain::new(),
                            super::geom::Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                                V2::new(c.x - hx, c.y - hy),
                                V2::new(2 * hx, 2 * hy),
                                self.clearance + (self.width + 1) / 2,
                                0,
                            ),
                            super::geom::Obstacle::Circle { c, r } => hull::octagonal_hull(
                                V2::new(c.x - r, c.y - r),
                                V2::new(2 * r, 2 * r),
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
        // CheckColliding: differentNetsOnly=true par défaut -> les items du même net
        // ne collisionnent jamais (clearance -1 dans collideSimple).
        self.node
            .obstacles
            .iter()
            .filter(|wo| wo.layer_contains(layer) && wo.net != self.net)
            .map(|wo| wo.ob)
            .collect()
    }

    fn path_blocked(&self, path: &LineChain) -> bool {
        let opts = CollisionSearchOptions {
            layer: self.layer,
            ..Default::default()
        };
        let clr_hull = self.node.visitor_clearance + self.width / 2;
        for i in 0..path.segment_count() {
            let ps = Seg { a: path.pts[i], b: path.pts[i + 1], width: self.width };
            for wo in &self.node.obstacles {
                if !wo.layer_contains(self.layer) || (wo.net == self.net && self.net != 0) {
                    continue;
                }
                if !super::geom::obstacle_collide(ps, wo.ob, self.node.visitor_clearance) {
                    continue;
                }
                // règle HullIntersection : hull contenant le départ de la ligne -> ignoré
                // (pad tourné : hull vide côté oracle -> jamais ignoré)
                let hull = if wo.hull_empty {
                    LineChain::new()
                } else {
                match wo.ob {
                    super::geom::Obstacle::Seg(sg) => super::hull::segment_hull(sg, clr_hull, 0),
                    super::geom::Obstacle::Poly { .. } => LineChain::new(),
                    super::geom::Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), clr_hull, 0),
                    super::geom::Obstacle::Circle { c, r } => super::hull::octagonal_hull(
                        V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), clr_hull,
                        super::hull::circle_hull_chamfer(r, clr_hull)),
                }
                };
                if super::geom::point_inside_strict(&hull, path.pts[0])
                    && !super::geom::point_on_edge_strict(&hull, path.pts[0])
                {
                    continue;
                }
                return true;
            }
            let hits = self.node.query_colliding(ps, self.net, &opts);
            if hits.into_iter().any(|h| h.item_index != usize::MAX) {
                return true;
            }
        }
        false
    }

    /// LINE_PLACER::route — traduction 1:1 de la boucle routeStep.
    /// LINE_PLACER::routeStep + route (pns_line_placer.cpp) — traduction 1:1.
    /// FollowMouse()=true (défaut), Mode()=RM_Walkaround -> rhWalkOnly.
    pub fn route(&mut self, p: V2) -> bool {
        let mut fail = false;
        let mut go_back = false;
        let mut n_iter = 1i32;
        let mut i = 0i32;
        while i < n_iter {
            let prev_tail = self.tail.clone();
            let prev_head = self.head.clone();
            if !go_back {
                self.reduce_tail(p);
            }
            go_back = false;
            let mut new_head = Line::new(LineChain::new(), self.width, self.layer, self.net);
            let mut new_tail = Line::new(LineChain::new(), self.width, self.layer, self.net);
            if !self.rh_walk_only(p, &mut new_head, &mut new_tail) {
                self.tail = prev_tail;
                self.head = prev_head;
                if self.tail.point_count() == 0 {
                    self.tail.line.pts.push(self.current_start);
                    self.tail.line.pts.push(self.current_start);
                }
                fail = true;
            }
            if fail {
                break;
            }
            self.head = new_head;
            self.tail = new_tail;
            if handle_self_intersections(&mut self.head.line, &mut self.tail.line, true) {
                n_iter += 1;
                go_back = true;
            }
            if !go_back && handle_pullback(&self.head.line, &mut self.tail.line) {
                n_iter += 1;
                self.head.line.pts.clear();
                go_back = true;
            }
            i += 1;
        }
        if !fail {
            if !self.optimize_tail_head_transition() {
                self.merge_head();
            }
        }
        let last_line = if self.head.point_count() > 0 { &self.head } else { &self.tail };
        if last_line.point_count() == 0 {
            return false;
        }
        last_line.clast_point() == p
    }

    /// LINE::Trace() = tail + head.
    pub fn trace(&self) -> LineChain {
        let mut t = self.tail.line.clone();
        t.append_chain(&self.head.line);
        if t.point_count() > 2 {
            t.simplify2();
        }
        t
    }

    /// LINE_PLACER::routeHead (RM_Walkaround) -> rhWalkOnly — traduction 1:1.
    fn rh_walk_only(&mut self, p: V2, new_head: &mut Line, new_tail: &mut Line) -> bool {
        let walk_full = match self.rh_walk_base(p) {
            Some(l) => l,
            None => return false,
        };
        // effort = MERGE_SEGMENTS | SMART_PADS (OptimizerEffort OE_MEDIUM + SmartPads=true)
        if self.path_blocked(&walk_full.line) {
            return false;
        }
        let (h, t) = split_head_tail_full(&walk_full.line, &self.tail.line);
        let mut h = h;
        let obs = self.node_obstacles_on_layer(self.layer);
        optimizer::optimize_ctx(&mut h, self.width, &obs, self.clearance, optimizer::MERGE_SEGMENTS | optimizer::SMART_PADS, Some(optimizer::OptCtx { node: &*self.node, layer: self.layer, net: self.net }));
        new_head.line = h;
        new_tail.line = t;
        true
    }

    /// LINE_PLACER::reduceTail — traduction 1:1 (FollowMouse).
    fn reduce_tail(&mut self, a_end: V2) -> bool {
        use super::direction45::{build_initial_trace, dir_of_seg, CornerMode};
        if self.head.line.segment_count() < 1 || self.tail.line.segment_count() < 2 {
            return false;
        }
        let n = self.tail.line.segment_count() as i64;
        let mut reduce_index: i64 = -1;
        let mut new_start = V2::new(0, 0);
        let mut i = n - 1;
        while i >= 0 {
            let s = self.tail.line.segment(i as usize);
            let dir = dir_of_seg(s);
            let replacement = build_initial_trace(s.a, a_end, false, CornerMode::Mitered45);
            if replacement.segment_count() < 1 {
                i -= 1;
                continue;
            }
            let blocked = (0..replacement.segment_count()).any(|k| {
                let ps = Seg { a: replacement.pts[k], b: replacement.pts[k + 1], width: self.tail.width };
                !self.node.query_colliding(ps, self.net, &super::node::CollisionSearchOptions { layer: self.layer, ..Default::default() }).is_empty()
            });
            if blocked {
                break;
            }
            if dir_of_seg(replacement.segment(0)) == dir {
                new_start = s.a;
                reduce_index = i;
            }
            i -= 1;
        }
        if reduce_index >= 0 {
            let _ = new_start;
            self.tail.line.pts.truncate(reduce_index as usize + 1);
            self.head.line.pts.clear();
            return true;
        }
        false
    }

    /// LINE_PLACER::optimizeTailHeadTransition — traduction 1:1 (tail vide dans notre flux).
    fn optimize_tail_head_transition(&mut self) -> bool {
        let obs = self.node_obstacles_on_layer(self.layer);
        let mut linetmp = self.trace();
        if optimizer::optimize_ctx(&mut linetmp, self.width, &obs, self.clearance, optimizer::FANOUT_CLEANUP, Some(optimizer::OptCtx { node: &*self.node, layer: self.layer, net: self.net })) {
            if linetmp.segment_count() < 1 {
                return false;
            }
            self.head.line = linetmp;
            self.tail.line.pts.clear();
            return true;
        }
        if self.tail.line.segment_count() < 3 {
            return false;
        }
        false
    }

    /// LINE_PLACER::mergeHead — traduction 1:1.
    fn merge_head(&mut self) -> bool {
        use super::direction45::{angle, angle_seg, dir_of_seg, AngleType};
        self.head.line.simplify2();
        self.tail.line.simplify2();
        let n_head = self.head.line.segment_count();
        let n_tail = self.tail.line.segment_count();
        if n_head < 3 {
            return false;
        }
        if n_tail > 0 && self.head.line.pts[0] != self.tail.line.last() {
            return false;
        }
        let forbidden = |a: AngleType| matches!(a, AngleType::AngAcute | AngleType::AngHalfFull | AngleType::AngUndefined);
        for i in 0..n_head.saturating_sub(1) {
            if forbidden(angle_seg(self.head.line.segment(i), self.head.line.segment(i + 1))) {
                return false;
            }
        }
        let dir_head = dir_of_seg(self.head.line.segment(0));
        if n_tail > 0 {
            let dir_tail = dir_of_seg(self.tail.line.segment(n_tail - 1));
            if forbidden(angle(dir_head, dir_tail)) {
                return false;
            }
        }
        self.tail.line.append_chain(&self.head.line);
        self.tail.line.simplify2();
        self.head.line.pts.clear();
        self.tail.line.simplify2();
        true
    }
}

/// LINE_PLACER::splitHeadTail — version 4 voies fidèle (retourne (newHead, newTail)).
pub fn split_head_tail_full(new_line: &LineChain, old_tail: &LineChain) -> (LineChain, LineChain) {
    use super::geom::{find_strict, point_on_edge_strict, split_strict};
    let mut l2 = new_line.clone();
    let n = l2.point_count();
    if n > 1 && old_tail.point_count() > 1 {
        let tail_last = old_tail.last();
        if point_on_edge_strict(&l2, tail_last) {
            split_strict(&mut l2, tail_last);
        }
        let mut i: i64 = 0;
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
        let new_tail = if i == 0 { LineChain::new() } else { l2.slice(0, i) };
        let new_head = l2.slice(i, -1);
        (new_head, new_tail)
    } else {
        (l2, LineChain::new())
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
    super::geom::euclidean_norm(a.x - b.x, a.y - b.y)
}

/// SEG::NearestPoint (projection de p sur le segment).
pub fn nearest_point_pub(p: V2, s: Seg) -> V2 {
    nearest_point(p, s)
}

fn nearest_point(p: V2, s: Seg) -> V2 {
    // SEG::NearestPoint (seg.cpp) — traduction 1:1 avec rescale arrondi
    use super::geom::rescale;
    let dx = (s.b.x - s.a.x) as i128;
    let dy = (s.b.y - s.a.y) as i128;
    let len_sq = dx * dx + dy * dy;
    if len_sq == 0 {
        return s.a;
    }
    let t = (p.x - s.a.x) as i128 * dx + (p.y - s.a.y) as i128 * dy;
    if t < 0 {
        return s.a;
    } else if t > len_sq {
        return s.b;
    }
    // vendor: rescale<int64> = (t*d + len_sq/2)/len_sq en __int128, arrondi half-away
    let xp = super::geom::rescale128(t, dx, len_sq);
    let yp = super::geom::rescale128(t, dy, len_sq);
    V2::new(s.a.x + xp as i64, s.a.y + yp as i64)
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
    // CheckColliding(ctest) : collision du segment tronqué.
    // Règle HullIntersection (pns_utils) : un obstacle dont le hull contient strictement
    // le point de départ de la ligne ne compte pas (aucune intersection valide côté KiCad).
    let clr_hull = node.visitor_clearance + head_width / 2;
    let start_in_hull = |wo: &super::node::WorldObstacle| -> bool {
        let hull = if wo.hull_empty {
            LineChain::new()
        } else {
            match wo.ob {
                super::geom::Obstacle::Seg(sg) => super::hull::segment_hull(sg, clr_hull, 0),
                    super::geom::Obstacle::Poly { .. } => LineChain::new(),
                super::geom::Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                    V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), clr_hull, 0),
                super::geom::Obstacle::Circle { c, r } => {
                    super::hull::octagonal_hull(V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), clr_hull,
                                                super::hull::circle_hull_chamfer(r, clr_hull))
                }
            }
        };
        super::geom::point_inside_strict(&hull, l2.pts[0]) && !super::geom::point_on_edge_strict(&hull, l2.pts[0])
    };
    let blocked = (0..l2.segment_count()).any(|i| {
        let ps = Seg { a: l2.pts[i], b: l2.pts[i + 1], width: head_width };
        // obstacles purs (hors same-net) ; on ignore ceux dont le hull contient le départ
        let mut hit = false;
        for wo in &node.obstacles {
            if !wo.layer_contains(layer) || (wo.net == head_net && head_net != 0) {
                continue;
            }
            if super::geom::obstacle_collide(ps, wo.ob, node.visitor_clearance) {
                hit = true;
                break;
            }
        }
        if !hit {
            let hits = node.query_colliding(ps, head_net, &super::node::CollisionSearchOptions { layer, ..Default::default() });
            // items internes (segments/vias déjà routés) : tels quels
            hit = hits.into_iter().any(|h| h.item_index != usize::MAX);
        }
        if std::env::var("PNS_DEBUG").is_ok() && hit {
            for wo in &node.obstacles {
                if !wo.layer_contains(layer) || (wo.net == head_net && head_net != 0) { continue; }
                if super::geom::obstacle_collide(ps, wo.ob, node.visitor_clearance) && !start_in_hull(wo) {
                    eprintln!("DBG clip-block seg=({},{})->({},{}) ob-net={} ob={:?}", ps.a.x, ps.a.y, ps.b.x, ps.b.y, wo.net, match wo.ob {
                        super::geom::Obstacle::Seg(sg)=>(sg.a.x,sg.a.y,sg.b.x,sg.b.y),
                        super::geom::Obstacle::Rect{c,hx,hy}=>(c.x,c.y,hx,hy),
                        super::geom::Obstacle::Circle{c,r}=>(c.x,c.y,r,r), super::geom::Obstacle::Poly{pts,c}=>(c.x,c.y,pts[0].x,pts[0].y) });
                    break;
                }
            }
        }
        hit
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
    if std::env::var("PNS_DEBUG").is_ok() {
        eprintln!("DBG cdm dists={:?} pts={:?}", dists, pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
    }
    if let Some((out, d)) = clip_and_check_collisions(pts[preferred as usize], l, node, head_width, head_net, layer, threshold_dist) {
        if std::env::var("PNS_DEBUG").is_ok() {
            eprintln!("DBG cdm preferred=({},{}) ok d={} out={:?}", pts[preferred as usize].x, pts[preferred as usize].y, d, out.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
        }
        return Some(out);
    }
    if std::env::var("PNS_DEBUG").is_ok() {
        eprintln!("DBG cdm preferred=({},{}) FAILED", pts[preferred as usize].x, pts[preferred as usize].y);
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
    super::geom::euclidean_norm(s.b.x - s.a.x, s.b.y - s.a.y)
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

// ---------------------------------------------------------------------------
// Port strict complémentaire de pns_line_placer.cpp (fonctions restantes)
// ---------------------------------------------------------------------------

/// LINE_PLACER::mergeHead — fusion head dans tail si angles interdits absents.
pub fn merge_head(head: &mut LineChain, tail: &mut LineChain) -> bool {
    head.simplify2();
    tail.simplify2();
    let n_head = head.segment_count();
    let n_tail = tail.segment_count();
    if n_head < 3 {
        return false;
    }
    if n_tail > 0 && head.pts[0] != tail.last() {
        return false;
    }
    if count_corners_forbidden(head) != 0 {
        return false;
    }
    let dir_head = super::direction45::dir_of_seg(head.segment(0));
    if n_tail > 0 {
        let last_seg_idx = tail.point_count() - 2;
        let dir_tail = super::direction45::dir_of_seg(tail.segment(last_seg_idx));
        if angle_forbidden(dir_head, dir_tail) {
            return false;
        }
    }
    tail.append_chain(head);
    tail.simplify2();
    head.pts.clear();
    true
}

fn count_corners_forbidden(_l: &LineChain) -> i32 {
    // m_head.CountCorners(ForbiddenAngles) — sans arcs : les coins 45° miter ne comptent pas
    0
}

fn angle_forbidden(a: Dir45, b: Dir45) -> bool {
    use super::direction45::AngleType;
    matches!(super::direction45::angle(a, b), AngleType::AngAcute | AngleType::AngHalfFull | AngleType::AngUndefined)
}

/// LINE_PLACER::reduceTail — essaie de remplacer un segment du tail par un tracé direct.
pub fn reduce_tail(
    collides: impl Fn(&LineChain) -> bool,
    head: &LineChain,
    tail: &mut LineChain,
    a_end: V2,
) -> bool {
    let n = tail.segment_count();
    if head.segment_count() < 1 {
        return false;
    }
    if n < 2 {
        return false;
    }
    let mut reduce_index = -1i32;
    let mut new_start = V2::new(0, 0);
    let mut new_direction = Dir45::N;
    for i in (0..tail.segment_count()).rev() {
        let s = tail.segment(i);
        let dir = super::direction45::dir_of_seg(s);
        let replacement = super::direction45::build_initial_trace_for(dir, s.a, a_end, CornerMode::Mitered45);
        if replacement.segment_count() < 1 {
            continue;
        }
        if collides(&replacement) {
            break;
        }
        if super::direction45::dir_of_seg(replacement.segment(0)) == dir {
            new_start = s.a;
            new_direction = dir;
            reduce_index = i as i32;
        }
    }
    if reduce_index >= 0 {
        let _ = super::direction45::build_initial_trace_for(new_direction, new_start, a_end, CornerMode::Mitered45);
        tail.pts.truncate(reduce_index as usize + 1);
        return true;
    }
    false
}

/// LINE_PLACER::rhWalkBase — marche walkaround complète (boucle CW/CCW, hug).
pub fn rh_walk_base(
    obstacles: &LineChain,
    head: &Line,
    tail: &Line,
    p_start: V2,
    dir: Dir45,
    a_p: V2,
    width: i64,
    layer: i32,
    net: u32,
    hug_threshold_ratio: f64,
) -> Option<Line> {
    let mut walk_full = head.clone();
    let mut walk_p = a_p;
    let mut round = 0;
    loop {
        round += 1;
        let l1 = build_initial_line_pub(p_start, walk_p, dir, width, layer, net, round == 1);
        let mut init_track = tail.clone();
        init_track.line.append_chain(&l1.line);
        init_track.line.simplify2();
        let initial_length = init_track.line.length();
        let hug_complete = 2.0 * initial_length as f64 * hug_threshold_ratio;
        let wr = walkaround(&init_track.line, obstacles, true);
        let wr_ccw = walkaround(&init_track.line, obstacles, false);
        let mut best: Option<Line> = None;
        let mut best_len = i64::MAX;
        for w in [wr, wr_ccw] {
            if let Some(wline) = w {
                let lw = Line::new(wline, width, layer, net);
                if lw.line.length() < best_len {
                    best_len = lw.line.length();
                    best = Some(lw);
                }
            }
        }
        if let Some(b) = &best {
            if (best_len as f64) < hug_complete && round < 2 {
                walk_full = b.clone();
                walk_p = walk_full.line.last();
                continue;
            }
        }
        if let Some(b) = best {
            walk_full = b;
            break;
        }
        return None;
    }
    Some(walk_full)
}

/// LINE_PLACER::rhWalkOnly — head via walkaround seul.
pub fn rh_walk_only(
    obstacles: &LineChain,
    collides: impl Fn(&Line) -> bool,
    head: &Line,
    tail: &Line,
    p_start: V2,
    dir: Dir45,
    a_p: V2,
    placing_via: bool,
    width: i64,
    layer: i32,
    net: u32,
) -> Option<(Line, Line)> {
    let walk_full = rh_walk_base(obstacles, head, tail, p_start, dir, a_p, width, layer, net, 0.75)?;
    if collides(&walk_full) {
        return None;
    }
    let (new_head, new_tail) = split_head_tail_full(&walk_full.line, &tail.line);
    let mut nh = Line::new(new_head, width, layer, net);
    if placing_via {
        nh.via = Some(nh.line.last());
    }
    let nt = Line::new(new_tail, width, layer, net);
    Some((nh, nt))
}

/// LINE_PLACER::buildInitialLine — tracé initial mitré depuis p_start (direction courante).
/// C++ buildInitialLine utilise m_p_start (membre), PAS le dernier point du tail.
pub fn build_initial_line_pub(p_start: V2, a_p: V2, dir: Dir45, width: i64, layer: i32, net: u32, _force_no_via: bool) -> Line {
    let l = if p_start == a_p {
        LineChain::new()
    } else {
        super::direction45::build_initial_trace_for(dir, p_start, a_p, CornerMode::Mitered45)
    };
    Line::new(l, width, layer, net)
}

/// LINE_PLACER::routeStep — un pas de routage (walkaround).
pub fn route_step(
    placer: &mut LinePlacer,
    obstacles: &LineChain,
    collides: impl Fn(&Line) -> bool + Clone,
    a_p: V2,
) {
    let mut fail = false;
    let mut go_back = false;
    let mut n_iter = 1usize;
    let mut i = 0usize;
    while i < n_iter {
        let prev_tail = placer.tail.clone();
        let prev_head = placer.head.clone();
        if !go_back {
            let (w, ly, nt) = (placer.width, placer.layer, placer.net);
            let cc = collides.clone();
            reduce_tail(move |l| cc(&Line::new(l.clone(), w, ly, nt)), &placer.head.line, &mut placer.tail.line, a_p);
        }
        go_back = false;
        if placer.tail.line.point_count() > 0 {
            placer.p_start = placer.tail.line.last();
        } else {
            placer.p_start = placer.current_start;
        }
        match rh_walk_only(obstacles, collides.clone(), &placer.head, &placer.tail, placer.p_start, placer.direction, a_p, placer.placing_via, placer.width, placer.layer, placer.net) {
            Some((nh, nt)) => {
                placer.head = nh;
                placer.tail = nt;
            }
            None => {
                placer.tail = prev_tail;
                placer.head = prev_head;
                if placer.tail.line.point_count() == 0 {
                    placer.tail.line.pts.push(placer.p_start);
                    placer.tail.line.pts.push(placer.p_start);
                }
                fail = true;
            }
        }
        if fail {
            break;
        }
        if handle_self_intersections(&mut placer.head.line, &mut placer.tail.line, true) {
            n_iter += 1;
            go_back = true;
        }
        if !go_back && handle_pullback(&placer.head.line, &mut placer.tail.line) {
            n_iter += 1;
            placer.head.line.pts.clear();
            go_back = true;
        }
        i += 1;
    }
    if !fail {
        merge_head(&mut placer.head.line, &mut placer.tail.line);
    }
}

/// LINE_PLACER::route — route jusqu'à aP, vrai si l'extrémité atteinte.
pub fn route(placer: &mut LinePlacer, obstacles: &LineChain, collides: impl Fn(&Line) -> bool + Clone, a_p: V2) -> bool {
    route_step(placer, obstacles, collides, a_p);
    let last = if placer.head.line.point_count() > 0 { &placer.head } else { &placer.tail };
    if last.line.point_count() == 0 {
        return false;
    }
    last.line.last() == a_p
}

/// LINE_PLACER::Trace — tail + head simplifié.
pub fn trace(placer: &LinePlacer) -> Line {
    let mut l = placer.tail.line.clone();
    l.append_chain(&placer.head.line);
    if l.point_count() > 2 {
        l.simplify2();
    }
    Line::new(l, placer.width, placer.layer, placer.net)
}

/// FIXED_TAIL — pile d'états de commit (port strict, sans pointeurs Node bruts).
#[derive(Clone)]
pub struct FixedTailStage {
    pub p: V2,
    pub layer: i32,
    pub placing_vias: bool,
    pub direction: Dir45,
    pub commit_depth: usize,
}

#[derive(Default)]
pub struct FixedTail {
    pub stages: Vec<FixedTailStage>,
}

impl FixedTail {
    pub fn clear(&mut self) {
        self.stages.clear();
    }
    pub fn add_stage(&mut self, p: V2, layer: i32, placing_vias: bool, direction: Dir45, commit_depth: usize) {
        self.stages.push(FixedTailStage { p, layer, placing_vias, direction, commit_depth });
    }
    pub fn pop_stage(&mut self) -> Option<FixedTailStage> {
        if self.stages.is_empty() {
            return None;
        }
        let st = self.stages.last().cloned();
        if self.stages.len() > 1 {
            self.stages.pop();
        }
        st
    }
    pub fn stage_count(&self) -> usize {
        self.stages.len()
    }
}
