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
        let mut l = build_initial_trace(self.current_start, p, true, CornerMode::Mitered45);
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
            let mut path = init.clone();
            // boucle WALKAROUND::singleStep : on traite l'obstacle LE PLUS PROCHE
            // (nearestObstacle), pas le premier en collision
            for _ in 0..32 {
                let near = self.node.nearest_obstacle(&path, self.width, self.net, self.layer);
                let Some((ob, _li, _d)) = near else { break };
                // en collision avec le chemin ?
                let collides = (0..path.segment_count()).any(|i| {
                    let ps = Seg { a: path.pts[i], b: path.pts[i + 1], width: self.width };
                    super::geom::obstacle_collide(ps, ob, self.clearance)
                });
                if !collides {
                    break;
                }
                let hull = match ob {
                    super::geom::Obstacle::Seg(s) => super::hull::segment_hull(s, self.clearance, self.width),
                    super::geom::Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy),
                        V2::new(2 * hx, 2 * hy),
                        self.clearance + (self.width + 1) / 2,
                        0,
                    ),
                };
                match walkaround(&path, &hull, cw) {
                    Some(np) => path = np,
                    None => break,
                }
            }
            // optimize merge
            let mut cand = Line::new(path.clone(), self.width, self.layer, self.net);
            let obs = self.node_obstacles_on_layer(self.layer);
            optimizer::merge_full(&mut cand.line, self.width, &obs, self.clearance);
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
