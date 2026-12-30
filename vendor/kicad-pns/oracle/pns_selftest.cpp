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
