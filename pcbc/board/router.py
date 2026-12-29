"""Routing : A* in Rust (pcbc_rust, mandatory) + orchestration connect_net.

The A* pur Python a been deleted : build required, `cd rust && cargo build --release`
then copy libpcbc_rust.so in pcbc_rust.so (see rust/build.sh).
"""

import math
from .geometry import board_grid_mm

from .drc import _seg_of, _union_touching_endpoints, _UnionFind, _pad_positions, board_rules
from .router_rust import HAS_RUST, rust_astar_route

if not HAS_RUST:
    raise ImportError(
        "pcbc_rust (extension Rust) required for routing : "
        "cd rust && cargo build --release && cp target/release/libpcbc_rust.so pcbc_rust.so"
    )


import time as _time

# Cap dur by default on EACH call of routing (A*, batch, rescue) :
# no call not exceeds 60 s, quoi that on lui request. The duration not solves not
# the problems of design — a net which not passe not in 60 s not passera not.
TIME_BUDGET_CAP_MS = 60_000

class RouteTimeout(Exception):
    """Raised when a call A* atteint the cap of time (TIME_BUDGET_CAP_MS)
    or the cap of expansions — code return specific 'timeout' of Rust."""

def _cap_budget(time_budget_ms):
    """Brings all budget requested under the cap by default of 60 s."""
    try:
        return min(float(time_budget_ms), TIME_BUDGET_CAP_MS)
    except (TypeError, ValueError):
        return TIME_BUDGET_CAP_MS

ROUTE_STATS = {"calls": 0, "timeouts": 0, "failures": 0, "ms_total": 0.0, "per_net_ms": {},
               "failed_nets": [], "expansions": 0, "per_net_exp": {}}  # [(net, raison)] : nets no routed (max_attempts or impossible)


def astar_route(state, start, goal, net=None, layer="top", goal_layer=None, grid_mm=0.1,
                allow_via=True, via_cost=5.0, max_expansions=200000,
                soft=False, penalty=3.0, history=None, time_budget_ms=2000,
                pth_multilayer=False, allow_plane_passage=None, plane_mult=None):
    """Route A* (Rust) between deux points. Returns {"segments", "vias"} or None.
    All call is capped to TIME_BUDGET_CAP_MS (60 s) quoi that on request.
    soft=True : the traces of others nets not bloquent not, they coutent
    `penalty` of more (congestion negotiated PathFinder) ; `history` is a
    list of [x, y, layer, cost] of cellules already congested."""
    time_budget_ms = _cap_budget(time_budget_ms)
    t0 = _time.perf_counter()
    r = rust_astar_route(state, start, goal, net=net, layer=layer, grid_mm=grid_mm,
                         allow_via=allow_via, via_cost=via_cost,
                         max_expansions=max_expansions * 10,
                         soft=soft, penalty=penalty, history=history,
                         time_budget_ms=time_budget_ms, goal_layer=goal_layer,
                         pth_multilayer=pth_multilayer,
                         allow_plane_passage=allow_plane_passage, plane_mult=plane_mult)
    dt = (_time.perf_counter() - t0) * 1000.0
    ROUTE_STATS["calls"] += 1
    ROUTE_STATS["ms_total"] += dt
    if net:
        ROUTE_STATS["per_net_ms"][net] = ROUTE_STATS["per_net_ms"].get(net, 0.0) + dt
    if r is None:
        ROUTE_STATS["failures"] += 1
    elif r.get("timeout"):
        ROUTE_STATS["timeouts"] += 1
        raise RouteTimeout(f"A* timeout after {time_budget_ms:.0f} ms (cap {TIME_BUDGET_CAP_MS} ms)")
    else:
        ROUTE_STATS["expansions"] = ROUTE_STATS.get("expansions", 0) + r.get("expansions", 0)
        if net:
            ROUTE_STATS["per_net_exp"][net] = ROUTE_STATS["per_net_exp"].get(net, 0) + r.get("expansions", 0)
    return r


def min_pad_pitch_mm(state):
    """More petit pitch (distance center to center) between pads of a same component.
    The grid of routing doit to be lower to this pitch for atteindre pads."""
    best = None
    for ref, entry in state.data["placement"].items():
        pads = _pad_positions(ref, entry)
        for i in range(len(pads)):
            for j in range(i + 1, len(pads)):
                d = math.hypot(pads[i]["x"] - pads[j]["x"], pads[i]["y"] - pads[j]["y"])
                if d > 1e-9 and (best is None or d < best):
                    best = d
    return best


def _pad_components(state, net, pads):
    """Racines union-find of pads of a net according to the segments/vias already routed
    (same criterion that the DRC net_connectivity, without the plans)."""
    uf = _UnionFind()
    entry = state.data["routing"]["nets"].get(net, {"segments": [], "vias": []})
    endpoints = []
    for i, seg in enumerate(entry.get("segments", [])):
        a, b = _seg_of(seg)
        w = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
        uf.union(f"s{i}a", f"s{i}b")
        endpoints.append((f"s{i}a", a, seg.get("layer", "top"), w / 2))
        endpoints.append((f"s{i}b", b, seg.get("layer", "top"), w / 2))
    _union_touching_endpoints(uf, endpoints)
    for j, via in enumerate(entry.get("vias", [])):
        radius = float(via.get("pad_mm", 0.6)) / 2
        vx, vy = float(via["x"]), float(via["y"])
        for node, (ex, ey), _l, hw in endpoints:
            if math.hypot(ex - vx, ey - vy) <= radius + hw + 1e-9:
                uf.union(f"v{j}", node)
        for k, pad in enumerate(pads):
            if math.hypot(pad["x"] - vx, pad["y"] - vy) <= pad["size_mm"] / 2 + radius + 1e-9:
                uf.union(f"p{k}", f"v{j}")
    from .drc import layer_index
    for k, pad in enumerate(pads):
        for node, (ex, ey), layer, hw in endpoints:
            if layer_index(state, layer) != layer_index(state, pad["layer"]):
                continue
            if math.hypot(ex - pad["x"], ey - pad["y"]) <= pad["size_mm"] / 2 + hw + 1e-9:
                uf.union(f"p{k}", node)
    return [uf.find(f"p{k}") for k in range(len(pads))]



def _astar_no_timeout(*a, **kw):
    """astar_route without raise RouteTimeout : a timeout rend None (FAILURE simple)."""
    try:
        return astar_route(*a, **kw)
    except RouteTimeout:
        return None

def _fanout_target_layers(state, net, pad_layer):
    """Layers candidates for the via of fanout : nor the layer of pad, nor the
    plans servant of others nets. Layers median of abord."""
    from .drc import layer_order, layer_index
    order = layer_order(state)
    plane_layers = set()
    for plane in state.data.get("planes", {}).values():
        if plane.get("net") != net:
            ln = plane.get("layer", "bottom")
            if ln in order:
                plane_layers.add(layer_index(state, ln))
    skip = layer_index(state, pad_layer)
    targets = [i for i in range(len(order)) if i != skip and i not in plane_layers]
    targets.sort(key=lambda i: (abs(i - (len(order) - 1) / 2), i))
    return order, targets


def _fanout_route(state, a, b, net, grid_mm, soft, penalty, history,
                  max_expansions, time_budget_ms, pth_multilayer, max_tries=48):
    """Fanout dogbone (escape routing) : pad a -> via placed in the interstice,
    direction opposee at the center of component -> pad b. Returns True if connecte."""
    order, targets = _fanout_target_layers(state, net, a["layer"])
    if not targets:
        return False
    entry = state.data["placement"].get(a["ref"])
    if entry is None:
        return False
    comp_pads = _pad_positions(a["ref"], entry)
    if len(comp_pads) >= 2:
        cx = sum(p["x"] for p in comp_pads) / len(comp_pads)
        cy = sum(p["y"] for p in comp_pads) / len(comp_pads)
    else:
        cx, cy = a["x"], a["y"]
    base = math.atan2(a["y"] - cy, a["x"] - cx)
    # fanout legs are courts (<= 4 mm) : budget A* réduit par appel, sinon
    # max_tries x 2 appels x budget plein peuvent depasser toute la passe.
    leg_budget_ms = min(time_budget_ms, 300.0)
    tries = 0
    for dist in (0.75, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 3.5, 4.0):
        for dang in (0, 20, -20, 40, -40, 60, -60, 90, -90, 135, -135, 180):
            ang = math.radians(dang) + base
            vx = round((a["x"] + dist * math.cos(ang)) / grid_mm) * grid_mm
            vy = round((a["y"] + dist * math.sin(ang)) / grid_mm) * grid_mm
            for t in targets[:3]:
                tries += 1
                if tries > max_tries:
                    return False
                r1 = _astar_no_timeout(state, (a["x"], a["y"]), (vx, vy), net=net,
                                 layer=a["layer"], goal_layer=order[t], grid_mm=grid_mm,
                                 allow_via=True, via_cost=8.0, soft=soft, penalty=penalty,
                                 history=history, max_expansions=max_expansions,
                                 time_budget_ms=leg_budget_ms, pth_multilayer=pth_multilayer)
                if r1 is None:
                    continue
                for seg in r1["segments"]:
                    state.add_segment(net, seg)
                for via in r1["vias"]:
                    state.add_via(net, via)
                r2 = _astar_no_timeout(state, (vx, vy), (b["x"], b["y"]), net=net,
                                 layer=order[t], goal_layer=b["layer"], grid_mm=grid_mm,
                                 allow_via=True, soft=soft, penalty=penalty, history=history,
                                 max_expansions=max_expansions, time_budget_ms=leg_budget_ms,
                                 pth_multilayer=pth_multilayer)
                if r2 is not None:
                    for seg in r2["segments"]:
                        state.add_segment(net, seg)
                    for via in r2["vias"]:
                        state.add_via(net, via)
                    return True
    return False


def escape_fanout_pass(state, grid_mm=None, fine_pitch_mm=1.0, max_dist_mm=4.0,
                      via_in_pad=False, nets=None, refs=None):
    """Passe of escape dedicated BEFORE the batch : for each pad of component
    fine-pitch (pitch <= fine_pitch_mm), poser a via at point libre the more
    close out of footprints (direction radiale from the center of component),
    then router pad -> via in direct on the layer of pad. The batch peut then
    emprunter these segments (owner == net_id, passables for the net).
    `via_in_pad=True` (option user) : pose also a via traversante at
    CENTER of pads PTH (drill_mm) — never on pads SMD.
    `nets` : list of nets to escaper (escape) (default None = all nets no-plan).
    `refs` : list of designators of components to escaper (default None = all)."""
    from .drc import _bbox
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])
    deadline = _time.time() + TIME_BUDGET_CAP_MS / 1000.0  # the passe whole is capped to 60 s
    rules = board_rules(state.data["board"])
    clearance = float(rules.get("clearance_mm", 0.2))
    via_pad = float(rules.get("via_pad_mm", 0.5))
    plane_nets = {p["net"] for p in state.data.get("planes", {}).values()}
    placed = state.data["placement"]
    if via_in_pad:
        for ref, entry in placed.items():
            for pad in _pad_positions(ref, entry):
                if not pad.get("net") or not pad.get("drill_mm"):
                    continue  # via-in-pad reserved at pads traversants
                entry_r = state.data["routing"]["nets"].setdefault(
                    pad["net"], {"segments": [], "vias": []})
                if any(abs(v["x"] - pad["x"]) < 1e-9 and abs(v["y"] - pad["y"]) < 1e-9
                       for v in entry_r.get("vias", [])):
                    continue
                state.add_via(pad["net"], {"x": pad["x"], "y": pad["y"], "type": "through",
                                            "drill_mm": rules["via_drill_mm"],
                                            "pad_mm": via_pad})
    boxes = [list(_bbox(e)) for e in placed.values()]
    margin = via_pad / 2 + clearance
    # pre-filter geometric gratuit : pads and vias of OTHERS nets (avoids a A*
    # by candidat) — the via doit to be to more of via_pad/2+clearance of all
    other_pads = [(p["x"], p["y"], p.get("size_mm", 1.0) / 2, p["net"])
                  for ref, e in placed.items() for p in _pad_positions(ref, e)]
    other_vias = [(v["x"], v["y"], float(v.get("pad_mm", via_pad)) / 2, v.get("net"))
                  for nm, e in state.data["routing"]["nets"].items()
                  for v in e.get("vias", [])]
    # hash spatial 2 mm for a test of proximity O(1) (otherwise O(nb_pads) by candidat)
    CELL = 2.0
    pad_grid = {}
    for (px, py, pr, pn) in other_pads:
        pad_grid.setdefault((int(px // CELL), int(py // CELL)), []).append((px, py, pr, pn))
    via_grid = {}
    for (px, py, pr, pn) in other_vias:
        via_grid.setdefault((int(px // CELL), int(py // CELL)), []).append((px, py, pr, pn))
    # segments of others nets (bbox) for the test of path
    from .drc import _seg_rect_dist as _srd
    trace_w = float(rules.get("trace_width_mm", 0.2))
    seg_grid = {}
    for nm, e in state.data["routing"]["nets"].items():
        for sg in e.get("segments", []):
            x1, y1 = sg["from"]; x2, y2 = sg["to"]
            w = float(sg.get("width_mm", trace_w)) / 2
            x0, x1b = min(x1, x2) - w, max(x1, x2) + w
            y0, y1b = min(y1, y2) - w, max(y1, y2) + w
            for gx in range(int(x0 // CELL), int(x1b // CELL) + 1):
                for gy in range(int(y0 // CELL), int(y1b // CELL) + 1):
                    seg_grid.setdefault((gx, gy), []).append((x0, y0, x1b, y1b, nm))

    from .drc import _seg_rect_dist

    def _remember_via(x, y, net):
        # via posé pendant la passe : il bloque les escapes des autres nets suivants
        via_grid.setdefault((int(x // CELL), int(y // CELL)), []).append((x, y, via_pad / 2, net))

    def _remember_seg(x1, y1, x2, y2, net, w):
        ww = float(w) / 2
        x0, x1b = min(x1, x2) - ww, max(x1, x2) + ww
        y0, y1b = min(y1, y2) - ww, max(y1, y2) + ww
        for gx in range(int(x0 // CELL), int(x1b // CELL) + 1):
            for gy in range(int(y0 // CELL), int(y1b // CELL) + 1):
                seg_grid.setdefault((gx, gy), []).append((x0, y0, x1b, y1b, net))

    def _seg_clear(pad, vx, vy, net):
        """The path droit pad->(vx,vy) doit stay to >= clearance of edge of
        all pad foreign (otherwise the trace of escape viole the DRC net_clearance)."""
        need = clearance + trace_w / 2
        cx, cy = int((pad["x"] + vx) / 2 // CELL), int((pad["y"] + vy) / 2 // CELL)
        span = int(math.hypot(vx - pad["x"], vy - pad["y"]) / CELL) + 2
        for gx in range(cx - span, cx + span + 1):
            for gy in range(cy - span, cy + span + 1):
                for (px, py, pr, pn) in pad_grid.get((gx, gy), ()):
                    if pn == net:
                        continue
                    w = h = 2 * pr
                    d = _seg_rect_dist(pad["x"], pad["y"], vx, vy, px - w/2, py - h/2, w, h)
                    if d < need:
                        return False
        # path vs segments foreign (bbox) : distance center-a-bbox >= clearance + demi-widths
        for gx in range(cx - span, cx + span + 1):
            for gy in range(cy - span, cy + span + 1):
                for (x0, y0, x1b, y1b, snm) in seg_grid.get((gx, gy), ()):
                    if snm == net:
                        continue
                    d = _seg_rect_dist(pad["x"], pad["y"], vx, vy, (x0+x1b)/2, (y0+y1b)/2, (x1b-x0)/2, (y1b-y0)/2)
                    if d < clearance:
                        return False
        return True

    def _free(vx, vy, net, own_box=None):
        """Test geometric seul (not of A*) : out of footprint OF PAD (the
        courtyards of others components not bloquent not a via — seuls the
        pads/vias of others nets comptent), loin of pads/vias foreign.
        O(1) via hash spatial."""
        if own_box is not None and (own_box[0] - margin <= vx <= own_box[2] + margin and
                                    own_box[1] - margin <= vy <= own_box[3] + margin):
            return False
        need = via_pad / 2 + clearance
        cx, cy = int(vx // CELL), int(vy // CELL)
        for gx in (cx - 1, cx, cx + 1):
            for gy in (cy - 1, cy, cy + 1):
                for (px, py, pr, pn) in pad_grid.get((gx, gy), ()):
                    if pn != net and math.hypot(px - vx, py - vy) < need + pr:
                        return False
                for (px, py, pr, pn) in via_grid.get((gx, gy), ()):
                    if pn != net and math.hypot(px - vx, py - vy) < need + pr:
                        return False
        return True

    made = 0
    # all pads fine-pitch to couvrir (the ones restants no processed, ex. cap 60 s,
    # are also bloquants)
    todo = []
    for ref, entry in placed.items():
        if refs is not None and ref not in refs:
            continue
        pads = [p for p in _pad_positions(ref, entry) if p.get("net")]
        if len(pads) < 2:
            continue
        pitch = min((math.hypot(pads[i]["x"] - pads[j]["x"], pads[i]["y"] - pads[j]["y"])
                     for i in range(len(pads)) for j in range(i + 1, len(pads))),
                    default=99.0)
        if pitch > fine_pitch_mm:
            continue
        for pad in pads:
            if pad["net"] not in plane_nets and (nets is None or pad["net"] in nets):
                todo.append((ref, pad))
    todo_set = {(r, round(p['x'],6), round(p['y'],6), p.get('number')) for r, p in todo}
    missing = []  # pads fine-pitch without via of escape -> bloquant
    for ref, entry in placed.items():
        if _time.time() > deadline:
            break
        if refs is not None and ref not in refs:
            continue
        pads = [p for p in _pad_positions(ref, entry) if p.get("net")]
        if len(pads) < 2:
            continue
        pitch = min((math.hypot(pads[i]["x"] - pads[j]["x"], pads[i]["y"] - pads[j]["y"])
                     for i in range(len(pads)) for j in range(i + 1, len(pads))),
                    default=99.0)
        if pitch > fine_pitch_mm:
            continue  # not fine-pitch
        cx, cy = entry["x"], entry["y"]
        own_box = list(_bbox(entry))
        for pad in pads:
            if _time.time() > deadline:
                break
            todo_set.discard((ref, round(pad['x'],6), round(pad['y'],6), pad.get('number')))
            net = pad["net"]
            if net in plane_nets or (nets is not None and net not in nets):
                continue
            entry_r = state.data["routing"]["nets"].get(net) or {}
            if any(math.hypot(v["x"] - pad["x"], v["y"] - pad["y"]) < pitch
                   for v in entry_r.get("vias", [])):
                continue  # pad already equipped of a via of escape
            # (2) of abord : via IN THE INTERSTICE between this pad and its voisin the more
            # close, if the gap libre tient (via_pad + 2*clearance) — like KiCad
            nb = min((q for q in pads if q is not pad),
                     key=lambda q: math.hypot(q["x"] - pad["x"], q["y"] - pad["y"]), default=None)
            if nb is not None:
                gap = math.hypot(nb["x"] - pad["x"], nb["y"] - pad["y"]) \
                      - pad.get("size_mm", 1.0) / 2 - nb.get("size_mm", 1.0) / 2
                if gap >= via_pad + 2 * clearance - 1e-9:
                    mx = round((pad["x"] + nb["x"]) / 2 / grid_mm) * grid_mm
                    my = round((pad["y"] + nb["y"]) / 2 / grid_mm) * grid_mm
                    if _free(mx, my, net, own_box) and _seg_clear(pad, mx, my, net):
                        r = astar_route(state, (pad["x"], pad["y"]), (mx, my), net=net,
                                        layer=pad["layer"], goal_layer=pad["layer"], grid_mm=grid_mm,
                                        allow_via=False, soft=False, penalty=3.0, history=None,
                                        max_expansions=8000, time_budget_ms=100)
                        if r is not None:
                            for seg in r["segments"]:
                                state.add_segment(net, seg)
                                _remember_seg(seg["from"][0], seg["from"][1],
                                              seg["to"][0], seg["to"][1], net,
                                              seg.get("width_mm", trace_w))
                            state.add_via(net, {"x": mx, "y": my, "type": "through",
                                                "drill_mm": rules["via_drill_mm"],
                                                "pad_mm": via_pad})
                            _remember_via(mx, my, net)
                            made += 1
                            continue  # via placed in the interstice, pad suivant
            # logique KiCad : trace DROITE of fanout PERPENDICULAIRE to the row
            # of pads (not radiale from the center : on a SODIMM the row interne
            # ferait pointer towards the other row) + via at premier point where she
            # tient (1-3 mm), without A*
            nb0 = min((q for q in pads if q is not pad),
                      key=lambda q: math.hypot(q["x"] - pad["x"], q["y"] - pad["y"]), default=None)
            if nb0 is not None:
                tx, ty = nb0["x"] - pad["x"], nb0["y"] - pad["y"]
                tn = math.hypot(tx, ty) or 1.0
                nx, ny = -ty / tn, tx / tn  # normale to the row
                # Side external (away of center of component)
                if nx * (pad["x"] - cx) + ny * (pad["y"] - cy) < 0:
                    nx, ny = -nx, -ny
                base = math.atan2(ny, nx)
            else:
                base = math.atan2(pad["y"] - cy, pad["x"] - cx)
            dirs = [base] + [base + math.radians(a) for a in (30, -30, 60, -60, 90, -90, 180)]
            tries = 0
            placed_via = False
            # output of bbox of component the long of the direction (1 candidat),
            # then some not of secours
            mybox = next((b for b in boxes
                          if b[0] - 1e-9 <= pad["x"] <= b[2] + 1e-9 and
                             b[1] - 1e-9 <= pad["y"] <= b[3] + 1e-9), None)
            for ang in dirs:
                if placed_via or _time.time() > deadline or tries >= 10:
                    break
                ux, uy = math.cos(ang), math.sin(ang)
                d0 = max(pitch, 0.3)
                if mybox is not None:
                    # distance until at edge of bbox + marge
                    t = 1e9
                    if ux > 1e-9: t = min(t, (mybox[2] + margin - pad["x"]) / ux)
                    if ux < -1e-9: t = min(t, (mybox[0] - margin - pad["x"]) / ux)
                    if uy > 1e-9: t = min(t, (mybox[3] + margin - pad["y"]) / uy)
                    if uy < -1e-9: t = min(t, (mybox[1] - margin - pad["y"]) / uy)
                    if t < 1e9:
                        d0 = max(d0, t)
                d = max(pitch, 0.5)
                while d <= max_dist_mm and not placed_via:
                    vx = round((pad["x"] + ux * d) / grid_mm) * grid_mm
                    vy = round((pad["y"] + uy * d) / grid_mm) * grid_mm
                    d += 0.25
                    if not (_free(vx, vy, net, own_box) and _seg_clear(pad, vx, vy, net)):
                        continue  # the via not tient not here, on continue more loin
                    # trace droite pad -> via (logique KiCad), not of A* necessary
                    state.add_segment(net, {"from": [pad["x"], pad["y"]],
                                            "to": [vx, vy],
                                            "layer": pad["layer"],
                                            "width_mm": rules["trace_width_mm"]})
                    _remember_seg(pad["x"], pad["y"], vx, vy, net, rules["trace_width_mm"])
                    state.add_via(net, {"x": vx, "y": vy, "type": "through",
                                        "drill_mm": rules["via_drill_mm"],
                                        "pad_mm": via_pad})
                    _remember_via(vx, vy, net)
                    made += 1
                    placed_via = True
            if not placed_via:
                # generalization : same without via, the trace of fanout sort the pad
                # of the row (like KiCad on J15 : 0 via, traces seules) —
                # on essaie the 8 directions, not seulement the normale
                best = None
                for ang in dirs:
                    ux, uy = math.cos(ang), math.sin(ang)
                    d = max(pitch, 0.5)
                    while d <= max_dist_mm:
                        vx = round((pad["x"] + ux * d) / grid_mm) * grid_mm
                        vy = round((pad["y"] + uy * d) / grid_mm) * grid_mm
                        d += 0.25
                        if _free(vx, vy, net, own_box) and _seg_clear(pad, vx, vy, net):
                            best = (vx, vy)
                            break
                    if best is not None:
                        break
                if best is not None:
                    state.add_segment(net, {"from": [pad["x"], pad["y"]],
                                            "to": [best[0], best[1]],
                                            "layer": pad["layer"],
                                            "width_mm": rules["trace_width_mm"]})
                    _remember_seg(pad["x"], pad["y"], best[0], best[1], net, rules["trace_width_mm"])
                    made += 1
                else:
                    missing.append(f"{ref}.{pad.get('number')}")
    missing += [f"{r}.{p.get('number')}" for (r, p) in todo
                if (r, round(p['x'],6), round(p['y'],6), p.get('number')) in todo_set]
    if missing:
        raise RuntimeError(
            f"escape fanout INCOMPLET : {len(missing)} pad(s) fine-pitch without via "
            f"of escape (bloquant) : {', '.join(missing[:20])}")
    return made


def _pad_stub_segments(cur, goal, leg, grid_mm):
    """Moignons exacts pad -> grille when a pad is hors grille (composant tourné
    en degrés, ex. 45°). Returns (pre, post) : segments to add before/after the
    segments of the leg A* (whose extrémités are snapped on the grid)."""
    segs = leg.get("segments", [])
    if not segs:
        return [], []
    pre, post = [], []
    sx, sy = round(cur[0] / grid_mm) * grid_mm, round(cur[1] / grid_mm) * grid_mm
    if math.hypot(cur[0] - sx, cur[1] - sy) > 1e-9:
        first = segs[0]
        if first.get("layer", cur[2]) == cur[2]:
            pre.append({"from": [cur[0], cur[1]], "to": list(first["from"]),
                        "layer": cur[2], "width_mm": first.get("width_mm", 0.2)})
    gx, gy = round(goal[0] / grid_mm) * grid_mm, round(goal[1] / grid_mm) * grid_mm
    if math.hypot(goal[0] - gx, goal[1] - gy) > 1e-9:
        last = segs[-1]
        if last.get("layer", goal[2]) == goal[2]:
            post.append({"from": list(last["to"]), "to": [goal[0], goal[1]],
                         "layer": goal[2], "width_mm": last.get("width_mm", 0.2)})
    return pre, post


def connect_net(state, net, grid_mm=None, max_attempts=50, soft=False, penalty=3.0, history=None,
                max_expansions=200000, time_budget_ms=2000, fanout=None, pth_multilayer=None):
    """Connecte between them all pads of a net (A* Rust + vias), logged.

    The grid effective is capped to the half of more petit pitch of pads
    (the grid doit stay < pitch for atteindre pads). All call A* is
    capped to TIME_BUDGET_CAP_MS (60 s)."""
    time_budget_ms = _cap_budget(time_budget_ms)
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])  # grille unique of the board
    pads = []
    for ref, entry in state.data["placement"].items():
        for pad in _pad_positions(ref, entry):
            if pad["net"] == net:
                pads.append(pad)
    # ordre canonique (independent of hash seed / of the ordre of insertion of dict)
    pads.sort(key=lambda p: (p["ref"], p["x"], p["y"]))
    if len(pads) < 2:
        return True
    rules = state.data.get("rules", {})
    if fanout is None:
        fanout = rules.get("fanout", True)
    if pth_multilayer is None:
        pth_multilayer = rules.get("pth_multilayer", False)

    components = lambda: _pad_components(state, net, pads)

    attempts = 0
    while len(set(components())) > 1 and attempts < max_attempts:
        attempts += 1
        roots = components()
        main_root = min(sorted(set(roots)), key=lambda r: (-roots.count(r), r))  # Deterministic (hash-seed)
        a = next(p for k, p in enumerate(pads) if roots[k] == main_root)
        others = [(math.hypot(p["x"] - a["x"], p["y"] - a["y"]), p)
                  for k, p in enumerate(pads) if roots[k] != main_root]
        others.sort(key=lambda t: t[0])
        routed = False
        # points of passage declared (ng.waypoint) : chained between a and b
        net_opt = state.data.get("rules", {}).get("net_options", {}).get(net, {})
        wps = net_opt.get("waypoints", [])
        # option par net : passage par les plans d'alim autorisé (coûteux,
        # dernier recours si aucun chemin sinon — on creuse le plan)
        plane_ok = bool(net_opt.get("allow_plane_passage",
                        state.data.get("rules", {}).get("allow_plane_passage", False)))
        plane_pen = float(net_opt.get("plane_mult", 50.0))  # cher : on revient sur signaux dès que possible
        for _dist, b in others:
            result = None
            chain = [(wp["x"], wp["y"], wp.get("layer", a["layer"])) for wp in wps] + \
                    [(b["x"], b["y"], b["layer"])]
            cur = (a["x"], a["y"], a["layer"])
            for g in (grid_mm,):  # the grid not change NEVER of size
                ok_chain = True
                for (gx_, gy_, gl) in chain:
                    leg = _astar_no_timeout(state, (cur[0], cur[1]), (gx_, gy_),
                                            net=net, layer=cur[2], goal_layer=gl, grid_mm=g,
                                            soft=soft, penalty=penalty, history=history,
                                            max_expansions=max_expansions,
                                            time_budget_ms=time_budget_ms,
                                            pth_multilayer=pth_multilayer,
                                            allow_plane_passage=plane_ok, plane_mult=plane_pen)
                    if leg is None and not plane_ok:
                        # dernier recours : on autorise à creuser les plans (pénalité forte)
                        leg = _astar_no_timeout(state, (cur[0], cur[1]), (gx_, gy_),
                                                net=net, layer=cur[2], goal_layer=gl, grid_mm=g,
                                                soft=soft, penalty=penalty, history=history,
                                                max_expansions=max_expansions,
                                                time_budget_ms=time_budget_ms,
                                                pth_multilayer=pth_multilayer,
                                                allow_plane_passage=True, plane_mult=plane_pen)
                    if leg is None:
                        ok_chain = False
                        break
                    pre, post = _pad_stub_segments(cur, (gx_, gy_, gl), leg, g)
                    for seg in pre + leg["segments"] + post:
                        state.add_segment(net, seg)
                    for via in leg["vias"]:
                        state.add_via(net, via)
                    cur = (gx_, gy_, gl)
                if ok_chain:
                    result = {"segments": [], "vias": []}  # marked routed
                    break
            if result is None and fanout and not soft:
                # escape routing : pad -> via in the interstice -> cible
                if (_fanout_route(state, a, b, net, g, soft, penalty, history,
                                  max_expansions, time_budget_ms, pth_multilayer)
                        or _fanout_route(state, b, a, net, g, soft, penalty, history,
                                         max_expansions, time_budget_ms, pth_multilayer)):
                    result = {"segments": [], "vias": []}  # marked routed
            if result is not None:
                routed = True
                break
        if not routed:
            ROUTE_STATS["failed_nets"].append(
                (net, "impossible : no path A* found (obstacles)"))
            return False
    if len(set(components())) > 1:
        ROUTE_STATS["failed_nets"].append(
            (net, f"max_attempts={max_attempts} atteint, net still cut"))
        return False
    return True


def _net_conflicts(state, nets, grid_mm):
    """Cellules of the grid occupied by at less 2 nets different
    (conflits of congestion PathFinder). Returns [(x_mm, y_mm, layer_idx)]."""
    from collections import defaultdict
    from .drc import ipc_rules, clearance_between
    board = state.data["board"]
    clearance = board_rules(board)["clearance_mm"]
    owners = defaultdict(set)
    for net in nets:
        entry = state.data["routing"]["nets"].get(net)
        if not entry:
            continue
        nw = float(entry.get("width_mm", 0.2))
        for seg in entry.get("segments", []):
            from .drc import layer_index
            l = layer_index(state, seg.get("layer", "top"))
            r = float(seg.get("width_mm", nw)) / 2 + clearance
            x1, y1 = seg["from"]; x2, y2 = seg["to"]
            steps = max(1, int(math.hypot(x2 - x1, y2 - y1) / (grid_mm / 2)))
            for s in range(steps + 1):
                t = s / steps
                cx, cy = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
                ix0 = max(0, int((cx - r) / grid_mm)); ix1 = int((cx + r) / grid_mm)
                iy0 = max(0, int((cy - r) / grid_mm)); iy1 = int((cy + r) / grid_mm)
                for x in range(ix0, ix1 + 1):
                    for y in range(iy0, iy1 + 1):
                        if math.hypot(x * grid_mm - cx, y * grid_mm - cy) <= r + grid_mm / 2:
                            owners[(x, y, l)].add(net)
        for via in entry.get("vias", []):
            owners[(int(round(via["x"] / grid_mm)), int(round(via["y"] / grid_mm)), 0)].add(net)
            owners[(int(round(via["x"] / grid_mm)), int(round(via["y"] / grid_mm)), 1)].add(net)
    return [(x * grid_mm, y * grid_mm, l) for (x, y, l), ns in owners.items() if len(ns) > 1]


def pathfinder_route_all(state, nets, grid_mm=0.5, max_iter=12, penalty=3.0,
                        max_expansions=30000, time_budget_ms=300, deadline=None):
    """Routing with congestion negotiated (PathFinder) : to each iteration, all
    nets are re-routed, the cellules already occupied by a other net
    cost `penalty * (1 + it)` of more ; the cellules in conflit voient their
    cost of historique increased and nets concerned are rip-up and re-routed.
    `deadline` (time.time()) : stop between deux nets at-beyond. Returns True if
    no conflit not remains."""
    nets = [n for n in nets if state.data["routing"]["nets"].get(n) is not None or True]
    history = []
    for it in range(max_iter):
        for net in nets:
            state.route_net(net, segments=[], vias=[])
        for net in nets:
            if deadline is not None and _time.time() > deadline:
                return False
            connect_net(state, net, grid_mm=grid_mm, soft=True,
                        penalty=penalty * (1.0 + it), history=history,
                        max_attempts=4, max_expansions=max_expansions,
                        time_budget_ms=time_budget_ms)
        conflicts = _net_conflicts(state, nets, grid_mm)
        if not conflicts:
            return True
        for (x, y, l) in conflicts:
            history.append([x, y, l, 1.0])
    return False


def _conflict_nets(state, grid_mm):
    """Nets involved in at less a cellule of conflit (occupation shared)."""
    from collections import defaultdict
    from .drc import ipc_rules, layer_index
    board = state.data["board"]
    clearance = board_rules(board)["clearance_mm"]
    owners = defaultdict(set)
    for net, entry in state.data["routing"]["nets"].items():
        if not entry:
            continue
        nw = float(entry.get("width_mm", 0.2))
        for seg in entry.get("segments", []):
            l = layer_index(state, seg.get("layer", "top"))
            r = float(seg.get("width_mm", nw)) / 2 + clearance
            x1, y1 = seg["from"]; x2, y2 = seg["to"]
            steps = max(1, int(math.hypot(x2 - x1, y2 - y1) / (grid_mm / 2)))
            for s in range(steps + 1):
                t = s / steps
                cx, cy = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
                ix0 = max(0, int((cx - r) / grid_mm)); ix1 = int((cx + r) / grid_mm)
                iy0 = max(0, int((cy - r) / grid_mm)); iy1 = int((cy + r) / grid_mm)
                for x in range(ix0, ix1 + 1):
                    for y in range(iy0, iy1 + 1):
                        if math.hypot(x * grid_mm - cx, y * grid_mm - cy) <= r + grid_mm / 2:
                            owners[(x, y, l)].add(net)
        for via in entry.get("vias", []):
            owners[(int(round(via["x"] / grid_mm)), int(round(via["y"] / grid_mm)), 0)].add(net)
            owners[(int(round(via["x"] / grid_mm)), int(round(via["y"] / grid_mm)), 1)].add(net)
    out = set()
    for ns in owners.values():
        if len(ns) > 1:
            out |= ns
    return out


def pathfinder_rescue(state, nets, grid_mm=None, max_iter=4, time_budget_ms=250,
                     rounds=2, max_total_ms=60000):
    """Passe of secours for nets in FAILURE : congestion negotiated (soft) on these nets,
    then rip-up of OTHERS nets involved in a conflit -> re-routing dur, and
    re-routing dur nets of secours. Budgets stricts : `time_budget_ms` real
    by call A*, `max_iter` capped, and deadline global `max_total_ms` — at-beyond,
    nets restants are rendus tels quels (reported, not retried)."""
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])
    from .drc import run_drc
    deadline = _time.time() + max_total_ms / 1000.0
    nets = list(nets)
    plane_nets = {p["net"] for p in state.data.get("planes", {}).values()}
    nets = [n for n in nets if n not in plane_nets]  # les plans ne sont jamais rippés
    for _ in range(rounds):
        if not nets or _time.time() > deadline:
            break
        pathfinder_route_all(state, nets, grid_mm=grid_mm, max_iter=max_iter,
                             time_budget_ms=time_budget_ms, deadline=deadline)
        if _time.time() > deadline:
            break
        conflicts = _conflict_nets(state, grid_mm)
        if not conflicts:
            break
        victims = sorted(n for n in conflicts if n not in nets and n not in plane_nets)
        for net in victims:
            state.route_net(net, segments=[], vias=[])  # rip-up
        for net in victims:
            if _time.time() > deadline:
                break
            connect_net(state, net, grid_mm=grid_mm, max_attempts=4,
                        time_budget_ms=time_budget_ms)
        # re-tente nets of secours in dur after release of space (a seul
        # run_drc global, not a by net)
        failing_now = {v.net for v in run_drc(state) if v.rule == "net_connectivity"
                       and v.severity == "error"}
        nets = [n for n in nets if n in failing_now]
    # dernier essai dur on the ones which remain (budget court, deadline global)
    for net in nets:
        if _time.time() > deadline:
            break
        connect_net(state, net, grid_mm=grid_mm, max_attempts=4,
                    time_budget_ms=time_budget_ms)
    return nets


def route_diff_pair(state, name, grid_mm=0.1):
    """Route a pair differential declared via `diff_pair(name, P, M)` :
    route P then M (the traces of P servent of obstacles to M), then
    length-matche the shortest with a trombone. Returns True if the
    deux nets are fully connected."""
    from .drc import net_length_mm
    rule = next((r for r in state.data["rules"]["custom_rules"]
                 if r.get("kind") == "diff_pair" and r.get("name") == name), None)
    if rule is None:
        raise ValueError(f"pair differential unknown: {name!r}")
    net_p, net_m = rule["nets"]
    ok_p = connect_net(state, net_p, grid_mm=grid_mm)
    ok_m = connect_net(state, net_m, grid_mm=grid_mm)
    lp, lm = net_length_mm(state, net_p), net_length_mm(state, net_m)
    tol = float(rule.get("tolerance_mm", 0.25))
    if lp > 0 and lm > 0 and abs(lp - lm) > tol:
        add_trombone(state, net_p if lp < lm else net_m, abs(lp - lm))
    return ok_p and ok_m


def length_match_groups(state):
    """Length-matche all the groups of length : the net the shortest of
    each group recoit a trombone for rattraper the longest (if the ecart
    depasse the tolerance of group). Logged. Returns {group: skew_final}."""
    from .drc import net_length_mm
    out = {}
    for group in state.data["rules"].get("length_groups", []):
        lengths = {n: net_length_mm(state, n) for n in group["nets"]}
        routed = {n: l for n, l in lengths.items() if l > 0}
        if len(routed) < 2:
            continue
        target = max(routed.values())
        tol = float(group.get("tolerance_mm", 0.5))
        for n, l in routed.items():
            if target - l > tol:
                add_trombone(state, n, target - l)
        out[group["name"]] = max(net_length_mm(state, n) for n in routed) - \
            min(net_length_mm(state, n) for n in routed)
    return out


def add_trombone(state, net, extra_mm, amplitude_mm=1.0):
    """Allonge a net of about `extra_mm` by a zigzag (trombone) inserted
    in the middle of its more long segment. Logged (undoable)."""
    entry = state.data["routing"]["nets"].get(net)
    if entry is None or not entry.get("segments"):
        return None
    segs = entry["segments"]
    i = max(range(len(segs)), key=lambda k: math.hypot(
        segs[k]["to"][0] - segs[k]["from"][0], segs[k]["to"][1] - segs[k]["from"][1]))
    seg = segs[i]
    ax, ay = seg["from"]
    bx, by = seg["to"]
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length == 0:
        return None
    px, py = -dy / length, dx / length
    n = max(2, int(math.ceil(extra_mm / (2 * amplitude_mm))))
    half = length / (2 * n)

    # amplitude max allowed : the zigzag not doit not exit of outline of
    # board (marge = half-width of trace) ; if the place manque, on augmente
    # the number of dents (amplitude more faible) rather that of overflow
    from .geometry import outline_polygon, signed_dist_point_polygon
    board = state.data["board"]
    poly = outline_polygon(board) if board.get("outline") else None
    w_half = float(seg.get("width_mm", 0.2)) / 2.0
    if poly is not None:
        steps = max(8, int(length / (2 * (board.get("grid_mm") or 0.05))))
        room = min(signed_dist_point_polygon(ax + t * dx, ay + t * dy, poly)
                   for t in (s / steps for s in range(steps + 1)))
        a_max = max(0.0, room - w_half - 0.05)
    else:
        a_max = float("inf")

    def zigzag_length(a, n_teeth):
        h = length / (2 * n_teeth)
        return 2 * math.hypot(h, a) + (2 * n_teeth - 2) * math.hypot(h, 2 * a)

    n_teeth = n
    for _ in range(40):
        lo, hi = 0.0, min(length, max(a_max, 1e-6))
        for _ in range(60):
            mid = (lo + hi) / 2
            if zigzag_length(mid, n_teeth) < length + extra_mm:
                lo = mid
            else:
                hi = mid
        amplitude_mm = (lo + hi) / 2
        if (zigzag_length(amplitude_mm, n_teeth) >= length + extra_mm - 1e-6
                and amplitude_mm <= a_max + 1e-9) or n_teeth >= 4096:
            break
        n_teeth = min(4096, n_teeth * 2)
    n = n_teeth
    half = length / (2 * n)
    pts = [(ax, ay)]
    for k in range(1, 2 * n):
        t = k / (2 * n)
        off = amplitude_mm if k % 2 == 1 else -amplitude_mm
        pts.append((ax + t * dx + off * px, ay + t * dy + off * py))
    pts.append((bx, by))
    state.remove_segment(net, i)
    for k in range(len(pts) - 1):
        new_seg = {"from": list(pts[k]), "to": list(pts[k + 1]),
                   "layer": seg.get("layer", "top")}
        if seg.get("width_mm") is not None:
            new_seg["width_mm"] = seg["width_mm"]
        state.add_segment(net, new_seg)
    return extra_mm


def connect_nets_batch(state, nets, grid_mm=None, progress_cb=None, total_budget_ms=None):
    """Route a list of nets in A SEULE passe Rust (the boucle tourne Side Rust,
    `progress_cb(done, total, name)` is called ~1 times/s for a barre of progression).
    `total_budget_ms` : budget total of la batch (nets restants markés en échec).
    Returns {net: bool}."""
    from .router_rust import rust_route_all, HAS_RUST
    from .drc import class_rules, ipc_rules, _pad_positions
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])
    if not HAS_RUST or not nets:
        return {n: connect_net(state, n, grid_mm=grid_mm) for n in nets}
    rules = ipc_rules(state.data["board"].get("ipc_class", "2"))
    net_ids = state.data.setdefault("_net_ids", {})
    jobs = []

    def _escape_pt(net, pad, max_d=1.0):
        """Point of start effectif : the via of escape placed to Side of pad if
        she existe (routing via->via, like KiCad), otherwise the pad lui-same."""
        entry = state.data["routing"]["nets"].get(net) or {}
        for v in entry.get("vias", []):
            if math.hypot(v["x"] - pad["x"], v["y"] - pad["y"]) <= max_d:
                return v["x"], v["y"]
        return pad["x"], pad["y"]

    for net in nets:
        pads = [p for ref, e in state.data["placement"].items()
                for p in _pad_positions(ref, e) if p["net"] == net]
        pads.sort(key=lambda p: (p["ref"], p["x"], p["y"]))  # ordre canonique
        if len(pads) < 2:
            continue
        if len(set(_pad_components(state, net, pads))) == 1:
            continue  # already fully connected (ex. retouche manuelle) : on not reroute not
        a = pads[0]
        ax, ay = _escape_pt(net, a)
        pairs = []
        for p in pads[1:]:
            px, py = _escape_pt(net, p)
            pairs.append((ax, ay, px, py, a["layer"]))
        nid = net_ids.setdefault(net, len(net_ids) + 100)
        jobs.append((net, nid, pairs))
    if not jobs:
        return {n: True for n in nets}
    results = rust_route_all(state, jobs, grid_mm=grid_mm, progress_cb=progress_cb,
                             total_budget_ms=total_budget_ms)
    out = {}
    for r in results:
        net = r["name"]
        out[net] = bool(r["ok"])
        ROUTE_STATS["calls"] += 1
        ROUTE_STATS["ms_total"] += r.get("ms", 0.0)
        ROUTE_STATS["per_net_ms"][net] = ROUTE_STATS["per_net_ms"].get(net, 0.0) + r.get("ms", 0.0)
        ROUTE_STATS["expansions"] = ROUTE_STATS.get("expansions", 0) + r.get("expansions", 0)
        ROUTE_STATS["per_net_exp"][net] = r.get("expansions", 0)
        if not r["ok"]:
            ROUTE_STATS["failures"] += 1
            ROUTE_STATS["failed_nets"].append((net, "impossible : no path A* found (obstacles)"))
        # width 2N+1 x grille + application of results
        from .geometry import board_grid_mm as _bgm
        import math as _m
        _g = _bgm(state.data["board"])
        entry = state.data["routing"]["nets"].get(net)
        w = (entry or {}).get("width_mm") or class_rules(state, net)["trace_width_mm"]
        from .geometry import snap_width_2n1
        from .drc import has_impedance_rule
        if not has_impedance_rule(state, net):
            w = snap_width_2n1(w, _g, w)  # never under the width requested of net
        # otherwise : width imposed by Z0 (impedance checked), NOT of snap grille
        for seg in r.get("segments", []):
            seg = dict(seg)
            seg["width_mm"] = w
            state.add_segment(net, seg)
        for via in r.get("vias", []):
            via = dict(via)
            via["drill_mm"] = rules["via_drill_mm"]
            via["pad_mm"] = rules["via_pad_mm"]
            state.add_via(net, via)
    return out


def profile_failed_nets(state, nets=None):
    """Profiling of each net that failed to route : pourquoi il est bloqué.

    Pour chaque pad du net, on sonde 16 directions jusqu'à 3 mm et on
    classe le premier obstacle rencontré (pad/via/segment d'un autre net,
    cellule de plan d'un autre net, hors board/keep-out). On évalue aussi
    si un via d'échappement est possible à proximité (couche adjacente libre).
    Retourne une liste de dicts (un par net), triée par sévérité.
    Générique : aucun nom de net/composant en dur.
    """
    import math as _m
    from .drc import _pad_positions, board_rules, layer_order, layer_index
    from .geometry import inside_board
    from .planes import plane_contains

    board = state.data["board"]
    rules = board_rules(board)
    clr = float(rules.get("clearance_mm", 0.2))
    via_pad = float(rules.get("via_pad_mm", 0.6))
    order = layer_order(state)
    planes = [p for p in state.data.get("planes", {}).values()]

    all_nets = state.data["routing"]["nets"]
    if nets is None:
        nets = [n for n, e in all_nets.items() if not e.get("segments")]

    # index spatial des obstacles des autres nets
    pads_o, vias_o, segs_o = [], [], []
    for ref, entry in state.data["placement"].items():
        for p in _pad_positions(ref, entry):
            pads_o.append((p["x"], p["y"], p.get("net"), p))
    for nname, e in all_nets.items():
        for v in e.get("vias", []):
            vias_o.append((v["x"], v["y"], nname, v))
        for s in e.get("segments", []):
            segs_o.append((s["from"], s["to"], nname, s))

    def _obstacle_at(x, y, net, layer):
        """Premier obstacle à (x,y) sur `layer` pour un autre net, ou None."""
        li = layer_index(state, layer) if layer in order else None
        for (px, py, pnet, p) in pads_o:
            if pnet == net or pnet is None:
                continue
            # pad bloque sa couche (SMD) ou toutes (PTH)
            pl = p.get("layer", "top")
            if p.get("drill_mm") or pl == layer or li is None:
                w = float(p.get("w_mm", p.get("size_mm", 1.0)))
                h = float(p.get("h_mm", w))
                if abs(px - x) <= w / 2 + clr and abs(py - y) <= h / 2 + clr:
                    return ("pad", pnet)
        for (vx, vy, vnet, v) in vias_o:
            if vnet == net:
                continue
            if _m.hypot(vx - x, vy - y) < float(v.get("pad_mm", 0.6)) / 2 + clr:
                return ("via", vnet)
        for (a, b, snet, s) in segs_o:
            if snet == net:
                continue
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
            if _m.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy)) < float(s.get("width_mm", 0.2)) / 2 + clr:
                return ("segment", snet)
        for pl in planes:
            if pl.get("net") == net:
                continue
            if pl.get("layer") == layer and plane_contains(pl, board, x, y):
                return ("plan", pl.get("net"))
        if not inside_board(state, x, y, margin=clr):
            return ("hors_board", None)
        return None

    reports = []
    for net in nets:
        pads = [p for ref, e in state.data["placement"].items()
                for p in _pad_positions(ref, e) if p.get("net") == net]
        if not pads:
            continue
        pad_reports = []
        for p in pads:
            counts = {"pad": 0, "via": 0, "segment": 0, "plan": 0, "hors_board": 0}
            nearest = None
            for k in range(16):
                a = 2 * _m.pi * k / 16
                ux, uy = _m.cos(a), _m.sin(a)
                for r in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0):
                    x, y = p["x"] + ux * r, p["y"] + uy * r
                    ob = _obstacle_at(x, y, net, p.get("layer", "top"))
                    if ob:
                        counts[ob[0]] += 1
                        if nearest is None or r < nearest[0]:
                            nearest = (r, ob[0], ob[1])
                        break
            # via d'échappement possible ? (couche adjacente libre à < 2 mm)
            li = order.index(p.get("layer", "top")) if p.get("layer", "top") in order else 0
            escape = False
            for dl in (1, 2):
                for li2 in (li - dl, li + dl):
                    if 0 <= li2 < len(order):
                        lay2 = order[li2]
                        for k in range(8):
                            a = 2 * _m.pi * k / 8
                            for r in (0.5, 1.0, 1.5, 2.0):
                                x, y = p["x"] + _m.cos(a) * r, p["y"] + _m.sin(a) * r
                                if _obstacle_at(x, y, net, lay2) is None:
                                    escape = True
                                    break
                            if escape:
                                break
                    if escape:
                        break
                if escape:
                    break
            pad_reports.append({
                "ref": p.get("ref"), "x": round(p["x"], 3), "y": round(p["y"], 3),
                "layer": p.get("layer", "top"),
                "obstacles_16dir": counts, "nearest": nearest, "escape_via_possible": escape,
            })
        # classification globale du blocage
        tot = {k: sum(pr["obstacles_16dir"][k] for pr in pad_reports) for k in
               ("pad", "via", "segment", "plan", "hors_board")}
        dom = max(tot, key=tot.get) if any(tot.values()) else None
        if dom == "pad":
            cause = "champ de pads dense autour des pads du net (couloir < clearance)"
        elif dom == "plan":
            cause = "couche plan bloque le passage (remplissage/antipad ou allow_plane_passage)"
        elif dom == "segment":
            cause = "pistes d'autres nets déjà routées ferment le couloir (ordre de routage)"
        elif dom == "via":
            cause = "vias d'autres nets ferment le couloir"
        elif dom == "hors_board":
            cause = "pad proche du bord/hors outline"
        else:
            cause = "aucun obstacle proche : échec A* par budget/timeout, pas par blocage géométrique"
        reports.append({"net": net, "pads": len(pads), "obstacles_total": tot,
                        "cause_dominante": cause, "detail_pads": pad_reports})
    reports.sort(key=lambda r: -sum(r["obstacles_total"].values()))
    return reports
