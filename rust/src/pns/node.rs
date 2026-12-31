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
    // Pad rect tourné (rot effective != 0 mod 360) : l'oracle le construit en
    // SHAPE_POLY_SET dont BuildHullForPrimitiveShape retourne un hull VIDE
    // (cas default) -> walkaround no-op. On reproduit : hull vide.
    pub hull_empty: bool,
    // HOLE_T : index du VIA/SOLID parent (shouldWeConsiderHoleCollisions prune la paire)
    pub hole_of: Option<usize>,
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

/// PNS::JOINT — joint à une position, avec liens vers les items et via éventuel.
#[derive(Clone, Debug)]
pub struct Joint {
    pub pos: V2,
    pub layers: (usize, usize),
    pub net: u32,
    pub links: Vec<usize>, // indices dans Node.items
    pub via: Option<usize>,
    pub locked: bool,
}

/// PNS::NODE — monde des obstacles + items routés + arbre de branches (springback).
#[derive(Clone)]
pub struct Node {
    pub items: Vec<Item>,
    pub obstacles: Vec<WorldObstacle>, // obstacles purs (pads/vias/murs), ordre payload
    pub pads: Vec<(Obstacle, usize, u32)>, // (forme, layer, net) — pads du net routé (smart pads)
    pub clearance: i64,
    pub visitor_clearance: i64,
    pub joints: std::collections::HashMap<(i64, i64, i32, u32), Joint>,
    pub children: Vec<Box<Node>>,
    pub parent: Option<usize>,
    pub depth: i32,
}

impl Node {
    pub fn new(clearance: i64) -> Self {
        Self {
            items: Vec::new(),
            obstacles: Vec::new(),
            pads: Vec::new(),
            clearance,
            visitor_clearance: clearance,
            joints: std::collections::HashMap::new(),
            children: Vec::new(),
            parent: None,
            depth: 0,
        }
    }

    // NODE::Branch / Commit / KillChildren (pns_node.cpp:174,1641,1666)
    /// NODE::Branch : fils (clone si pas racine, vide si fils direct de la racine).
    pub fn branch(&mut self) -> &mut Node {
        let mut child = Box::new(self.clone());
        child.children.clear();
        child.parent = Some(0);
        if self.depth == 0 {
            child.items.clear();
            child.obstacles.clear();
            child.pads.clear();
            child.joints.clear();
        }
        child.depth = self.depth + 1;
        self.children.push(child);
        self.children.last_mut().unwrap()
    }

    /// NODE::Commit : adopte les items/joints du fils, retire les segments remplacés.
    pub fn commit(&mut self, child_idx: usize) {
        let child = self.children.remove(child_idx);
        for it in &child.items {
            if let Some(seg) = it.seg {
                self.items.retain(|e| e.seg.map(|s| s.a != seg.a || s.b != seg.b).unwrap_or(true));
            }
            self.items.push(it.clone());
        }
        self.joints = child.joints;
        self.children.clear();
    }

    pub fn kill_children(&mut self) {
        self.children.clear();
    }

    // Joints (pns_node.cpp:1372-1486)
    fn joint_key(pos: V2, layer: i32, net: u32) -> (i64, i64, i32, u32) {
        (pos.x, pos.y, layer, net)
    }

    /// NODE::FindJoint.
    pub fn find_joint(&self, pos: V2, layer: i32, net: u32) -> Option<&Joint> {
        self.joints.get(&Self::joint_key(pos, layer, net))
    }

    /// NODE::touchJoint.
    pub fn touch_joint(&mut self, pos: V2, l0: usize, l1: usize, net: u32) -> &mut Joint {
        let key = Self::joint_key(pos, l0 as i32, net);
        self.joints.entry(key).or_insert_with(|| Joint {
            pos, layers: (l0, l1), net, links: Vec::new(), via: None, locked: false,
        })
    }

    /// NODE::linkJoint.
    pub fn link_joint(&mut self, pos: V2, l0: usize, l1: usize, net: u32, item: usize) {
        let j = self.touch_joint(pos, l0, l1, net);
        if !j.links.contains(&item) {
            j.links.push(item);
        }
    }

    /// NODE::unlinkJoint.
    pub fn unlink_joint(&mut self, pos: V2, l0: usize, l1: usize, net: u32, item: usize) {
        let key = Self::joint_key(pos, l0 as i32, net);
        if let Some(j) = self.joints.get_mut(&key) {
            j.links.retain(|&l| l != item);
        }
    }

    /// NODE::QueryJoints.
    pub fn query_joints(&self, x0: i64, y0: i64, x1: i64, y1: i64) -> Vec<(V2, u32)> {
        self.joints.values()
            .filter(|j| j.pos.x >= x0 && j.pos.x <= x1 && j.pos.y >= y0 && j.pos.y <= y1)
            .map(|j| (j.pos, j.net))
            .collect()
    }

    // NODE::Replace / Remove (pns_node.cpp:957-1060)
    pub fn replace_item(&mut self, old: usize, new: Item) {
        self.remove_item_full(old);
        let idx = self.items.len();
        self.items.push(new);
        if let Some(seg) = self.items[idx].seg {
            let (l0, l1) = (self.items[idx].layers.start as usize, self.items[idx].layers.end as usize);
            let net = self.items[idx].net;
            self.link_joint(seg.a, l0, l1, net, idx);
            self.link_joint(seg.b, l0, l1, net, idx);
        }
    }

    pub fn remove_item_full(&mut self, idx: usize) {
        if idx >= self.items.len() {
            return;
        }
        let it = self.items[idx].clone();
        if let Some(seg) = it.seg {
            let (l0, l1) = (it.layers.start as usize, it.layers.end as usize);
            self.unlink_joint(seg.a, l0, l1, it.net, idx);
            self.unlink_joint(seg.b, l0, l1, it.net, idx);
        }
        self.items.remove(idx);
    }

    // NODE::followLine + AssembleLine (pns_node.cpp:1080-1221), segments uniquement.
    /// NODE::followLine (pns_node.cpp:1080) — 1:1. a_pos est modifié comme int& aPos vendor.
    fn follow_line(&self, seg_idx: usize, scan_direction: bool, mut a_pos: i64, limit: i64,
                   corners: &mut Vec<Option<V2>>, segs: &mut Vec<Option<usize>>) -> (bool, i64) {
        let mut prev_reversed = false;
        let guard = {
            let sg = self.items[seg_idx].seg.unwrap();
            if scan_direction { sg.b } else { sg.a } // Anchor(scan): 1=B, 0=A
        };
        let start_width = self.items[seg_idx].seg.map(|x| x.width).unwrap_or(0);
        let mut current = seg_idx;
        let mut count = 0i64;
        let mut guard_hit = false;
        loop {
            let sg = self.items[current].seg.unwrap();
            let p = if scan_direction ^ prev_reversed { sg.b } else { sg.a }; // Anchor(scan^prev)
            let layer = self.items[current].layers.start;
            let net = self.items[current].net;
            let jt = match self.find_joint(p, layer, net) {
                Some(j) => j,
                None => break,
            };
            if a_pos >= 0 && a_pos < limit {
                corners[a_pos as usize] = Some(p);
                segs[a_pos as usize] = Some(current);
            }
            a_pos += if scan_direction { 1 } else { -1 };
            count += 1;
            if count > 1 && guard == p {
                if a_pos >= 0 && a_pos < limit {
                    segs[a_pos as usize] = None;
                }
                guard_hit = true;
                break;
            }
            if jt.locked || a_pos < 0 || a_pos == limit {
                break;
            }
            let next = jt.links.iter().copied().find(|&l| {
                l != current && l < self.items.len() && self.items[l].seg.is_some()
                    && self.items[l].seg.map(|x| x.width).unwrap_or(0) == start_width
            });
            let Some(n) = next else { break };
            let ns = self.items[n].seg.unwrap();
            prev_reversed = jt.pos == if scan_direction { ns.b } else { ns.a };
            current = n;
        }
        (guard_hit, a_pos)
    }

    /// NODE::AssembleLine (pns_node.cpp:1138) — ligne chaînée par les joints.
    pub fn assemble_line(&self, seg_idx: usize) -> (LineChain, i64) {
        const MAX_VERTS: i64 = 1024 * 16;
        let mut corners: Vec<Option<V2>> = vec![None; (MAX_VERTS + 1) as usize];
        let mut segs: Vec<Option<usize>> = vec![None; (MAX_VERTS + 1) as usize];
        let i_start = MAX_VERTS / 2;
        let mut i_end = i_start + 1;
        let (guard_hit, new_start) = self.follow_line(seg_idx, false, i_start, MAX_VERTS, &mut corners, &mut segs);
        let i_start = new_start;
        if !guard_hit {
            let (_, new_end) = self.follow_line(seg_idx, true, i_end, MAX_VERTS, &mut corners, &mut segs);
            i_end = new_end;
        }
        let mut pts: Vec<V2> = Vec::new();
        let mut origin = -1i64;
        let mut origin_set = false;
        let mut n = 0i64;
        for i in i_start + 1..i_end {
            if let Some(p) = corners[i as usize] {
                pts.push(p);
                if !origin_set && segs[i as usize] == Some(seg_idx) {
                    origin = n;
                    origin_set = true;
                }
                n += 1;
            }
        }
        if origin < 0 {
            origin = 0;
        }
        (LineChain::from_pts(pts), origin)
    }

    /// NODE::findRedundantSegment.
    pub fn find_redundant_segment(&self, a: V2, b: V2, l0: usize, l1: usize) -> Option<usize> {
        self.items.iter().position(|it| {
            it.kind == 8 && it.layers.start == l0 as i32 && it.layers.end == l1 as i32
                && it.seg.map(|s| (s.a == a && s.b == b) || (s.a == b && s.b == a)).unwrap_or(false)
        })
    }

    /// NODE::ClearRanks / RemoveByMarker.
    pub fn clear_ranks(&mut self) {
        for it in self.items.iter_mut() {
            it.rank = -1;
        }
    }

    pub fn remove_by_marker(&mut self, marker: u32) {
        let to_remove: Vec<usize> = self.items.iter().enumerate()
            .filter(|(_, it)| it.marker & marker != 0)
            .map(|(i, _)| i).collect();
        for i in to_remove.into_iter().rev() {
            self.remove_item_full(i);
        }
    }

    /// NODE::GetUpdatedItems (pns_node.cpp:1573) : diff fils vs parent.
    pub fn get_updated_items(&self, child: &Node) -> (Vec<usize>, Vec<usize>) {
        let parent_segs: std::collections::HashSet<(V2, V2, u32)> = self.items.iter()
            .filter_map(|it| it.seg.map(|s| (s.a, s.b, it.net))).collect();
        let child_segs: std::collections::HashSet<(V2, V2, u32)> = child.items.iter()
            .filter_map(|it| it.seg.map(|s| (s.a, s.b, it.net))).collect();
        let removed: Vec<usize> = self.items.iter().enumerate()
            .filter(|(_, it)| it.seg.map(|s| !child_segs.contains(&(s.a, s.b, it.net))).unwrap_or(false))
            .map(|(i, _)| i).collect();
        let added: Vec<usize> = child.items.iter().enumerate()
            .filter(|(_, it)| it.seg.map(|s| !parent_segs.contains(&(s.a, s.b, it.net))).unwrap_or(false))
            .map(|(i, _)| i).collect();
        (removed, added)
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
                Obstacle::Poly { .. } => false,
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
        self.obstacles.push(WorldObstacle { ob, kind: 8, net: 0, l0: layer, l1: layer, hull_empty: false, hole_of: None });
    }

    pub fn add_world_obstacle(&mut self, ob: Obstacle, kind: u32, net: u32, l0: usize, l1: usize) {
        self.obstacles.push(WorldObstacle { ob, kind, net, l0, l1, hull_empty: false, hole_of: None });
    }

    pub fn add_world_obstacle_hull_empty(&mut self, ob: Obstacle, kind: u32, net: u32, l0: usize, l1: usize, hull_empty: bool) {
        self.obstacles.push(WorldObstacle { ob, kind, net, l0, l1, hull_empty, hole_of: None });
    }

    pub fn add_world_obstacle_full(&mut self, wo: WorldObstacle) {
        self.obstacles.push(wo);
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
                Obstacle::Poly { pts, .. } => {
                    let (x0, y0, x1, y1) = super::geom::poly_bbox(&pts[..]);
                    let r = clr + head.width / 2;
                    (x0 - r, y0 - r, x1 + r, y1 + r)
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
            if opts.different_nets_only && wo.net == head_net && head_net != 0 {
                continue;
            }
            let ob = wo.ob;
            if !in_bbox(bbox(&ob)) {
                continue;
            }
            if obstacle_collide(head, ob, clr) {
                if std::env::var("PNS_DEBUG").is_ok() {
                    eprintln!("DBG qc-hit ob-net={} head_net={} ob={:?}", wo.net, head_net, match ob {
                        Obstacle::Seg(sg)=>(sg.a.x,sg.a.y,sg.b.x,sg.b.y),
                        Obstacle::Rect{c,hx,hy}=>(c.x,c.y,hx,hy),
                        Obstacle::Circle{c,r}=>(c.x,c.y,r,r),
                        Obstacle::Poly{pts,c}=>(c.x,c.y,pts[0].x,pts[0].y) });
                }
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
        use super::geom::{intersect_strict, path_length, point_inside_strict, point_on_edge_strict, seg_collinear, seg_contains, seg_intersect_point, Obstacle, Seg, V2};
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
            // pad tourné : hull vide côté oracle (SHAPE_POLY_SET) -> aucune intersection
            let hull_empty = j != usize::MAX && j < self.obstacles.len() && self.obstacles[j].hull_empty;
            let hull = if hull_empty {
                LineChain::new()
            } else {
                match ob {
                    Obstacle::Seg(s) => super::hull::segment_hull(s, clr, 0),
                    Obstacle::Poly { .. } => LineChain::new(),
                    Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), clr, 0),
                    Obstacle::Circle { c, r } => {
                        let cl2 = clr;
                        super::hull::octagonal_hull(V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), cl2,
                                                    super::hull::circle_hull_chamfer(r, cl2))
                    }
                }
            };
            // KiCad : un hull qui contient strictement le point de départ du path
            // ne produit aucune intersection valide -> ignoré (sinon walkaround stuck)
            if point_inside_strict(&hull, path.pts[0]) && !point_on_edge_strict(&hull, path.pts[0]) {
                continue;
            }
            // HullIntersection(hull, linePath) avec filtre de coins (comme pns_utils)
            let raw = intersect_strict(&hull, path, false);
            if std::env::var("PNS_DEBUG").is_ok() && self.obstacles[j].net == 3 {
                for ip in &raw {
                    eprintln!("DBG ip net3 p=({},{}) i_our={} i_their={} c_our={} c_their={}", ip.p.x, ip.p.y, ip.index_our, ip.index_their, ip.is_corner_our, ip.is_corner_their);
                }
                eprintln!("DBG hull net3={:?}", hull.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
            }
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
        if std::env::var("PNS_DEBUG").is_ok() {
            let mut all: Vec<(usize, i128)> = obstacles.iter().map(|&j| (j, i128::MAX)).collect();
            for &j in &obstacles {
                let ob = Some(self.obstacles[j].ob);
                let ob = match ob { Some(o) => o, None => continue };
                let hull = match ob {
                    Obstacle::Seg(sg) => super::hull::segment_hull(sg, clr, 0),
                    Obstacle::Poly { .. } => LineChain::new(),
                    Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), clr, 0),
                    Obstacle::Circle { c, r } => {
                    let cl2 = clr;
                    super::hull::octagonal_hull(V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), cl2,
                                                super::hull::circle_hull_chamfer(r, cl2))
                }
                };
                if point_inside_strict(&hull, path.pts[0]) && !point_on_edge_strict(&hull, path.pts[0]) {
                    for a in all.iter_mut() { if a.0 == j { a.1 = i128::MAX; } }
                    continue;
                }
                let raw = intersect_strict(&hull, path, false);
                let mut bd = i128::MAX;
                for ip in raw {
                    let dist = path_length(path, ip.p, ip.index_their) as i128;
                    if dist < bd { bd = dist; }
                }
                for a in all.iter_mut() { if a.0 == j { a.1 = bd; } }
            }
            all.sort_by_key(|a| a.1);
            for (j, d) in all.iter().take(3) {
                let ob = self.obstacles[*j].ob;
                eprintln!("DBG cand net={} kind={} l0={} l1={} d={} ob={:?}", self.obstacles[*j].net, self.obstacles[*j].kind, self.obstacles[*j].l0, self.obstacles[*j].l1, d, match ob {
                    Obstacle::Seg(sg)=>(sg.a.x,sg.a.y,sg.b.x,sg.b.y),
                    Obstacle::Rect{c,hx,hy}=>(c.x,c.y,hx,hy),
                    Obstacle::Circle{c,r}=>(c.x,c.y,r,r),
                    Obstacle::Poly{pts,c}=>(c.x,c.y,pts[0].x,pts[0].y) });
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
                    (Obstacle::Poly { .. }, _) | (_, Obstacle::Poly { .. }) => {
                        // distance au centre (approximation probe)
                        let cc = |o: &Obstacle| -> V2 {
                            match o {
                                Obstacle::Seg(s) => V2::new((s.a.x + s.b.x) / 2, (s.a.y + s.b.y) / 2),
                                Obstacle::Rect { c, .. } | Obstacle::Circle { c, .. } | Obstacle::Poly { c, .. } => *c,
                            }
                        };
                        cc(&cur).squared_distance(cc(ob)) < (margin as i128) * (margin as i128)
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
