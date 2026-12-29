// Miroir de DIRECTION_45 (src/geometry/direction_45.cpp) — BuildInitialTrace,
// mode MITERED_45 (par défaut PNS). Entiers nm.

use super::geom::{LineChain, V2};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CornerMode {
    Mitered45,
    Rounded45,
    Mitered90,
    Rounded90,
}

fn sign(v: i64) -> i64 {
    if v > 0 { 1 } else if v < 0 { -1 } else { 0 }
}

/// DIRECTION_45::BuildInitialTrace — mitered 45°.
pub fn build_initial_trace(p0: V2, p1: V2, start_diagonal: bool, mode: CornerMode) -> LineChain {
    let w = (p1.x - p0.x).abs();
    let h = (p1.y - p0.y).abs();
    let sw = sign(p1.x - p0.x);
    let sh = sign(p1.y - p0.y);

    let is90 = matches!(mode, CornerMode::Mitered90 | CornerMode::Rounded90);

    if w == 0 || h == 0 || (!is90 && h == w) {
        return LineChain::from_pts(vec![p0, p1]);
    }

    let (mp0, mp1) = if is90 {
        if start_diagonal == (h >= w) {
            (V2::new(w * sw, 0), V2::new(w * sw, 0))
        } else {
            (V2::new(0, sh * h), V2::new(0, sh * h))
        }
    } else if w > h {
        (V2::new((w - h) * sw, 0), V2::new(h * sw, h * sh))
    } else {
        (V2::new(0, sh * (h - w)), V2::new(sw * w, sh * w))
    };

    match mode {
        CornerMode::Mitered45 | CornerMode::Rounded45 => {
            let mid = if start_diagonal { V2::new(p0.x + mp1.x, p0.y + mp1.y) } else { V2::new(p0.x + mp0.x, p0.y + mp0.y) };
            LineChain::from_pts(vec![p0, mid, p1])
        }
        _ => LineChain::from_pts(vec![p0, V2::new(p0.x + mp0.x, p0.y + mp0.y), p1]),
    }
}

#[cfg(test)]
mod d45_tests {
    use super::*;

    #[test]
    fn diagonal_shortcut() {
        let p = build_initial_trace(V2::new(0, 0), V2::new(5, 5), false, CornerMode::Mitered45);
        assert_eq!(p.pts, vec![V2::new(0, 0), V2::new(5, 5)]);
    }

    #[test]
    fn wide_start_straight() {
        // w=30, h=8.4 -> mp0=(21.6,0) E ; start straight
        let p = build_initial_trace(V2::new(0, 0), V2::new(30_000_000, 8_400_000), false, CornerMode::Mitered45);
        assert_eq!(p.pts, vec![V2::new(0, 0), V2::new(21_600_000, 0), V2::new(30_000_000, 8_400_000)]);
    }

    #[test]
    fn wide_start_diagonal() {
        let p = build_initial_trace(V2::new(0, 0), V2::new(30_000_000, 8_400_000), true, CornerMode::Mitered45);
        assert_eq!(p.pts, vec![V2::new(0, 0), V2::new(8_400_000, 8_400_000), V2::new(30_000_000, 8_400_000)]);
    }
}

// ===========================================================================
// Traduction stricte 1:1 de include/geometry/direction45.h (DIRECTION_45) :
// enum Directions, construct_ (atan2, axe Y inversé), Angle, IsObtuse.
// ===========================================================================

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Dir45 {
    N = 0, NE = 1, E = 2, SE = 3, S = 4, SW = 5, W = 6, NW = 7, Undefined = -1,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum AngleType {
    AngObtuse, AngRight, AngAcute, AngHalfFull, AngStraight, AngUndefined,
}

/// DIRECTION_45::construct_ — traduction 1:1 (aVec.y inversé comme le vendor).
pub fn construct_(vx: i64, vy: i64) -> Dir45 {
    if vx == 0 && vy == 0 {
        return Dir45::Undefined;
    }
    let mut mag = 360.0 - (180.0 / std::f64::consts::PI * (vy as f64).atan2(vx as f64)) + 90.0;
    if mag >= 360.0 {
        mag -= 360.0;
    }
    if mag < 0.0 {
        mag += 360.0;
    }
    let mut dir = ((mag + 22.5) / 45.0) as i32;
    if dir >= 8 {
        dir -= 8;
    }
    if dir < 0 {
        dir += 8;
    }
    match dir {
        0 => Dir45::N, 1 => Dir45::NE, 2 => Dir45::E, 3 => Dir45::SE,
        4 => Dir45::S, 5 => Dir45::SW, 6 => Dir45::W, _ => Dir45::NW,
    }
}

/// DIRECTION_45(seg) : vec = B - A, y inversé.
pub fn dir_of_seg(s: super::geom::Seg) -> Dir45 {
    construct_(s.b.x - s.a.x, -(s.b.y - s.a.y))
}

/// DIRECTION_45::Angle — traduction 1:1.
pub fn angle(d1: Dir45, d2: Dir45) -> AngleType {
    if d1 == Dir45::Undefined || d2 == Dir45::Undefined {
        return AngleType::AngUndefined;
    }
    let d = (d1 as i32 - d2 as i32).abs();
    match d {
        1 | 7 => AngleType::AngObtuse,
        2 | 6 => AngleType::AngRight,
        3 | 5 => AngleType::AngAcute,
        4 => AngleType::AngHalfFull,
        _ => AngleType::AngStraight,
    }
}

pub fn is_obtuse(d1: Dir45, d2: Dir45) -> bool {
    angle(d1, d2) == AngleType::AngObtuse
}

/// angle entre deux segments via DIRECTION_45 (remplace l'approximation).
pub fn angle_seg(a: super::geom::Seg, b: super::geom::Seg) -> AngleType {
    angle(dir_of_seg(a), dir_of_seg(b))
}

/// alias public de IsDiagonal pour line_placer.
pub fn is_diagonal_pub(d: Dir45) -> bool {
    matches!(d, Dir45::NE | Dir45::SE | Dir45::SW | Dir45::NW)
}

/// DIRECTION_45::BuildInitialTrace (méthode membre) — délègue avec start_diagonal selon la direction.
pub fn build_initial_trace_for(dir: Dir45, p0: V2, p1: V2, mode: CornerMode) -> LineChain {
    build_initial_trace(p0, p1, is_diagonal_pub(dir), mode)
}
