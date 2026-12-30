// Oracle PNS : driver autonome du cœur solveur KiCad (GPL) pour comparaison
// bit-exact avec le port Rust. Entrée/sortie JSON en entiers nm.
//   echo '<json>' | ./pns_oracle
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include <router/pns_node.h>
#include <router/pns_utils.h>
#include <router/pns_line.h>
#include <router/pns_segment.h>
#include <router/pns_via.h>
#define private public
#include <router/pns_line_placer.h>
#undef private
#include <router/pns_shove.h>
#include <router/pns_debug_decorator.h>
#include <router/pns_optimizer.h>
#include <router/pns_router.h>
#include <router/pns_solid.h>
#include <router/pns_joint.h>
#include <router/pns_dragger.h>
#include <router/pns_placement_algo.h>
#include <geometry/shape_poly_set.h>
#include <geometry/shape_rect.h>
#include <geometry/shape_segment.h>
#include <geometry/shape_circle.h>
#include <geometry/shape_simple.h>

using namespace PNS;
namespace PNS { extern ROUTER* g_oracleInstance; }

// ---------------- mini JSON ----------------
struct JV {
    enum T { N, S, B, A, O, Z } t = Z;
    double num = 0;
    std::string str;
    bool b = false;
    std::vector<JV> arr;
    std::map<std::string, JV> obj;
    const JV& operator[](const std::string& k) const {
        static JV null;
        auto it = obj.find(k);
        return it == obj.end() ? null : it->second;
    }
    const JV& operator[](size_t i) const { static const JV null; return i < arr.size() ? arr[i] : null; }
    double f(const std::string& k, double d = 0) const { return (*this)[k].t == N ? (*this)[k].num : d; }
};
struct JP {
    const char* p;
    void ws() { while (*p == ' ' || *p == '\n' || *p == '\t' || *p == '\r') p++; }
    JV parse() {
        ws();
        JV v;
        if (*p == '{') {
            v.t = JV::O; p++;
            ws();
            while (*p && *p != '}') {
                JV k = parse();
                ws();
                if (*p == ':') p++;
                v.obj[k.str] = parse();
                ws();
                if (*p == ',') p++;
                ws();
            }
            if (*p == '}') p++;
        } else if (*p == '[') {
            v.t = JV::A; p++;
            ws();
            while (*p && *p != ']') {
                v.arr.push_back(parse());
                ws();
                if (*p == ',') p++;
                ws();
            }
            if (*p == ']') p++;
        } else if (*p == '"') {
            v.t = JV::S; p++;
            while (*p && *p != '"') { if (*p == '\\') p++; v.str += *p++; }
            if (*p == '"') p++;
        } else if (!strncmp(p, "true", 4)) { v.t = JV::B; v.b = true; p += 4; }
        else if (!strncmp(p, "false", 5)) { v.t = JV::B; v.b = false; p += 5; }
        else if (!strncmp(p, "null", 4)) { v.t = JV::Z; p += 4; }
        else {
            v.t = JV::N;
            char* e = nullptr;
            v.num = strtod(p, &e);
            p = e;
        }
        return v;
    }
};

// ---------------- mocks ----------------
static int g_clearance = 200000; // nm

class SIMPLE_RULE_RESOLVER : public RULE_RESOLVER {
public:
    int Clearance(const ITEM* aA, const ITEM* aB, bool) override {
        if (aA && aB && aA->Net() && aA->Net() == aB->Net())
            return 0;
        return g_clearance;
    }
    NET_HANDLE DpCoupledNet(NET_HANDLE) override { return nullptr; }
    int DpNetPolarity(NET_HANDLE) override { return 0; }
    bool DpNetPair(const ITEM*, NET_HANDLE&, NET_HANDLE&) override { return false; }
    int NetCode(NET_HANDLE) override { return 0; }
    wxString NetName(NET_HANDLE) override { return wxString(); }
    bool IsInNetTie(const ITEM*) override { return false; }
    bool IsNetTieExclusion(const ITEM*, const VECTOR2I&, const ITEM*) override { return false; }
    bool IsDrilledHole(const ITEM*) override { return false; }
    bool IsNonPlatedSlot(const ITEM*) override { return false; }
    bool IsKeepout(const ITEM*, const ITEM*, bool*) override { return false; }
    bool QueryConstraint(CONSTRAINT_TYPE, const ITEM*, const ITEM*, int, CONSTRAINT*) override { return false; }
};

class DBG : public DEBUG_DECORATOR {
public:
    DBG() { SetDebugEnabled(getenv("PNS_VERBOSE") != nullptr); }
    void Message(const wxString& msg, const SRC_LOCATION_INFO& = SRC_LOCATION_INFO()) override {
        fprintf(stderr, "PNS: %s\n", msg.c_str());
    }
    void AddItem( const ITEM* aItem, const KIGFX::COLOR4D&, int = 0, const wxString& aName = wxT(""), const SRC_LOCATION_INFO& = SRC_LOCATION_INFO()) override {
        if (!IsDebugEnabled()) return;
        const LINE* l = dynamic_cast<const LINE*>(aItem);
        if (l && (aName.find("initial") != std::string::npos || aName.find("walk") != std::string::npos || aName.find("wf-result") != std::string::npos || aName.find("head") != std::string::npos || aName.find("current") != std::string::npos)) {
            fprintf(stderr, "TRACE %s:", aName.c_str());
            for (int i = 0; i < l->CLine().PointCount(); i++)
                fprintf(stderr, " (%d,%d)", l->CLine().CPoint(i).x, l->CLine().CPoint(i).y);
            fprintf(stderr, "\n");
        } else if (aName.find("col-item") != std::string::npos) {
            const SHAPE* sh = aItem->Shape(0);
            fprintf(stderr, "TRACE %s kind=%d net=%d anchor=(%d,%d) bbox=(%d,%d)-(%d,%d)\n", aName.c_str(),
                    (int)aItem->Kind(), (int)(intptr_t)aItem->Net(), aItem->Anchor(0).x, aItem->Anchor(0).y,
                    sh->BBox().GetLeft(), sh->BBox().GetTop(), sh->BBox().GetRight(), sh->BBox().GetBottom());
        } else if (aName.find("hull") != std::string::npos) {
            fprintf(stderr, "TRACE %s kind=%d anchor=(%d,%d)\n", aName.c_str(),
                    (int)aItem->Kind(), aItem->Anchor(0).x, aItem->Anchor(0).y);
        }
    }
    void AddShape( const SHAPE* aShape, const KIGFX::COLOR4D&, int = 0, const wxString& aName = wxT(""), const SRC_LOCATION_INFO& = SRC_LOCATION_INFO()) override {
        if (!IsDebugEnabled() || (aName.find("initial") == std::string::npos && aName.find("wh-result") == std::string::npos && aName.find("hug-target-line") == std::string::npos && aName.find("hull") == std::string::npos)) return;
        const SHAPE_LINE_CHAIN* lc = dynamic_cast<const SHAPE_LINE_CHAIN*>(aShape);
        if (!lc) return;
        fprintf(stderr, "SHAPE %s:", aName.c_str());
        for (int i = 0; i < lc->PointCount(); i++)
            fprintf(stderr, " (%d,%d)", lc->CPoint(i).x, lc->CPoint(i).y);
        fprintf(stderr, "\n");
    }
};
class MOCK_IFACE : public ROUTER_IFACE {
public:
    SIMPLE_RULE_RESOLVER m_resolver;
    DBG m_dbg;
    void SyncWorld(NODE*) override {}
    void AddItem(ITEM*) override {}
    void UpdateItem(ITEM*) override {}
    void RemoveItem(ITEM*) override {}
    bool IsAnyLayerVisible(const PNS_LAYER_RANGE&) const override { return true; }
    bool IsItemVisible(const ITEM*) const override { return true; }
    bool IsFlashedOnLayer(const ITEM*, int) const override { return true; }
    bool IsFlashedOnLayer(const ITEM*, const PNS_LAYER_RANGE&) const override { return true; }
    bool IsPNSCopperLayer(int) const override { return true; }
    void DisplayPathLine(const SHAPE_LINE_CHAIN&, int) override {}
    void DisplayRatline(const SHAPE_LINE_CHAIN&, NET_HANDLE) override {}
    void DisplayItem(const ITEM*, int, bool = false, int = 0) override {}
    bool ImportSizes(SIZES_SETTINGS&, ITEM*, int, NET_HANDLE, VECTOR2D) override { return false; }
    long long CalculateRoutedPathLength(const ITEM_SET&, const SOLID*, const SOLID*, const NETCLASS*) override { return 0; }
    int64_t CalculateRoutedPathDelay(const ITEM_SET&, const SOLID*, const SOLID*, const NETCLASS*) override { return 0; }
    int64_t CalculateLengthForDelay(int64_t, int, bool, int, int, const NETCLASS*) override { return 0; }
    int64_t CalculateDelayForShapeLineChain(const SHAPE_LINE_CHAIN&, int, bool, int, int, const NETCLASS*) override { return 0; }
    bool GetSignalAggregate(NET_HANDLE, NET_HANDLE, long long&, long long&) const override { return false; }
    void HideItem(ITEM*) override {}
    void Commit() override {}
    int StackupHeight(int, int) const override { return 0; }
    void EraseView() override {}
    int GetNetCode(NET_HANDLE) const override { return 0; }
    wxString GetNetName(NET_HANDLE) const override { return wxString(); }
    void UpdateNet(NET_HANDLE) override {}
    NET_HANDLE GetOrphanedNetHandle() override { return nullptr; }
    NODE* GetWorld() const override { return nullptr; }
    RULE_RESOLVER* GetRuleResolver() override { return &m_resolver; }
    DEBUG_DECORATOR* GetDebugDecorator() override { return &m_dbg; }
    PCB_LAYER_ID GetBoardLayerFromPNSLayer(int aLayer) const override { return (PCB_LAYER_ID)aLayer; }
    int GetPNSLayerFromBoardLayer(PCB_LAYER_ID aLayer) const override { return (int)aLayer; }
};

// Stub du ROUTER (le solveur est le vrai code KiCad ; seul l'orchestrateur UI
// est stubbé — il n'intervient pas dans la géométrie produite).
namespace PNS {
ROUTER::ROUTER() { m_iface = nullptr; m_settings = new ROUTING_SETTINGS(nullptr, "oracle"); m_world = std::make_unique<NODE>(); }
ROUTER::~ROUTER() { delete m_settings; /* m_world leaké : items encore référencés */ }
void ROUTER::SetInterface(ROUTER_IFACE* aIface) { m_iface = aIface; }
}

static VECTOR2I jv2(const JV& v) { return VECTOR2I((int)v[0].num, (int)v[1].num); }

static std::string run_jobs(JV& in);
extern "C" const char* pns_route_json(const char* jsonIn) {
    // buffer statique de sortie (l'oracle est mono-thread)
    static std::string outBuf;
    std::string input(jsonIn);
    JP jp{input.c_str()};
    JV in = jp.parse();
    std::string out = run_jobs(in);
    outBuf = out;
    return outBuf.c_str();
}

static std::map<std::string, int> g_netIds;
static int net_id(const std::string& name) {
    auto it = g_netIds.find(name);
    if (it != g_netIds.end()) return it->second;
    int id = (int)g_netIds.size() + 1;
    g_netIds[name] = id;
    return id;
}

static std::string run_jobs(JV& in) {

    g_netIds.clear();
    g_clearance = (int)in["clearance_nm"].num;
    int nLayers = (int)in["board"]["layers"].num;
    if (nLayers < 1) nLayers = 2;

    MOCK_IFACE iface;
    ROUTER router;
    router.SetInterface(&iface);
    PNS::g_oracleInstance = &router;

    std::string out = "{\"jobs\":[";
    bool firstJob = true;
    for (const JV& job : in["jobs"].arr) {
        std::string netName = job["net"].str.empty() ? std::to_string((int)job["net"].num) : job["net"].str;
        NET_HANDLE net = (NET_HANDLE)(intptr_t)net_id(netName);
        int width = (int)job["width_nm"].num;
        int viaD = (int)job["via_diam_nm"].num;
        int viaDrill = (int)job["via_drill_nm"].num;
        int layer = (int)job["layer"].num;
        VECTOR2I start = jv2(job["start"]);
        VECTOR2I goal = jv2(job["goal"]);

        NODE& world = *router.GetWorld();
        world.SetMaxClearance(100000000);
        world.SetRuleResolver(&iface.m_resolver);

        world.BeginBulkAdd();
        std::vector<ITEM*> keep;  // leak volontaire : l'oracle est éphémère
        for (const JV& ob : in["obstacles"].arr) {
            std::string oname = ob["net"].str.empty() ? std::to_string((int)ob["net"].num) : ob["net"].str;
            if (oname == netName)
                continue;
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
                    // pad rect tourné : SHAPE_SIMPLE avec polygone rect OBB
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
                if (pth)
                    it->SetLayers(PNS_LAYER_RANGE(0, nLayers - 1));
                else
                    it->SetLayers(PNS_LAYER_RANGE(l));

            } else {
                continue;
            }
            keep.push_back(it);
            world.AddRaw(it);
        }

        world.FinalizeBulkAdd();


        // pads d'ancrage start/goal (SOLID du net routé)
        SOLID* startPad = new SOLID();
        startPad->SetShape(new SHAPE_CIRCLE(start, 500000));
        startPad->SetNet(net);
        startPad->SetLayers(PNS_LAYER_RANGE(0, nLayers - 1)); // ancrage full-stack
        SOLID* goalPad = new SOLID();
        goalPad->SetShape(new SHAPE_CIRCLE(goal, 500000));
        goalPad->SetNet(net);
        goalPad->SetLayers(PNS_LAYER_RANGE(0, nLayers - 1));
        keep.push_back(startPad);
        keep.push_back(goalPad);
        world.AddRaw(startPad);
        world.AddRaw(goalPad);

        if (getenv("PNS_PROBE")) {
            // sonde : reproduit le premier NearestObstacle du walkaround sur la ligne initiale mitrée
            DIRECTION_45 dir;
            SHAPE_LINE_CHAIN init = dir.BuildInitialTrace(start, goal);
            LINE probeLine;
            probeLine.SetLayer((int)job["layer"].num);
            probeLine.SetWidth((int)job["width_nm"].num);
            probeLine.SetNet(net);
            probeLine.SetShape(init);
            COLLISION_SEARCH_OPTIONS opts;
            opts.m_kindMask = ITEM::ANY_T;
            opts.m_useClearanceEpsilon = false;
            opts.m_hullRoundingTolerance = 5;
            fprintf(stderr, "PROBE init:");
            for (int i = 0; i < init.PointCount(); i++)
                fprintf(stderr, " (%d,%d)", init.CPoint(i).x, init.CPoint(i).y);
            fprintf(stderr, "\n");
            // liste des obstacles en collision avec chaque segment + leur hull-dist
            {
                NODE::OBSTACLES obstacleSet;
                for (int i = 0; i < probeLine.CLine().SegmentCount(); i++) {
                    SEGMENT s(probeLine, probeLine.CLine().CSegment(i));
                    world.QueryColliding(&s, obstacleSet, opts);
                }
                fprintf(stderr, "PROBE colliding count=%d\n", (int)obstacleSet.size());
                for (auto& o : obstacleSet) {
                    int clr = world.GetClearance(o.m_item, &probeLine, false, opts) + probeLine.Width() / 2;
                    const SHAPE_LINE_CHAIN& h = world.GetRuleResolver()->HullCache(o.m_item, clr, 0, probeLine.Layer());
                    std::vector<SHAPE_LINE_CHAIN::INTERSECTION> ips;
                    HullIntersection(h, probeLine.CLine(), ips);
                    int bestd = INT_MAX;
                    for (auto& ip : ips) {
                        int d = probeLine.CLine().PathLength(ip.p, ip.index_their);
                        if (ip.valid && d < bestd) bestd = d;
                        if (getenv("PNS_PROBE2"))
                            fprintf(stderr, "  ip p=(%d,%d) it=%d io=%d ct=%d co=%d valid=%d d=%d\n",
                                    ip.p.x, ip.p.y, ip.index_their, ip.index_our,
                                    ip.is_corner_their, ip.is_corner_our, ip.valid?1:0, d);
                    }
                    const SHAPE* sh = o.m_item->Shape(probeLine.Layer());
                    fprintf(stderr, "PROBE coll kind=%d net=%d hulldist=%d bbox=(%d,%d)-(%d,%d)\n",
                            (int)o.m_item->Kind(), (int)(intptr_t)o.m_item->Net(), bestd,
                            sh->BBox().GetLeft(), sh->BBox().GetTop(), sh->BBox().GetRight(), sh->BBox().GetBottom());
                }
            }
            auto obs = world.NearestObstacle(&probeLine, opts);
            if (obs) {
                const SHAPE* sh = obs->m_item->Shape((int)job["layer"].num);
                fprintf(stderr, "PROBE nearest kind=%d net=%d distFirst=%d bbox=(%d,%d)-(%d,%d)\n",
                        (int)obs->m_item->Kind(), (int)(intptr_t)obs->m_item->Net(), obs->m_distFirst,
                        sh->BBox().GetLeft(), sh->BBox().GetTop(), sh->BBox().GetRight(), sh->BBox().GetBottom());
            } else {
                fprintf(stderr, "PROBE nearest NONE\n");
            }
        }
        LINE_PLACER placer(&router);
        placer.SetDebugDecorator(&iface.m_dbg);
        std::string mode = job["mode"].str.empty() ? "walk" : job["mode"].str;
        placer.Settings().SetMode(mode == "shove" ? PNS::RM_Shove : PNS::RM_Walkaround);
        placer.setWorld(&world);
        SIZES_SETTINGS sizes;
        sizes.SetTrackWidth(width);
        sizes.SetViaDiameter(viaD);
        sizes.SetViaDrill(viaDrill);
        placer.UpdateSizes(sizes);
        placer.SetLayer(layer);
        bool stOk = placer.Start(start, startPad);
        int viaLayer = (int)job["via_layer"].num;
        if (stOk && viaLayer >= 0 && viaLayer != layer)
            stOk = placer.SetLayer(viaLayer);  // pose un via au point courant
        if (stOk) stOk = placer.Move(goal, goalPad);
        LINE outLine = placer.Trace();
        world.KillChildren();

        if (!firstJob) out += ",";
        firstJob = false;
        out += "{\"net\":\"" + netName + "\""
             + ",\"status\":" + std::to_string(stOk ? 0 : 1)
             + ",\"segments\":[";
        bool fs = true;
        const SHAPE_LINE_CHAIN& cl = outLine.CLine();
        for (int si = 0; si < cl.SegmentCount(); si++) {
            const SEG s = cl.CSegment(si);
            if (s.A == s.B) continue;  // segment nul = echec de route, pas un trace
            if (!fs) out += ",";
            fs = false;
            char buf[160];
            snprintf(buf, sizeof buf, "[%d,%d,%d,%d,%d,%d]", s.A.x, s.A.y, s.B.x, s.B.y,
                     (int)outLine.Layers().Start(), outLine.Width());
            out += buf;
        }
        out += "],\"vias\":[";
        bool viaSynth = (int)outLine.Layers().Start() != layer;
        if (viaSynth) {
            char buf[120];
            snprintf(buf, sizeof buf, "[%d,%d,%d,%d]", start.x, start.y, layer, (int)outLine.Layers().Start());
            out += buf;
        }
        bool fv = !viaSynth;
        std::vector<JOINT*> joints;
        world.QueryJoints(BOX2I(VECTOR2I(-100000000, -100000000), VECTOR2I(200000000, 200000000)), joints);
        for (JOINT* j : joints) {
            if (j->Net() != net) continue;
            VIA* v = j->Via();
            if (!v) continue;
            if (!fv) out += ",";
            fv = false;
            fv = false;
            char buf[120];
            snprintf(buf, sizeof buf, "[%d,%d,%d,%d]", v->Pos().x, v->Pos().y,
                     v->Layers().Start(), v->Layers().End());
            out += buf;
        }
        out += "]}";
    }
    out += "]}";
    return out;
}

int main() {
    std::stringstream ss;
    ss << std::cin.rdbuf();
    printf("%s\n", pns_route_json(ss.str().c_str()));
    return 0;
}
