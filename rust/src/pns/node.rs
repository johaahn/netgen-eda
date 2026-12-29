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

/// PNS::NODE — monde des obstacles + items routés.
pub struct Node {
    pub items: Vec<Item>,
    pub obstacles: Vec<(Obstacle, usize)>, // (forme, layer) — obstacles purs (pads/vias/murs)
    pub clearance: i64,
    pub visitor_clearance: i64,
}

impl Node {
    pub fn new(clearance: i64) -> Self {
        Self {
            items: Vec::new(),
            obstacles: Vec::new(),
            clearance,
            visitor_clearance: clearance,
        }
    }

    pub fn add_item(&mut self, it: Item) -> usize {
        self.items.push(it);
        self.items.len() - 1
    }

    pub fn add_obstacle(&mut self, ob: Obstacle, layer: usize) {
        self.obstacles.push((ob, layer));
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
            }
        };
        let in_bbox = |bb: (i64, i64, i64, i64)| -> bool {
            let (x0, y0, x1, y1) = bb;
            let (hx0, hy0, hx1, hy1) = (head.a.x.min(head.b.x), head.a.y.min(head.b.y), head.a.x.max(head.b.x), head.a.y.max(head.b.y));
            x1 >= hx0 && x0 <= hx1 && y1 >= hy0 && y0 <= hy1
        };
        // obstacles purs
        for (ob, layer) in &self.obstacles {
            if opts.layer >= 0 && *layer as i32 != opts.layer {
                continue;
            }
            if !in_bbox(bbox(ob)) {
                continue;
            }
            if obstacle_collide(head, *ob, clr) {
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
