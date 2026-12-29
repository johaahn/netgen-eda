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
    return 0;
}
