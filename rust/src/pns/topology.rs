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
        let mut leaves: HashSet<usize> = HashSet::new();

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
                // exemptLink = aOverrideExemptPairs && resolver->Clearance(top, obs) <= 0.
                // SIMPLE_RULE_RESOLVER : même net (non nul) -> 0, sinon g_clearance > 0.
                let exempt_link = top_wo.net != 0 && top_wo.net == wo.net;
                if !processed.contains(&j) {
                    processed.insert(j);
                    cluster.items.push(j);
                    if exempt_link {
                        leaves.insert(j);
                    } else {
                        pending.push_back(j);
                    }
                    if max_items > 0 && cluster.items.len() > max_items {
                        cluster.truncated = true;
                        return cluster;
                    }
                } else if !exempt_link && leaves.remove(&j) {
                    pending.push_back(j);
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
    // NODE::GetClearance (pns_node.cpp:148) : overrideExemptPairs=true ici
    // (AssembleCluster avec m_clusterSameNet=true) -> l'override s'applique à TOUTES
    // les paires, même même-net.
    let clr = clearance;
    use crate::pns::geom::{point_seg_dist_sq, seg_circle_dist_sq, seg_rect_dist_sq};
    // distance forme-à-forme (les largeurs de segment sont ajoutées via `need`,
    // comme SHAPE_SEGMENT::Collide / ITEM::collideSimple)
    let (dist_sq, wa, wb) = match (a.ob, b.ob) {
        (Obstacle::Seg(sa), Obstacle::Seg(sb)) => {
            let d = point_seg_dist_sq(sa.a, sb)
                .min(point_seg_dist_sq(sa.b, sb))
                .min(point_seg_dist_sq(sb.a, sa))
                .min(point_seg_dist_sq(sb.b, sa));
            (d, sa.width, sb.width)
        }
        (Obstacle::Seg(s), Obstacle::Rect { c, hx, hy }) => (seg_rect_dist_sq(s, c, hx, hy), s.width, 0),
        (Obstacle::Rect { c, hx, hy }, Obstacle::Seg(s)) => (seg_rect_dist_sq(s, c, hx, hy), 0, s.width),
        (Obstacle::Rect { c: ca, hx: hxa, hy: hya }, Obstacle::Rect { c: cb, hx: hxb, hy: hyb }) => {
            let dx = (ca.x - cb.x).abs() - hxa - hxb;
            let dy = (ca.y - cb.y).abs() - hya - hyb;
            let dx = dx.max(0) as i128;
            let dy = dy.max(0) as i128;
            (dx * dx + dy * dy, 0, 0)
        }
        (Obstacle::Seg(s), Obstacle::Circle { c, r }) => (seg_circle_dist_sq(s, c, r), s.width, 0),
        (Obstacle::Circle { c, r }, Obstacle::Seg(s)) => (seg_circle_dist_sq(s, c, r), 0, s.width),
        (Obstacle::Circle { c: ca, r: ra }, Obstacle::Circle { c: cb, r: rb }) => {
            let d = crate::pns::geom::euclidean_norm(ca.x - cb.x, ca.y - cb.y) as i128 - ra as i128 - rb as i128;
            let d = d.max(0);
            (d * d, 0, 0)
        }
        (Obstacle::Rect { c, hx, hy }, Obstacle::Circle { c: cc, r }) => {
            let dseg = Seg { a: cc, b: cc, width: 0 };
            (seg_rect_dist_sq(dseg, c, hx, hy).min({
                // distance cercle-rect : dist(centre, rect) - r
                let x0 = c.x - hx; let x1 = c.x + hx; let y0 = c.y - hy; let y1 = c.y + hy;
                let dx = (x0 - cc.x).max(0).max(cc.x - x1) as i128;
                let dy = (y0 - cc.y).max(0).max(cc.y - y1) as i128;
                let dd = dx * dx + dy * dy;
                let d = crate::pns::geom::isqrt128(dd) - r as i128;
                if d <= 0 { 0 } else { d * d }
            }), 0, 0)
        }
        (Obstacle::Circle { c: cc, r }, Obstacle::Rect { c, hx, hy }) => {
            let x0 = c.x - hx; let x1 = c.x + hx; let y0 = c.y - hy; let y1 = c.y + hy;
            let dx = (x0 - cc.x).max(0).max(cc.x - x1) as i128;
            let dy = (y0 - cc.y).max(0).max(cc.y - y1) as i128;
            let dd = dx * dx + dy * dy;
            let d = crate::pns::geom::isqrt128(dd) - r as i128;
            ((if d <= 0 { 0 } else { d * d }), 0, 0)
        }
    };
    let need = clr + wa / 2 + wb / 2 - 1;
    if need < 0 {
        return false;
    }
    dist_sq < need as i128 * need as i128
}

#[cfg(test)]
mod probe_tests {
    use super::*;
    use crate::pns::geom::{Obstacle, Seg, V2};

    fn wo(ob: Obstacle, net: u32, l0: i32, l1: i32) -> WorldObstacle {
        WorldObstacle { ob, net, l0: l0 as usize, l1: l1 as usize, kind: 0 }
    }

    #[test]
    fn probe_collide() {
        let pad = wo(Obstacle::Rect { c: V2::new(-20047589, 50813374), hx: 200000, hy: 200000 }, 13, 0, 3);
        // mur du board eloigné (50mm) -> ne doit PAS collider avec marge 600000
        let wall = wo(Obstacle::Seg(Seg { a: V2::new(0, 0), b: V2::new(130000000, 0), width: 200000 }), 0, 0, 0);
        eprintln!("pad-vs-farwall = {}", items_collide(&pad, &wall, 600000));
        // pad proche (LED4 seg vertical en x=-1mm) -> distance ~19mm, non plus
        let seg = wo(Obstacle::Seg(Seg { a: V2::new(-1000000, 55000000), b: V2::new(-1000000, 51413374), width: 200000 }), 3, 0, 0);
        eprintln!("pad-vs-led4seg = {}", items_collide(&pad, &seg, 600000));
        // deux pads collés (0.5mm d'entraxe, half 0.2) -> dist 0.1mm < 0.6 -> true
        let pad2 = wo(Obstacle::Rect { c: V2::new(-19500000, 50813374), hx: 200000, hy: 200000 }, 13, 0, 3);
        eprintln!("pad-vs-pad2 = {}", items_collide(&pad, &pad2, 600000));
        // meme net -> clr 0
        let pad3 = wo(Obstacle::Rect { c: V2::new(-20047589, 51000000), hx: 200000, hy: 200000 }, 13, 0, 3);
        eprintln!("pad-vs-pad3-samenet = {}", items_collide(&pad, &pad3, 600000));
    }
}
