// Miroir de pns_line.h : LINE = chaîne de points entiers nm + largeur + couche + via.

use super::geom::V2;
use super::item::LayerRange;

#[derive(Clone, Debug, Default)]
pub struct Via {
    pub pos: V2,
    pub layers: LayerRange,
    pub diameter: i64,
    pub drill: i64,
}

#[derive(Clone, Debug, Default)]
pub struct Line {
    pub points: Vec<V2>,
    pub width: i64,
    pub layer: i32,
    pub net: i32,
    pub via: Option<Via>,
}

impl Line {
    pub fn clear(&mut self) {
        self.points.clear();
        self.via = None;
    }
    pub fn point_count(&self) -> usize {
        self.points.len()
    }
    pub fn ends_with_via(&self) -> bool {
        self.via.is_some()
    }
}
