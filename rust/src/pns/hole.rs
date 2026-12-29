// Port strict de pns_hole.h/cpp (PNS::HOLE) — sous-ensemble.
use super::geom::V2;

#[derive(Clone, Copy, Debug)]
pub struct Hole {
    pub center: V2,
    pub radius: i64,
    pub drill: i64,
    pub net: u32,
    pub layers: (usize, usize),
}

impl Hole {
    pub fn radius(&self) -> i64 {
        self.radius
    }
    pub fn set_center(&mut self, c: V2) {
        self.center = c;
    }
    pub fn set_radius(&mut self, r: i64) {
        self.radius = r;
    }
    pub fn move_by(&mut self, d: V2) {
        self.center = V2::new(self.center.x + d.x, self.center.y + d.y);
    }
}
