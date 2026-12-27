"""Routage : A* en Rust (netgen_rust, obligatoire) + orchestration connect_net.

Le A* pur Python a été supprimé : build requis, `cd rust && cargo build --release`
puis copier libnetgen_rust.so en netgen_rust.so (voir rust/build.sh).
"""

import math
from .geometry import board_grid_mm

from .drc import _seg_of, _union_touching_endpoints, _UnionFind, _pad_positions, board_rules
from .router_rust import HAS_RUST, rust_astar_route

if not HAS_RUST:
    raise ImportError(
        "netgen_rust (extension Rust) requise pour le routage : "
        "cd rust && cargo build --release && cp target/release/libnetgen_rust.so netgen_rust.so"
    )


import time as _time

# Plafond dur par défaut sur CHAQUE appel de routage (A*, batch, rescue) :
# aucun appel ne dépasse 60 s, quoi qu'on lui demande. La durée ne résout pas
# les problèmes de design — un net qui ne passe pas en 60 s ne passera pas.
TIME_BUDGET_CAP_MS = 60_000

class RouteTimeout(Exception):
    """Levée quand un appel A* atteint le plafond de temps (TIME_BUDGET_CAP_MS)
    ou le plafond d'expansions — code retour spécifique 'timeout' du Rust."""

def _cap_budget(time_budget_ms):
    """Ramène tout budget demandé sous le plafond par défaut de 60 s."""
    try:
        return min(float(time_budget_ms), TIME_BUDGET_CAP_MS)
    except (TypeError, ValueError):
        return TIME_BUDGET_CAP_MS

ROUTE_STATS = {"calls": 0, "timeouts": 0, "failures": 0, "ms_total": 0.0, "per_net_ms": {},
               "failed_nets": [], "expansions": 0, "per_net_exp": {}}  # [(net, raison)] : nets non routés (max_attempts ou impossible)


def astar_route(state, start, goal, net=None, layer="top", goal_layer=None, grid_mm=0.1,
                allow_via=True, via_cost=5.0, max_expansions=200000,
                soft=False, penalty=3.0, history=None, time_budget_ms=2000,
                pth_multilayer=False):
    """Route A* (Rust) entre deux points. Retourne {"segments", "vias"} ou None.
    Tout appel est capé à TIME_BUDGET_CAP_MS (60 s) quoi qu'on demande.
    soft=True : les pistes des autres nets ne bloquent pas, elles coutent
    `penalty` de plus (congestion négociée PathFinder) ; `history` est une
    liste de [x, y, layer, cost] de cellules déjà congestionnées."""
    time_budget_ms = _cap_budget(time_budget_ms)
    t0 = _time.perf_counter()
    r = rust_astar_route(state, start, goal, net=net, layer=layer, grid_mm=grid_mm,
                         allow_via=allow_via, via_cost=via_cost,
                         max_expansions=max_expansions * 10,
                         soft=soft, penalty=penalty, history=history,
                         time_budget_ms=time_budget_ms, goal_layer=goal_layer,
                         pth_multilayer=pth_multilayer)
    dt = (_time.perf_counter() - t0) * 1000.0
    ROUTE_STATS["calls"] += 1
    ROUTE_STATS["ms_total"] += dt
    if net:
        ROUTE_STATS["per_net_ms"][net] = ROUTE_STATS["per_net_ms"].get(net, 0.0) + dt
    if r is None:
        ROUTE_STATS["failures"] += 1
    elif r.get("timeout"):
        ROUTE_STATS["timeouts"] += 1
        raise RouteTimeout(f"A* timeout après {time_budget_ms:.0f} ms (cap {TIME_BUDGET_CAP_MS} ms)")
    else:
        ROUTE_STATS["expansions"] = ROUTE_STATS.get("expansions", 0) + r.get("expansions", 0)
        if net:
            ROUTE_STATS["per_net_exp"][net] = ROUTE_STATS["per_net_exp"].get(net, 0) + r.get("expansions", 0)
    return r


def min_pad_pitch_mm(state):
    """Plus petit pitch (distance centre à centre) entre pads d'un même composant.
    La grille de routage doit être inférieure à ce pitch pour atteindre les pads."""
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
    """Racines union-find des pads d'un net selon les segments/vias déjà routés
    (même critère que le DRC net_connectivity, sans les plans)."""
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
    """astar_route sans lever RouteTimeout : un timeout rend None (échec simple)."""
    try:
        return astar_route(*a, **kw)
    except RouteTimeout:
        return None

def _fanout_target_layers(state, net, pad_layer):
    """Couches candidates pour la via de fanout : ni la couche du pad, ni les
    plans servant d'autres nets. Couches médianes d'abord."""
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
    """Fanout dogbone (escape routing) : pad a -> via placée dans l'interstice,
    direction opposee au centre du composant -> pad b. Retourne True si connecte."""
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
                                 time_budget_ms=time_budget_ms, pth_multilayer=pth_multilayer)
                if r1 is None:
                    continue
                for seg in r1["segments"]:
                    state.add_segment(net, seg)
                for via in r1["vias"]:
                    state.add_via(net, via)
                r2 = _astar_no_timeout(state, (vx, vy), (b["x"], b["y"]), net=net,
                                 layer=order[t], goal_layer=b["layer"], grid_mm=grid_mm,
                                 allow_via=True, soft=soft, penalty=penalty, history=history,
                                 max_expansions=max_expansions, time_budget_ms=time_budget_ms,
                                 pth_multilayer=pth_multilayer)
                if r2 is not None:
                    for seg in r2["segments"]:
                        state.add_segment(net, seg)
                    for via in r2["vias"]:
                        state.add_via(net, via)
                    return True
    return False


def escape_fanout_pass(state, grid_mm=None, fine_pitch_mm=1.0, max_dist_mm=4.0,
                      via_in_pad=False, nets=None):
    """Passe d'escape dédiée AVANT le batch : pour chaque pad de composant
    fine-pitch (pitch <= fine_pitch_mm), poser une via au point libre le plus
    proche hors des footprints (direction radiale depuis le centre du composant),
    puis router pad -> via en direct sur la couche du pad. Le batch peut ensuite
    emprunter ces segments (owner == net_id, passables pour le net).
    `via_in_pad=True` (option utilisateur) : pose aussi une via traversante au
    CENTRE des pads PTH (drill_mm) — jamais sur les pads SMD.
    `nets` : liste de nets à escaper (escape) (défaut None = tous les nets non-plan)."""
    from .drc import _bbox
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])
    deadline = _time.time() + TIME_BUDGET_CAP_MS / 1000.0  # la passe entière est capée à 60 s
    rules = board_rules(state.data["board"])
    clearance = float(rules.get("clearance_mm", 0.2))
    via_pad = float(rules.get("via_pad_mm", 0.5))
    plane_nets = {p["net"] for p in state.data.get("planes", {}).values()}
    placed = state.data["placement"]
    if via_in_pad:
        for ref, entry in placed.items():
            for pad in _pad_positions(ref, entry):
                if not pad.get("net") or not pad.get("drill_mm"):
                    continue  # via-in-pad réservé aux pads traversants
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
    # pré-filtre géométrique gratuit : pads et vias des AUTRES nets (évite un A*
    # par candidat) — la via doit être à plus de via_pad/2+clearance de tout
    other_pads = [(p["x"], p["y"], p.get("size_mm", 1.0) / 2, p["net"])
                  for ref, e in placed.items() for p in _pad_positions(ref, e)]
    other_vias = [(v["x"], v["y"], float(v.get("pad_mm", via_pad)) / 2, v.get("net"))
                  for nm, e in state.data["routing"]["nets"].items()
                  for v in e.get("vias", [])]
    # hash spatial 2 mm pour un test de proximité O(1) (sinon O(nb_pads) par candidat)
    CELL = 2.0
    pad_grid = {}
    for (px, py, pr, pn) in other_pads:
        pad_grid.setdefault((int(px // CELL), int(py // CELL)), []).append((px, py, pr, pn))
    via_grid = {}
    for (px, py, pr, pn) in other_vias:
        via_grid.setdefault((int(px // CELL), int(py // CELL)), []).append((px, py, pr, pn))
    # segments des autres nets (bbox) pour le test de trajet
    from .drc import _seg_rect_dist as _srd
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
    trace_w = float(rules.get("trace_width_mm", 0.2))

    def _seg_clear(pad, vx, vy, net):
        """Le trajet droit pad->(vx,vy) doit rester à >= clearance du bord de
        tout pad étranger (sinon la piste d'escape viole le DRC net_clearance)."""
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
        # trajet vs segments étrangers (bbox) : distance centre-a-bbox >= clearance + demi-largeurs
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
        """Test géométrique seul (pas d'A*) : hors du footprint DU PAD (les
        courtyards des autres composants ne bloquent pas une via — seuls les
        pads/vias des autres nets comptent), loin des pads/vias étrangers.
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
    # tous les pads fine-pitch à couvrir (ceux restants non traités, ex. cap 60 s,
    # sont aussi bloquants)
    todo = []
    for ref, entry in placed.items():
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
    missing = []  # pads fine-pitch sans via d'escape -> bloquant
    for ref, entry in placed.items():
        if _time.time() > deadline:
            break
        pads = [p for p in _pad_positions(ref, entry) if p.get("net")]
        if len(pads) < 2:
            continue
        pitch = min((math.hypot(pads[i]["x"] - pads[j]["x"], pads[i]["y"] - pads[j]["y"])
                     for i in range(len(pads)) for j in range(i + 1, len(pads))),
                    default=99.0)
        if pitch > fine_pitch_mm:
            continue  # pas fine-pitch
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
                continue  # pad déjà doté d'une via d'escape
            # (2) d'abord : via DANS L'INTERSTICE entre ce pad et son voisin le plus
            # proche, si le gap libre tient (via_pad + 2*clearance) — comme KiCad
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
                            state.add_via(net, {"x": mx, "y": my, "type": "through",
                                                "drill_mm": rules["via_drill_mm"],
                                                "pad_mm": via_pad})
                            made += 1
                            continue  # via posée dans l'interstice, pad suivant
            # logique KiCad : piste DROITE de fanout PERPENDICULAIRE à la rangée
            # de pads (pas radiale depuis le centre : sur un SODIMM la rangée interne
            # ferait pointer vers l'autre rangée) + via au premier point où elle
            # tient (1-3 mm), sans A*
            nb0 = min((q for q in pads if q is not pad),
                      key=lambda q: math.hypot(q["x"] - pad["x"], q["y"] - pad["y"]), default=None)
            if nb0 is not None:
                tx, ty = nb0["x"] - pad["x"], nb0["y"] - pad["y"]
                tn = math.hypot(tx, ty) or 1.0
                nx, ny = -ty / tn, tx / tn  # normale à la rangée
                # côté extérieur (away du centre du composant)
                if nx * (pad["x"] - cx) + ny * (pad["y"] - cy) < 0:
                    nx, ny = -nx, -ny
                base = math.atan2(ny, nx)
            else:
                base = math.atan2(pad["y"] - cy, pad["x"] - cx)
            dirs = [base] + [base + math.radians(a) for a in (30, -30, 60, -60, 90, -90, 180)]
            tries = 0
            placed_via = False
            # sortie du bbox du composant le long de la direction (1 candidat),
            # puis quelques pas de secours
            mybox = next((b for b in boxes
                          if b[0] - 1e-9 <= pad["x"] <= b[2] + 1e-9 and
                             b[1] - 1e-9 <= pad["y"] <= b[3] + 1e-9), None)
            for ang in dirs:
                if placed_via or _time.time() > deadline or tries >= 10:
                    break
                ux, uy = math.cos(ang), math.sin(ang)
                d0 = max(pitch, 0.3)
                if mybox is not None:
                    # distance jusqu'au bord du bbox + marge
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
                        continue  # la via ne tient pas ici, on continue plus loin
                    # piste droite pad -> via (logique KiCad), pas d'A* nécessaire
                    state.add_segment(net, {"from": [pad["x"], pad["y"]],
                                            "to": [vx, vy],
                                            "layer": pad["layer"],
                                            "width_mm": rules["trace_width_mm"]})
                    state.add_via(net, {"x": vx, "y": vy, "type": "through",
                                        "drill_mm": rules["via_drill_mm"],
                                        "pad_mm": via_pad})
                    made += 1
                    placed_via = True
            if not placed_via:
                # généralisation : même sans via, la piste de fanout sort le pad
                # de la rangée (comme KiCad sur J15 : 0 via, pistes seules) —
                # on essaie les 8 directions, pas seulement la normale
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
                    made += 1
                else:
                    missing.append(f"{ref}.{pad.get('number')}")
    missing += [f"{r}.{p.get('number')}" for (r, p) in todo
                if (r, round(p['x'],6), round(p['y'],6), p.get('number')) in todo_set]
    if missing:
        raise RuntimeError(
            f"escape fanout INCOMPLET : {len(missing)} pad(s) fine-pitch sans via "
            f"d'escape (bloquant) : {', '.join(missing[:20])}")
    return made


def connect_net(state, net, grid_mm=None, max_attempts=50, soft=False, penalty=3.0, history=None,
                max_expansions=200000, time_budget_ms=2000, fanout=None, pth_multilayer=None):
    """Connecte entre eux tous les pads d'un net (A* Rust + vias), journalisé.

    La grille effective est plafonnée à la moitié du plus petit pitch de pads
    (la grille doit rester < pitch pour atteindre les pads). Tout appel A* est
    capé à TIME_BUDGET_CAP_MS (60 s)."""
    time_budget_ms = _cap_budget(time_budget_ms)
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])  # grille unique de la carte
    pads = []
    for ref, entry in state.data["placement"].items():
        for pad in _pad_positions(ref, entry):
            if pad["net"] == net:
                pads.append(pad)
    # ordre canonique (indépendant du hash seed / de l'ordre d'insertion du dict)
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
        main_root = min(sorted(set(roots)), key=lambda r: (-roots.count(r), r))  # déterministe (hash-seed)
        a = next(p for k, p in enumerate(pads) if roots[k] == main_root)
        others = [(math.hypot(p["x"] - a["x"], p["y"] - a["y"]), p)
                  for k, p in enumerate(pads) if roots[k] != main_root]
        others.sort(key=lambda t: t[0])
        routed = False
        # points de passage déclarés (ng.waypoint) : chaînés entre a et b
        wps = (state.data.get("rules", {}).get("net_options", {}).get(net, {})
               .get("waypoints", []))
        for _dist, b in others:
            result = None
            chain = [(wp["x"], wp["y"], wp.get("layer", a["layer"])) for wp in wps] + \
                    [(b["x"], b["y"], b["layer"])]
            cur = (a["x"], a["y"], a["layer"])
            for g in (grid_mm,):  # la grille ne change JAMAIS de taille
                ok_chain = True
                for (gx_, gy_, gl) in chain:
                    leg = _astar_no_timeout(state, (cur[0], cur[1]), (gx_, gy_),
                                            net=net, layer=cur[2], goal_layer=gl, grid_mm=g,
                                            soft=soft, penalty=penalty, history=history,
                                            max_expansions=max_expansions,
                                            time_budget_ms=time_budget_ms,
                                            pth_multilayer=pth_multilayer)
                    if leg is None:
                        ok_chain = False
                        break
                    for seg in leg["segments"]:
                        state.add_segment(net, seg)
                    for via in leg["vias"]:
                        state.add_via(net, via)
                    cur = (gx_, gy_, gl)
                if ok_chain:
                    result = {"segments": [], "vias": []}  # marqué routé
                    break
            if result is None and fanout and not soft:
                # escape routing : pad -> via dans l'interstice -> cible
                if (_fanout_route(state, a, b, net, g, soft, penalty, history,
                                  max_expansions, time_budget_ms, pth_multilayer)
                        or _fanout_route(state, b, a, net, g, soft, penalty, history,
                                         max_expansions, time_budget_ms, pth_multilayer)):
                    result = {"segments": [], "vias": []}  # marqué routé
            if result is not None:
                routed = True
                break
        if not routed:
            ROUTE_STATS["failed_nets"].append(
                (net, "impossible : aucun chemin A* trouvé (obstacles)"))
            return False
    if len(set(components())) > 1:
        ROUTE_STATS["failed_nets"].append(
            (net, f"max_attempts={max_attempts} atteint, net encore coupé"))
        return False
    return True


def _net_conflicts(state, nets, grid_mm):
    """Cellules de la grille occupées par au moins 2 nets différents
    (conflits de congestion PathFinder). Retourne [(x_mm, y_mm, layer_idx)]."""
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
    """Routage avec congestion négociée (PathFinder) : à chaque itération, tous
    les nets sont re-routés, les cellules déjà occupées par un autre net
    coûtent `penalty * (1 + it)` de plus ; les cellules en conflit voient leur
    coût d'historique augmenté et les nets concernés sont rip-up et re-routés.
    `deadline` (time.time()) : arrêt entre deux nets au-delà. Retourne True si
    aucun conflit ne reste."""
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
    """Nets impliqués dans au moins une cellule de conflit (occupation partagée)."""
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
    """Passe de secours pour nets en échec : congestion négociée (soft) sur ces nets,
    puis rip-up des AUTRES nets impliqués dans un conflit -> re-routage dur, et
    re-routage dur des nets de secours. Budgets stricts : `time_budget_ms` réel
    par appel A*, `max_iter` capé, et deadline global `max_total_ms` — au-delà,
    les nets restants sont rendus tels quels (rapportés, pas retentés)."""
    if grid_mm is None:
        grid_mm = board_grid_mm(state.data["board"])
    from .drc import run_drc
    deadline = _time.time() + max_total_ms / 1000.0
    nets = list(nets)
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
        victims = sorted(n for n in conflicts if n not in nets)
        for net in victims:
            state.route_net(net, segments=[], vias=[])  # rip-up
        for net in victims:
            if _time.time() > deadline:
                break
            connect_net(state, net, grid_mm=grid_mm, max_attempts=4,
                        time_budget_ms=time_budget_ms)
        # re-tente les nets de secours en dur après libération d'espace (un seul
        # run_drc global, pas un par net)
        failing_now = {v.net for v in run_drc(state) if v.rule == "net_connectivity"
                       and v.severity == "error"}
        nets = [n for n in nets if n in failing_now]
    # dernier essai dur sur ceux qui restent (budget court, deadline global)
    for net in nets:
        if _time.time() > deadline:
            break
        connect_net(state, net, grid_mm=grid_mm, max_attempts=4,
                    time_budget_ms=time_budget_ms)
    return nets


def route_diff_pair(state, name, grid_mm=0.1):
    """Route une paire différentielle déclarée via `diff_pair(name, P, M)` :
    route P puis M (les pistes de P servent d'obstacles à M), puis
    length-matche le plus court avec un trombone. Retourne True si les
    deux nets sont fully connectés."""
    from .drc import net_length_mm
    rule = next((r for r in state.data["rules"]["custom_rules"]
                 if r.get("kind") == "diff_pair" and r.get("name") == name), None)
    if rule is None:
        raise ValueError(f"paire différentielle inconnue: {name!r}")
    net_p, net_m = rule["nets"]
    ok_p = connect_net(state, net_p, grid_mm=grid_mm)
    ok_m = connect_net(state, net_m, grid_mm=grid_mm)
    lp, lm = net_length_mm(state, net_p), net_length_mm(state, net_m)
    tol = float(rule.get("tolerance_mm", 0.25))
    if lp > 0 and lm > 0 and abs(lp - lm) > tol:
        add_trombone(state, net_p if lp < lm else net_m, abs(lp - lm))
    return ok_p and ok_m


def length_match_groups(state):
    """Length-matche tous les groupes de longueur : le net le plus court de
    chaque groupe recoit un trombone pour rattraper le plus long (si l'ecart
    depasse la tolerance du groupe). Journalisé. Retourne {groupe: skew_final}."""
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
    """Allonge un net d'environ `extra_mm` par un zigzag (trombone) inséré
    au milieu de son plus long segment. Journalisé (undoable)."""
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

    # amplitude max autorisée : le zigzag ne doit pas sortir du contour de
    # carte (marge = demi-largeur de piste) ; si la place manque, on augmente
    # le nombre de dents (amplitude plus faible) plutôt que de déborder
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


def connect_nets_batch(state, nets, grid_mm=None, progress_cb=None):
    """Route une liste de nets en UNE SEULE passe Rust (la boucle tourne côté Rust,
    `progress_cb(done, total, name)` est appelé ~1 fois/s pour une barre de progression).
    Retourne {net: bool}."""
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
        """Point de départ effectif : la via d'escape posée à côté du pad si
        elle existe (routage via->via, comme KiCad), sinon le pad lui-même."""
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
            continue  # déjà fully connecté (ex. retouche manuelle) : on ne reroute pas
        a = pads[0]
        ax, ay = _escape_pt(net, a)
        pairs = []
        for p in pads[1:]:
            px, py = _escape_pt(net, p)
            pairs.append((ax, ay, px, py, a["layer"]))
        nid = net_ids.setdefault(net, len(net_ids) + 2)
        jobs.append((net, nid, pairs))
    if not jobs:
        return {n: True for n in nets}
    results = rust_route_all(state, jobs, grid_mm=grid_mm, progress_cb=progress_cb)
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
            ROUTE_STATS["failed_nets"].append((net, "impossible : aucun chemin A* trouvé (obstacles)"))
        # largeur 2N+1 x grille + application des résultats
        from .geometry import board_grid_mm as _bgm
        import math as _m
        _g = _bgm(state.data["board"])
        entry = state.data["routing"]["nets"].get(net)
        w = (entry or {}).get("width_mm") or class_rules(state, net)["trace_width_mm"]
        from .geometry import snap_width_2n1
        from .drc import has_impedance_rule
        if not has_impedance_rule(state, net):
            w = snap_width_2n1(w, _g, w)  # jamais sous la largeur demandée du net
        # sinon : largeur imposée par Z0 (impédance contrôlée), PAS de snap grille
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
