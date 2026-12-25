import heapq
import math

from .drc import _bbox, _pad_positions, _seg_of, _point_seg_dist, class_rules, clearance_between, ipc_rules
from .planes import region_of

_DIRS = [
    (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
    (1, 1, math.sqrt(2)), (-1, 1, math.sqrt(2)),
    (1, -1, math.sqrt(2)), (-1, -1, math.sqrt(2)),
]


def _obstacle_grid(state, net, grid_mm):
    """Grille d'obstacles par couche (0=top, 1=bottom) pour le net cible.

    Bloquent : boîtiers des composants, zones interdites, et pistes des AUTRES
    nets (élargies de leur demi-largeur + clearance IPC). Les segments du net
    cible restent conducteurs.
    """
    board = state.data["board"]
    rules = ipc_rules(board.get("ipc_class", "2"))
    clearance = rules["clearance_mm"]
    w, h = float(board["width_mm"]), float(board["height_mm"])
    nx, ny = int(round(w / grid_mm)) + 1, int(round(h / grid_mm)) + 1
    blocked = [[[False, False] for _ in range(ny)] for _ in range(nx)]

    def mark(cx, cy, radius, layers=(0, 1)):
        ix0 = max(0, int((cx - radius) / grid_mm))
        ix1 = min(nx - 1, int((cx + radius) / grid_mm) + 1)
        iy0 = max(0, int((cy - radius) / grid_mm))
        iy1 = min(ny - 1, int((cy + radius) / grid_mm) + 1)
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                px, py = ix * grid_mm, iy * grid_mm
                if math.hypot(px - cx, py - cy) <= radius + grid_mm / 2:
                    for layer in layers:
                        blocked[ix][iy][layer] = True

    def mark_box(x0, y0, x1, y1, expand, layers=(0, 1)):
        ix0 = max(0, int((x0 - expand) / grid_mm))
        ix1 = min(nx - 1, int((x1 + expand) / grid_mm) + 1)
        iy0 = max(0, int((y0 - expand) / grid_mm))
        iy1 = min(ny - 1, int((y1 + expand) / grid_mm) + 1)
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                for layer in layers:
                    blocked[ix][iy][layer] = True

    target_pads = set()
    if net is not None:
        for ref, entry in state.data["placement"].items():
            for pad in _pad_positions(ref, entry):
                if pad["net"] == net:
                    target_pads.add(ref)
    for ref, entry in state.data["placement"].items():
        if ref in target_pads:
            continue  # boîtier du net cible : ses pads sont des points de connexion
        x0, y0, x1, y1 = _bbox(entry)
        mark_box(x0, y0, x1, y1, clearance)

    for zone in state.data["constraints"]["keep_out"]:
        mark_box(zone["x0"], zone["y0"], zone["x1"], zone["y1"], clearance)

    for zone in state.data["constraints"].get("routing_keep_out", []):
        mark_box(zone["x0"], zone["y0"], zone["x1"], zone["y1"], clearance)

    # un plan est obstacle pour les autres nets, conducteur pour le sien
    for pname, plane in state.data.get("planes", {}).items():
        if net is not None and plane["net"] == net:
            continue
        if plane.get("layer", "bottom") not in ("top", "bottom"):
            continue  # plan interne (L2/L3...) : ne bloque pas les couches signal
        x0, y0, x1, y1 = region_of(plane, board)
        c = float(plane.get("clearance_mm", clearance))
        layer_i = 0 if plane.get("layer", "bottom") == "top" else 1
        mark_box(x0, y0, x1, y1, c, layers=(layer_i,))

    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        for via in entry.get("vias", []):
            mark(float(via["x"]), float(via["y"]), float(via.get("pad_mm", 0.6)) / 2 + clearance)
        net_width = float(entry.get("width_mm", class_rules(state, name)["trace_width_mm"]))
        pair_c = clearance_between(state, net, name) if net is not None else clearance
        for seg in entry.get("segments", []):
            a, b = _seg_of(seg)
            layer = 0 if seg.get("layer", "top") == "top" else 1
            w = float(seg.get("width_mm", net_width))
            r = w / 2 + pair_c
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            steps = max(1, int(length / (grid_mm / 2)))
            for s in range(steps + 1):
                t = s / steps
                mark(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), r, layers=(layer,))
    return blocked, nx, ny


def astar_route(state, start, goal, net=None, layer="top", grid_mm=0.1,
                allow_via=True, via_cost=5.0, max_expansions=200000):
    from .router_rust import rust_astar_route, HAS_RUST
    if HAS_RUST:
        r = rust_astar_route(state, start, goal, net=net, layer=layer, grid_mm=grid_mm,
                             allow_via=allow_via, via_cost=via_cost,
                             max_expansions=max_expansions * 10)
        if r is not None:
            return r
    """Route déterministe A* sur grille entre deux points.

    `start`/`goal` : (x, y) en mm. `layer` : couche de départ.
    Retourne {"segments": [...], "vias": [...]} ou None si pas de chemin.
    Les vias ne sont posés qu'avec `allow_via` (changement de couche, coût fixe).
    """
    board = state.data["board"]
    rules = ipc_rules(board.get("ipc_class", "2"))
    blocked, nx, ny = _obstacle_grid(state, net, grid_mm)

    def cell(x, y):
        return min(nx - 1, max(0, int(round(x / grid_mm)))), min(ny - 1, max(0, int(round(y / grid_mm))))

    sx, sy = cell(*start)
    gx, gy = cell(*goal)
    start_layer = 0 if layer == "top" else 1
    for layer_i in (0, 1):
        blocked[sx][sy][layer_i] = False
        blocked[gx][gy][layer_i] = False
    # libère les cellules autour des pads du net cible, assez loin pour sortir
    # de la boîte élargie du composant (rayon = demi-pad + clearance + 2x grille)
    if net is not None:
        pad_clearance = rules["clearance_mm"]
        for ref, entry in state.data["placement"].items():
            for pad in _pad_positions(ref, entry):
                if pad["net"] != net:
                    continue
                pr = pad["size_mm"] / 2 + pad_clearance + 2 * grid_mm
                pix, piy = cell(pad["x"], pad["y"])
                for ix in range(max(0, pix - 4), min(nx, pix + 5)):
                    for iy in range(max(0, piy - 4), min(ny, piy + 5)):
                        if math.hypot(ix * grid_mm - pad["x"], iy * grid_mm - pad["y"]) <= pr:
                            layer_i = 0 if pad["layer"] == "top" else 1
                            blocked[ix][iy][layer_i] = False

    def h(ix, iy):
        return math.hypot((gx - ix) * grid_mm, (gy - iy) * grid_mm)

    open_heap = [(h(sx, sy), 0.0, sx, sy, start_layer)]
    came = {(sx, sy, start_layer): None}
    gscore = {(sx, sy, start_layer): 0.0}
    expansions = 0
    while open_heap:
        f, g, ix, iy, layer_i = heapq.heappop(open_heap)
        if (ix, iy) == (gx, gy):
            path = []
            node = (ix, iy, layer_i)
            while node is not None:
                path.append(node)
                node = came[node]
            path.reverse()
            return _path_to_routing(path, grid_mm, net, state, rules)
        if g > gscore.get((ix, iy, layer_i), math.inf):
            continue
        expansions += 1
        if expansions > max_expansions:
            return None
        for dx, dy, cost in _DIRS:
            jx, jy = ix + dx, iy + dy
            if not (0 <= jx < nx and 0 <= jy < ny):
                continue
            if blocked[jx][jy][layer_i]:
                continue
            if dx != 0 and dy != 0:
                if blocked[ix + dx][iy][layer_i] or blocked[ix][iy + dy][layer_i]:
                    continue
            ng = g + cost * grid_mm
            key = (jx, jy, layer_i)
            if ng < gscore.get(key, math.inf):
                gscore[key] = ng
                came[key] = (ix, iy, layer_i)
                heapq.heappush(open_heap, (ng + h(jx, jy), ng, jx, jy, layer_i))
        if allow_via:
            other = 1 - layer_i
            if not blocked[ix][iy][other]:
                ng = g + via_cost
                key = (ix, iy, other)
                if ng < gscore.get(key, math.inf):
                    gscore[key] = ng
                    came[key] = (ix, iy, layer_i)
                    heapq.heappush(open_heap, (ng + h(ix, iy), ng, ix, iy, other))
    return None


def _path_to_routing(path, grid_mm, net, state, rules):
    segments = []
    vias = []
    width = None
    if net is not None:
        entry = state.data["routing"]["nets"].get(net)
        if entry is not None and "width_mm" in entry:
            width = entry["width_mm"]
    width = width or (class_rules(state, net)["trace_width_mm"] if net is not None else rules["trace_width_mm"])
    i = 0
    while i < len(path) - 1:
        j = i
        while j + 1 < len(path) and path[j + 1][2] == path[i][2]:
            j += 1
        layer = "top" if path[i][2] == 0 else "bottom"
        pts = [(path[k][0] * grid_mm, path[k][1] * grid_mm) for k in range(i, j + 1)]
        # simplifie les points colinéaires
        simplified = [pts[0]]
        for k in range(1, len(pts) - 1):
            ax, ay = simplified[-1]
            bx, by = pts[k]
            cx, cy = pts[k + 1]
            if abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) > 1e-9:
                simplified.append(pts[k])
        simplified.append(pts[-1])
        for k in range(len(simplified) - 1):
            segments.append({
                "from": list(simplified[k]),
                "to": list(simplified[k + 1]),
                "layer": layer,
                "width_mm": width,
            })
        if j + 1 < len(path) and path[j + 1][2] != path[i][2]:
            vias.append({
                "x": path[j][0] * grid_mm,
                "y": path[j][1] * grid_mm,
                "drill_mm": rules["via_drill_mm"],
                "pad_mm": rules["via_pad_mm"],
            })
        i = j + 1 if j + 1 < len(path) and path[j + 1][2] != path[i][2] else j
        if i <= j:
            i = j + 1
    return {"segments": segments, "vias": vias}


def connect_net(state, net, grid_mm=0.1, max_attempts=50):
    """Connecte entre eux tous les pads d'un net (A* + vias), via l'historique.

    Retourne True si tous les pads du net sont en une seule composante.
    """
    from .drc import _UnionFind

    pads = []
    for ref, entry in state.data["placement"].items():
        for pad in _pad_positions(ref, entry):
            if pad["net"] == net:
                pads.append(pad)
    if len(pads) < 2:
        return True

    def components():
        uf = _UnionFind()
        entry = state.data["routing"]["nets"].get(net, {"segments": [], "vias": []})
        endpoints = []
        for i, seg in enumerate(entry.get("segments", [])):
            a, b = _seg_of(seg)
            w = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
            uf.union(f"s{i}a", f"s{i}b")
            endpoints.append((f"s{i}a", a, seg.get("layer", "top"), w / 2))
            endpoints.append((f"s{i}b", b, seg.get("layer", "top"), w / 2))
        from .drc import _union_touching_endpoints
        _union_touching_endpoints(uf, endpoints)
        for j, via in enumerate(entry.get("vias", [])):
            radius = float(via.get("pad_mm", 0.6)) / 2
            for node, (ex, ey), _l, hw in endpoints:
                if math.hypot(ex - float(via["x"]), ey - float(via["y"])) <= radius + hw + 1e-9:
                    uf.union(f"v{j}", node)
        for k, pad in enumerate(pads):
            for node, (ex, ey), layer, hw in endpoints:
                if layer != pad["layer"]:
                    continue
                if math.hypot(ex - pad["x"], ey - pad["y"]) <= pad["size_mm"] / 2 + hw + 1e-9:
                    uf.union(f"p{k}", node)
        return [uf.find(f"p{k}") for k in range(len(pads))]

    attempts = 0
    while len(set(components())) > 1 and attempts < max_attempts:
        attempts += 1
        roots = components()
        main_root = max(set(roots), key=roots.count)
        a = next(p for k, p in enumerate(pads) if roots[k] == main_root)
        others = [(math.hypot(p["x"] - a["x"], p["y"] - a["y"]), p)
                  for k, p in enumerate(pads) if roots[k] != main_root]
        others.sort(key=lambda t: t[0])
        routed = False
        for _dist, b in others:
            result = None
            for g in (grid_mm, grid_mm / 2, grid_mm / 4):
                result = astar_route(state, (a["x"], a["y"]), (b["x"], b["y"]),
                                    net=net, layer=a["layer"], grid_mm=g)
                if result is not None:
                    break
            if result is None:
                continue
            for seg in result["segments"]:
                state.add_segment(net, seg)
            for via in result["vias"]:
                state.add_via(net, via)
            routed = True
            break
        if not routed:
            return False
    return len(set(components())) == 1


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
    ux, uy = dx / length, dy / length
    px, py = -uy, ux  # perpendiculaire
    n = max(2, int(math.ceil(extra_mm / (2 * amplitude_mm))))
    half = length / (2 * n)

    def zigzag_length(a):
        # bords (off 0 -> ±a) puis alternance ±a : 2*sqrt(half^2+a^2) + (2n-2)*sqrt(half^2+4a^2)
        return 2 * math.hypot(half, a) + (2 * n - 2) * math.hypot(half, 2 * a)

    # amplitude résolue numériquement pour viser length + extra_mm
    lo, hi = 0.0, extra_mm
    for _ in range(60):
        mid = (lo + hi) / 2
        if zigzag_length(mid) < length + extra_mm:
            lo = mid
        else:
            hi = mid
    amplitude_mm = (lo + hi) / 2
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
