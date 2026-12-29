// Port fidèle de pns_topology.h/cpp (PNS::TOPOLOGY) — clusters d'obstacles.
// Entiers nm. AssembleCluster : BFS sur les obstacles en collision, comme pns_topology.cpp.

use super::geom::{Obstacle, Seg, V2};
use super::node::Node;
use std::collections::HashSet;

#[derive(Clone, Debug, Default)]
pub struct Cluster {
    pub items: Vec<Obstacle>,
    pub truncated: bool,
}

/// PNS::TOPOLOGY
pub struct Topology<'a> {
    pub world: &'a Node,
}

impl<'a> Topology<'a> {
    pub fn new(world: &'a Node) -> Self {
        Self { world }
    }

    /// TOPOLOGY::AssembleCluster — BFS depuis aStart sur les obstacles qui se
    /// touchent (marge = override_clearance), en excluant le net aExcludedNet.
    pub fn assemble_cluster(
        &self,
        start: &Obstacle,
        layer: i32,
        excluded_net_same_shape: bool,
        override_clearance: i64,
        max_items: usize,
    ) -> Cluster {
        let mut cluster = Cluster::default();
        let mut pending: Vec<Obstacle> = vec![*start];
        let mut processed: HashSet<Obstacle> = HashSet::new();

        while let Some(top) = pending.pop() {
            if processed.contains(&top) {
                continue;
            }
            processed.insert(top);
            cluster.items.push(top);
            if max_items > 0 && cluster.items.len() > max_items {
                cluster.truncated = true;
                return cluster;
            }
            // QueryColliding(top) : obstacles en collision avec top (marge override_clearance)
            for (ob, l) in &self.world.obstacles {
                if *l as i32 != layer || processed.contains(ob) || cluster.items.contains(ob) {
                    continue;
                }
                if shapes_touch(top, *ob, override_clearance) {
                    if excluded_net_same_shape {
                        // on ne l'exclut pas ici : les obstacles purs n'ont pas de net ;
                        // l'exclusion de net se fait côté items (déjà gérée par nearest_obstacle)
                    }
                    pending.push(*ob);
                }
            }
        }
        cluster
    }
}

/// true si les deux formes se touchent à la marge près (comme QueryColliding).
fn shapes_touch(a: Obstacle, b: Obstacle, margin: i64) -> bool {
    match (a, b) {
        (Obstacle::Seg(s1), Obstacle::Seg(s2)) => {
            let probe = Seg { width: 2 * margin, ..s1 };
            super::geom::seg_seg_collide(probe, s2, 0)
        }
        (Obstacle::Rect { c, hx, hy }, Obstacle::Seg(s)) => {
            super::geom::seg_rect_dist_sq(s, c, hx + margin, hy + margin) == 0
        }
        (Obstacle::Seg(s), Obstacle::Rect { c, hx, hy }) => {
            super::geom::seg_rect_dist_sq(s, c, hx + margin, hy + margin) == 0
        }
        (Obstacle::Rect { c: c1, hx: h1x, hy: h1y }, Obstacle::Rect { c: c2, hx: h2x, hy: h2y }) => {
            (c1.x - c2.x).abs() <= h1x + h2x + margin && (c1.y - c2.y).abs() <= h1y + h2y + margin
        }
    }
}

/// centre d'une forme (pour Ancrage / debug).
pub fn obstacle_center(ob: Obstacle) -> V2 {
    match ob {
        Obstacle::Seg(s) => V2::new((s.a.x + s.b.x) / 2, (s.a.y + s.b.y) / 2),
        Obstacle::Rect { c, .. } => c,
    }
}
