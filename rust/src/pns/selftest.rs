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
    // --- Walkaround DA5 : ligne walkaround pol0 cw (194 pts) vs hull rect pad P54-1 ---
    {
        use super::walkaround::walkaround;
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 63288200),
            V2::new(47276426, 63288200),
            V2::new(47105546, 63117320),
            V2::new(46207947, 63117320),
            V2::new(46014520, 62923893),
            V2::new(46014520, 62650347),
            V2::new(46108707, 62556160),
            V2::new(45989120, 62436574),
            V2::new(45989120, 62144500),
            V2::new(45091550, 62144500),
            V2::new(45091550, 63084350),
            V2::new(43999250, 63084350),
            V2::new(43999250, 62144500),
            V2::new(43791994, 62144500),
            V2::new(43441550, 62494944),
            V2::new(43441550, 63084350),
            V2::new(42852144, 63084350),
            V2::new(42793774, 63142720),
            V2::new(42539774, 63142720),
            V2::new(40037874, 65644620),
            V2::new(39743286, 65644620),
            V2::new(39534980, 65436314),
            V2::new(39534980, 65141726),
            V2::new(41533986, 63142720),
            V2::new(39768273, 63142720),
            V2::new(39776280, 63150727),
            V2::new(39776280, 63424273),
            V2::new(39662863, 63537690),
            V2::new(39776280, 63651107),
            V2::new(39776280, 63924653),
            V2::new(39698474, 64002459),
            V2::new(39826400, 64130385),
            V2::new(39826400, 64446015),
            V2::new(39603215, 64669200),
            V2::new(39014400, 64669200),
            V2::new(39014400, 65161831),
            V2::new(38721127, 65455104),
            V2::new(39034600, 65768576),
            V2::new(39034600, 66242024),
            V2::new(38699824, 66576800),
            V2::new(38486631, 66576800),
            V2::new(38894900, 66985069),
            V2::new(38894900, 67616331),
            V2::new(38448531, 68062700),
            V2::new(37817269, 68062700),
            V2::new(37370900, 67616331),
            V2::new(37370900, 66985069),
            V2::new(37817269, 66538700),
            V2::new(38188276, 66538700),
            V2::new(37985076, 66335500),
            V2::new(37966674, 66335500),
            V2::new(37830374, 66471800),
            V2::new(37556826, 66471800),
            V2::new(37363400, 66278374),
            V2::new(37363400, 66106900),
            V2::new(37044000, 66106900),
            V2::new(36761300, 65824200),
            V2::new(36761300, 65424400),
            V2::new(36786700, 65399000),
            V2::new(36786700, 64306801),
            V2::new(36962721, 64130780),
            V2::new(36509079, 64130780),
            V2::new(36685100, 64306801),
            V2::new(36685100, 64706599),
            V2::new(36402399, 64989300),
            V2::new(35933931, 64989300),
            V2::new(35527531, 65395700),
            V2::new(34896269, 65395700),
            V2::new(34449900, 64949331),
            V2::new(34449900, 64318069),
            V2::new(34637189, 64130780),
            V2::new(34000706, 64130780),
            V2::new(31490800, 61620874),
            V2::new(31490800, 61347326),
            V2::new(31684226, 61153900),
            V2::new(31957774, 61153900),
            V2::new(34028250, 63224376),
            V2::new(34142925, 63109700),
            V2::new(36205801, 63109700),
            V2::new(36151700, 63055599),
            V2::new(36151700, 62655801),
            V2::new(36434401, 62373100),
            V2::new(36709700, 62373100),
            V2::new(36658900, 62322300),
            V2::new(36434401, 62322300),
            V2::new(36151700, 62039599),
            V2::new(36151700, 61639801),
            V2::new(36434401, 61357100),
            V2::new(37058700, 61357100),
            V2::new(37525200, 61823600),
            V2::new(37920331, 61823600),
            V2::new(38301331, 62204600),
            V2::new(38397400, 62204600),
            V2::new(38397400, 62130385),
            V2::new(38620585, 61907200),
            V2::new(39603215, 61907200),
            V2::new(39826400, 62130385),
            V2::new(39826400, 62431520),
            V2::new(42245186, 62431520),
            V2::new(42265506, 62411200),
            V2::new(41790500, 61936194),
            V2::new(41790500, 59411073),
            V2::new(41782493, 59419080),
            V2::new(41508947, 59419080),
            V2::new(41315520, 59225653),
            V2::new(41315520, 55183534),
            V2::new(41282114, 55216940),
            V2::new(41104700, 55216940),
            V2::new(41104700, 55429966),
            V2::new(40740166, 55794500),
            V2::new(40224634, 55794500),
            V2::new(39860100, 55429966),
            V2::new(39860100, 54914434),
            V2::new(40224634, 54549900),
            V2::new(40408740, 54549900),
            V2::new(40408740, 54343566),
            V2::new(40602166, 54150140),
            V2::new(40774500, 54150140),
            V2::new(40774500, 53995676),
            V2::new(41109276, 53660900),
            V2::new(41582724, 53660900),
            V2::new(41650800, 53728976),
            V2::new(41650800, 52698627),
            V2::new(41844227, 52505200),
            V2::new(42117773, 52505200),
            V2::new(42311200, 52698627),
            V2::new(42311200, 54751974),
            V2::new(41975920, 55087254),
            V2::new(41975920, 56704581),
            V2::new(42187501, 56493000),
            V2::new(43603300, 56493000),
            V2::new(44063800, 56953500),
            V2::new(44063800, 55620466),
            V2::new(43788166, 55896100),
            V2::new(43272634, 55896100),
            V2::new(42908100, 55531566),
            V2::new(42908100, 55016034),
            V2::new(43272634, 54651500),
            V2::new(43507926, 54651500),
            V2::new(43505000, 54648574),
            V2::new(43505000, 54375026),
            V2::new(43698426, 54181600),
            V2::new(43898700, 54181600),
            V2::new(43898700, 53995676),
            V2::new(44233476, 53660900),
            V2::new(44706924, 53660900),
            V2::new(44775000, 53728976),
            V2::new(44775000, 52698627),
            V2::new(44968427, 52505200),
            V2::new(45241973, 52505200),
            V2::new(45435400, 52698627),
            V2::new(45435400, 54419500),
            V2::new(45749166, 54419500),
            V2::new(46113700, 54784034),
            V2::new(46113700, 55299566),
            V2::new(45749166, 55664100),
            V2::new(45233634, 55664100),
            V2::new(45084880, 55515346),
            V2::new(45084880, 56897621),
            V2::new(45362501, 56620000),
            V2::new(45762299, 56620000),
            V2::new(46045000, 56902701),
            V2::new(46045000, 57345769),
            V2::new(46324400, 57625169),
            V2::new(46324400, 58256431),
            V2::new(45878031, 58702800),
            V2::new(45501440, 58702800),
            V2::new(45501440, 58733280),
            V2::new(46083100, 58733280),
            V2::new(46083100, 58577669),
            V2::new(46529469, 58131300),
            V2::new(47160731, 58131300),
            V2::new(47607100, 58577669),
            V2::new(47607100, 59208931),
            V2::new(47358851, 59457180),
            V2::new(48243246, 59457180),
            V2::new(51171226, 56529200),
            V2::new(51444774, 56529200),
            V2::new(51600100, 56684526),
            V2::new(52806866, 55477760),
            V2::new(53080414, 55477760),
            V2::new(53273840, 55671186),
            V2::new(53273840, 55909946),
            V2::new(53446560, 56082666),
            V2::new(53446560, 56300720),
            V2::new(56793893, 56300720),
            V2::new(56987320, 56494147),
            V2::new(56987320, 56767693),
            V2::new(56793893, 56961120),
            V2::new(53425854, 56961120),
            V2::new(48940650, 61446323),
            V2::new(48940650, 63288200),
            V2::new(53939300, 63288200),
            V2::new(58745000, 58482500)]);
        let hull = super::hull::octagonal_hull(V2::new(34772550, 65303350),
            V2::new(36499850 - 34772550, 67030650 - 65303350), 0, 0);
        pline("wa_da5_hull", &hull);
        let out_cw = walkaround(&path, &hull, true);
        match &out_cw { Some(o) => { print!("wa_da5_cw=1 "); pline("wa_da5_cw_out", o); },
                        None => println!("wa_da5_cw=0") }
    }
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
    // --- Walkaround DA5b ---
    {
        use super::walkaround::walkaround;
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 63288200),
            V2::new(47276426, 63288200),
            V2::new(47105546, 63117320),
            V2::new(46207947, 63117320),
            V2::new(46014520, 62923893),
            V2::new(46014520, 62650347),
            V2::new(46108707, 62556160),
            V2::new(45989120, 62436574),
            V2::new(45989120, 62144500),
            V2::new(45091550, 62144500),
            V2::new(45091550, 63084350),
            V2::new(43999250, 63084350),
            V2::new(43999250, 62144500),
            V2::new(43791994, 62144500),
            V2::new(43441550, 62494944),
            V2::new(43441550, 63084350),
            V2::new(42852144, 63084350),
            V2::new(42793774, 63142720),
            V2::new(42539774, 63142720),
            V2::new(40037874, 65644620),
            V2::new(39743286, 65644620),
            V2::new(39534980, 65436314),
            V2::new(39534980, 65141726),
            V2::new(41533986, 63142720),
            V2::new(39768273, 63142720),
            V2::new(39776280, 63150727),
            V2::new(39776280, 63424273),
            V2::new(39662863, 63537690),
            V2::new(39776280, 63651107),
            V2::new(39776280, 63924653),
            V2::new(39698474, 64002459),
            V2::new(39826400, 64130385),
            V2::new(39826400, 64446015),
            V2::new(39603215, 64669200),
            V2::new(39014400, 64669200),
            V2::new(39014400, 65161831),
            V2::new(38721127, 65455104),
            V2::new(39034600, 65768576),
            V2::new(39034600, 66242024),
            V2::new(38699824, 66576800),
            V2::new(38226376, 66576800),
            V2::new(37891600, 66242024),
            V2::new(37891600, 65768576),
            V2::new(38051976, 65608200),
            V2::new(37936769, 65608200),
            V2::new(37657369, 65328800),
            V2::new(37328600, 65328800),
            V2::new(36786700, 64786900),
            V2::new(36786700, 64387100),
            V2::new(37043020, 64130780),
            V2::new(35786611, 64130780),
            V2::new(35973900, 64318069),
            V2::new(35973900, 64949331),
            V2::new(35527531, 65395700),
            V2::new(34896269, 65395700),
            V2::new(34449900, 64949331),
            V2::new(34449900, 64318069),
            V2::new(34637189, 64130780),
            V2::new(34000706, 64130780),
            V2::new(31490800, 61620874),
            V2::new(31490800, 61347326),
            V2::new(31684226, 61153900),
            V2::new(31957774, 61153900),
            V2::new(34028250, 63224376),
            V2::new(34142925, 63109700),
            V2::new(37051169, 63109700),
            V2::new(36842700, 62901231),
            V2::new(36842700, 62269969),
            V2::new(37289069, 61823600),
            V2::new(37920331, 61823600),
            V2::new(38301331, 62204600),
            V2::new(38397400, 62204600),
            V2::new(38397400, 62130385),
            V2::new(38620585, 61907200),
            V2::new(39603215, 61907200),
            V2::new(39826400, 62130385),
            V2::new(39826400, 62431520),
            V2::new(42245186, 62431520),
            V2::new(42265506, 62411200),
            V2::new(41790500, 61936194),
            V2::new(41790500, 59411073),
            V2::new(41782493, 59419080),
            V2::new(41508947, 59419080),
            V2::new(41315520, 59225653),
            V2::new(41315520, 54813707),
            V2::new(41508947, 54620280),
            V2::new(41782493, 54620280),
            V2::new(41975920, 54813707),
            V2::new(41975920, 57569456),
            V2::new(42214176, 57331200),
            V2::new(42687624, 57331200),
            V2::new(42996098, 57639674),
            V2::new(43368071, 57267700),
            V2::new(43946729, 57267700),
            V2::new(44063800, 57384771),
            V2::new(44063800, 54933827),
            V2::new(44257227, 54740400),
            V2::new(44424480, 54740400),
            V2::new(44424480, 54676547),
            V2::new(44617907, 54483120),
            V2::new(44891453, 54483120),
            V2::new(45084880, 54676547),
            V2::new(45084880, 57340689),
            V2::new(45246769, 57178800),
            V2::new(45878031, 57178800),
            V2::new(46324400, 57625169),
            V2::new(46324400, 58256431),
            V2::new(45878031, 58702800),
            V2::new(45501440, 58702800),
            V2::new(45501440, 58733280),
            V2::new(46083100, 58733280),
            V2::new(46083100, 58577669),
            V2::new(46529469, 58131300),
            V2::new(47160731, 58131300),
            V2::new(47607100, 58577669),
            V2::new(47607100, 59208931),
            V2::new(47358851, 59457180),
            V2::new(48516793, 59457180),
            V2::new(48672120, 59612507),
            V2::new(52806866, 55477760),
            V2::new(53080414, 55477760),
            V2::new(53273840, 55671186),
            V2::new(53273840, 55909946),
            V2::new(53446560, 56082666),
            V2::new(53446560, 56300720),
            V2::new(56793893, 56300720),
            V2::new(56987320, 56494147),
            V2::new(56987320, 56767693),
            V2::new(56793893, 56961120),
            V2::new(53425854, 56961120),
            V2::new(48940650, 61446323),
            V2::new(48940650, 63288200),
            V2::new(53939300, 63288200),
            V2::new(58745000, 58482500)]);
        let hull = LineChain::closed(vec![
            V2::new(36786700, 64306801), V2::new(37069401, 64024100), V2::new(37469199, 64024100), V2::new(37751900, 64306801), V2::new(37751900, 65798799), V2::new(37469199, 66081500), V2::new(37069401, 66081500), V2::new(36786700, 65798799)]);
        pline("wa_da5b_hull", &hull);
        let out_cw = walkaround(&path, &hull, true);
        match &out_cw { Some(o) => { print!("wa_da5b_cw=1 "); pline("wa_da5b_cw_out", o); },
                        None => println!("wa_da5b_cw=0") }
    }
    // --- Walkaround DA5c ---
    {
        use super::walkaround::walkaround;
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 63288200),
            V2::new(47276426, 63288200),
            V2::new(47105546, 63117320),
            V2::new(46207947, 63117320),
            V2::new(46014520, 62923893),
            V2::new(46014520, 62650347),
            V2::new(46108707, 62556160),
            V2::new(45989120, 62436574),
            V2::new(45989120, 62144500),
            V2::new(45091550, 62144500),
            V2::new(45091550, 63084350),
            V2::new(43999250, 63084350),
            V2::new(43999250, 62144500),
            V2::new(43497406, 62144500),
            V2::new(43441550, 62088644),
            V2::new(43441550, 63084350),
            V2::new(42852144, 63084350),
            V2::new(42793774, 63142720),
            V2::new(42539774, 63142720),
            V2::new(40037874, 65644620),
            V2::new(39743286, 65644620),
            V2::new(39534980, 65436314),
            V2::new(39534980, 65141726),
            V2::new(41533986, 63142720),
            V2::new(39298786, 63142720),
            V2::new(39090480, 62934414),
            V2::new(39090480, 62639826),
            V2::new(39298786, 62431520),
            V2::new(42245186, 62431520),
            V2::new(42265506, 62411200),
            V2::new(41790500, 61936194),
            V2::new(41790500, 58941586),
            V2::new(41998806, 58733280),
            V2::new(42293394, 58733280),
            V2::new(42501700, 58941586),
            V2::new(42501700, 61641606),
            V2::new(42852144, 61992050),
            V2::new(43344956, 61992050),
            V2::new(43289100, 61936194),
            V2::new(43289100, 61641606),
            V2::new(43497406, 61433300),
            V2::new(43999250, 61433300),
            V2::new(43999250, 60342050),
            V2::new(45091550, 60342050),
            V2::new(45091550, 61433300),
            V2::new(46022527, 61433300),
            V2::new(46014520, 61425293),
            V2::new(46014520, 61151747),
            V2::new(46127937, 61038330),
            V2::new(46014520, 60924913),
            V2::new(46014520, 60651367),
            V2::new(46207947, 60457940),
            V2::new(48684433, 60457940),
            V2::new(48839760, 60613266),
            V2::new(53152306, 56300720),
            V2::new(53425854, 56300720),
            V2::new(53619280, 56494146),
            V2::new(53619280, 56767694),
            V2::new(48940650, 61446323),
            V2::new(48940650, 63288200),
            V2::new(53939300, 63288200),
            V2::new(58745000, 58482500)]);
        let hull = LineChain::closed(vec![
            V2::new(42788720, 58941586), V2::new(42997026, 58733280), V2::new(43291614, 58733280), V2::new(43499920, 58941586), V2::new(43499920, 62436574), V2::new(43291614, 62644880), V2::new(42997026, 62644880), V2::new(42788720, 62436574)]);
        pline("wa_da5c_hull", &hull);
        let out_cw = walkaround(&path, &hull, true);
        match &out_cw { Some(o) => { print!("wa_da5c_cw=1 "); pline("wa_da5c_cw_out", o); },
                        None => println!("wa_da5c_cw=0") }
    }
    // --- wa_da5d : walk DA5 #785 (divergence point 20) ---
    {
        use super::walkaround::walkaround;
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 63288200),
            V2::new(47276426, 63288200),
            V2::new(48326427, 64338200),
            V2::new(50835174, 64338200),
            V2::new(51841400, 63331974),
            V2::new(51841400, 63288200),
            V2::new(52179896, 63288200),
            V2::new(50977492, 64490604),
            V2::new(48263298, 64490604),
            V2::new(47230373, 63457680),
            V2::new(46207947, 63457680),
            V2::new(46014520, 63651107),
            V2::new(46014520, 63924653),
            V2::new(46127937, 64038070),
            V2::new(46014520, 64151487),
            V2::new(46014520, 64425033),
            V2::new(46127937, 64538450),
            V2::new(46014520, 64651867),
            V2::new(46014520, 64925413),
            V2::new(46207947, 65118840),
            V2::new(47101373, 65118840),
            V2::new(47294800, 64925413),
            V2::new(47294800, 64651867),
            V2::new(47208703, 64565770),
            V2::new(47306610, 64467863),
            V2::new(47989751, 65151004),
            V2::new(51251040, 65151004),
            V2::new(53029950, 63372094),
            V2::new(53029950, 63941476),
            V2::new(51882490, 65088936),
            V2::new(51882490, 65362484),
            V2::new(52075916, 65555910),
            V2::new(52349464, 65555910),
            V2::new(52699750, 65205624),
            V2::new(52699750, 65908476),
            V2::new(52603404, 66004822),
            V2::new(52603404, 66278370),
            V2::new(52699750, 66374716),
            V2::new(52699750, 66389650),
            V2::new(52714684, 66389650),
            V2::new(52796830, 66471796),
            V2::new(53070378, 66471796),
            V2::new(53152524, 66389650),
            V2::new(54427050, 66389650),
            V2::new(54427050, 65129324),
            V2::new(55168792, 64387581),
            V2::new(55168792, 62382732),
            V2::new(57433570, 60117954),
            V2::new(57433570, 59844406),
            V2::new(57408332, 59819168),
            V2::new(57914340, 59313160),
            V2::new(58881773, 59313160),
            V2::new(59075200, 59119733),
            V2::new(59075200, 58846187),
            V2::new(58881773, 58652760),
            V2::new(58574740, 58652760),
            V2::new(58745000, 58482500)
        ]);
        let hull = LineChain::closed(vec![
            V2::new(46634400, 64925414),
            V2::new(46634400, 64651866),
            V2::new(46827826, 64458440),
            V2::new(47101374, 64458440),
            V2::new(48647756, 66004822),
            V2::new(48647756, 66278370),
            V2::new(48454330, 66471796),
            V2::new(48180782, 66471796)
        ]);
        pline("wa_da5d_hull", &hull);
        let out_ccw = walkaround(&path, &hull, false);
        match &out_ccw { Some(o) => { print!("wa_da5d_ccw=1 "); pline("wa_da5d_ccw_out", o); },
                         None => println!("wa_da5d_ccw=0 wa_da5d_ccw_out=") }
        let out_cw = walkaround(&path, &hull, true);
        match &out_cw { Some(o) => { print!("wa_da5d_cw=1 "); pline("wa_da5d_cw_out", o); },
                        None => println!("wa_da5d_cw=0 wa_da5d_cw_out=") }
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
