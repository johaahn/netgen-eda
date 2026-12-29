// Port fidèle de pns_topology.h/cpp (PNS::TOPOLOGY) — clusters d'obstacles.
// Entiers nm. AssembleCluster : BFS + tri par clusterOrderKey, comme pns_topology.cpp:1237.

use super::geom::{obstacle_collide, Obstacle, Seg, V2};
use super::node::{Node, WorldObstacle};
use std::collections::{HashSet, VecDeque};

#[derive(Clone, Debug, Default)]
pub struct Cluster {
    pub items: Vec<usize>, // indices dans world.obstacles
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

    /// TOPOLOGY::AssembleCluster (pns_topology.cpp:1237) — aAreaExpansionLimit = 0.0
    /// (appel walkaround), aOverrideExemptPairs = false (m_clusterSameNet=false).
    pub fn assemble_cluster(
        &self,
        start: usize,
        layer: i32,
        excluded_net: u32,
        override_clearance: i64,
        max_items: usize,
    ) -> Cluster {
        let mut cluster = Cluster::default();
        let mut pending: VecDeque<usize> = VecDeque::from([start]);
        let mut processed: HashSet<usize> = HashSet::new();
        let leaves: HashSet<usize> = HashSet::new(); // exemptLink toujours false ici

        while let Some(top) = pending.pop_front() {
            if !processed.contains(&top) {
                cluster.items.push(top);
            }
            processed.insert(top);

            // QueryColliding(top, obstacles, opts{differentNetsOnly:false, override=margin})
            let mut found: Vec<usize> = Vec::new();
            for (j, wo) in self.world.obstacles.iter().enumerate() {
                if j == top {
                    continue;
                }
                if processed.contains(&j) && !leaves.contains(&j) {
                    continue;
                }
                if !items_collide(&self.world.obstacles[top], wo, override_clearance) {
                    continue;
                }
                found.push(j);
            }
            // tri par clusterOrderKey puis clusterOrderTieLess
            found.sort_by(|&a, &b| {
                let ka = cluster_order_key(&self.world.obstacles[a]);
                let kb = cluster_order_key(&self.world.obstacles[b]);
                ka.cmp(&kb).then_with(|| {
                    if cluster_tie_less(&self.world.obstacles[a], &self.world.obstacles[b]) {
                        std::cmp::Ordering::Less
                    } else if cluster_tie_less(&self.world.obstacles[b], &self.world.obstacles[a]) {
                        std::cmp::Ordering::Greater
                    } else {
                        std::cmp::Ordering::Equal
                    }
                })
            });
            for j in found {
                let wo = &self.world.obstacles[j];
                let top_wo = &self.world.obstacles[top];
                // trackOnTrack : deux segments de nets différents ne se joignent pas
                if wo.net != top_wo.net && wo.kind == 8 && top_wo.kind == 8 {
                    continue;
                }
                if excluded_net != 0 && wo.net == excluded_net {
                    continue;
                }
                if !wo.layer_contains(layer) {
                    continue;
                }
                if !processed.contains(&j) {
                    processed.insert(j);
                    cluster.items.push(j);
                    pending.push_back(j);
                    if max_items > 0 && cluster.items.len() > max_items {
                        cluster.truncated = true;
                        return cluster;
                    }
                }
            }
        }
        cluster
    }
}

/// CLUSTER_ORDER_KEY (pns_topology.cpp:1201) : {Kind, Layers.Start, Layers.End,
/// NetCode(=0 dans l'oracle), bbox.X, bbox.Y, bbox.Width, bbox.Height}.
/// bbox = SHAPE::BBox(0) NON normalisée (BOX2I(pos, size) + Inflate((w+1)/2) pour un segment).
fn cluster_order_key(wo: &WorldObstacle) -> (i64, i64, i64, i64, i64, i64, i64, i64) {
    let (bx, by, bw, bh) = match wo.ob {
        Obstacle::Seg(s) => {
            let hw = (s.width + 1) / 2;
            (
                s.a.x - hw,
                s.a.y - hw,
                (s.b.x - s.a.x) + 2 * hw,
                (s.b.y - s.a.y) + 2 * hw,
            )
        }
        Obstacle::Rect { c, hx, hy } => (c.x - hx, c.y - hy, 2 * hx, 2 * hy),
        Obstacle::Circle { c, r } => (c.x - r, c.y - r, 2 * r, 2 * r),
    };
    (
        wo.kind as i64,
        wo.l0 as i64,
        wo.l1 as i64,
        0, // NetCode : 0 pour tout dans l'oracle (SIMPLE_RULE_RESOLVER::NetCode)
        bx,
        by,
        bw,
        bh,
    )
}

/// clusterOrderTieLess (pns_topology.cpp:1212) : AnchorCount, anchors, uuid (nil ici).
fn cluster_tie_less(a: &WorldObstacle, b: &WorldObstacle) -> bool {
    let anchors = |wo: &WorldObstacle| -> Vec<V2> {
        match wo.ob {
            Obstacle::Seg(s) => vec![s.a, s.b],
            Obstacle::Rect { c, .. } | Obstacle::Circle { c, .. } => vec![c],
        }
    };
    let aa = anchors(a);
    let bb = anchors(b);
    if aa.len() != bb.len() {
        return aa.len() < bb.len();
    }
    for i in 0..aa.len() {
        if aa[i].x != bb[i].x {
            return aa[i].x < bb[i].x;
        }
        if aa[i].y != bb[i].y {
            return aa[i].y < bb[i].y;
        }
    }
    false
}

/// ITEM::collideSimple (pns_item.cpp:105) pour deux obstacles du monde :
/// differentNetsOnly=false (opts cluster), overrideClearance = marge,
/// collide si dist < clearance + wH/2 + wI/2 - 1 (les SHAPE_SEGMENT ajoutent leur width/2).
pub fn items_collide(a: &WorldObstacle, b: &WorldObstacle, clearance: i64) -> bool {
    if !a.layers_overlap(b.l0, b.l1) {
        return false;
    }
    // resolver->Clearance : même net -> 0 (override ne s'applique pas car rrClearance==0
    // et overrideExemptPairs=false) ; nets différents -> override.
    let clr = if a.net == b.net && a.net != 0 { 0 } else { clearance };
    let head = match a.ob {
        Obstacle::Seg(s) => s,
        Obstacle::Rect { c, .. } | Obstacle::Circle { c, .. } => Seg { a: c, b: c, width: 0 },
    };
    obstacle_collide(head, b.ob, clr)
}
