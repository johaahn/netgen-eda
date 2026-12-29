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

    /// SHOVE::Run — tant que la head collisionne, on la fait longer l'obstacle
    /// le plus proche (walkaround), comme le shove de pns_shove.cpp.
    pub fn run(&mut self) -> ShoveStatus {
        if self.heads.is_empty() {
            return ShoveStatus::Ok;
        }
        let mut status = ShoveStatus::Ok;
        for h in 0..self.heads.len() {
            let mut cur = self.heads[h].orig_head.line.clone();
            for _ in 0..64 {
                if !self.collides(&cur) {
                    break;
                }
                let Some((near_idx, _d)) = self.world.nearest_obstacle(&cur, self.width, self.net, self.layer) else {
                    break;
                };
                let ob = self.world.obstacles[near_idx].ob;
                let hit = (0..cur.segment_count()).any(|i| {
                    let ps = Seg { a: cur.pts[i], b: cur.pts[i + 1], width: self.width };
                    super::geom::obstacle_collide(ps, ob, self.clearance)
                });
                if !hit {
                    break;
                }
                let h = match ob {
                    Obstacle::Seg(s) => super::hull::segment_hull(s, self.clearance, self.width),
                    Obstacle::Rect { c, hx, hy } => super::hull::octagonal_hull(
                        V2::new(c.x - hx, c.y - hy),
                        V2::new(2 * hx, 2 * hy),
                        self.clearance + (self.width + 1) / 2,
                        0,
                    ),
                    Obstacle::Circle { c, r } => super::hull::octagonal_hull(
                        V2::new(c.x - r, c.y - r),
                        V2::new(2 * r, 2 * r),
                        self.clearance + (self.width + 1) / 2,
                        0,
                    ),
                };
                match super::walkaround::walkaround(&cur, &h, true) {
                    Some(np) => cur = np,
                    None => {
                        status = ShoveStatus::Incomplete;
                        break;
                    }
                }
            }
            self.heads[h].orig_head.line = cur;
            self.heads_modified = true;
        }
        status
    }
}
