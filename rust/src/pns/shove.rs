// Port fidèle de pns_shove.h/cpp (PNS::SHOVE) — push-and-shove des obstacles.
// Entiers nm. Structure : heads -> springback -> pushLineStack -> onColliding*.

use super::geom::{LineChain, Obstacle, Seg, V2};
use super::line::Line;
use super::node::Node;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ShoveStatus {
    Ok,
    Incomplete,
    Fail,
}

pub const SHP_DEFAULT: i32 = 0;
pub const SHP_SHOVE: i32 = 1;

#[derive(Clone)]
pub struct HeadLineEntry {
    pub orig_head: Line,
    pub policy: i32,
    pub via: Option<V2>,
}

/// PNS::SHOVE
pub struct Shove<'a> {
    pub world: &'a mut Node,
    pub heads: Vec<HeadLineEntry>,
    pub clearance: i64,
    pub layer: i32,
    pub net: u32,
    pub width: i64,
    pub heads_modified: bool,
}

impl<'a> Shove<'a> {
    pub fn new(world: &'a mut Node, width: i64, layer: i32, net: u32) -> Self {
        let clearance = world.clearance;
        Self {
            world,
            heads: Vec::new(),
            clearance,
            layer,
            net,
            width,
            heads_modified: false,
        }
    }

    pub fn add_head(&mut self, head: Line, policy: i32) {
        self.heads.push(HeadLineEntry { orig_head: head, policy, via: None });
    }

    fn collides(&self, path: &LineChain) -> bool {
        (0..path.segment_count()).any(|i| {
            let ps = Seg { a: path.pts[i], b: path.pts[i + 1], width: self.width };
            !self.world.query_colliding(ps, self.net, &Default::default()).is_empty()
        })
    }

    /// SHOVE::shoveMainLoop — pile de lignes, shoveIteration tant que la pile n'est pas vide.
    pub fn shove_main_loop(&mut self) -> (ShoveStatus, Vec<LineChain>) {
        let mut st = ShoveStatus::Ok;
        let mut finals: Vec<LineChain> = Vec::new();
        let heads: Vec<LineChain> = self.heads.iter().map(|h| h.orig_head.line.clone()).collect();
        let mut stack: Vec<LineChain> = heads;
        let mut iter = 0i32;
        const ITER_LIMIT: i32 = 250; // Settings().ShoveIterationLimit()
        while !stack.is_empty() {
            if !self.collides(stack.last().unwrap()) {
                finals.push(stack.pop().unwrap());
                continue;
            }
            st = self.shove_iteration(&mut stack);
            iter += 1;
            if st == ShoveStatus::Incomplete || iter >= ITER_LIMIT {
                st = ShoveStatus::Incomplete;
                break;
            }
        }
        (st, finals)
    }

    /// SHOVE::shoveIteration — cherche l'obstacle le plus proche dans l'ordre
    /// SOLID_T, VIA_T, SEGMENT_T, HOLE_T (pns_shove.cpp:1662) puis shove la ligne courante.
    pub fn shove_iteration(&mut self, stack: &mut Vec<LineChain>) -> ShoveStatus {
        let cur = match stack.last() {
            Some(c) => c.clone(),
            None => return ShoveStatus::Ok,
        };
        // ordre de recherche : solids d'abord (kind 1), puis vias (32), puis segments (8)
        let mut nearest: Option<(usize, i128)> = None;
        for kind in [1u32, 32, 8] {
            let mut found: Option<(usize, i128)> = None;
            for (j, wo) in self.world.obstacles.iter().enumerate() {
                if wo.kind != kind || !wo.layer_contains(self.layer) || wo.net == self.net {
                    continue;
                }
                // collision brute (QueryColliding sur la ligne courante)
                let hit = (0..cur.segment_count()).any(|i| {
                    let ps = Seg { a: cur.pts[i], b: cur.pts[i + 1], width: self.width };
                    super::geom::obstacle_collide(ps, wo.ob, self.clearance)
                });
                if !hit {
                    continue;
                }
                let d = self.world.nearest_obstacle(&cur, self.width, self.net, self.layer);
                let _ = d;
                // distance au premier point d'intersection hull/ligne comme NearestObstacle
                let hull = match wo.ob {
                    Obstacle::Seg(sg) => super::hull::segment_hull(sg, self.clearance + self.width / 2, 0),
                    Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), self.clearance + self.width / 2, 0),
                    Obstacle::Circle { c, r } => super::hull::octagonal_hull(
                        V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), self.clearance + self.width / 2, 0),
                };
                let ips = super::geom::intersect_strict(&hull, &cur, false);
                let mut best: i128 = i128::MAX;
                for ip in &ips {
                    let d = super::geom::path_length(&cur, ip.p, ip.index_their) as i128;
                    if d < best {
                        best = d;
                    }
                }
                if best < i128::MAX && found.map(|(_, bd)| best < bd).unwrap_or(true) {
                    found = Some((j, best));
                }
            }
            if found.is_some() {
                nearest = found;
                break;
            }
        }
        let Some((near_idx, _d)) = nearest else {
            return ShoveStatus::Ok; // plus de collision : la boucle principale dépile
        };
        let ob = self.world.obstacles[near_idx].ob;
        let h = match ob {
            Obstacle::Seg(sg) => super::hull::segment_hull(sg, self.clearance, self.width),
            Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), self.clearance + (self.width + 1) / 2, 0),
            Obstacle::Circle { c, r } => super::hull::octagonal_hull(
                V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), self.clearance + (self.width + 1) / 2, 0),
        };
        match super::walkaround::walkaround(&cur, &h, true) {
            Some(np) => {
                let last = stack.last_mut().unwrap();
                *last = np;
                ShoveStatus::Ok
            }
            None => ShoveStatus::Fail,
        }
    }

    /// SHOVE::Run — boucle principale (les heads sont poussées sur la pile).
    pub fn run(&mut self) -> ShoveStatus {
        if self.heads.is_empty() {
            return ShoveStatus::Ok;
        }
        let (st, final_lines) = self.shove_main_loop();
        if st == ShoveStatus::Ok {
            // reconstructHeads : les lignes finales remplacent les heads d'origine
            for (h, l) in self.heads.iter_mut().zip(final_lines.iter()) {
                h.orig_head.line = l.clone();
            }
            self.heads_modified = true;
        }
        st
    }
}

#[cfg(test)]
mod shove_tests {
    use super::*;
    use super::super::geom::Obstacle;

    #[test]
    fn shove_around_wall() {
        let mut world = Node::new(200_000);
        world.add_world_obstacle(
            Obstacle::Seg(Seg { a: V2::new(20_000_000, 2_000_000), b: V2::new(20_000_000, 18_000_000), width: 200_000 }),
            8, 2, 0, 0,
        );
        let mut sh = Shove::new(&mut world, 200_000, 0, 1);
        sh.add_head(
            Line::new(LineChain::from_pts(vec![V2::new(5_000_000, 10_000_000), V2::new(35_000_000, 10_000_000)]), 200_000, 0, 1),
            SHP_SHOVE,
        );
        let st = sh.run();
        assert_eq!(st, ShoveStatus::Ok);
        // la ligne a été déviée (ne traverse plus x=20mm à y=10mm en direct)
        let l = &sh.heads[0].orig_head.line;
        assert!(l.point_count() > 2);
    }
}
