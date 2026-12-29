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
            // QueryColliding(top) trié par clusterOrderKey (pns_topology.cpp)
            let mut found: Vec<Obstacle> = Vec::new();
            for (ob, l) in &self.world.obstacles {
                if *l as i32 == layer && !processed.contains(ob) && !cluster.items.contains(ob) {
                    if shapes_touch(top, *ob, override_clearance) {
                        found.push(*ob);
                    }
                }
            }
            // tri par clusterOrderKey = (kind, layer, net, bbox x,y,w,h)
            found.sort_by_key(|ob| cluster_order_key(ob));
            for ob in found {
                pending.push(ob);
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
        (Obstacle::Circle { c, r }, Obstacle::Seg(s)) | (Obstacle::Seg(s), Obstacle::Circle { c, r }) => {
            super::geom::seg_circle_dist_sq(s, c, r + margin) == 0
        }
        (Obstacle::Circle { c: c1, r: r1 }, Obstacle::Circle { c: c2, r: r2 }) => {
            let dx = (c1.x - c2.x) as i128;
            let dy = (c1.y - c2.y) as i128;
            super::geom::isqrt128(dx * dx + dy * dy) <= (r1 + r2 + margin) as i128
        }
        (Obstacle::Circle { c, r }, Obstacle::Rect { c: c2, hx, hy }) => {
            super::geom::seg_rect_dist_sq(Seg { a: c, b: c, width: 0 }, c2, hx + r + margin, hy + r + margin) == 0
        }
        (Obstacle::Rect { c: c2, hx, hy }, Obstacle::Circle { c, r }) => {
            super::geom::seg_rect_dist_sq(Seg { a: c, b: c, width: 0 }, c2, hx + r + margin, hy + r + margin) == 0
        }
    }
}

/// centre d'une forme (pour Ancrage / debug).
pub fn obstacle_center(ob: Obstacle) -> V2 {
    match ob {
        Obstacle::Seg(s) => V2::new((s.a.x + s.b.x) / 2, (s.a.y + s.b.y) / 2),
        Obstacle::Rect { c, .. } => c,
        Obstacle::Circle { c, .. } => c,
    }
}

/// clusterOrderKey (pns_topology.cpp) — (kind, layerStart, layerEnd, netCode,
/// bbox.x, bbox.y, bbox.w, bbox.h). Obstacle::Rect = SOLID_T(1), Seg = SEGMENT_T(8).
pub fn cluster_order_key(ob: &Obstacle) -> (i64, i64, i64, i64, i64, i64, i64, i64) {
    let (kind, x, y, w, h) = match ob {
        Obstacle::Seg(s) => {
            let x0 = s.a.x.min(s.b.x);
            let y0 = s.a.y.min(s.b.y);
            let w = (s.b.x - s.a.x).abs() + s.width;
            let h = (s.b.y - s.a.y).abs() + s.width;
            (8, x0, y0, w, h)
        }
        Obstacle::Rect { c, hx, hy } => (1, c.x - hx, c.y - hy, 2 * hx, 2 * hy),
        Obstacle::Circle { c, r } => (1, c.x - r, c.y - r, 2 * r, 2 * r),
    };
    (kind, 0, 0, 0, x, y, w, h)
}
