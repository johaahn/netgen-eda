// Port fidèle de pns_line.h/cpp (PNS::LINE) — ligne de routage (chemin + largeur + via).
// Entiers nm. La plupart des méthodes géométriques délèguent à geom::LineChain ;
// Walkaround délègue à walkaround.rs (port fidèle de LINE::Walkaround).

use super::geom::{LineChain, Seg, V2};
use super::walkaround::walkaround;

/// PNS::LINE — une ligne (chaîne de points) avec largeur et via terminale.
#[derive(Clone)]
pub struct Line {
    pub line: LineChain,
    pub width: i64,
    pub via: Option<V2>, // position du via terminal (None = pas de via)
    pub layer: i32,
    pub net: u32,
    pub marker: u32,
    pub rank: i32,
}

impl Line {
    pub fn new(line: LineChain, width: i64, layer: i32, net: u32) -> Self {
        Self {
            line,
            width,
            via: None,
            layer,
            net,
            marker: 0,
            rank: -1,
        }
    }

    pub fn segment_count(&self) -> usize {
        self.line.segment_count()
    }
    pub fn point_count(&self) -> usize {
        self.line.point_count()
    }
    pub fn cpoint(&self, i: usize) -> V2 {
        self.line.point(i)
    }
    pub fn clast_point(&self) -> V2 {
        self.line.last()
    }
    pub fn csegment(&self, i: usize) -> Seg {
        self.line.segment(i)
    }

    pub fn reverse(&mut self) {
        self.line = self.line.reverse();
    }

    pub fn ends_with_via(&self) -> bool {
        self.via.is_some()
    }

    /// LINE::Walkaround( obstacle, path, cw ) — délègue au port fidèle.
    pub fn walkaround(&self, obstacle: &LineChain, path: &LineChain, cw: bool) -> Option<LineChain> {
        walkaround(path, obstacle, cw)
    }

    /// Longueur totale (entiers nm).
    pub fn length(&self) -> i64 {
        self.line.length()
    }

    /// Nombre de coins à ~aAngles (simplifié : compte les changements de direction).
    pub fn count_corners(&self, _angles: i32) -> i32 {
        let mut n = 0;
        for i in 1..self.line.point_count().saturating_sub(1) {
            let a = self.line.segment(i - 1);
            let b = self.line.segment(i);
            let d1 = (a.b.x - a.a.x, a.b.y - a.a.y);
            let d2 = (b.b.x - b.a.x, b.b.y - b.a.y);
            if d1 != d2 {
                n += 1;
            }
        }
        n
    }
}
