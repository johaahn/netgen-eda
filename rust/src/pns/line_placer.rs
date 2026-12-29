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
            let wa = super::walkaround::Walkaround::new(self.node, &init, self.width, self.layer, self.net);
            let wr = wa.route(&init);
            // comme rhWalkBase : on ne garde que les policies ST_DONE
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
            // splitHeadTail : tronque au but atteint (ou au point le plus proche du
            // but, à la marge clearance+width/2 près — le walkaround peut dépasser)
            let tol = (self.clearance + self.width / 2) as i128;
            let tol_sq = tol * tol;
            let goal_pos = cand.line.pts.iter().enumerate()
                .filter(|(_, q)| q.squared_distance(p) <= tol_sq)
                .map(|(i, _)| i)
                .next();
            if let Some(pos) = goal_pos {
                if pos + 1 < cand.line.pts.len() {
                    cand.line.pts.truncate(pos + 1);
                }
                // le dernier point doit être exactement le but
                if let Some(last) = cand.line.pts.last_mut() {
                    *last = p;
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

    /// rhWalkOnly : walkaround + optimize, retourne la nouvelle head.
    pub fn route(&mut self, p: V2) -> bool {
        match self.rh_walk_base(p) {
            Some(l) => {
                self.head = l;
                let last = if self.head.point_count() > 0 { self.head.clast_point() } else { self.tail.clast_point() };
                last == p
            }
            None => false,
        }
    }
}
