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
