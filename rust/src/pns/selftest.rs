// Selftest unitaire RUST : imprime les mêmes lignes canoniques que
// vendor/kicad-pns/build/pns_selftest (oracle). Comparé par tests/compare_selftest.sh.
// Lancé via : cargo test --release selftest_print -- --nocapture

use super::direction45::{build_initial_trace, dir_of_seg, CornerMode, Dir45};
use super::geom::{seg_intersect_point, LineChain, Seg, V2};
use super::line::Line;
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
    // --- Walkaround + cluster (mini-cas LED5) ---
    {
        use super::node::Node;
        use super::topology::Topology;
        use super::walkaround::walkaround;
        let mut world = Node::new(200_000);
        world.add_world_obstacle(
            super::geom::Obstacle::Rect { c: V2::new(-1_000_000, 55_000_000), hx: 200_000, hy: 200_000 },
            1, 2, 0, 3,
        );
        world.add_world_obstacle(
            super::geom::Obstacle::Seg(Seg { a: V2::new(-1_000_000, 55_000_000), b: V2::new(-1_000_000, 51_413_374), width: 200_000 }),
            8, 3, 0, 0,
        );
        let path = LineChain::from_pts(vec![
            V2::new(-22_047_589, 50_813_374),
            V2::new(-3_186_626, 50_813_374),
            V2::new(1_000_000, 55_000_000),
        ]);
        let near = world.nearest_obstacle(&path, 200_000, 1, 0);
        println!("nearest_dist={}", near.map(|(_, d)| d).unwrap_or(-1));
        let hull = super::hull::segment_hull(
            Seg { a: V2::new(-1_000_000, 55_000_000), b: V2::new(-1_000_000, 51_413_374), width: 200_000 },
            200_000, 200_000,
        );
        let out_cw = walkaround(&path, &hull, true).unwrap();
        print!("walk_cw=1 "); pline("walk_cw_out", &out_cw);
        let out_ccw = walkaround(&path, &hull, false).unwrap();
        print!("walk_ccw=1 "); pline("walk_ccw_out", &out_ccw);
        let topo = Topology::new(&world);
        let cl = topo.assemble_cluster(1, 0, 1, 600_000, 2048);
        println!("cluster_n={}", cl.items.len());
    }
    // --- Walkaround DA3 ligne finale vs hull pad DA4 (repro divergence) ---
    {
        use super::walkaround::walkaround;
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 61288200), V2::new(49976569, 61288200), V2::new(50187069, 61077700),
            V2::new(50622150, 61077700), V2::new(50622150, 59842350), V2::new(51181000, 59842350),
            V2::new(51181000, 58856226), V2::new(53325027, 56712200), V2::new(56621174, 56712200),
            V2::new(57060594, 57151620), V2::new(58574780, 57151620), V2::new(58745000, 56981400),
        ]);
        let hull = super::hull::octagonal_hull(V2::new(57994350, 57334450), V2::new(1501300, 294700), 228600, 0);
        pline("wa_da3_hull", &hull);
        let out_cw = walkaround(&path, &hull, true);
        match &out_cw { Some(o) => { print!("wa_da3_cw=1 "); pline("wa_da3_cw_out", o); },
                        None => println!("wa_da3_cw=0") }
        let out_ccw = walkaround(&path, &hull, false);
        match &out_ccw { Some(o) => { print!("wa_da3_ccw=1 "); pline("wa_da3_ccw_out", o); },
                         None => println!("wa_da3_ccw=0") }
    }
    // --- LongestCoveringSegment ---
    {
        let a = Seg { a: V2::new(0, 0), b: V2::new(10_000_000, 0), width: 0 };
        let b = Seg { a: V2::new(0, 5_000_000), b: V2::new(10_000_000, 5_000_000), width: 0 };
    // --- primitives shove ---
    {
        use super::geom::{seg_nearest_point, seg_distance, chain_nearest_point, PointInsideTracker, test_segment_hit, compare_geometry};
        let s = Seg { a: V2::new(0, 0), b: V2::new(10_000_000, 0), width: 200_000 };
        let np = seg_nearest_point(V2::new(3_000_000, 4_000_000), s);
        println!("shv_seg_nearest={},{}", np.x, np.y);
        println!("shv_seg_dist={}", seg_distance(s, V2::new(3_000_000, 4_000_000)));
        let c = LineChain::from_pts(vec![V2::new(0,0), V2::new(10_000_000,0), V2::new(10_000_000,10_000_000)]);
        let cp = chain_nearest_point(&c, V2::new(12_000_000, 3_000_000));
        println!("shv_chain_nearest={},{}", cp.x, cp.y);
        let poly = LineChain::from_pts(vec![V2::new(0,0), V2::new(10_000_000,0), V2::new(10_000_000,10_000_000), V2::new(0,10_000_000)]);
        let mut tr = PointInsideTracker::new(V2::new(5_000_000, 5_000_000));
        tr.add_polyline(&poly);
        println!("shv_inside={}", if tr.is_inside() { 1 } else { 0 });
        let mut tr2 = PointInsideTracker::new(V2::new(15_000_000, 5_000_000));
        tr2.add_polyline(&poly);
        println!("shv_outside={}", if tr2.is_inside() { 1 } else { 0 });
        println!("shv_tsh={}", if test_segment_hit(V2::new(5_000_000, 1), V2::new(0,0), V2::new(10_000_000,0), 0) { 1 } else { 0 });
        let g = LineChain::from_pts(vec![V2::new(0,0), V2::new(5_000_000,0), V2::new(10_000_000,0)]);
        let h = LineChain::from_pts(vec![V2::new(0,0), V2::new(10_000_000,0)]);
        println!("shv_cmpgeom={}", if compare_geometry(&g, &h, 0) { 1 } else { 0 });
    }
    // --- NODE::AssembleLine (deux segments chaînés) ---
    {
        use super::node::Node;
        use super::item::Item;
        let mut w = Node::new(200_000);
        let mut i1 = Item::new(8);
        i1.seg = Some(Seg { a: V2::new(0, 0), b: V2::new(10_000_000, 0), width: 200_000 });
        i1.set_layer(0);
        i1.net = 5;
        let mut i2 = Item::new(8);
        i2.seg = Some(Seg { a: V2::new(10_000_000, 0), b: V2::new(10_000_000, 10_000_000), width: 200_000 });
        i2.set_layer(0);
        i2.net = 5;
        let i1x = w.add_item(i1);
        let _i2x = w.add_item(i2);
        w.link_joint(V2::new(0, 0), 0, 0, 5, i1x);
        w.link_joint(V2::new(10_000_000, 0), 0, 0, 5, i1x);
        w.link_joint(V2::new(10_000_000, 0), 0, 0, 5, _i2x);
        w.link_joint(V2::new(10_000_000, 10_000_000), 0, 0, 5, _i2x);
        let (l, idx) = w.assemble_line(i1x);
        print!("assemble_idx={} ", idx);
        print!("assemble_line=");
        for (i, q) in l.pts.iter().enumerate() { print!("{}({},{})", if i > 0 { " " } else { "" }, q.x, q.y); }
        println!();
    }
    // --- SHOVE mini-cas croix ---
    {
        use super::shove::Shove;
        use super::node::Node;
        let mut world = Node::new(200_000);
        let cur = Line::new(LineChain::from_pts(vec![V2::new(10_000_000, 5_000_000), V2::new(10_000_000, 15_000_000)]), 200_000, 0, 1);
        let obstacle = Line::new(LineChain::from_pts(vec![V2::new(5_000_000, 10_000_000), V2::new(15_000_000, 10_000_000)]), 200_000, 0, 2);
        let sh = Shove::new(&mut world, 200_000, 0, 1);
        let res = sh.shove_obstacle_line(&cur, &obstacle);
        print!("shove_obs={} ", if res.is_some() { 1 } else { 0 });
        let out = res.unwrap_or_else(|| obstacle.line.clone());
        print!("shove_obs_out=");
        for (i, q) in out.pts.iter().enumerate() { print!("{}({},{})", if i > 0 { " " } else { "" }, q.x, q.y); }
        println!();
    }


    // --- OPTIMIZER::mergeObtuse ---
    {
        use super::optimizer::{optimize, Obstacles, MERGE_OBTUSE};
        let mut l = LineChain::from_pts(vec![
            V2::new(0, 0), V2::new(10_000_000, 0), V2::new(12_000_000, 5_000_000), V2::new(20_000_000, 5_000_000),
        ]);
        let obs: Obstacles = Vec::new();
        let ch = optimize(&mut l, 200_000, &obs, 200_000, MERGE_OBTUSE);
        print!("merge_obtuse={} ", if ch { 1 } else { 0 });
        print!("merge_obtuse_out=");
        for (i, q) in l.pts.iter().enumerate() { print!("{}({},{})", if i > 0 { " " } else { "" }, q.x, q.y); }
        println!();
    }

        let l = super::utils::longest_covering_segment(a, b);
        println!("longest=({},{})->({},{})", l.a.x, l.a.y, l.b.x, l.b.y);
    }
}

fn nearest_point_pub(p: V2, s: Seg) -> V2 {
    super::line_placer::nearest_point_pub(p, s)
}
