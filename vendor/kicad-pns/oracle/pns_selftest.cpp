// Selftest unitaire ORACLE : appelle directement les fonctions vendor KiCad et
// imprime des lignes canoniques "KEY=valeur" comparées avec le port Rust
// (cargo test selftest_print -- --nocapture). Ne modifie pas le code vendor.
#define main pns_oracle_cli_main
#include "pns_oracle_main.cpp"
#undef main

#include <cstdio>
#include <router/pns_utils.h>

static void pline(const char* key, const SHAPE_LINE_CHAIN& l) {
    printf("%s=", key);
    for (int i = 0; i < l.PointCount(); i++)
        printf("%s(%d,%d)", i ? " " : "", l.CPoint(i).x, l.CPoint(i).y);
    printf("\n");
}

int main() {
    // --- SEG géométrie (entiers nm) ---
    {
        SEG a(VECTOR2I(0, 0), VECTOR2I(10000000, 0), 200000);
        SEG b(VECTOR2I(5000000, -5000000), VECTOR2I(5000000, 5000000), 200000);
        auto ip = a.Intersect(b);
        printf("seg_intersect=%d ip=(%d,%d)\n", ip.has_value() ? 1 : 0,
               ip.has_value() ? ip->x : -1, ip.has_value() ? ip->y : -1);
        VECTOR2I np = a.NearestPoint(VECTOR2I(3000000, 4000000));
        printf("seg_nearest=%d,%d\n", np.x, np.y);
        printf("seg_sqdist=%lld\n", (long long)a.SquaredDistance(b));
    }
    // --- DIRECTION_45::BuildInitialTrace ---
    pline("d45_straight", DIRECTION_45(DIRECTION_45::E).BuildInitialTrace(VECTOR2I(0,0), VECTOR2I(30000000, 8400000), false));
    pline("d45_diag", DIRECTION_45(DIRECTION_45::NE).BuildInitialTrace(VECTOR2I(0,0), VECTOR2I(30000000, 8400000), true));
    pline("d45_undef", DIRECTION_45().BuildInitialTrace(VECTOR2I(0,0), VECTOR2I(30000000, 8400000), false));
    // --- hulls ---
    pline("seg_hull", SegmentHull(SHAPE_SEGMENT(SEG(VECTOR2I(0,0), VECTOR2I(10000000,0)), 200000), 300000, 200000));
    pline("oct_hull", OctagonalHull(VECTOR2I(-200000,-200000), VECTOR2I(400000,400000), 300000, 0));
    // --- MOUSE_TRAIL_TRACER::GetPosture ---
    {
        MOCK_IFACE iface;
        ROUTER router;
        router.SetInterface(&iface);
        PNS::g_oracleInstance = &router;
        PNS::MOUSE_TRAIL_TRACER t;
        t.SetTolerance(200000);
        t.SetDefaultDirections(DIRECTION_45(DIRECTION_45::N), DIRECTION_45::UNDEFINED);
        t.SetMouseDisabled(false);
        t.AddTrailPoint(VECTOR2I(0,0));
        t.AddTrailPoint(VECTOR2I(1000000,0));
        t.AddTrailPoint(VECTOR2I(2000000,0));
        printf("posture_straight=%s\n", t.GetPosture(VECTOR2I(5000000, 0)).Format().c_str());
        PNS::MOUSE_TRAIL_TRACER t2;
        t2.SetTolerance(200000);
        t2.SetDefaultDirections(DIRECTION_45(DIRECTION_45::N), DIRECTION_45::UNDEFINED);
        printf("posture_notrail=%s\n", t2.GetPosture(VECTOR2I(5000000, 5000000)).Format().c_str());
    }

    // --- LINE::Walkaround + TOPOLOGY::AssembleCluster + NearestObstacle (mini-cas LED5) ---
    {
        MOCK_IFACE iface2;
        ROUTER router2;
        router2.SetInterface(&iface2);
        PNS::g_oracleInstance = &router2;
        NODE& world = *router2.GetWorld();
        world.SetMaxClearance(100000000);
        world.SetRuleResolver(&iface2.m_resolver);
        // obstacle : pad rect (-1.2,-0.8..)-style -> SOLID rect 0.4x0.4 en (-1mm,55mm), net 2
        {
            SOLID* sol = new SOLID();
            sol->SetShape(new SHAPE_RECT(BOX2I(VECTOR2I(-1200000, 54800000), VECTOR2I(400000, 400000))));
            sol->SetNet((NET_HANDLE)(intptr_t)2);
            sol->SetLayers(PNS_LAYER_RANGE(0, 3));
            world.AddRaw(sol);
        }
        // obstacle : segment LED4 (-1,55)->(-1,51.413374) w=0.2 net 3
        SEGMENT* sg = new SEGMENT(SEG(VECTOR2I(-1000000, 55000000), VECTOR2I(-1000000, 51413374)), (NET_HANDLE)(intptr_t)3);
        sg->SetWidth(200000);
        sg->SetLayers(PNS_LAYER_RANGE(0));
        world.AddRaw(sg);
        world.FinalizeBulkAdd();
        // ligne initiale : start (-22.047589,50.813374) -> (-3.186626,50.813374) -> goal (1,55)
        LINE base;
        base.SetWidth(200000);
        base.SetLayer(0);
        base.SetNet((NET_HANDLE)(intptr_t)1);
        LINE l(base, SHAPE_LINE_CHAIN({VECTOR2I(-22047589, 50813374), VECTOR2I(-3186626, 50813374), VECTOR2I(1000000, 55000000)}));
        // NearestObstacle
        auto obs = world.NearestObstacle(&l);
        if (obs) {
            printf("nearest_dist=%d\n", obs->m_distFirst);
        } else printf("nearest_dist=NONE\n");
        // hull du segment LED4 (gardé via pointeur)
        const SHAPE_LINE_CHAIN& hull = world.GetRuleResolver()->HullCache(sg, 200000, 200000, 0);
        SHAPE_LINE_CHAIN out;
        LINE l2(l);
        bool ok = l2.Walkaround(hull, out, true);
        printf("walk_cw=%d ", ok ? 1 : 0); pline("walk_cw_out", out);
        SHAPE_LINE_CHAIN out2;
        LINE l3(l);
        bool ok2 = l3.Walkaround(hull, out2, false);
        printf("walk_ccw=%d ", ok2 ? 1 : 0); pline("walk_ccw_out", out2);
        // AssembleCluster depuis le segment, marge 600000, layer 0, net exclu 1
        PNS::TOPOLOGY topo(&world, &iface2);
        auto cl = topo.AssembleCluster(sg, 0, 0.0, (NET_HANDLE)(intptr_t)1, 600000, 2048, false);
        printf("cluster_n=%zu\n", cl.m_items.size());
    }
    // --- Walkaround DA3 ligne finale vs hull pad DA4 (repro divergence) ---
    {
        MOCK_IFACE iface5;
        ROUTER router5;
        router5.SetInterface(&iface5);
        PNS::g_oracleInstance = &router5;
        NODE& w5 = *router5.GetWorld();
        w5.SetMaxClearance(100000000);
        w5.SetRuleResolver(&iface5.m_resolver);
        SOLID* sol = new SOLID();
        sol->SetShape(new SHAPE_RECT(BOX2I(VECTOR2I(57994350, 57334450), VECTOR2I(1501300, 294700))));
        sol->SetNet((NET_HANDLE)(intptr_t)2);
        sol->SetLayers(PNS_LAYER_RANGE(0, 3));
        w5.AddRaw(sol);
        w5.FinalizeBulkAdd();
        const SHAPE_LINE_CHAIN& hull = w5.GetRuleResolver()->HullCache(sol, 228600, 0, 0);
        pline("wa_da3_hull", hull);
        LINE base;
        base.SetWidth(203200);
        base.SetLayer(0);
        base.SetNet((NET_HANDLE)(intptr_t)1);
        LINE l(base, SHAPE_LINE_CHAIN({
            VECTOR2I(46345400, 61288200), VECTOR2I(49976569, 61288200), VECTOR2I(50187069, 61077700),
            VECTOR2I(50622150, 61077700), VECTOR2I(50622150, 59842350), VECTOR2I(51181000, 59842350),
            VECTOR2I(51181000, 58856226), VECTOR2I(53325027, 56712200), VECTOR2I(56621174, 56712200),
            VECTOR2I(57060594, 57151620), VECTOR2I(58574780, 57151620), VECTOR2I(58745000, 56981400)}));
        SHAPE_LINE_CHAIN out;
        LINE l2(l);
        bool ok = l2.Walkaround(hull, out, true);
        printf("wa_da3_cw=%d ", ok ? 1 : 0); pline("wa_da3_cw_out", out);
        SHAPE_LINE_CHAIN out2;
        LINE l3(l);
        bool ok2 = l3.Walkaround(hull, out2, false);
        printf("wa_da3_ccw=%d ", ok2 ? 1 : 0); pline("wa_da3_ccw_out", out2);
    }
    // --- Walkaround DA5 : ligne walkaround pol0 cw (194 pts) vs hull rect pad P54-1 ---
    {
        LINE base;
        base.SetWidth(203200);
        base.SetLayer(0);
        base.SetNet((NET_HANDLE)(intptr_t)1);
        LINE l(base, SHAPE_LINE_CHAIN({
            VECTOR2I(46345400, 63288200),
            VECTOR2I(47276426, 63288200),
            VECTOR2I(47105546, 63117320),
            VECTOR2I(46207947, 63117320),
            VECTOR2I(46014520, 62923893),
            VECTOR2I(46014520, 62650347),
            VECTOR2I(46108707, 62556160),
            VECTOR2I(45989120, 62436574),
            VECTOR2I(45989120, 62144500),
            VECTOR2I(45091550, 62144500),
            VECTOR2I(45091550, 63084350),
            VECTOR2I(43999250, 63084350),
            VECTOR2I(43999250, 62144500),
            VECTOR2I(43791994, 62144500),
            VECTOR2I(43441550, 62494944),
            VECTOR2I(43441550, 63084350),
            VECTOR2I(42852144, 63084350),
            VECTOR2I(42793774, 63142720),
            VECTOR2I(42539774, 63142720),
            VECTOR2I(40037874, 65644620),
            VECTOR2I(39743286, 65644620),
            VECTOR2I(39534980, 65436314),
            VECTOR2I(39534980, 65141726),
            VECTOR2I(41533986, 63142720),
            VECTOR2I(39768273, 63142720),
            VECTOR2I(39776280, 63150727),
            VECTOR2I(39776280, 63424273),
            VECTOR2I(39662863, 63537690),
            VECTOR2I(39776280, 63651107),
            VECTOR2I(39776280, 63924653),
            VECTOR2I(39698474, 64002459),
            VECTOR2I(39826400, 64130385),
            VECTOR2I(39826400, 64446015),
            VECTOR2I(39603215, 64669200),
            VECTOR2I(39014400, 64669200),
            VECTOR2I(39014400, 65161831),
            VECTOR2I(38721127, 65455104),
            VECTOR2I(39034600, 65768576),
            VECTOR2I(39034600, 66242024),
            VECTOR2I(38699824, 66576800),
            VECTOR2I(38486631, 66576800),
            VECTOR2I(38894900, 66985069),
            VECTOR2I(38894900, 67616331),
            VECTOR2I(38448531, 68062700),
            VECTOR2I(37817269, 68062700),
            VECTOR2I(37370900, 67616331),
            VECTOR2I(37370900, 66985069),
            VECTOR2I(37817269, 66538700),
            VECTOR2I(38188276, 66538700),
            VECTOR2I(37985076, 66335500),
            VECTOR2I(37966674, 66335500),
            VECTOR2I(37830374, 66471800),
            VECTOR2I(37556826, 66471800),
            VECTOR2I(37363400, 66278374),
            VECTOR2I(37363400, 66106900),
            VECTOR2I(37044000, 66106900),
            VECTOR2I(36761300, 65824200),
            VECTOR2I(36761300, 65424400),
            VECTOR2I(36786700, 65399000),
            VECTOR2I(36786700, 64306801),
            VECTOR2I(36962721, 64130780),
            VECTOR2I(36509079, 64130780),
            VECTOR2I(36685100, 64306801),
            VECTOR2I(36685100, 64706599),
            VECTOR2I(36402399, 64989300),
            VECTOR2I(35933931, 64989300),
            VECTOR2I(35527531, 65395700),
            VECTOR2I(34896269, 65395700),
            VECTOR2I(34449900, 64949331),
            VECTOR2I(34449900, 64318069),
            VECTOR2I(34637189, 64130780),
            VECTOR2I(34000706, 64130780),
            VECTOR2I(31490800, 61620874),
            VECTOR2I(31490800, 61347326),
            VECTOR2I(31684226, 61153900),
            VECTOR2I(31957774, 61153900),
            VECTOR2I(34028250, 63224376),
            VECTOR2I(34142925, 63109700),
            VECTOR2I(36205801, 63109700),
            VECTOR2I(36151700, 63055599),
            VECTOR2I(36151700, 62655801),
            VECTOR2I(36434401, 62373100),
            VECTOR2I(36709700, 62373100),
            VECTOR2I(36658900, 62322300),
            VECTOR2I(36434401, 62322300),
            VECTOR2I(36151700, 62039599),
            VECTOR2I(36151700, 61639801),
            VECTOR2I(36434401, 61357100),
            VECTOR2I(37058700, 61357100),
            VECTOR2I(37525200, 61823600),
            VECTOR2I(37920331, 61823600),
            VECTOR2I(38301331, 62204600),
            VECTOR2I(38397400, 62204600),
            VECTOR2I(38397400, 62130385),
            VECTOR2I(38620585, 61907200),
            VECTOR2I(39603215, 61907200),
            VECTOR2I(39826400, 62130385),
            VECTOR2I(39826400, 62431520),
            VECTOR2I(42245186, 62431520),
            VECTOR2I(42265506, 62411200),
            VECTOR2I(41790500, 61936194),
            VECTOR2I(41790500, 59411073),
            VECTOR2I(41782493, 59419080),
            VECTOR2I(41508947, 59419080),
            VECTOR2I(41315520, 59225653),
            VECTOR2I(41315520, 55183534),
            VECTOR2I(41282114, 55216940),
            VECTOR2I(41104700, 55216940),
            VECTOR2I(41104700, 55429966),
            VECTOR2I(40740166, 55794500),
            VECTOR2I(40224634, 55794500),
            VECTOR2I(39860100, 55429966),
            VECTOR2I(39860100, 54914434),
            VECTOR2I(40224634, 54549900),
            VECTOR2I(40408740, 54549900),
            VECTOR2I(40408740, 54343566),
            VECTOR2I(40602166, 54150140),
            VECTOR2I(40774500, 54150140),
            VECTOR2I(40774500, 53995676),
            VECTOR2I(41109276, 53660900),
            VECTOR2I(41582724, 53660900),
            VECTOR2I(41650800, 53728976),
            VECTOR2I(41650800, 52698627),
            VECTOR2I(41844227, 52505200),
            VECTOR2I(42117773, 52505200),
            VECTOR2I(42311200, 52698627),
            VECTOR2I(42311200, 54751974),
            VECTOR2I(41975920, 55087254),
            VECTOR2I(41975920, 56704581),
            VECTOR2I(42187501, 56493000),
            VECTOR2I(43603300, 56493000),
            VECTOR2I(44063800, 56953500),
            VECTOR2I(44063800, 55620466),
            VECTOR2I(43788166, 55896100),
            VECTOR2I(43272634, 55896100),
            VECTOR2I(42908100, 55531566),
            VECTOR2I(42908100, 55016034),
            VECTOR2I(43272634, 54651500),
            VECTOR2I(43507926, 54651500),
            VECTOR2I(43505000, 54648574),
            VECTOR2I(43505000, 54375026),
            VECTOR2I(43698426, 54181600),
            VECTOR2I(43898700, 54181600),
            VECTOR2I(43898700, 53995676),
            VECTOR2I(44233476, 53660900),
            VECTOR2I(44706924, 53660900),
            VECTOR2I(44775000, 53728976),
            VECTOR2I(44775000, 52698627),
            VECTOR2I(44968427, 52505200),
            VECTOR2I(45241973, 52505200),
            VECTOR2I(45435400, 52698627),
            VECTOR2I(45435400, 54419500),
            VECTOR2I(45749166, 54419500),
            VECTOR2I(46113700, 54784034),
            VECTOR2I(46113700, 55299566),
            VECTOR2I(45749166, 55664100),
            VECTOR2I(45233634, 55664100),
            VECTOR2I(45084880, 55515346),
            VECTOR2I(45084880, 56897621),
            VECTOR2I(45362501, 56620000),
            VECTOR2I(45762299, 56620000),
            VECTOR2I(46045000, 56902701),
            VECTOR2I(46045000, 57345769),
            VECTOR2I(46324400, 57625169),
            VECTOR2I(46324400, 58256431),
            VECTOR2I(45878031, 58702800),
            VECTOR2I(45501440, 58702800),
            VECTOR2I(45501440, 58733280),
            VECTOR2I(46083100, 58733280),
            VECTOR2I(46083100, 58577669),
            VECTOR2I(46529469, 58131300),
            VECTOR2I(47160731, 58131300),
            VECTOR2I(47607100, 58577669),
            VECTOR2I(47607100, 59208931),
            VECTOR2I(47358851, 59457180),
            VECTOR2I(48243246, 59457180),
            VECTOR2I(51171226, 56529200),
            VECTOR2I(51444774, 56529200),
            VECTOR2I(51600100, 56684526),
            VECTOR2I(52806866, 55477760),
            VECTOR2I(53080414, 55477760),
            VECTOR2I(53273840, 55671186),
            VECTOR2I(53273840, 55909946),
            VECTOR2I(53446560, 56082666),
            VECTOR2I(53446560, 56300720),
            VECTOR2I(56793893, 56300720),
            VECTOR2I(56987320, 56494147),
            VECTOR2I(56987320, 56767693),
            VECTOR2I(56793893, 56961120),
            VECTOR2I(53425854, 56961120),
            VECTOR2I(48940650, 61446323),
            VECTOR2I(48940650, 63288200),
            VECTOR2I(53939300, 63288200),
            VECTOR2I(58745000, 58482500)}));
        SHAPE_LINE_CHAIN hull({VECTOR2I(34772550, 65303350), VECTOR2I(36499850, 65303350),
                            VECTOR2I(36499850, 67030650), VECTOR2I(34772550, 67030650)});
        hull.SetClosed(true);
        pline("wa_da5_hull", hull);
        SHAPE_LINE_CHAIN out;
        LINE l2(l);
        bool ok = l2.Walkaround(hull, out, true);
        printf("wa_da5_cw=%d ", ok ? 1 : 0); pline("wa_da5_cw_out", out);
    }
    // --- Walkaround DA5b : ligne 134 pts vs hull segment vertical w=508000 ---
    {
        LINE base;
        base.SetWidth(508000);
        base.SetLayer(0);
        base.SetNet((NET_HANDLE)(intptr_t)1);
        LINE l(base, SHAPE_LINE_CHAIN({
            VECTOR2I(46345400, 63288200),
            VECTOR2I(47276426, 63288200),
            VECTOR2I(47105546, 63117320),
            VECTOR2I(46207947, 63117320),
            VECTOR2I(46014520, 62923893),
            VECTOR2I(46014520, 62650347),
            VECTOR2I(46108707, 62556160),
            VECTOR2I(45989120, 62436574),
            VECTOR2I(45989120, 62144500),
            VECTOR2I(45091550, 62144500),
            VECTOR2I(45091550, 63084350),
            VECTOR2I(43999250, 63084350),
            VECTOR2I(43999250, 62144500),
            VECTOR2I(43791994, 62144500),
            VECTOR2I(43441550, 62494944),
            VECTOR2I(43441550, 63084350),
            VECTOR2I(42852144, 63084350),
            VECTOR2I(42793774, 63142720),
            VECTOR2I(42539774, 63142720),
            VECTOR2I(40037874, 65644620),
            VECTOR2I(39743286, 65644620),
            VECTOR2I(39534980, 65436314),
            VECTOR2I(39534980, 65141726),
            VECTOR2I(41533986, 63142720),
            VECTOR2I(39768273, 63142720),
            VECTOR2I(39776280, 63150727),
            VECTOR2I(39776280, 63424273),
            VECTOR2I(39662863, 63537690),
            VECTOR2I(39776280, 63651107),
            VECTOR2I(39776280, 63924653),
            VECTOR2I(39698474, 64002459),
            VECTOR2I(39826400, 64130385),
            VECTOR2I(39826400, 64446015),
            VECTOR2I(39603215, 64669200),
            VECTOR2I(39014400, 64669200),
            VECTOR2I(39014400, 65161831),
            VECTOR2I(38721127, 65455104),
            VECTOR2I(39034600, 65768576),
            VECTOR2I(39034600, 66242024),
            VECTOR2I(38699824, 66576800),
            VECTOR2I(38226376, 66576800),
            VECTOR2I(37891600, 66242024),
            VECTOR2I(37891600, 65768576),
            VECTOR2I(38051976, 65608200),
            VECTOR2I(37936769, 65608200),
            VECTOR2I(37657369, 65328800),
            VECTOR2I(37328600, 65328800),
            VECTOR2I(36786700, 64786900),
            VECTOR2I(36786700, 64387100),
            VECTOR2I(37043020, 64130780),
            VECTOR2I(35786611, 64130780),
            VECTOR2I(35973900, 64318069),
            VECTOR2I(35973900, 64949331),
            VECTOR2I(35527531, 65395700),
            VECTOR2I(34896269, 65395700),
            VECTOR2I(34449900, 64949331),
            VECTOR2I(34449900, 64318069),
            VECTOR2I(34637189, 64130780),
            VECTOR2I(34000706, 64130780),
            VECTOR2I(31490800, 61620874),
            VECTOR2I(31490800, 61347326),
            VECTOR2I(31684226, 61153900),
            VECTOR2I(31957774, 61153900),
            VECTOR2I(34028250, 63224376),
            VECTOR2I(34142925, 63109700),
            VECTOR2I(37051169, 63109700),
            VECTOR2I(36842700, 62901231),
            VECTOR2I(36842700, 62269969),
            VECTOR2I(37289069, 61823600),
            VECTOR2I(37920331, 61823600),
            VECTOR2I(38301331, 62204600),
            VECTOR2I(38397400, 62204600),
            VECTOR2I(38397400, 62130385),
            VECTOR2I(38620585, 61907200),
            VECTOR2I(39603215, 61907200),
            VECTOR2I(39826400, 62130385),
            VECTOR2I(39826400, 62431520),
            VECTOR2I(42245186, 62431520),
            VECTOR2I(42265506, 62411200),
            VECTOR2I(41790500, 61936194),
            VECTOR2I(41790500, 59411073),
            VECTOR2I(41782493, 59419080),
            VECTOR2I(41508947, 59419080),
            VECTOR2I(41315520, 59225653),
            VECTOR2I(41315520, 54813707),
            VECTOR2I(41508947, 54620280),
            VECTOR2I(41782493, 54620280),
            VECTOR2I(41975920, 54813707),
            VECTOR2I(41975920, 57569456),
            VECTOR2I(42214176, 57331200),
            VECTOR2I(42687624, 57331200),
            VECTOR2I(42996098, 57639674),
            VECTOR2I(43368071, 57267700),
            VECTOR2I(43946729, 57267700),
            VECTOR2I(44063800, 57384771),
            VECTOR2I(44063800, 54933827),
            VECTOR2I(44257227, 54740400),
            VECTOR2I(44424480, 54740400),
            VECTOR2I(44424480, 54676547),
            VECTOR2I(44617907, 54483120),
            VECTOR2I(44891453, 54483120),
            VECTOR2I(45084880, 54676547),
            VECTOR2I(45084880, 57340689),
            VECTOR2I(45246769, 57178800),
            VECTOR2I(45878031, 57178800),
            VECTOR2I(46324400, 57625169),
            VECTOR2I(46324400, 58256431),
            VECTOR2I(45878031, 58702800),
            VECTOR2I(45501440, 58702800),
            VECTOR2I(45501440, 58733280),
            VECTOR2I(46083100, 58733280),
            VECTOR2I(46083100, 58577669),
            VECTOR2I(46529469, 58131300),
            VECTOR2I(47160731, 58131300),
            VECTOR2I(47607100, 58577669),
            VECTOR2I(47607100, 59208931),
            VECTOR2I(47358851, 59457180),
            VECTOR2I(48516793, 59457180),
            VECTOR2I(48672120, 59612507),
            VECTOR2I(52806866, 55477760),
            VECTOR2I(53080414, 55477760),
            VECTOR2I(53273840, 55671186),
            VECTOR2I(53273840, 55909946),
            VECTOR2I(53446560, 56082666),
            VECTOR2I(53446560, 56300720),
            VECTOR2I(56793893, 56300720),
            VECTOR2I(56987320, 56494147),
            VECTOR2I(56987320, 56767693),
            VECTOR2I(56793893, 56961120),
            VECTOR2I(53425854, 56961120),
            VECTOR2I(48940650, 61446323),
            VECTOR2I(48940650, 63288200),
            VECTOR2I(53939300, 63288200),
            VECTOR2I(58745000, 58482500)}));
        SHAPE_LINE_CHAIN hull({VECTOR2I(36786700, 64306801), VECTOR2I(37069401, 64024100), VECTOR2I(37469199, 64024100), VECTOR2I(37751900, 64306801), VECTOR2I(37751900, 65798799), VECTOR2I(37469199, 66081500), VECTOR2I(37069401, 66081500), VECTOR2I(36786700, 65798799)});
        hull.SetClosed(true);
        pline("wa_da5b_hull", hull);
        SHAPE_LINE_CHAIN out;
        LINE l2(l);
        bool ok = l2.Walkaround(hull, out, true);
        printf("wa_da5b_cw=%d ", ok ? 1 : 0); pline("wa_da5b_cw_out", out);
    }
    // --- Walkaround DA5c : ligne 62 pts vs hull segment vertical (43144320,59088880)-(43144320,62289280) w=254000 ---
    {
        LINE base;
        base.SetWidth(254000);
        base.SetLayer(0);
        base.SetNet((NET_HANDLE)(intptr_t)1);
        LINE l(base, SHAPE_LINE_CHAIN({
            VECTOR2I(46345400, 63288200),
            VECTOR2I(47276426, 63288200),
            VECTOR2I(47105546, 63117320),
            VECTOR2I(46207947, 63117320),
            VECTOR2I(46014520, 62923893),
            VECTOR2I(46014520, 62650347),
            VECTOR2I(46108707, 62556160),
            VECTOR2I(45989120, 62436574),
            VECTOR2I(45989120, 62144500),
            VECTOR2I(45091550, 62144500),
            VECTOR2I(45091550, 63084350),
            VECTOR2I(43999250, 63084350),
            VECTOR2I(43999250, 62144500),
            VECTOR2I(43497406, 62144500),
            VECTOR2I(43441550, 62088644),
            VECTOR2I(43441550, 63084350),
            VECTOR2I(42852144, 63084350),
            VECTOR2I(42793774, 63142720),
            VECTOR2I(42539774, 63142720),
            VECTOR2I(40037874, 65644620),
            VECTOR2I(39743286, 65644620),
            VECTOR2I(39534980, 65436314),
            VECTOR2I(39534980, 65141726),
            VECTOR2I(41533986, 63142720),
            VECTOR2I(39298786, 63142720),
            VECTOR2I(39090480, 62934414),
            VECTOR2I(39090480, 62639826),
            VECTOR2I(39298786, 62431520),
            VECTOR2I(42245186, 62431520),
            VECTOR2I(42265506, 62411200),
            VECTOR2I(41790500, 61936194),
            VECTOR2I(41790500, 58941586),
            VECTOR2I(41998806, 58733280),
            VECTOR2I(42293394, 58733280),
            VECTOR2I(42501700, 58941586),
            VECTOR2I(42501700, 61641606),
            VECTOR2I(42852144, 61992050),
            VECTOR2I(43344956, 61992050),
            VECTOR2I(43289100, 61936194),
            VECTOR2I(43289100, 61641606),
            VECTOR2I(43497406, 61433300),
            VECTOR2I(43999250, 61433300),
            VECTOR2I(43999250, 60342050),
            VECTOR2I(45091550, 60342050),
            VECTOR2I(45091550, 61433300),
            VECTOR2I(46022527, 61433300),
            VECTOR2I(46014520, 61425293),
            VECTOR2I(46014520, 61151747),
            VECTOR2I(46127937, 61038330),
            VECTOR2I(46014520, 60924913),
            VECTOR2I(46014520, 60651367),
            VECTOR2I(46207947, 60457940),
            VECTOR2I(48684433, 60457940),
            VECTOR2I(48839760, 60613266),
            VECTOR2I(53152306, 56300720),
            VECTOR2I(53425854, 56300720),
            VECTOR2I(53619280, 56494146),
            VECTOR2I(53619280, 56767694),
            VECTOR2I(48940650, 61446323),
            VECTOR2I(48940650, 63288200),
            VECTOR2I(53939300, 63288200),
            VECTOR2I(58745000, 58482500)}));
        SHAPE_LINE_CHAIN hull({VECTOR2I(42788720, 58941586), VECTOR2I(42997026, 58733280), VECTOR2I(43291614, 58733280), VECTOR2I(43499920, 58941586), VECTOR2I(43499920, 62436574), VECTOR2I(43291614, 62644880), VECTOR2I(42997026, 62644880), VECTOR2I(42788720, 62436574)});
        hull.SetClosed(true);
        pline("wa_da5c_hull", hull);
        SHAPE_LINE_CHAIN out;
        LINE l2(l);
        bool ok = l2.Walkaround(hull, out, true);
        printf("wa_da5c_cw=%d ", ok ? 1 : 0); pline("wa_da5c_cw_out", out);
    }
    // --- wa_da5d : walk DA5 #785 ---
    {
        LINE ld;
        ld.SetWidth(203200);
        ld.SetLayer(0);
        ld.SetNet((NET_HANDLE)(intptr_t)1);
        ld.SetShape(SHAPE_LINE_CHAIN({VECTOR2I(46345400, 63288200), VECTOR2I(47276426, 63288200), VECTOR2I(48326427, 64338200), VECTOR2I(50835174, 64338200), VECTOR2I(51841400, 63331974), VECTOR2I(51841400, 63288200), VECTOR2I(52179896, 63288200), VECTOR2I(50977492, 64490604), VECTOR2I(48263298, 64490604), VECTOR2I(47230373, 63457680), VECTOR2I(46207947, 63457680), VECTOR2I(46014520, 63651107), VECTOR2I(46014520, 63924653), VECTOR2I(46127937, 64038070), VECTOR2I(46014520, 64151487), VECTOR2I(46014520, 64425033), VECTOR2I(46127937, 64538450), VECTOR2I(46014520, 64651867), VECTOR2I(46014520, 64925413), VECTOR2I(46207947, 65118840), VECTOR2I(47101373, 65118840), VECTOR2I(47294800, 64925413), VECTOR2I(47294800, 64651867), VECTOR2I(47208703, 64565770), VECTOR2I(47306610, 64467863), VECTOR2I(47989751, 65151004), VECTOR2I(51251040, 65151004), VECTOR2I(53029950, 63372094), VECTOR2I(53029950, 63941476), VECTOR2I(51882490, 65088936), VECTOR2I(51882490, 65362484), VECTOR2I(52075916, 65555910), VECTOR2I(52349464, 65555910), VECTOR2I(52699750, 65205624), VECTOR2I(52699750, 65908476), VECTOR2I(52603404, 66004822), VECTOR2I(52603404, 66278370), VECTOR2I(52699750, 66374716), VECTOR2I(52699750, 66389650), VECTOR2I(52714684, 66389650), VECTOR2I(52796830, 66471796), VECTOR2I(53070378, 66471796), VECTOR2I(53152524, 66389650), VECTOR2I(54427050, 66389650), VECTOR2I(54427050, 65129324), VECTOR2I(55168792, 64387581), VECTOR2I(55168792, 62382732), VECTOR2I(57433570, 60117954), VECTOR2I(57433570, 59844406), VECTOR2I(57408332, 59819168), VECTOR2I(57914340, 59313160), VECTOR2I(58881773, 59313160), VECTOR2I(59075200, 59119733), VECTOR2I(59075200, 58846187), VECTOR2I(58881773, 58652760), VECTOR2I(58574740, 58652760), VECTOR2I(58745000, 58482500)}));
        SHAPE_LINE_CHAIN hulld({VECTOR2I(46634400, 64925414), VECTOR2I(46634400, 64651866), VECTOR2I(46827826, 64458440), VECTOR2I(47101374, 64458440), VECTOR2I(48647756, 66004822), VECTOR2I(48647756, 66278370), VECTOR2I(48454330, 66471796), VECTOR2I(48180782, 66471796)});
        hulld.SetClosed(true);
        pline("wa_da5d_hull", hulld);
        SHAPE_LINE_CHAIN outd;
        bool okd = ld.Walkaround(hulld, outd, false);
        printf("wa_da5d_ccw=%d ", okd ? 1 : 0); pline("wa_da5d_ccw_out", outd);
        okd = ld.Walkaround(hulld, outd, true);
        printf("wa_da5d_cw=%d ", okd ? 1 : 0); pline("wa_da5d_cw_out", outd);
    }
    // --- primitives shove : NearestPoint / Distance / PointInsideTracker / TestSegmentHit / CompareGeometry ---
    {
        SEG s(VECTOR2I(0, 0), VECTOR2I(10000000, 0), 200000);
        VECTOR2I np = s.NearestPoint(VECTOR2I(3000000, 4000000));
        printf("shv_seg_nearest=%d,%d\n", np.x, np.y);
        printf("shv_seg_dist=%d\n", s.Distance(VECTOR2I(3000000, 4000000)));
        SHAPE_LINE_CHAIN c({VECTOR2I(0,0), VECTOR2I(10000000,0), VECTOR2I(10000000,10000000)});
        VECTOR2I cp = c.NearestPoint(VECTOR2I(12000000, 3000000), true);
        printf("shv_chain_nearest=%d,%d\n", cp.x, cp.y);
        SHAPE_LINE_CHAIN::POINT_INSIDE_TRACKER tr(VECTOR2I(5000000, 5000000));
        SHAPE_LINE_CHAIN poly({VECTOR2I(0,0), VECTOR2I(10000000,0), VECTOR2I(10000000,10000000), VECTOR2I(0,10000000)});
        tr.AddPolyline(poly);
        printf("shv_inside=%d\n", tr.IsInside() ? 1 : 0);
        SHAPE_LINE_CHAIN::POINT_INSIDE_TRACKER tr2(VECTOR2I(15000000, 5000000));
        tr2.AddPolyline(poly);
        printf("shv_outside=%d\n", tr2.IsInside() ? 1 : 0);
        printf("shv_tsh=%d\n", TestSegmentHit(VECTOR2I(5000000, 1), VECTOR2I(0,0), VECTOR2I(10000000,0), 0) ? 1 : 0);
        SHAPE_LINE_CHAIN g({VECTOR2I(0,0), VECTOR2I(5000000,0), VECTOR2I(10000000,0)});
        SHAPE_LINE_CHAIN h({VECTOR2I(0,0), VECTOR2I(10000000,0)});
        printf("shv_cmpgeom=%d\n", g.CompareGeometry(h, false, 0) ? 1 : 0);
    }
    // --- NODE::AssembleLine (deux segments chaînés par joint) ---
    {
        MOCK_IFACE iface4;
        ROUTER router4;
        router4.SetInterface(&iface4);
        PNS::g_oracleInstance = &router4;
        NODE& w4 = *router4.GetWorld();
        w4.SetMaxClearance(100000000);
        w4.SetRuleResolver(&iface4.m_resolver);
        SEGMENT* s1 = new SEGMENT(SEG(VECTOR2I(0,0), VECTOR2I(10000000,0)), (NET_HANDLE)(intptr_t)5);
        s1->SetWidth(200000);
        s1->SetLayers(PNS_LAYER_RANGE(0));
        SEGMENT* s2 = new SEGMENT(SEG(VECTOR2I(10000000,0), VECTOR2I(10000000,10000000)), (NET_HANDLE)(intptr_t)5);
        s2->SetWidth(200000);
        s2->SetLayers(PNS_LAYER_RANGE(0));
        w4.AddRaw(s1);
        w4.AddRaw(s2);
        w4.FinalizeBulkAdd();
        int idx = -1;
        LINE al = w4.AssembleLine(s1, &idx, true);
        printf("assemble_idx=%d ", idx);
        pline("assemble_line", al.CLine());
    }
    // --- SHOVE : ShoveObstacleLine / checkShoveDirection (mini-cas croix) ---
    {
        MOCK_IFACE iface3;
        ROUTER router3;
        router3.SetInterface(&iface3);
        PNS::g_oracleInstance = &router3;
        NODE& world3 = *router3.GetWorld();
        world3.SetMaxClearance(100000000);
        world3.SetRuleResolver(&iface3.m_resolver);
        PNS::SHOVE shove(&world3, &router3);
        // cur : segment vertical (10,5)->(10,15) w=0.2 net 1
        LINE cur;
        cur.SetWidth(200000);
        cur.SetLayer(0);
        cur.SetNet((NET_HANDLE)(intptr_t)1);
        cur.SetShape(SHAPE_LINE_CHAIN({VECTOR2I(10000000, 5000000), VECTOR2I(10000000, 15000000)}));
        // obstacle : segment horizontal (5,10)->(15,10) w=0.2 net 2
        LINE obstacle;
        obstacle.SetWidth(200000);
        obstacle.SetLayer(0);
        obstacle.SetNet((NET_HANDLE)(intptr_t)2);
        obstacle.SetShape(SHAPE_LINE_CHAIN({VECTOR2I(5000000, 10000000), VECTOR2I(15000000, 10000000)}));
        LINE result(obstacle);
        bool ok = shove.ShoveObstacleLine(cur, obstacle, result);
        printf("shove_obs=%d ", ok ? 1 : 0);
        pline("shove_obs_out", result.CLine());
    }
    // --- OPTIMIZER::mergeObtuse (chemin avec un coin obtus) ---
    {
        MOCK_IFACE iface5;
        ROUTER router5;
        router5.SetInterface(&iface5);
        PNS::g_oracleInstance = &router5;
        NODE& w5 = *router5.GetWorld();
        w5.SetMaxClearance(100000000);
        w5.SetRuleResolver(&iface5.m_resolver);
        LINE l;
        l.SetWidth(200000);
        l.SetLayer(0);
        l.SetNet((NET_HANDLE)(intptr_t)1);
        // coin obtus : (0,0)->(10M,0)->(12M,5M)->(20M,5M)
        l.SetShape(SHAPE_LINE_CHAIN({VECTOR2I(0,0), VECTOR2I(10000000,0), VECTOR2I(12000000,5000000), VECTOR2I(20000000,5000000)}));
        bool ch = PNS::OPTIMIZER::Optimize(&l, PNS::OPTIMIZER::MERGE_OBTUSE, &w5);
        printf("merge_obtuse=%d ", ch ? 1 : 0);
        pline("merge_obtuse_out", l.CLine());
    }
    // --- LongestCoveringSegment ---
    {
        SEG a(VECTOR2I(0,0), VECTOR2I(10000000,0));
        SEG b(VECTOR2I(0,5000000), VECTOR2I(10000000,5000000));
        SEG l = LongestCoveringSegment(a, b);
        printf("longest=(%d,%d)->(%d,%d)\n", l.A.x, l.A.y, l.B.x, l.B.y);
    }
    return 0;
}
