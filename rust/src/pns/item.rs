// Port fidèle de pns_item.h / pns_item.cpp (PNS::ITEM et dérivés) — entiers nm.
// Structure identique au code KiCad vendored (vendor/kicad-pns/router/pns_item.h).

use super::geom::{LineChain, Seg, V2};
use super::hull;
use std::collections::BTreeSet;

pub type NetHandle = u32;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum PnsKind {
    Invalid = 0,
    Solid = 1,
    Line = 2,
    Joint = 4,
    Segment = 8,
    Arc = 16,
    Via = 32,
    DiffPair = 64,
    Hole = 128,
}

impl PnsKind {
    pub fn mask(self) -> u32 {
        self as u32
    }
}

pub const MK_HEAD: u32 = 1 << 0;
pub const MK_VIOLATION: u32 = 1 << 3;
pub const MK_LOCKED: u32 = 1 << 4;
pub const MK_DP_COUPLED: u32 = 1 << 5;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub struct LayerRange {
    pub start: i32,
    pub end: i32,
}

impl LayerRange {
    pub fn new(start: i32, end: i32) -> Self {
        Self { start, end }
    }
    pub fn overlaps(&self, o: &LayerRange) -> bool {
        self.start <= o.end && o.start <= self.end
    }
}

/// PNS::ITEM — base de tous les objets du routeur.
#[derive(Clone)]
pub struct Item {
    pub kind: u32,
    pub layers: LayerRange,
    pub net: NetHandle,
    pub movable: bool,
    pub marker: u32,
    pub rank: i32,
    pub routable: bool,
    pub is_virtual: bool,
    pub is_free_pad: bool,
    // shape data (union discriminée par kind)
    pub seg: Option<Seg>,
    pub via_pos: Option<V2>,
    pub via_diameter: i64,
    pub joint_pos: Option<V2>,
}

impl Item {
    pub fn new(kind: u32) -> Self {
        Self {
            kind,
            layers: LayerRange::new(-1, -1),
            net: 0,
            movable: true,
            marker: 0,
            rank: -1,
            routable: true,
            is_virtual: false,
            is_free_pad: false,
            seg: None,
            via_pos: None,
            via_diameter: 0,
            joint_pos: None,
        }
    }

    pub fn of_kind(&self, mask: u32) -> bool {
        self.kind & mask != 0
    }

    pub fn set_layers(&mut self, l: LayerRange) {
        self.layers = l;
    }
    pub fn set_layer(&mut self, l: i32) {
        self.layers = LayerRange::new(l, l);
    }
    pub fn layers_overlap(&self, o: &Item) -> bool {
        self.layers.overlaps(&o.layers)
    }
    pub fn mark(&mut self, m: u32) {
        self.marker = m;
    }
    pub fn unmark(&mut self, m: u32) {
        self.marker &= !m;
    }
    pub fn is_locked(&self) -> bool {
        self.marker & MK_LOCKED != 0
    }
    pub fn set_rank(&mut self, r: i32) {
        self.rank = r;
    }

    /// Hull de l'obstacle (comme ITEM::Hull / BuildHullForPrimitiveShape).
    pub fn hull(&self, clearance: i64, walkaround_thickness: i64, _layer: i32) -> LineChain {
        let cl = clearance + (walkaround_thickness + 1) / 2;
        match self.kind {
            k if k == PnsKind::Segment.mask() || k == PnsKind::Line.mask() => {
                if let Some(s) = self.seg {
                    return hull::segment_hull(s, clearance, walkaround_thickness);
                }
                LineChain::closed(Vec::new())
            }
            k if k == PnsKind::Via.mask() || k == PnsKind::Solid.mask() => {
                if let Some(p) = self.via_pos {
                    let r = if k == PnsKind::Via.mask() { self.via_diameter / 2 } else { self.via_diameter / 2 };
                    return hull::octagonal_hull(V2::new(p.x - r, p.y - r), V2::new(2 * r, 2 * r), cl, 0);
                }
                LineChain::closed(Vec::new())
            }
            _ => LineChain::closed(Vec::new()),
        }
    }
}

/// PNS::SEGMENT — item segment de piste.
pub fn segment_item(seg: Seg, layer: i32, net: NetHandle) -> Item {
    let mut it = Item::new(PnsKind::Segment.mask());
    it.seg = Some(seg);
    it.set_layer(layer);
    it.net = net;
    it
}

/// PNS::VIA — item via (position + diamètre + span de couches).
pub fn via_item(pos: V2, diameter: i64, layers: LayerRange, net: NetHandle) -> Item {
    let mut it = Item::new(PnsKind::Via.mask());
    it.via_pos = Some(pos);
    it.via_diameter = diameter;
    it.layers = layers;
    it.net = net;
    it
}

/// PNS::JOINT — jonction entre items.
pub fn joint_item(pos: V2, layers: LayerRange) -> Item {
    let mut it = Item::new(PnsKind::Joint.mask());
    it.joint_pos = Some(pos);
    it.layers = layers;
    it
}

/// PNS::ITEM_SET — ensemble d'items avec filtrage par kind/layers/net.
#[derive(Clone, Default)]
pub struct ItemSet {
    pub items: Vec<Item>,
}

impl ItemSet {
    pub fn new() -> Self {
        Self { items: Vec::new() }
    }
    pub fn add(&mut self, it: Item) {
        self.items.push(it);
    }
    pub fn filter_kind(&self, mask: u32) -> Vec<&Item> {
        self.items.iter().filter(|i| i.kind & mask != 0).collect()
    }
    pub fn filter_net(&self, net: NetHandle) -> Vec<&Item> {
        self.items.iter().filter(|i| i.net == net).collect()
    }
    pub fn filter_layers(&self, l: &LayerRange) -> Vec<&Item> {
        self.items.iter().filter(|i| i.layers.overlaps(l)).collect()
    }
    pub fn nets(&self) -> BTreeSet<NetHandle> {
        self.items.iter().map(|i| i.net).collect()
    }
}
