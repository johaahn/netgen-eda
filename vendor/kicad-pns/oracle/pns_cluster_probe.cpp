// Sonde : charge un payload JSON (comme pns_oracle_main), construit le monde,
// exécute NearestObstacle + AssembleCluster comme WALKAROUND::singleStep et imprime
// le cluster canonique pour comparaison avec le port Rust. Ne modifie pas le vendor.
#define main pns_oracle_cli_main
#include "pns_oracle_main.cpp"
#undef main

#include <cstdio>
#include <deque>
#include <unordered_set>

static void dump_item(const char* tag, const ITEM* it) {
    const SHAPE* sh = it->Shape(0);
    BOX2I bb = sh->BBox(0);
    fprintf(stderr, "%s kind=%d net=%lld bbox=(%d,%d %dx%d)\n", tag,
            (int)it->Kind(), (long long)(intptr_t)it->Net(),
            bb.GetX(), bb.GetY(), (int)bb.GetWidth(), (int)bb.GetHeight());
}

int main(int argc, char** argv) {
    const char* path = argc > 1 ? argv[1] : "/tmp/led5_real.json";
    FILE* f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "no file\n"); return 1; }
    std::string input;
    char buf[65536];
    size_t n;
    while ((n = fread(buf, 1, sizeof buf, f)) > 0) input.append(buf, n);
    fclose(f);

    JP jp{input.c_str()};
    JV in = jp.parse();
    g_netIds.clear();
    g_clearance = (int)in["clearance_nm"].num;
    int nLayers = (int)in["board"]["layers"].num;
    if (nLayers < 1) nLayers = 2;

    MOCK_IFACE iface;
    ROUTER router;
    router.SetInterface(&iface);
    PNS::g_oracleInstance = &router;

    const JV& job = in["jobs"].arr[0];
    std::string netName = job["net"].str;
    NET_HANDLE net = (NET_HANDLE)(intptr_t)net_id(netName);
    int width = (int)job["width_nm"].num;
    int layer = (int)job["layer"].num;
    VECTOR2I start = jv2(job["start"]);
    VECTOR2I goal = jv2(job["goal"]);

    NODE& world = *router.GetWorld();
    world.SetMaxClearance(100000000);
    world.SetRuleResolver(&iface.m_resolver);
    world.BeginBulkAdd();
    std::vector<ITEM*> loaded;
    for (const JV& ob : in["obstacles"].arr) {
        std::string oname = ob["net"].str.empty() ? std::to_string((int)ob["net"].num) : ob["net"].str;
        if (oname == netName) continue;
        NET_HANDLE onh = (NET_HANDLE)(intptr_t)net_id(oname);
        std::string kind = ob["kind"].str;
        ITEM* it = nullptr;
        if (kind == "seg") {
            SEG s(jv2(ob["a"]), jv2(ob["b"]), (int)ob["w"].num);
            it = new SEGMENT(s, onh);
            static_cast<SEGMENT*>(it)->SetWidth((int)ob["w"].num);
            it->SetLayers(PNS_LAYER_RANGE((int)ob["layer"].num));
        } else if (kind == "via") {
            int lo = (int)ob["lo"].num, hi = (int)ob["hi"].num;
            it = new VIA(jv2(ob["at"]), PNS_LAYER_RANGE(lo, hi), (int)ob["diam"].num,
                         (int)ob["drill"].num, onh);
        } else if (kind == "pad") {
            bool pth = ob["pth"].t == JV::B && ob["pth"].b;
            double rot = ob["rot"].num;
            int w = (int)ob["w"].num, h = (int)ob["h"].num;
            SHAPE* sh;
            if (rot != 0.0) {
                double r = rot * M_PI / 180.0, c = cos(r), s = sin(r);
                VECTOR2I pts[4] = {
                    jv2(ob["at"]) + VECTOR2I((int)(-w / 2 * c + h / 2 * s), (int)(-w / 2 * s - h / 2 * c)),
                    jv2(ob["at"]) + VECTOR2I((int)(w / 2 * c + h / 2 * s), (int)(w / 2 * s - h / 2 * c)),
                    jv2(ob["at"]) + VECTOR2I((int)(w / 2 * c - h / 2 * s), (int)(w / 2 * s + h / 2 * c)),
                    jv2(ob["at"]) + VECTOR2I((int)(-w / 2 * c - h / 2 * s), (int)(-w / 2 * s + h / 2 * c)),
                };
                SHAPE_LINE_CHAIN ch;
                for (auto& q : pts) ch.Append(q);
                ch.SetClosed(true);
                sh = new SHAPE_POLY_SET();
                ((SHAPE_POLY_SET*)sh)->AddOutline(ch);
            } else {
                BOX2I box(jv2(ob["at"]) - VECTOR2I(w / 2, h / 2), VECTOR2I(w, h));
                sh = new SHAPE_RECT(box);
            }
            SOLID* sol = new SOLID();
            sol->SetShape(sh);
            sol->SetNet(onh);
            it = sol;
            int l = (int)ob["layer"].num;
            if (pth) it->SetLayers(PNS_LAYER_RANGE(0, nLayers - 1));
            else it->SetLayers(PNS_LAYER_RANGE(l));
        } else continue;
        loaded.push_back(it);
        world.AddRaw(it);
    }
    world.FinalizeBulkAdd();
    SOLID* startPad = new SOLID();
    startPad->SetShape(new SHAPE_CIRCLE(start, 500000));
    startPad->SetNet(net);
    startPad->SetLayers(PNS_LAYER_RANGE(0, nLayers - 1));
    SOLID* goalPad = new SOLID();
    goalPad->SetShape(new SHAPE_CIRCLE(goal, 500000));
    goalPad->SetNet(net);
    goalPad->SetLayers(PNS_LAYER_RANGE(0, nLayers - 1));
    world.AddRaw(startPad);
    world.AddRaw(goalPad);

    // ligne initiale = buildInitialLine (tail vide) : BuildInitialTrace mitered45
    LINE base;
    base.SetWidth(width);
    base.SetLayer(layer);
    base.SetNet(net);
    DIRECTION_45 d45;
    SHAPE_LINE_CHAIN l1 = d45.BuildInitialTrace(start, goal, false, DIRECTION_45::MITERED_45);
    LINE init(base, l1);
    if (getenv("PNS_PROBE_LINE")) {
        JP jp2(getenv("PNS_PROBE_LINE"));
        JV pts = jp2.parse();
        SHAPE_LINE_CHAIN ch;
        for (auto& p : pts.arr) ch.Append(VECTOR2I((int)p.arr[0].num, (int)p.arr[1].num));
        LINE init2(base, ch);
        init = init2;
        fprintf(stderr, "probe_line pts=%d first=(%d,%d) last=(%d,%d)\n", init.CLine().PointCount(),
                init.CLine().CPoint(0).x, init.CLine().CPoint(0).y,
                init.CLine().CPoint(init.CLine().PointCount()-1).x, init.CLine().CPoint(init.CLine().PointCount()-1).y);
    }

    COLLISION_SEARCH_OPTIONS opts;
    opts.m_kindMask = ITEM::ANY_T;
    opts.m_useClearanceEpsilon = false;
    opts.m_hullRoundingTolerance = 5; // HULL_ROUNDING_TOLERANCE_IU
    auto obs = world.NearestObstacle(&init, opts);
    if (!obs) { fprintf(stderr, "nearest=NONE\n"); return 0; }
    fprintf(stderr, "nearest dist=%d net=%lld kind=%d\n", obs->m_distFirst,
            (long long)(intptr_t)obs->m_item->Net(), (int)obs->m_item->Kind());
    dump_item("nearest_item", obs->m_item);

    // top-N candidats par distFirst (miroir interne de NearestObstacle)
    if (getenv("PNS_PROBE_TOP")) {
        NODE::OBSTACLES obstacleSet;
        for (int i = 0; i < init.CLine().SegmentCount(); i++) {
            SEGMENT s(init, init.CLine().CSegment(i));
            world.QueryColliding(&s, obstacleSet, opts);
        }
        std::vector<std::pair<int, const ITEM*>> cands;
        for (auto& o : obstacleSet) {
            int clr = world.GetClearance(o.m_item, &init, false, opts) + width / 2;
            const SHAPE_LINE_CHAIN& h = world.GetRuleResolver()->HullCache(o.m_item, clr, 0, layer);
            std::vector<SHAPE_LINE_CHAIN::INTERSECTION> ips;
            HullIntersection(h, init.CLine(), ips);
            int bestd = INT_MAX;
            for (auto& ip : ips) {
                if (!ip.valid) continue;
                int d = init.CLine().PathLength(ip.p, ip.index_their);
                if (d < bestd) bestd = d;
            }
            if (getenv("PNS_PROBE_IPS")) {
                const SHAPE* sh0 = o.m_item->Shape(0);
                BOX2I bb0 = sh0->BBox(0);
                if (bb0.GetX() == 57994350 && bb0.GetY() == 57334450) {
                    fprintf(stderr, "pad ips: hullpts=%d nips=%d clr=%d\n", (int)h.PointCount(), (int)ips.size(), clr);
                    for (auto& ip : ips)
                        fprintf(stderr, "  ip p=(%d,%d) it=%d io=%d ct=%d co=%d valid=%d plen=%d\n",
                                ip.p.x, ip.p.y, ip.index_their, ip.index_our,
                                ip.is_corner_their, ip.is_corner_our, ip.valid ? 1 : 0,
                                init.CLine().PathLength(ip.p, ip.index_their));
                }
            }
            cands.push_back({bestd, o.m_item});
        }
        int nzero = 0;
        for (auto& c : cands) if (c.first == 0) { nzero++; dump_item("zero", c.second); }
        fprintf(stderr, "zero_count=%d\n", nzero);
        std::sort(cands.begin(), cands.end(), [](auto& a, auto& b){ return a.first < b.first; });
        int n = atoi(getenv("PNS_PROBE_TOP"));
        for (int i = 0; i < n && i < (int)cands.size(); i++) {
            fprintf(stderr, "top%d dist=%d ", i, cands[i].first);
            dump_item("top", cands[i].second);
            if (getenv("PNS_PROBE_IPS")) {
                int clr = world.GetClearance(cands[i].second, &init, false, opts) + width / 2;
                const SHAPE_LINE_CHAIN& h = world.GetRuleResolver()->HullCache(cands[i].second, clr, 0, layer);
                std::vector<SHAPE_LINE_CHAIN::INTERSECTION> ips2;
                HullIntersection(h, init.CLine(), ips2);
                for (auto& ip : ips2)
                    fprintf(stderr, "  ip p=(%d,%d) it=%d io=%d ct=%d co=%d valid=%d plen=%d\n",
                            ip.p.x, ip.p.y, ip.index_their, ip.index_our,
                            ip.is_corner_their, ip.is_corner_our, ip.valid ? 1 : 0,
                            init.CLine().PathLength(ip.p, ip.index_their));
            }
        }
    }

    int clusterMargin = 2 * obs->m_clearance + width;
    fprintf(stderr, "clusterMargin=%d clearance=%d\n", clusterMargin, obs->m_clearance);
    PNS::TOPOLOGY topo(&world, &iface);
    auto cl = topo.AssembleCluster(obs->m_item, layer, 0.0, net, clusterMargin, 2048, true);
    fprintf(stderr, "cluster_n=%zu truncated=%d\n", cl.m_items.size(), (int)cl.m_truncated);
    for (auto* it : cl.m_items) dump_item("cl", it);

    // cluster depuis le mur gauche (0,130000000)->(0,0) layer 0
    ITEM* wallItem = nullptr;
    NODE::OBSTACLES all;
    COLLISION_SEARCH_OPTIONS aopts;
    aopts.m_kindMask = ITEM::ANY_T;
    world.QueryColliding(&init, all, aopts);
    // récupère tous les items du monde via QueryColliding sur une grosse boîte n'est pas direct ;
    // on rescanne les obstacles du payload pour retrouver le SEGMENT mur correspondant
    for (const JV& ob : in["obstacles"].arr) {
        if (ob["kind"].str == "seg" && ob["layer"].num == 0) {
            auto a = jv2(ob["a"]); auto b = jv2(ob["b"]);
            if ((a.x == 0 && a.y == 130000000 && b.x == 0 && b.y == 0)
                || (a.x == 0 && a.y == 0 && b.x == 0 && b.y == 130000000)) {
                // on ne peut pas référencer directement ; on refait un SEGMENT identique et on
                // demande le cluster depuis un item frais ajouté au monde
            }
        }
    }
    // plus simple : ajoute un nouveau SEGMENT mur et assemble depuis lui
    SEG wallSeg(VECTOR2I(0, 130000000), VECTOR2I(0, 0), 200000);
    SEGMENT* wall = new SEGMENT(wallSeg, (NET_HANDLE)(intptr_t)net_id("__BOARD__"));
    wall->SetWidth(200000);
    wall->SetLayers(PNS_LAYER_RANGE(0));
    world.AddRaw(wall);
    int wm = 2 * 200000 + width;
    auto cl2 = topo.AssembleCluster(wall, layer, 0.0, net, wm, 2048, true);
    fprintf(stderr, "wall_cluster_n=%zu truncated=%d margin=%d\n", cl2.m_items.size(), (int)cl2.m_truncated, wm);
    for (auto* it : cl2.m_items) dump_item("wcl", it);

    // QueryColliding depuis chaque item chargé, avec les opts du cluster
    COLLISION_SEARCH_OPTIONS copts;
    copts.m_differentNetsOnly = false;
    copts.SetFixedClearanceOverride(600000);
    copts.m_overrideExemptPairs = true;
    for (auto* it : loaded) {
        const SHAPE* sh = it->Shape(0);
        BOX2I bb = sh->BBox(0);
        if (bb.GetX() > 100000000) continue; // on ne regarde que le mur droit
        NODE::OBSTACLES res;
        world.QueryColliding(it, res, copts);
        fprintf(stderr, "qc from net=%lld kind=%d bbox=(%d,%d): %zu hits\n",
                (long long)(intptr_t)it->Net(), (int)it->Kind(), bb.GetX(), bb.GetY(), res.size());
        for (auto& o : res) dump_item("  hit", o.m_item);
    }
    // cluster depuis le mur gauche original (layer 0, x=0 vertical)
    for (auto* it : loaded) {
        const SHAPE* sh = it->Shape(0);
        BOX2I bb = sh->BBox(0);
        if (it->Kind() == ITEM::SEGMENT_T && bb.GetWidth() < 1000000 && bb.GetHeight() > 100000000
            && bb.GetX() < 0 && (intptr_t)it->Net() == (intptr_t)net_id("__BOARD__") && it->Layers().Start() == 0) {
            auto cl3 = topo.AssembleCluster(it, 0, 0.0, net, 600000, 2048, true);
            fprintf(stderr, "leftwall_cluster_n=%zu\n", cl3.m_items.size());
            for (auto* i2 : cl3.m_items) dump_item("lcl", i2);
        }
    }
    // BFS manuel fidèle à AssembleCluster avec trace
    {
        ITEM* start = nullptr;
        for (auto* it : loaded) {
            const SHAPE* sh = it->Shape(0);
            BOX2I bb = sh->BBox(0);
            if (it->Kind() == ITEM::SEGMENT_T && bb.GetWidth() < 1000000 && bb.GetHeight() > 100000000
                && bb.GetX() < 0 && (intptr_t)it->Net() == (intptr_t)net_id("__BOARD__") && it->Layers().Start() == 0) {
                start = it; break;
            }
        }
        COLLISION_SEARCH_OPTIONS bopts;
        bopts.m_differentNetsOnly = false;
        bopts.SetFixedClearanceOverride(600000);
        bopts.m_overrideExemptPairs = true;
        std::deque<ITEM*> pending; std::unordered_set<ITEM*> processed; std::unordered_set<ITEM*> leaves;
        pending.push_back(start);
        while (!pending.empty()) {
            ITEM* top = pending.front(); pending.pop_front();
            bool first = processed.insert(top).second;
            fprintf(stderr, "BFS top net=%lld kind=%d first=%d\n", (long long)(intptr_t)top->Net(), (int)top->Kind(), (int)first);
            NODE::OBSTACLES obstacles;
            world.QueryColliding(top, obstacles, bopts);
            for (const OBSTACLE& obs : obstacles) {
                ITEM* oi = const_cast<ITEM*>(obs.m_item);
                bool trackOnTrack = (oi->Net() != top->Net()) && oi->OfKind(ITEM::SEGMENT_T) && top->OfKind(ITEM::SEGMENT_T);
                if (trackOnTrack) { fprintf(stderr, "  skip trackOnTrack net=%lld\n", (long long)(intptr_t)oi->Net()); continue; }
                if (oi->Net() == net) { fprintf(stderr, "  skip excluded net=%lld\n", (long long)(intptr_t)oi->Net()); continue; }
                if (!oi->Layers().Overlaps(0)) { fprintf(stderr, "  skip layer net=%lld\n", (long long)(intptr_t)oi->Net()); continue; }
                bool exemptLink = iface.m_resolver.Clearance(top, oi, false) <= 0;
                fprintf(stderr, "  cand net=%lld kind=%d exempt=%d processed=%d\n", (long long)(intptr_t)oi->Net(), (int)oi->Kind(), (int)exemptLink, (int)(processed.count(oi)>0));
                if (!processed.count(oi)) {
                    processed.insert(oi);
                    if (exemptLink) leaves.insert(oi); else pending.push_back(oi);
                }
            }
        }
        fprintf(stderr, "BFS cluster size=%zu\n", processed.size());
    }
    return 0;
}
