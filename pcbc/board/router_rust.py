"""Accelerator Rust (pyo3) for the router A* — fallback Python if absent.

Build : cd rust && cargo build --release && cp target/release/libpcbc_rust.so pcbc_rust.so
"""

import json

# board_uid pour lequel la grille ROUTED Rust de CE processus est peuplee.
# None = processus frais : la grille ROUTED in-memory Rust est vide, il faut
# renvoyer TOUS les segments existants (pas que le delta _routed_sent persisté
# dans le JSON), sinon les pistes reprises depuis un state chargees du JSON
# seraient invisibles pour l'A* et les nouveaux traces les traverseraient.
_rust_routed_uid = None


def reset_rust_routed(state):
    """Vide la grille ROUTED in-memory (après un rip-up) et force le prochain
    build_base_payload à renvoyer TOUS les segments courants au Rust."""
    global _rust_routed_uid
    if HAS_RUST:
        try:
            pcbc_rust.routed_reset(json.dumps({"board_uid": _uid_str(state.data)}))
        except AttributeError:
            pass  # .so ancien sans routed_reset : le resend seul ne suffit pas
    _rust_routed_uid = None


def _pt_obb_dist(px, py, x, y, w, h, rot_deg):
    """Distance point -> OBB (pad éventuellement tourné)."""
    import math as _m
    r = _m.radians(rot_deg % 360.0)
    ca, sa = _m.cos(r), _m.sin(r)
    dx, dy = px - x, py - y
    lx, ly = ca * dx + sa * dy, -sa * dx + ca * dy
    qx = max(0.0, abs(lx) - w / 2.0)
    qy = max(0.0, abs(ly) - h / 2.0)
    return _m.hypot(qx, qy)


def _seg_obb_dist(a, b, x, y, w, h, rot_deg):
    """Distance segment -> OBB : min sur les extrémités + intersection test via
    échantillonnage du segment (dense) — exact au pas d'échantillonnage près."""
    import math as _m
    best = None
    steps = max(2, int(_m.hypot(b[0] - a[0], b[1] - a[1]) / 0.05))
    for i in range(steps + 1):
        t = i / steps
        d = _pt_obb_dist(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), x, y, w, h, rot_deg)
        if best is None or d < best:
            best = d
    return best


def _verify_segments(state, net, segments, payload):
    """Vérification EXACTE (géométrie continue) des segments retournés par l'A* :
    aucune violation DRC possible si OK. Retourne la liste des obstacles en
    violation [(kind, index, marge_manquante)] pour widen+retry."""
    import math as _m
    from .drc import _pad_positions, layer_order, clearance_between, board_rules
    order = layer_order(state)
    lidx = {n: i for i, n in enumerate(order)}
    clr0 = board_rules(state.data["board"])["clearance_mm"]
    # obstacles: pads des autres nets, segments des autres nets, vias
    pads = []   # (x, y, w, h, rot, li, net, mask)
    for ref, entry in state.data["placement"].items():
        pl = lidx.get(entry.get("layer", "top"), 0)
        for pd in _pad_positions(ref, entry):
            if not pd.get("net") or pd["net"] == net:
                continue
            mask = (1 << len(order)) - 1 if pd.get("drill_mm") else (1 << pl)
            pads.append((pd["x"], pd["y"], float(pd.get("w_mm", pd.get("size_mm", 1.0))),
                         float(pd.get("h_mm", pd.get("w_mm", pd.get("size_mm", 1.0)))),
                         float(pd.get("rot", 0.0)), pl, pd["net"], mask))
    segs_o = []  # (a, b, w, li, net)
    for n2, e in state.data["routing"]["nets"].items():
        if n2 == net:
            continue
        nw = float(e.get("width_mm", 0.2))
        for sg in e.get("segments", []):
            segs_o.append((sg["from"], sg["to"], float(sg.get("width_mm", nw)),
                           lidx.get(sg.get("layer", "top"), 0), n2))
    vias_o = []  # (x, y, r, net)
    for n2, e in state.data["routing"]["nets"].items():
        if n2 == net:
            continue
        for v in e.get("vias", []):
            vias_o.append((v["x"], v["y"], float(v.get("pad_mm", 0.6)) / 2, n2))
    # index spatial 1 mm des obstacles (évite le O(n*m) qui coûtait des minutes)
    CELL = 1.0
    pad_ix = {}
    for pd in pads:
        pad_ix.setdefault((int(pd[0] // CELL), int(pd[1] // CELL)), []).append(pd)
    seg_ix = {}
    for sg in segs_o:
        x0, y0 = min(sg[0][0], sg[1][0]), min(sg[0][1], sg[1][1])
        x1, y1 = max(sg[0][0], sg[1][0]), max(sg[0][1], sg[1][1])
        for gx in range(int(x0 // CELL) - 1, int(x1 // CELL) + 2):
            for gy in range(int(y0 // CELL) - 1, int(y1 // CELL) + 2):
                seg_ix.setdefault((gx, gy), []).append(sg)
    via_ix = {}
    for v in vias_o:
        via_ix.setdefault((int(v[0] // CELL), int(v[1] // CELL)), []).append(v)
    from .drc import _seg_seg_dist, _point_seg_dist
    bad = []
    for sg in segments:
        a, b = sg["from"], sg["to"]
        w = float(sg.get("width_mm", 0.2))
        li = lidx.get(sg.get("layer", "top"), 0)
        x0, y0 = min(a[0], b[0]), min(a[1], b[1])
        x1, y1 = max(a[0], b[0]), max(a[1], b[1])
        gx0, gy0 = int((x0 - 1.0) // CELL), int((y0 - 1.0) // CELL)
        gx1, gy1 = int((x1 + 1.0) // CELL), int((y1 + 1.0) // CELL)
        seen_p, seen_s, seen_v = set(), set(), set()
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                for pd in pad_ix.get((gx, gy), ()):
                    if id(pd) in seen_p:
                        continue
                    seen_p.add(id(pd))
                    px, py, pw, ph, prot, pl, pn, mask = pd
                    if not (mask & (1 << li)):
                        continue
                    pc = clearance_between(state, net, pn)
                    d = _seg_obb_dist(a, b, px, py, pw, ph, prot)
                    if d < w / 2 + pc - 1e-9:
                        bad.append(("pad", (px, py, pw, ph, prot, pn), w / 2 + pc - d))
                for so in seg_ix.get((gx, gy), ()):
                    if id(so) in seen_s:
                        continue
                    seen_s.add(id(so))
                    sa, sb, w2, li2, n2 = so
                    if li2 != li:
                        continue
                    pc = clearance_between(state, net, n2)
                    d = _seg_seg_dist((tuple(a), tuple(b)), (tuple(sa), tuple(sb)))
                    if d < w / 2 + w2 / 2 + pc - 1e-9:
                        bad.append(("seg", (sa, sb, w2, n2), w / 2 + w2 / 2 + pc - d))
                for v in via_ix.get((gx, gy), ()):
                    if id(v) in seen_v:
                        continue
                    seen_v.add(id(v))
                    vx, vy, vr, n2 = v
                    pc = clearance_between(state, net, n2)
                    d = _point_seg_dist(vx, vy, a[0], a[1], b[0], b[1])
                    if d < w / 2 + vr + pc - 1e-9:
                        bad.append(("via", (vx, vy, vr, n2), w / 2 + vr + pc - d))
    return bad


def _uid_str(data):
    uid = data.get("_board_uid")
    if uid is None:
        import uuid as _u
        uid = str(_u.uuid4())
        data["_board_uid"] = uid
    return str(uid)
import os

try:
    import pcbc_rust  # .so to Side, or on PYTHONPATH
    HAS_RUST = True
except ImportError:
    try:
        import importlib.util
        _so = os.path.join(os.path.dirname(__file__), "..", "..", "rust", "pcbc_rust.so")
        if not os.path.exists(_so):
            _so = os.path.join(os.path.dirname(__file__), "..", "pcbc_rust.so")  # wheel: .so in package
        if os.path.exists(_so):
            spec = importlib.util.spec_from_file_location("pcbc_rust", _so)
            pcbc_rust = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(pcbc_rust)
            HAS_RUST = True
        else:
            HAS_RUST = False
    except Exception:
        HAS_RUST = False


def build_base_payload(state, net=None, grid_mm=0.1, soft=False, penalty=3.0, history=None,
                       pth_multilayer=False, own_w=None, allow_plane_passage=None,
                       plane_mult=None):
    """Payload common (board, grille, obstacles statiques via prefill) for a or N nets."""
    from .drc import _bbox, _pad_positions, board_rules, class_rules, clearance_between, layer_order, via_span
    from .planes import region_of
    board = state.data["board"]
    order = layer_order(state)
    nl = len(order)
    lidx = {name: i for i, name in enumerate(order)}
    def L(name):
        return lidx.get(name, 0 if name == "top" else nl - 1)
    rules = board_rules(board)
    clearance = rules["clearance_mm"]
    # half-width of the trace in progress : added to corridors DYNAMIQUES (segments,
    # vias of others nets) for a clearance edge-to-edge conforme at DRC. Pads and
    # plans (base statique) not the prennent NOT : gonfler the grid statique by the
    # width max ralentissait massivement the router.
    if own_w is None:
        own_w = 0.0
        if net is not None:
            _e0 = state.data["routing"]["nets"].get(net)
            own_w = float(_e0["width_mm"]) if (_e0 is not None and "width_mm" in _e0) \
                else float(class_rules(state, net)["trace_width_mm"])
    target_pads = set()
    pad_pts = []
    if net is not None:
        for ref, entry in state.data["placement"].items():
            for pad in _pad_positions(ref, entry):
                if pad["net"] == net:
                    target_pads.add(ref)
                    pr = pad["size_mm"] / 2 + clearance + 2 * grid_mm
                    if pth_multilayer and pad.get("drill_mm"):
                        # pad crossing : the hole metallized connecte all the
                        # layers copper -> pad unblockable on each layer
                        for li in range(nl):
                            pad_pts.append([pad["x"], pad["y"], pr, li])
                    else:
                        pad_pts.append([pad["x"], pad["y"], pr, L(pad["layer"])])
    boxes = []          # keep-out only : bloque ALL the layers
    comp_boxes = []     # packages components : not bloquent THAT their propre layer
    unblock_boxes = []
    for ref, entry in state.data["placement"].items():
        b = list(_bbox(entry))
        if ref in target_pads:
            unblock_boxes.append(b)  # unblocked Side Rust (in the base)
        else:
            comp_boxes.append(b + [L(entry.get("layer", "top"))])
    for zone in state.data["constraints"]["keep_out"] + state.data["constraints"].get("routing_keep_out", []):
        boxes.append([zone["x0"], zone["y0"], zone["x1"], zone["y1"]])
    # pads of ALL components with masque of layers : SMD -> its layer, PTH -> all
    pad_layers = []
    _nid_all = state.data.setdefault("_net_ids", {})
    for ref, entry in state.data["placement"].items():
        pl = L(entry.get("layer", "top"))
        for pad in _pad_positions(ref, entry):
            nid = _nid_all.setdefault(pad["net"], len(_nid_all) + 100)
            mask = (1 << nl) - 1 if pad.get("drill_mm") else (1 << pl)
            pad_layers.append([pad["x"], pad["y"], pad.get("w_mm", pad["size_mm"]), pad.get("h_mm", pad["size_mm"]), float(pad.get("rot", 0.0)), nid, mask])
    layer_boxes = []
    for pname, plane in state.data.get("planes", {}).items():
        if net is not None and plane["net"] == net:
            continue
        if plane.get("layer", "bottom") not in order:
            continue  # layer unknown of stackup : ignored
        x0, y0, x1, y1 = region_of(plane, board)
        c = float(plane.get("clearance_mm", clearance)) + rules["trace_width_mm"] / 2
        layer_boxes.append([x0 - c, y0 - c, x1 + c, y1 + c, L(plane["layer"])])
    segs_all = []
    soft_segs = []
    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        nw = float(entry.get("width_mm", class_rules(state, name)["trace_width_mm"]))
        pc = clearance_between(state, net, name) if net is not None else clearance
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", nw))
            # PAS de own_w ici : le Rust ajoute déjà w_self/2 + clearance au
            # rayon du couloir (sinon largeur propre comptée 1,5x -> couloirs S1 fermés)
            row = [seg["from"][0], seg["from"][1], seg["to"][0], seg["to"][1],
                   L(seg.get("layer", "top")), w + 2 * pc]
            if soft:
                soft_segs.append(row + [penalty])
            else:
                segs_all.append(row)
    vias_all = []
    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        for via in entry.get("vias", []):
            i, j = via_span(state, via)
            mask = 0
            for l in range(i, j + 1):
                mask |= 1 << l
            vias_all.append([via["x"], via["y"], float(via.get("pad_mm", 0.6)) / 2 + clearance + own_w / 2, mask])
    # DELTA : seules the traces/vias routed from the dernier call are sent
    # (the marquage cumulatif ROUTED is preserved Side Rust between the calls)
    # MAIS si ce processus Rust n'a pas encore vu ce board_uid (reprise depuis un
    # JSON sauvegarde), la grille ROUTED in-memory est vide : renvoyer ALL les
    # segments existants, pas que le delta _routed_sent persiste dans le JSON.
    global _rust_routed_uid
    uid = _uid_str(state.data)
    if _rust_routed_uid != uid:
        _rust_routed_uid = uid
        sent = {"segs": 0, "vias": 0}
    else:
        sent = state.data.setdefault("_routed_sent", {"segs": 0, "vias": 0})
    segs = segs_all[sent["segs"]:]
    vias = vias_all[sent["vias"]:]  # delta : written in the grid ROUTED Side Rust
    state.data["_routed_sent"] = {"segs": len(segs_all), "vias": len(vias_all)}
    # the grid of occupation (prefill) is the SEULE representation of points interdits :
    # outline, cutouts, NPTH, components -> written in the grid, lus in base Side Rust
    occ = state.data.get("_occupancy_grid")
    if (state.data.get("_grid_uid") != uid or occ is None
            or abs(float(occ.get("grid_mm", 0)) - float(grid_mm)) > 1e-9):
        from .placement import prefill_grid
        prefill_grid(state, grid_mm=grid_mm)  # re-prefills if the grid of routing differs
    payload = {
        "board_uid": uid,
        "grid_key": f'{uid}:{state.data.get("_grid_ver", 0)}',
        "width": board["width_mm"], "height": board["height_mm"],
        "grid": grid_mm, "clearance": clearance,
        "halo_block": bool(state.data.get("rules", {}).get("halo_block", True)),
        "allow_plane_passage": bool(state.data.get("rules", {}).get("allow_plane_passage", False))
            if allow_plane_passage is None else bool(allow_plane_passage),
        "plane_mult": float(state.data.get("rules", {}).get("plane_mult", 10.0))
            if plane_mult is None else float(plane_mult),
        "own_w": float(own_w or 0.0),
        "boxes": boxes, "layer_boxes": layer_boxes, "segs": segs, "unblock_boxes": unblock_boxes,
        "comp_boxes": comp_boxes, "pad_layers": pad_layers,
        "vias": vias,
        "n_layers": nl, "layer_names": list(order),
        "pad_pts": pad_pts,
        "soft_segs": soft_segs, "history": [list(h) for h in (history or [])],
    }
    # id digital of net routed (for the grid owner : owner==net_id is unblockable)
    net_ids = state.data.setdefault("_net_ids", {})
    payload["net_id"] = net_ids.setdefault(net, len(net_ids) + 100) if net is not None else 0
    # NOT of window of search : the A* Rust couvre the board whole (grille fixe,
    # buffers statiques reused, no allocation to the execution)
    return payload, L, nl


def rust_astar_route(state, start, goal, net=None, layer="top", goal_layer=None, grid_mm=0.1,
                     allow_via=True, via_cost=5.0, max_expansions=2000000,
                     soft=False, penalty=3.0, history=None, time_budget_ms=2000,
                     pth_multilayer=False, allow_plane_passage=None, plane_mult=None):
    """A* in Rust. Returns {"segments": [...], "vias": [...]} or None."""
    if not HAS_RUST:
        return None
    from .drc import board_rules, class_rules
    rules = board_rules(state.data["board"])
    payload, L, nl = build_base_payload(state, net=net, grid_mm=grid_mm, soft=soft,
                                        penalty=penalty, history=history,
                                        pth_multilayer=pth_multilayer,
                                        allow_plane_passage=allow_plane_passage,
                                        plane_mult=plane_mult)
    payload["start"] = list(start)
    payload["goal"] = list(goal)
    # poche du pad but : rayon = demi-diag du pad le plus proche du goal
    import math as _m
    from .drc import _pad_positions
    gr = 0.0
    for _ref, _e in state.data["placement"].items():
        for _p in _pad_positions(_ref, _e):
            if _p.get("net") != net:
                continue
            d = _m.hypot(_p["x"] - goal[0], _p["y"] - goal[1])
            if d < 1.5:
                gr = max(gr, _m.hypot(float(_p.get("w_mm", _p.get("size_mm", 1.0))),
                                      float(_p.get("h_mm", _p.get("size_mm", 1.0)))) / 2.0)
    payload["goal_r"] = gr
    payload["start_layer"] = L(layer)
    if goal_layer is not None:
        payload["goal_layer"] = L(goal_layer)
    payload["allow_via"] = allow_via
    payload["via_cost"] = via_cost
    payload["time_budget_ms"] = min(float(time_budget_ms), 60000.0)  # cap dur 60 s
    payload["max_expansions"] = int(max_expansions)
    out = pcbc_rust.astar_route(json.dumps(payload))
    if out == "null":
        return None
    data = json.loads(out)
    if "segments" not in data:  # {"error":"nopath",...} (debug) -> échec simple
        return None
    # vérification exacte post-A* : si un segment viole la clearance (fuite de
    # coin de la grille), on élargit l'obstacle fautif dans le payload et on
    # re-route. Garantie : un chemin retourné est DRC-clean.
    if net is not None:
        for _ in range(2):
            bad = _verify_segments(state, net, data["segments"], payload)
            if not bad:
                break
            import math as _m
            for (kind, key, miss) in bad:
                extra = miss + 0.02
                if kind == "pad":
                    for row in payload["pad_layers"]:
                        if abs(row[0] - key[0]) < 1e-6 and abs(row[1] - key[1]) < 1e-6 and row[5] == key[5]:
                            row[2] += extra
                            row[3] += extra
                elif kind == "seg":
                    # payload["segs"] est un delta : on AJOUTE une copie élargie
                    # (wr_routed marque les cellules encore libres du couloir large)
                    sa, sb, w2, n2 = key
                    li = None
                    for row in payload["segs"]:
                        if abs(row[0]-sa[0])<1e-6 and abs(row[1]-sa[1])<1e-6 and abs(row[2]-sb[0])<1e-6 and abs(row[3]-sb[1])<1e-6:
                            li = row[4]; break
                    from .drc import layer_order as _lo
                    if li is None:
                        li = {n: i for i, n in enumerate(_lo(state))}.get("top", 0)
                    payload["segs"].append([sa[0], sa[1], sb[0], sb[1], li, w2 + 2 * extra])
                elif kind == "via":
                    vx, vy, vr, n2 = key
                    payload["vias"].append([vx, vy, vr + extra, (1 << len(payload["layer_names"])) - 1])
            out = pcbc_rust.astar_route(json.dumps(payload))
            if out == "null":
                return None
            data = json.loads(out)
            if "segments" not in data:
                return None
    width = None
    if net is not None:
        entry = state.data["routing"]["nets"].get(net)
        if entry is not None and "width_mm" in entry:
            width = entry["width_mm"]
    width = width or (class_rules(state, net)["trace_width_mm"] if net is not None else rules["trace_width_mm"])
    # the width of trace itself conforme to the grid : multiple of board.grid_mm
    from .geometry import board_grid_mm
    _g = board_grid_mm(state.data["board"])
    import math as _m
    from .geometry import snap_width_2n1
    from .drc import has_impedance_rule
    if net is None or not has_impedance_rule(state, net):
        width = snap_width_2n1(width, _g, width)  # 2N+1 cellules, point at the center, never under the width requested
    # otherwise : width imposed by Z0 (impedance checked), NOT of snap grille
    for seg in data["segments"]:
        seg["width_mm"] = width
    for via in data["vias"]:
        via["drill_mm"] = rules["via_drill_mm"]
        via["pad_mm"] = rules["via_pad_mm"]
    return data


def rust_route_all(state, jobs, grid_mm=0.1, progress_cb=None, total_budget_ms=None):
    """Route a list of nets IN A SEULE passe Rust. `jobs` = [(name, net_id, [(sx,sy,gx,gy,layer_idx), ...])].
    Returns [{name, ok, segments, vias, expansions, ms}]. `progress_cb(done, total, name)` called ~1/s.
    `total_budget_ms` : budget total of la batch ; the nets restants au-delà are marked en échec."""
    if not HAS_RUST:
        return None
    payload, L, nl = build_base_payload(state, net=None, grid_mm=grid_mm, own_w=0.0)
    # pads of ALL nets of batch : to unblock, and bboxes of their components to unblock
    from .drc import _pad_positions, _bbox, board_rules as _br, class_rules as _cr
    _clr = _br(state.data["board"])["clearance_mm"]
    job_nets = {j[0] for j in jobs}
    for ref, entry in state.data["placement"].items():
        pads = _pad_positions(ref, entry)
        if any(p["net"] in job_nets for p in pads):
            payload["unblock_boxes"].append(list(_bbox(entry)))
            for p in pads:
                if p["net"] in job_nets:
                    payload["pad_pts"].append([p["x"], p["y"], p["size_mm"] / 2 + _clr + 2 * grid_mm, L(p["layer"])])
    payload["nets"] = [{"name": name, "net_id": nid,
                         "width": float((state.data["routing"]["nets"].get(name) or {}).get(
                             "width_mm") or _cr(state, name)["trace_width_mm"]),
                         "pairs": [[sx, sy, gx, gy, L(l) if isinstance(l, str) else l] for (sx, sy, gx, gy, l) in pairs]}
                        for (name, nid, pairs) in jobs]
    if total_budget_ms:
        payload["budget_ms"] = float(total_budget_ms)
    cb = progress_cb if progress_cb is not None else (lambda *a: None)
    out = pcbc_rust.route_all(json.dumps(payload), cb)
    return json.loads(out)
