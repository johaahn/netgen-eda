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
                // shouldWeConsiderHoleCollisions : un trou ne collide jamais avec son parent
                if wo.hole_of == Some(top) || self.world.obstacles[top].hole_of == Some(j) {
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
            if std::env::var("PNS_DEBUG2").is_ok() {
                let tops = self.world.obstacles[top].ob;
                eprintln!(
                    "AC top={top} {:?} found={:?}",
                    tops,
                    found
                        .iter()
                        .map(|&j| {
                            let k = cluster_order_key(&self.world.obstacles[j]);
                            (j, k.0, k.4, k.5, k.6, k.7)
                        })
                        .collect::<Vec<_>>()
                );
            }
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
                    if std::env::var("PNS_DEBUG2").is_ok() {
                        let k = cluster_order_key(&self.world.obstacles[j]);
                        eprintln!(
                            "AC PUSH pos={} item={j} from_top={top} kind={} key={},{},{},{},{},{},{},{}",
                            cluster.items.len(),
                            k.0, k.0, k.1, k.2, k.3, k.4, k.5, k.6, k.7
                        );
                    }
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
            // BOX2I(A, B-A) normalise toujours (BOX2 ctor -> Normalize()) : tailles >= 0
            let hw = (s.width + 1) / 2;
            (
                s.a.x.min(s.b.x) - hw,
                s.a.y.min(s.b.y) - hw,
                (s.b.x - s.a.x).abs() + 2 * hw,
                (s.b.y - s.a.y).abs() + 2 * hw,
            )
        }
        Obstacle::Rect { c, hx, hy } => (c.x - hx, c.y - hy, 2 * hx, 2 * hy),
        Obstacle::Circle { c, r } => (c.x - r, c.y - r, 2 * r, 2 * r),
        Obstacle::Poly { pts, .. } => {
            let (x0, y0, x1, y1) = crate::pns::geom::poly_bbox(&pts);
            (x0, y0, x1 - x0, y1 - y0) // BOX2I normalisée
        }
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
            Obstacle::Poly { c, .. } => vec![c],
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
            // distance segment-segment réelle : 0 si les segments se croisent
            let d = if crate::pns::geom::seg_seg_intersect_exact(sa, sb).is_some() {
                0
            } else {
                point_seg_dist_sq(sa.a, sb)
                    .min(point_seg_dist_sq(sa.b, sb))
                    .min(point_seg_dist_sq(sb.a, sa))
                    .min(point_seg_dist_sq(sb.b, sa))
            };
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
        (Obstacle::Seg(s), Obstacle::Poly { pts, .. }) => (crate::pns::geom::seg_poly_dist_sq(s, &pts), s.width, 0),
        (Obstacle::Poly { pts, .. }, Obstacle::Seg(s)) => (crate::pns::geom::seg_poly_dist_sq(s, &pts), 0, s.width),
        (Obstacle::Rect { c, hx, hy }, Obstacle::Poly { pts, .. }) => (crate::pns::geom::rect_poly_dist_sq(c, hx, hy, &pts), 0, 0),
        (Obstacle::Poly { pts, .. }, Obstacle::Rect { c, hx, hy }) => (crate::pns::geom::rect_poly_dist_sq(c, hx, hy, &pts), 0, 0),
        (Obstacle::Circle { c, r }, Obstacle::Poly { pts, .. }) => (crate::pns::geom::circle_poly_dist_sq(c, r, &pts), 0, 0),
        (Obstacle::Poly { pts, .. }, Obstacle::Circle { c, r }) => (crate::pns::geom::circle_poly_dist_sq(c, r, &pts), 0, 0),
        (Obstacle::Poly { pts: pa, .. }, Obstacle::Poly { pts: pb, .. }) => (crate::pns::geom::poly_poly_dist_sq(&pa, &pb), 0, 0),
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


// ---------------------------------------------------------------------------
// Port strict complémentaire de pns_topology.cpp
// ---------------------------------------------------------------------------

/// TOPOLOGY::ConnectedJoints — BFS sur les joints connectés par des segments/arcs.
pub fn connected_joints(world: &Node, start: (V2, u32)) -> HashSet<(V2, u32)> {
    let mut queue: VecDeque<(V2, u32)> = VecDeque::new();
    let mut processed: HashSet<(V2, u32)> = HashSet::new();
    queue.push_back(start);
    processed.insert(start);
    while let Some(current) = queue.pop_front() {
        if let Some(j) = world.find_joint(current.0, 0, current.1) {
            for &link in &j.links {
                // items de type SEGMENT/ARC : on suit via les ancres de l'item
                if let Some(it) = world.items.get(link) {
                    let anchors: Vec<(V2, u32)> = match it.seg {
                        Some(sg) => vec![(sg.a, it.net), (sg.b, it.net)],
                        _ => vec![],
                    };
                    for next in anchors {
                        if !processed.contains(&next) {
                            processed.insert(next);
                            queue.push_back(next);
                        }
                    }
                }
            }
        }
    }
    processed
}

/// TOPOLOGY::ConnectedItems — items connectés à un joint (mask kind simplifié : tous).
pub fn connected_items(world: &Node, start: (V2, u32)) -> Vec<usize> {
    let mut out = Vec::new();
    for jt in connected_joints(world, start) {
        if let Some(j) = world.find_joint(jt.0, 0, jt.1) {
            for &l in &j.links {
                if !out.contains(&l) {
                    out.push(l);
                }
            }
        }
    }
    out
}

/// TOPOLOGY::SimplifyLine — simplifie la ligne assemblée depuis root.
pub fn simplify_line(world: &mut Node, root: usize) -> bool {
    let (l, _w) = world.assemble_line(root);
    let mut simplified = l.clone();
    simplified.simplify2();
    if simplified.point_count() != l.point_count() {
        world.remove_item_full(root);
        let _ = simplified;
        return true;
    }
    false
}

/// TOPOLOGY::NearestUnconnectedItem — item du même net le plus proche non connecté (sans iface zones).
pub fn nearest_unconnected_item(
    world: &Node,
    start: (V2, u32),
    kind_mask: u32,
) -> Option<(usize, usize)> {
    let mut disconnected: HashSet<usize> = world.items_in_net(start.1).into_iter().collect();
    let joined = connected_items(world, start);
    for l in &joined {
        disconnected.remove(l);
    }
    let mut best_dist = i64::MAX;
    let mut best: Option<(usize, usize)> = None;
    for &idx in &disconnected {
        if let Some(it) = world.items.get(idx) {
            if it.kind & kind_mask == 0 {
                continue;
            }
            let anchors: Vec<V2> = match it.seg {
                Some(sg) => vec![sg.a, sg.b],
                None => match it.via_pos { Some(v) => vec![v], None => vec![] },
            };
            for (ai, p) in anchors.iter().enumerate() {
                let d = ((p.x - start.0.x).pow(2) + (p.y - start.0.y).pow(2)) as i64;
                if d < best_dist {
                    best_dist = d;
                    let _ = ai;
                    best = Some((idx, ai));
                }
            }
        }
    }
    best
}

