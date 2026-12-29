// Miroir de pns_item.h : ITEM et ses kinds, en entiers nm.

use super::geom::V2;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    SOLID_T = 1,
    SEGMENT_T = 2,
    VIA_T = 4,
    LINE_T = 8,
    JOINT_T = 16,
}

pub type NetHandle = i32;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct LayerRange {
    pub start: i32,
    pub end: i32,
}

impl LayerRange {
    pub fn new(start: i32, end: i32) -> Self {
        Self { start, end }
    }
    pub fn overlaps(&self, other: &LayerRange) -> bool {
        self.start <= other.end && other.start <= self.end
    }
}

pub struct Item {
    pub kind: Kind,
    pub net: NetHandle,
    pub layers: LayerRange,
    pub pos: V2,
    pub width: i64,
}
