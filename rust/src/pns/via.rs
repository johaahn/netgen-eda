// Port strict de pns_via.h/cpp (PNS::VIA) — sous-ensemble utile au moteur.
use super::geom::V2;
use super::hull;
use super::geom::LineChain;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StackMode {
    BlindBuried = 0,
    Through = 1,
}

#[derive(Clone, Copy, Debug)]
pub struct Via {
    pub pos: V2,
    pub layers: (usize, usize), // start, end
    pub diameter: i64,
    pub drill: i64,
    pub net: u32,
    pub stack_mode: StackMode,
}

impl Via {
    pub fn new(pos: V2, l0: usize, l1: usize, diam: i64, drill: i64, net: u32) -> Self {
        Self { pos, layers: (l0, l1), diameter: diam, drill, net, stack_mode: StackMode::Through }
    }

    /// VIA::Diameter(layer) — diamètre effectif (through = constant).
    pub fn diameter_eff(&self, _layer: i32) -> i64 {
        self.diameter
    }

    /// VIA::ConnectsLayer
    pub fn connects_layer(&self, layer: i32) -> bool {
        let l = layer as usize;
        self.layers.0 <= l && l <= self.layers.1
    }

    /// VIA::Hull — cercle de diamètre, hull octogonal (comme SHAPE_CIRCLE).
    pub fn hull(&self, clearance: i64, walkaround_thickness: i64) -> LineChain {
        hull::octagonal_hull(
            V2::new(self.pos.x - self.diameter / 2, self.pos.y - self.diameter / 2),
            V2::new(self.diameter, self.diameter),
            clearance + (walkaround_thickness + 1) / 2,
            0,
        )
    }
}

#[cfg(test)]
mod via_tests {
    use super::*;

    #[test]
    fn via_basics() {
        let v = Via::new(V2::new(1_000_000, 2_000_000), 0, 3, 600_000, 300_000, 7);
        assert!(v.connects_layer(2));
        assert!(!v.connects_layer(4));
        assert_eq!(v.diameter_eff(0), 600_000);
        let h = v.hull(200_000, 200_000);
        assert!(h.point_count() >= 4);
    }
}
