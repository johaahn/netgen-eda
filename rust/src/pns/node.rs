// Port fidèle de pns_node.h/cpp (PNS::NODE) — index spatial des obstacles.
// Entiers nm. L'index KiCad est un rtree ; ici index grille + balayage correct
// (mêmes résultats, perf à optimiser ensuite — l'exactitude d'abord, R17).

use super::geom::{obstacle_collide, LineChain, Obstacle, Seg, V2};
use super::item::{Item, LayerRange};

#[derive(Clone, Copy, Debug)]
pub struct ObstacleHit {
    pub item_index: usize,
    pub clearance: i64,
    pub dist: i64,
}

#[derive(Clone, Copy, Debug)]
pub struct CollisionSearchOptions {
    pub different_nets_only: bool,
    pub kind_mask: u32,
    pub layer: i32,
    pub limit_count: i32,
}

impl Default for CollisionSearchOptions {
    fn default() -> Self {
        Self {
            different_nets_only: true,
            kind_mask: 0xffff_ffff,
            layer: -1,
            limit_count: -1,
        }
    }
}

/// Obstacle du monde avec métadonnées ITEM (kind/layers/net) — ordre = ordre
/// d'insertion (payload oracle : pads, segments routés, murs de bord).
#[derive(Clone, Copy, Debug)]
pub struct WorldObstacle {
    pub ob: Obstacle,
    pub kind: u32, // ITEM::Kind : SOLID_T=1, SEGMENT_T=8, ARC_T=16, VIA_T=32
    pub net: u32,
    pub l0: usize,
    pub l1: usize,
}

impl WorldObstacle {
    pub fn layer_contains(&self, layer: i32) -> bool {
        let l = layer as usize;
        self.l0 <= l && l <= self.l1
    }
    pub fn layers_overlap(&self, l0: usize, l1: usize) -> bool {
        self.l0 <= l1 && l0 <= self.l1
    }
}

/// PNS::NODE — monde des obstacles + items routés.
pub struct Node {
    pub items: Vec<Item>,
    pub obstacles: Vec<WorldObstacle>, // obstacles purs (pads/vias/murs), ordre payload
    pub pads: Vec<(Obstacle, usize, u32)>, // (forme, layer, net) — pads du net routé (smart pads)
    pub clearance: i64,
    pub visitor_clearance: i64,
}

impl Node {
    pub fn new(clearance: i64) -> Self {
        Self {
            items: Vec::new(),
            obstacles: Vec::new(),
            pads: Vec::new(),
            clearance,
            visitor_clearance: clearance,
        }
    }

    pub fn add_pad(&mut self, ob: Obstacle, layer: usize, net: u32) {
        self.pads.push((ob, layer, net));
    }

    /// OPTIMIZER::findPadOrVia — pad du net à la position p sur la couche.
    pub fn find_pad_or_via(&self, layer: i32, net: u32, p: V2) -> Option<(Obstacle, usize, u32)> {
        for (ob, l, n) in &self.pads {
            if *n != net {
                continue;
            }
            if *l as i32 != layer && *l != usize::MAX {
                continue;
            }
            let inside = match ob {
                Obstacle::Rect { c, hx, hy } => {
                    p.x >= c.x - hx && p.x <= c.x + hx && p.y >= c.y - hy && p.y <= c.y + hy
                }
                Obstacle::Seg(s) => {
                    super::geom::point_seg_dist_sq(p, *s) <= (s.width / 2) as i128 * (s.width / 2) as i128
                }
                Obstacle::Circle { c, r } => {
                    let dx = (p.x - c.x) as i128;
                    let dy = (p.y - c.y) as i128;
                    dx * dx + dy * dy <= (*r as i128) * (*r as i128)
                }
            };
            if inside {
                return Some((*ob, *l, *n));
            }
        }
        None
    }

    pub fn add_item(&mut self, it: Item) -> usize {
        self.items.push(it);
        self.items.len() - 1
    }

    pub fn add_obstacle(&mut self, ob: Obstacle, layer: usize) {
        self.obstacles.push(WorldObstacle { ob, kind: 8, net: 0, l0: layer, l1: layer });
    }

    pub fn add_world_obstacle(&mut self, ob: Obstacle, kind: u32, net: u32, l0: usize, l1: usize) {
        self.obstacles.push(WorldObstacle { ob, kind, net, l0, l1 });
    }

    pub fn remove_item(&mut self, idx: usize) {
        if idx < self.items.len() {
            self.items[idx] = Item::new(0);
        }
    }

    /// Requête de collision d'un segment contre tous les obstacles/items
    /// (QueryColliding simplifié : balayage avec filtre bbox).
    pub fn query_colliding(&self, head: Seg, head_net: u32, opts: &CollisionSearchOptions) -> Vec<ObstacleHit> {
        let mut out = Vec::new();
        let clr = self.visitor_clearance;
        let bbox = |o: &Obstacle| -> (i64, i64, i64, i64) {
            match o {
                Obstacle::Seg(s) => {
                    let r = s.width / 2 + clr + head.width / 2;
                    (
                        s.a.x.min(s.b.x) - r,
                        s.a.y.min(s.b.y) - r,
                        s.a.x.max(s.b.x) + r,
                        s.a.y.max(s.b.y) + r,
                    )
                }
                Obstacle::Rect { c, hx, hy } => {
                    let r = clr + head.width / 2;
                    (c.x - hx - r, c.y - hy - r, c.x + hx + r, c.y + hy + r)
                }
                Obstacle::Circle { c, r } => {
                    let rr = r + clr + head.width / 2;
                    (c.x - rr, c.y - rr, c.x + rr, c.y + rr)
                }
            }
        };
        let in_bbox = |bb: (i64, i64, i64, i64)| -> bool {
            let (x0, y0, x1, y1) = bb;
            let (hx0, hy0, hx1, hy1) = (head.a.x.min(head.b.x), head.a.y.min(head.b.y), head.a.x.max(head.b.x), head.a.y.max(head.b.y));
            x1 >= hx0 && x0 <= hx1 && y1 >= hy0 && y0 <= hy1
        };
        // obstacles purs
        for wo in &self.obstacles {
            if opts.layer >= 0 && !wo.layer_contains(opts.layer) {
                continue;
            }
            let ob = wo.ob;
            if !in_bbox(bbox(&ob)) {
                continue;
            }
            if obstacle_collide(head, ob, clr) {
                out.push(ObstacleHit {
                    item_index: usize::MAX,
                    clearance: clr,
                    dist: 0,
                });
            }
        }
        // items (segments/vias des autres nets)
        for (i, it) in self.items.iter().enumerate() {
            if opts.different_nets_only && it.net == head_net && it.net != 0 {
                continue;
            }
            if it.kind & opts.kind_mask == 0 {
                continue;
            }
            if opts.layer >= 0 && it.layers.start > opts.layer || it.layers.end < opts.layer {
                if opts.layer >= 0 && (it.layers.end < opts.layer || it.layers.start > opts.layer) {
                    continue;
                }
            }
            let ob = match it.kind {
                k if k == 8 || k == 2 => it.seg.map(Obstacle::Seg),
                k if k == 32 => it.via_pos.map(|p| Obstacle::Rect {
                    c: p,
                    hx: it.via_diameter / 2,
                    hy: it.via_diameter / 2,
                }),
                _ => None,
            };
            if let Some(ob) = ob {
                if !in_bbox(bbox(&ob)) {
                    continue;
                }
                if obstacle_collide(head, ob, clr) {
                    out.push(ObstacleHit {
                        item_index: i,
                        clearance: clr,
                        dist: 0,
                    });
                    if opts.limit_count > 0 && out.len() as i32 >= opts.limit_count {
                        break;
                    }
                }
            }
        }
        out
    }

    /// NODE::NearestObstacle (pns_node.cpp) — traduction 1:1 :
    /// pour chaque obstacle en collision, HullIntersection(hull, linePath),
    /// dist = PathLength au point d'intersection ; le plus proche gagne
    /// (premier à dist==0). Si aucune intersection : premier obstacle.
    /// NODE::NearestObstacle (pns_node.cpp) — retourne l'INDEX dans self.obstacles
    /// (usize::MAX si item interne) et la dist (PathLength au 1er point d'intersection
    /// hull/ligne ; premier à dist==0 gagne, ordre = ordre d'insertion).
    pub fn nearest_obstacle(&self, path: &LineChain, head_width: i64, head_net: u32, layer: i32) -> Option<(usize, i128)> {
        use super::geom::{intersect_strict, path_length, seg_collinear, seg_contains, seg_intersect_point, Obstacle, Seg, V2};
        // QueryColliding : obstacles en collision avec la ligne
        let mut obstacles: Vec<usize> = Vec::new();
        for (j, wo) in self.obstacles.iter().enumerate() {
            if !wo.layer_contains(layer) {
                continue;
            }
            if wo.net == head_net && head_net != 0 {
                continue;
            }
            // HULL_ROUNDING_TOLERANCE_IU=5 ne s'applique qu'aux SEGMENT_T (pns_item.cpp:246) :
            // collisionClearance = max(0, clr - 5 + 1), puis -1 dans collideSimple -> net clr-5 pour Seg.
            let clr = match wo.ob {
                Obstacle::Seg(_) => self.visitor_clearance - 4,
                _ => self.visitor_clearance,
            };
            let hit = (0..path.segment_count()).any(|i| {
                let ps = Seg { a: path.pts[i], b: path.pts[i + 1], width: head_width };
                super::geom::obstacle_collide(ps, wo.ob, clr)
            });
            if hit {
                obstacles.push(j);
            }
        }
        for (ii, it) in self.items.iter().enumerate() {
            if it.net == head_net && head_net != 0 {
                continue;
            }
            let ob = match it.kind {
                k if k == 8 || k == 2 => it.seg.map(Obstacle::Seg),
                k if k == 32 => it.via_pos.map(|p| Obstacle::Circle { c: p, r: it.via_diameter / 2 }),
                _ => None,
            };
            if let Some(ob) = ob {
                if it.layers.start as i32 <= layer && layer <= it.layers.end as i32 {
                    let clr = match ob {
                        Obstacle::Seg(_) => self.visitor_clearance - 4,
                        _ => self.visitor_clearance,
                    };
                    let hit = (0..path.segment_count()).any(|i| {
                        let ps = Seg { a: path.pts[i], b: path.pts[i + 1], width: head_width };
                        super::geom::obstacle_collide(ps, ob, clr)
                    });
                    if hit {
                        obstacles.push(usize::MAX - ii); // items internes (hors flux pns)
                    }
                }
            }
        }
        if obstacles.is_empty() {
            return None;
        }
        // hull de chaque obstacle (clearance + width/2, walkaround_thickness 0 -> cl = clr)
        let clr = self.visitor_clearance + head_width / 2;
        let mut best: Option<(usize, i128)> = None;
        for &j in &obstacles {
            let ob = if j == usize::MAX || j >= self.obstacles.len() {
                match self.items.get(usize::MAX - j) {
                    Some(it) => match it.kind {
                        k if k == 8 || k == 2 => it.seg.map(Obstacle::Seg),
                        k if k == 32 => it.via_pos.map(|p| Obstacle::Circle { c: p, r: it.via_diameter / 2 }),
                        _ => None,
                    },
                    None => None,
                }
            } else {
                Some(self.obstacles[j].ob)
            };
            let ob = match ob { Some(o) => o, None => continue };
            let hull = match ob {
                Obstacle::Seg(s) => super::hull::segment_hull(s, clr, 0),
                Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                    V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), clr, 0),
                Obstacle::Circle { c, r } => super::hull::octagonal_hull(
                    V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), clr, 0),
            };
            // HullIntersection(hull, linePath) avec filtre de coins (comme pns_utils)
            let raw = intersect_strict(&hull, path, false);
            for mut ip in raw {
                if !ip.is_corner_our && !ip.is_corner_their {
                    // valide
                } else {
                    if ip.index_our >= hull.segment_count() as i64 {
                        ip.index_our -= hull.segment_count() as i64;
                    }
                    let mut d1: Vec<Seg> = Vec::new();
                    if ip.is_corner_our {
                        d1.push(hull.segment(ip.index_our as usize));
                        let prev = if ip.index_our > 0 { ip.index_our - 1 } else { hull.segment_count() as i64 - 1 };
                        d1.push(hull.segment(prev as usize));
                    } else {
                        d1.push(hull.segment(ip.index_our as usize));
                    }
                    let mut d2: Vec<V2> = Vec::new();
                    if ip.is_corner_their {
                        if ip.index_their > 0 {
                            d2.push(path.segment((ip.index_their - 1) as usize).a);
                        }
                        if ip.index_their < (path.point_count() - 1) as i64 {
                            d2.push(path.segment(ip.index_their as usize).b);
                        }
                    } else {
                        d2.push(path.segment(ip.index_their as usize).a);
                        d2.push(path.segment(ip.index_their as usize).b);
                    }
                    let mut valid = false;
                    for ds in &d1 {
                        for dp in &d2 {
                            let side = ((ds.b.x - ds.a.x) as i128) * ((dp.y - ds.a.y) as i128)
                                - ((ds.b.y - ds.a.y) as i128) * ((dp.x - ds.a.x) as i128);
                            if side > 0 {
                                valid = true;
                            }
                        }
                    }
                    if !valid {
                        continue;
                    }
                }
                let dist = path_length(path, ip.p, ip.index_their) as i128;
                if best.as_ref().map(|(_, b)| *b).unwrap_or(i128::MAX) > dist {
                    best = Some((j, dist));
                    if dist == 0 {
                        break;
                    }
                }
            }
        }
        // si aucune intersection trouvée, retourne le premier obstacle (comme le vendor)
        Some(best.unwrap_or((obstacles[0], i64::MAX as i128)))
    }

    /// TOPOLOGY::AssembleCluster (simplifié fidèle) : cluster d'obstacles
    /// touchant l'item de départ, limité à max_items.
    pub fn assemble_cluster(&self, start: &Obstacle, layer: i32, margin: i64, max_items: usize) -> Vec<Obstacle> {
        use super::geom::{obstacle_collide, Seg};
        let mut cluster = vec![*start];
        let mut i = 0;
        while i < cluster.len() && cluster.len() < max_items.max(1) {
            let cur = cluster[i];
            i += 1;
            // items/obstacles en collision avec cur (marge margin)
            let probe = |ob: &Obstacle| -> bool {
                match (cur, ob) {
                    (Obstacle::Seg(a), Obstacle::Seg(b)) => {
                        // distance centre à centre < marge
                        let ca = V2::new((a.a.x + a.b.x) / 2, (a.a.y + a.b.y) / 2);
                        let cb = V2::new((b.a.x + b.b.x) / 2, (b.a.y + b.b.y) / 2);
                        ca.squared_distance(cb) < (margin as i128) * (margin as i128)
                    }
                    (Obstacle::Rect { c: c1, .. }, Obstacle::Rect { c: c2, .. }) => {
                        c1.squared_distance(*c2) < (margin as i128) * (margin as i128)
                    }
                    (Obstacle::Seg(a), Obstacle::Rect { c, hx, hy }) => {
                        super::geom::seg_rect_dist_sq(a, *c, *hx, *hy) < (margin as i128) * (margin as i128)
                    }
                    (Obstacle::Rect { c, hx, hy }, Obstacle::Seg(b)) => {
                        super::geom::seg_rect_dist_sq(*b, c, hx, hy) < (margin as i128) * (margin as i128)
                    }
                    (Obstacle::Circle { .. }, _) | (_, Obstacle::Circle { .. }) => {
                        false
                    }
                }
            };
            for wo in &self.obstacles {
                if wo.layer_contains(layer) && !cluster.contains(&wo.ob) && probe(&wo.ob) {
                    cluster.push(wo.ob);
                }
            }
        }
        cluster
    }

    /// AllItemsInNet / filtrage par net.
    pub fn items_in_net(&self, net: u32) -> Vec<usize> {
        self.items
            .iter()
            .enumerate()
            .filter(|(_, it)| it.net == net)
            .map(|(i, _)| i)
            .collect()
    }
}
