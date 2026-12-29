// Selftest unitaire RUST : imprime les mêmes lignes canoniques que
// vendor/kicad-pns/build/pns_selftest (oracle). Comparé par tests/compare_selftest.sh.
// Lancé via : cargo test --release selftest_print -- --nocapture

use super::direction45::{build_initial_trace, dir_of_seg, CornerMode, Dir45};
use super::geom::{seg_intersect_point, LineChain, Seg, V2};
use super::hull::{octagonal_hull, segment_hull};
use super::mouse_trail_tracer::MouseTrailTracer;

fn pline(key: &str, l: &LineChain) {
    let pts: Vec<String> = l.pts.iter().map(|p| format!("({},{})", p.x, p.y)).collect();
    println!("{}={}", key, pts.join(" "));
}

fn dir_name(d: Dir45) -> &'static str {
    match d {
        Dir45::N => "north",
        Dir45::NE => "northeast",
        Dir45::E => "east",
        Dir45::SE => "southeast",
        Dir45::S => "south",
        Dir45::SW => "southwest",
        Dir45::W => "west",
        Dir45::NW => "northwest",
        Dir45::Undefined => "undefined",
    }
}

#[test]
fn selftest_print() {
    // --- SEG géométrie ---
    let a = Seg { a: V2::new(0, 0), b: V2::new(10_000_000, 0), width: 200_000 };
    let b = Seg { a: V2::new(5_000_000, -5_000_000), b: V2::new(5_000_000, 5_000_000), width: 200_000 };
    let ip = seg_intersect_point(a, b);
    println!("seg_intersect={} ip=({},{})", if ip.is_some() { 1 } else { 0 },
        ip.map(|p| p.x).unwrap_or(-1), ip.map(|p| p.y).unwrap_or(-1));
    let np = super::geom::point_seg_dist_sq(V2::new(3_000_000, 4_000_000), b); // placeholder
    let _ = np;
    let npp = nearest_point_pub(V2::new(3_000_000, 4_000_000), a);
    println!("seg_nearest={},{}", npp.x, npp.y);
    println!("seg_sqdist={}", super::mouse_trail_tracer::seg_seg_dist_sq(a, b));
    // --- DIRECTION_45::BuildInitialTrace ---
    pline("d45_straight", &build_initial_trace(V2::new(0, 0), V2::new(30_000_000, 8_400_000), false, CornerMode::Mitered45));
    // dir E -> IsDiagonal false -> startDiagonal false ; dir NE -> true
    pline("d45_diag", &build_initial_trace(V2::new(0, 0), V2::new(30_000_000, 8_400_000), true, CornerMode::Mitered45));
    pline("d45_undef", &build_initial_trace(V2::new(0, 0), V2::new(30_000_000, 8_400_000), false, CornerMode::Mitered45));
    let _ = dir_of_seg(a);
    // --- hulls ---
    pline("seg_hull", &segment_hull(Seg { a: V2::new(0, 0), b: V2::new(10_000_000, 0), width: 200_000 }, 300_000, 200_000));
    pline("oct_hull", &octagonal_hull(V2::new(-200_000, -200_000), V2::new(400_000, 400_000), 300_000, 0));
    // --- MOUSE_TRAIL_TRACER ---
    let mut t = MouseTrailTracer::new();
    t.set_tolerance(200_000);
    t.set_default_directions(Dir45::N, Dir45::Undefined);
    t.set_mouse_disabled(false);
    t.add_trail_point(V2::new(0, 0));
    t.add_trail_point(V2::new(1_000_000, 0));
    t.add_trail_point(V2::new(2_000_000, 0));
    println!("posture_straight={}", dir_name(t.get_posture(V2::new(5_000_000, 0))));
    let mut t2 = MouseTrailTracer::new();
    t2.set_tolerance(200_000);
    t2.set_default_directions(Dir45::N, Dir45::Undefined);
    println!("posture_notrail={}", dir_name(t2.get_posture(V2::new(5_000_000, 5_000_000))));
}

fn nearest_point_pub(p: V2, s: Seg) -> V2 {
    super::line_placer::nearest_point_pub(p, s)
}
