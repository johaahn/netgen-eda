// Port strict de pns_mouse_trail_tracer.h/cpp (PNS::MOUSE_TRAIL_TRACER).
// Entiers nm ; les aires sont en f64 comme SHAPE_LINE_CHAIN::Area().

use super::direction45::{angle, build_initial_trace, AngleType, CornerMode, Dir45};
use super::geom::{LineChain, Seg, V2};

/// aire signée x2 (shoelace) du polygone fermé — SHAPE_LINE_CHAIN::Area() * 2.
pub fn area2(chain: &LineChain) -> i128 {
    let n = chain.pts.len();
    if n < 3 {
        return 0;
    }
    let mut sum: i128 = 0;
    for i in 0..n {
        let a = chain.pts[i];
        let b = chain.pts[(i + 1) % n];
        sum += (a.x as i128) * (b.y as i128) - (b.x as i128) * (a.y as i128);
    }
    sum
}

/// SHAPE_LINE_CHAIN::Area() (f64, aire signée).
pub fn area(chain: &LineChain) -> f64 {
    area2(chain) as f64 / 2.0
}

/// SEG::SquaredDistance(seg) — distance min au carré entre deux segments (ecoord i128).
pub fn seg_seg_dist_sq(a: Seg, b: Seg) -> i128 {
    use super::geom::{point_seg_dist_sq, seg_seg_intersect_exact};
    if seg_seg_intersect_exact(a, b).is_some() {
        return 0;
    }
    point_seg_dist_sq(a.a, b)
        .min(point_seg_dist_sq(a.b, b))
        .min(point_seg_dist_sq(b.a, a))
        .min(point_seg_dist_sq(b.b, a))
}

/// SEG::Length() en f64 (sqrt euclidienne, comme kimath).
pub fn seg_length_f64(s: Seg) -> f64 {
    let dx = (s.b.x - s.a.x) as i128;
    let dy = (s.b.y - s.a.y) as i128;
    ((dx * dx + dy * dy) as f64).sqrt()
}

#[derive(Clone, Debug)]
pub struct MouseTrailTracer {
    pub m_tolerance: i64,
    pub m_disable_mouse: bool,
    pub m_forced: bool,
    pub m_manually_forced: bool,
    pub m_direction: Dir45,
    pub m_last_seg_direction: Dir45,
    pub m_trail: LineChain,
}

impl Default for MouseTrailTracer {
    fn default() -> Self {
        Self::new()
    }
}

impl MouseTrailTracer {
    pub fn new() -> Self {
        let mut t = MouseTrailTracer {
            m_tolerance: 0,
            m_disable_mouse: false,
            m_forced: false,
            m_manually_forced: false,
            m_direction: Dir45::Undefined,
            m_last_seg_direction: Dir45::Undefined,
            m_trail: LineChain::new(),
        };
        t.clear();
        t
    }

    pub fn clear(&mut self) {
        self.m_forced = false;
        self.m_manually_forced = false;
        self.m_trail.pts.clear();
    }

    pub fn set_tolerance(&mut self, t: i64) {
        self.m_tolerance = t;
    }

    pub fn set_default_directions(&mut self, a_dir: Dir45, a_last_seg: Dir45) {
        self.m_direction = a_dir;
        self.m_last_seg_direction = a_last_seg;
    }

    pub fn set_mouse_disabled(&mut self, d: bool) {
        self.m_disable_mouse = d;
    }

    pub fn is_manually_forced(&self) -> bool {
        self.m_manually_forced
    }

    pub fn add_trail_point(&mut self, a_p: V2) {
        if self.m_trail.segment_count() == 0 {
            self.m_trail.append(a_p);
        } else {
            let s_new = Seg { a: self.m_trail.last(), b: a_p, width: 0 };
            if self.m_trail.segment_count() > 2 {
                let limit = (self.m_tolerance as i128) * (self.m_tolerance as i128);
                for i in 0..self.m_trail.segment_count() - 2 {
                    let s_trail = self.m_trail.segment(i);
                    if seg_seg_dist_sq(s_trail, s_new) <= limit {
                        let sliced = self.m_trail.slice(0, i as i64);
                        self.m_trail = sliced;
                        break;
                    }
                }
            }
            self.m_trail.append(a_p);
        }
        self.m_trail.simplify2();
    }

    pub fn get_posture(&mut self, a_p: V2) -> Dir45 {
        let area_ratio_threshold = 1.3f64;
        let area_ratio_epsilon = 0.25f64;
        let min_area_cutoff_distance_factor = 6.0f64;
        let lock_distance_factor = 30i64;
        let unlock_distance_factor = 10i64;

        if self.m_trail.point_count() < 2 || self.m_manually_forced {
            if !self.m_manually_forced && self.m_last_seg_direction != Dir45::Undefined {
                self.m_direction = if self.m_disable_mouse {
                    right(self.m_last_seg_direction)
                } else {
                    self.m_last_seg_direction
                };
            }
            return self.m_direction;
        }

        let p0 = self.m_trail.pts[0];
        let ref_length = seg_length_f64(Seg { a: p0, b: a_p, width: 0 });
        let mut straight = build_initial_trace(p0, a_p, false, CornerMode::Mitered45);
        straight.closed = true;
        let rev = self.m_trail.reverse();
        straight.append_chain(&rev);
        straight.simplify2();
        let area_s = area(&straight);

        let mut diag = build_initial_trace(p0, a_p, true, CornerMode::Mitered45);
        diag.append_chain(&self.m_trail.reverse());
        diag.closed = true;
        diag.simplify2();
        let area_diag = area(&diag);
        let ratio = area_s / (area_diag + 1.0);

        if self.m_forced && ref_length < (unlock_distance_factor * self.m_tolerance) as f64 {
            self.m_forced = false;
            let start = p0;
            self.m_trail.pts.clear();
            self.m_trail.append(start);
        }

        let mut area_ok = false;
        if !self.m_forced && ref_length > min_area_cutoff_distance_factor * self.m_tolerance as f64 {
            let area_cutoff = self.m_tolerance as f64 * ref_length;
            let mut trail = self.m_trail.clone();
            trail.closed = true;
            if area(&trail) > area_cutoff {
                area_ok = true;
            }
        }

        let straight_direction = super::direction45::dir_of_seg(straight.segment(0));
        let diag_direction = super::direction45::dir_of_seg(diag.segment(0));
        let mut new_direction = self.m_direction;

        if !self.m_forced && area_ok && ratio > area_ratio_threshold + area_ratio_epsilon {
            new_direction = diag_direction;
        } else if !self.m_forced && area_ok && ratio < (1.0 / area_ratio_threshold) - area_ratio_epsilon {
            new_direction = straight_direction;
        } else {
            new_direction = if is_diagonal(self.m_direction) { diag_direction } else { straight_direction };
        }

        if !self.m_disable_mouse && new_direction != self.m_direction {
            self.m_direction = new_direction;
        }

        if !self.m_manually_forced && !self.m_disable_mouse && self.m_last_seg_direction != Dir45::Undefined {
            if straight_direction == self.m_last_seg_direction {
                self.m_direction = straight_direction;
            } else if diag_direction == self.m_last_seg_direction {
                self.m_direction = diag_direction;
            } else {
                match angle(self.m_direction, self.m_last_seg_direction) {
                    AngleType::AngHalfFull => {
                        self.m_direction = if is_diagonal(self.m_direction) { straight_direction } else { diag_direction };
                    }
                    AngleType::AngAcute => {
                        let candidate = if is_diagonal(self.m_direction) { straight_direction } else { diag_direction };
                        if angle(candidate, self.m_last_seg_direction) == AngleType::AngRight {
                            self.m_direction = candidate;
                        }
                    }
                    AngleType::AngRight => {
                        let candidate = if is_diagonal(self.m_direction) { straight_direction } else { diag_direction };
                        if angle(candidate, self.m_last_seg_direction) == AngleType::AngObtuse {
                            self.m_direction = candidate;
                        }
                    }
                    _ => {}
                }
            }
        }

        if !self.m_forced && ref_length > (lock_distance_factor * self.m_tolerance) as f64 {
            self.m_forced = true;
        }

        self.m_direction
    }

    pub fn flip_posture(&mut self) {
        self.m_direction = right(self.m_direction);
        self.m_forced = true;
        self.m_manually_forced = true;
    }

    pub fn get_trail_lead_vector(&self) -> V2 {
        if self.m_trail.point_count() < 2 {
            V2::new(0, 0)
        } else {
            V2::new(self.m_trail.last().x - self.m_trail.pts[0].x, self.m_trail.last().y - self.m_trail.pts[0].y)
        }
    }
}

/// DIRECTION_45::Right()
pub fn right(d: Dir45) -> Dir45 {
    match d {
        Dir45::N => Dir45::NE, Dir45::NE => Dir45::E, Dir45::E => Dir45::SE, Dir45::SE => Dir45::S,
        Dir45::S => Dir45::SW, Dir45::SW => Dir45::W, Dir45::W => Dir45::NW, Dir45::NW => Dir45::N,
        Dir45::Undefined => Dir45::Undefined,
    }
}

/// DIRECTION_45::IsDiagonal()
pub fn is_diagonal(d: Dir45) -> bool {
    matches!(d, Dir45::NE | Dir45::SE | Dir45::SW | Dir45::NW)
}

#[cfg(test)]
mod mtt_tests {
    use super::*;

    #[test]
    fn trail_point_and_posture_straight() {
        let mut t = MouseTrailTracer::new();
        t.set_tolerance(200_000);
        t.set_default_directions(Dir45::Undefined, Dir45::Undefined);
        t.add_trail_point(V2::new(0, 0));
        t.add_trail_point(V2::new(1_000_000, 0));
        t.add_trail_point(V2::new(2_000_000, 0));
        let d = t.get_posture(V2::new(5_000_000, 0));
        assert_eq!(d, Dir45::E);
    }

    #[test]
    fn no_trail_returns_last_seg_or_undefined() {
        let mut t = MouseTrailTracer::new();
        t.set_tolerance(200_000);
        t.set_default_directions(Dir45::N, Dir45::E);
        assert_eq!(t.get_posture(V2::new(1_000_000, 1_000_000)), Dir45::E);
    }

    #[test]
    fn area_shoelace() {
        let c = LineChain::from_pts(vec![V2::new(0, 0), V2::new(10, 0), V2::new(10, 10), V2::new(0, 10)]);
        assert_eq!(area2(&c), 200);
        assert_eq!(area(&c), 100.0);
    }
}
