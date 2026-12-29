"""Placement automatique : strength-directed in Rust (pcbc_rust, mandatory).

The Python pur a been deleted. Build : cd rust && cargo build --release &&
cp target/release/libpcbc_rust.so pcbc_rust.so (see rust/build.sh).
"""

import json


def _uid_str(data):
    uid = data.get("_board_uid")
    if uid is None:
        import uuid as _u
        uid = str(_u.uuid4())
        data["_board_uid"] = uid
    return str(uid)
import math

from .drc import board_rules, ipc_rules
from .geometry import cutout_polygons, outline_polygon, polygon_centroid, board_grid_mm
from .router_rust import HAS_RUST, pcbc_rust

if not HAS_RUST:
    raise ImportError(
        "pcbc_rust (extension Rust) required for placement : "
        "cd rust && cargo build --release && cp target/release/libpcbc_rust.so pcbc_rust.so"
    )


def _size_of(footprints, ref):
    fp = (footprints or {}).get(ref) or {}
    return float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))


def placement_stats(state, schematic=None):
    """Statistiques of the board : area (outline-aware), density footprints, HPWL
    estimated from placement, routing. Returns a dict (displayed by `stats()`)."""
    from .drc import _component_dist, board_rules, ipc_rules, net_length_mm
    from .geometry import cutout_polygons, outline_polygon, polygon_signed_area
    board = state.data["board"]
    if board.get("outline"):
        area = abs(polygon_signed_area(outline_polygon(board)))
        area -= sum(abs(polygon_signed_area(c)) for c in cutout_polygons(board))
    else:
        area = float(board["width_mm"]) * float(board["height_mm"])
    placement = state.data["placement"]
    fp_area = 0.0
    for e in placement.values():
        fp = e.get("footprint") or {}
        fp_area += float(fp.get("w_mm", 2.0)) * float(fp.get("h_mm", 2.0))
    clearance = board_rules(board)["clearance_mm"]
    refs = sorted(placement)
    min_gap = None
    for i, ra in enumerate(refs):
        for rb in refs[i + 1:]:
            d = _component_dist(placement[ra], placement[rb], clearance) - clearance
            if min_gap is None or d < min_gap:
                min_gap = d
    stats = {
        "board_area_mm2": area,
        "footprint_area_mm2": fp_area,
        "density_pct": 100.0 * fp_area / area if area > 0 else 0.0,
        "n_components": len(placement),
        "n_fixed": len(state.data["constraints"]["fixed_components"]),
        "min_component_gap_mm": min_gap,
    }
    if schematic is not None:
        centers = {ref: (float(e["x"]), float(e["y"])) for ref, e in placement.items()}
        hpwl = 0.0
        for net in schematic.nets:
            pts = [centers[p.component.designator] for p in net.pins
                   if getattr(p.component, "designator", None) in centers]
            if len(pts) >= 2:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                hpwl += (max(xs) - min(xs)) + (max(ys) - min(ys))
        stats["n_nets"] = len(schematic.nets)
        stats["hpwl_mm"] = hpwl
    routing = state.data["routing"]["nets"]
    stats["n_nets_routed"] = sum(1 for e in routing.values() if e.get("segments"))
    stats["trace_length_mm"] = sum(net_length_mm(state, n) for n, e in routing.items()
                                   if e.get("segments"))
    stats["n_vias"] = sum(len(e.get("vias", [])) for e in routing.values())
    return stats


def repair_near(state):
    """Repairs rules `near` no satisfaites after placement : for each pair,
    the component mobile is placed at point valide (in the outline, without collision)
    the more close of its partenaire, in the limit of max_mm. Logged (move)."""
    from .drc import _bbox, _component_dist, board_rules, ipc_rules
    from .geometry import inside_board
    placement = state.data["placement"]
    board = state.data["board"]
    clearance = board_rules(board)["clearance_mm"]
    fixed = state.data["constraints"]["fixed_components"]
    moved = []
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") != "near":
            continue
        ra, rb = rule.get("ref_a"), rule.get("ref_b")
        if ra not in placement or rb not in placement:
            continue
        ea, eb = placement[ra], placement[rb]
        d = math.hypot(float(ea["x"]) - float(eb["x"]), float(ea["y"]) - float(eb["y"]))
        if d <= float(rule["max_mm"]):
            continue
        movable, anchor = (ra, rb) if ra not in fixed else (rb, ra)
        if movable in fixed:
            continue
        anchor_entry = eb if movable == ra else ea
        ax, ay = float(anchor_entry["x"]), float(anchor_entry["y"])
        max_mm = float(rule["max_mm"])
        best = None
        r = 3.0
        while r <= max_mm + 0.001:
            g0 = board_grid_mm(board)
            for k in range(16):
                a = 2 * math.pi * k / 16
                x, y = ax + r * math.cos(a), ay + r * math.sin(a)
                x, y = round(x / g0) * g0, round(y / g0) * g0  # on the grid, always
                cand0 = {"x": x, "y": y, "rot": placement[movable].get("rot", 0),
                         "footprint": placement[movable].get("footprint")}
                # the candidat is valide if ALL the box (corners AABB) is in the board
                if not all(inside_board(state, cx, cy) for cx, cy in
                           (lambda b: ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])))(_bbox(cand0))):
                    continue
                ok = True
                for other, oe in placement.items():
                    if other == movable:
                        continue
                    if _component_dist(cand0, oe, clearance) < clearance - 1e-9:
                        ok = False
                        break
                if ok:
                    dd = math.hypot(x - ax, y - ay)
                    if best is None or dd < best[0]:
                        best = (dd, x, y)
            if best is not None:
                break
            r += 1.0
        if best is not None:
            state.move(movable, best[1], best[2])
            moved.append((movable, anchor))
    return moved


def _chain_init_positions(schematic, refs, board):
    """Detects the chains of components (nets with exactly 2 members, power/ground
    excluded) and proposes start positions ordered along the perimeter of the
    outline : a chain (ex. ring of WS2812B LEDs) then follows the contour in the
    order of the chain, instead of tangling in the middle of the board. Only the
    internal members of the chain (degree 2) are seeded, the ends stay free
    (attracted by their neighbor). The angular gap left between the last and the
    first seeded member sits at t=0, where an edge connector is typically placed.
    Returns {designator: (x, y)} snapped on the board grid, {} without outline."""
    if not board.get("outline"):
        return {}
    from ..core.io import IOType
    from .geometry import outline_point_at
    idx = set(refs)
    adj = {r: [] for r in refs}
    for net in schematic.nets:
        if any(pin.io.type in (IOType.POWER, IOType.GROUND) for pin in net.pins):
            continue
        members = sorted({p.component.designator for p in net.pins
                          if getattr(p.component, "designator", None) in idx})
        if len(members) == 2:
            adj[members[0]].append(members[1])
            adj[members[1]].append(members[0])
    seen = set()
    chains = []
    for r in refs:
        if r in seen or len(adj[r]) != 1:
            continue
        chain = []
        cur, prev = r, None
        while cur is not None and cur not in seen and len(adj[cur]) <= 2:
            seen.add(cur)
            chain.append(cur)
            nxts = [o for o in adj[cur] if o != prev]
            if len(nxts) != 1:
                break
            prev, cur = cur, nxts[0]
        if len(chain) >= 4:
            chains.append(chain)
    if not chains:
        return {}
    chain = max(chains, key=len)
    inner = [r for r in chain if len(adj[r]) == 2]
    if len(inner) < 4:
        return {}
    m = len(inner)
    cx, cy = polygon_centroid(outline_polygon(board))
    g = board_grid_mm(board) or 0.05
    out = {}
    for k, ref in enumerate(inner):
        (x, y), _normal = outline_point_at(board, t=(k + 0.5) / m)
        d = math.hypot(cx - x, cy - y) or 1.0
        inset = min(10.0, max(3.0, 0.08 * d))
        x, y = x + (cx - x) / d * inset, y + (cy - y) / d * inset
        out[ref] = (round(x / g) * g, round(y / g) * g)
    return out


def auto_place(state, schematic, footprints=None, grid_mm=None, iterations=300,
               init_positions=None, progress_cb=None):
    """Place automatically components no fixed (Rust). Returns {ref: (x, y, rot)}.

    `footprints` : {designator: {"w_mm","h_mm", ...}} ; default 2x2 mm.
    `init_positions` : {designator: (x, y) or (x, y, rot)} positions of start frozen.
    The rotations are of multiples of 90° only : pads remain thus
    aligned on the grid common (the boxes turns are managed in collision
    OBB/SAT and each component no fixed optimise its angle by not of 90°). If
    `board.outline` is defined (shape complexe), components are maintenus
    in the outline (out `cutouts`) and the treillis of start couvre the board.
    """
    board = state.data["board"]
    if grid_mm is None:
        # grille of search capped (meme cap that the grid of occupation)
        grid_mm = occupancy_grid_mm(board)
    w_board, h_board = float(board["width_mm"]), float(board["height_mm"])
    clearance = board_rules(board)["clearance_mm"]
    fixed = set(state.data["constraints"]["fixed_components"])

    comps = [c for c in schematic.components if getattr(c, "mounted", True)]
    refs = [c.designator for c in comps]
    idx = {r: i for i, r in enumerate(refs)}

    neighbors = {r: set() for r in refs}
    for net in schematic.nets:
        # Nets of alim/ground (set_power) not servent NOT to the attraction : this are
        # of rails = zones of plan, not of points. Otherwise all components of a
        # same rail (ex. VCC/GND omnipresent) attirent all towards their centroid
        # global and the nuage of placement itself collapse in a seul amas.
        from ..core.io import IOType
        if any(pin.io.type in (IOType.POWER, IOType.GROUND) for pin in net.pins):
            continue
        members = {p.component.designator for p in net.pins
                   if getattr(p.component, "designator", None)}
        for r in members:
            neighbors[r].update(members)

    # The rails of alim (set_power / plans) define of ZONES of placement, not
    # of poids of attraction : no power_neighbors (a rail not is not a point).
    # The appairages precise viennent of rules `near` (attraction forte, poids 1.5).
    near_neighbors = {r: set() for r in refs}
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") != "near":
            continue
        ra, rb = rule.get("ref_a"), rule.get("ref_b")
        if ra in idx and rb in idx:
            near_neighbors[ra].add(rb)
            near_neighbors[rb].add(ra)
    power_neighbors = {r: set() for r in refs}

    pos = {}
    init_rot = {}
    for ref, entry in state.data["placement"].items():
        pos[ref] = (float(entry["x"]), float(entry["y"]))
        init_rot[ref] = float(entry.get("rot", 0))
    for ref, xy in (init_positions or {}).items():
        if ref in idx:
            pos[ref] = (float(xy[0]), float(xy[1]))
            if len(xy) > 2:
                init_rot[ref] = float(xy[2])
    outline = outline_polygon(board) if board.get("outline") else []
    # Barycentre of start : centroid of outline if shape complexe, otherwise center of the box.
    cx, cy = polygon_centroid(outline) if outline else (w_board / 2, h_board / 2)
    # Init in treillis on the points valides of the board (avoids of empiler the spirale
    # on the edge internal of a anneau). All the points valides are collected then
    # sampled uniformly : otherwise the balayage row by row truncated not retiendrait
    # that a seul Side of the board (ex. a secteur of anneau) ; repli in spirale golden if need.
    from .geometry import inside_board, npth_circle_obstacles
    step = max(grid_mm * 8, 4.0)
    lattice = []
    yy = step / 2
    while yy < h_board and len(lattice) < 200000:
        xx = step / 2
        while xx < w_board and len(lattice) < 200000:
            if inside_board(state, xx, yy, margin=1.0):
                lattice.append((xx, yy))
            xx += step
        yy += step
    for i, ref in enumerate(refs):
        if ref not in pos:
            if lattice:
                pos[ref] = lattice[min(i * len(lattice) // len(refs), len(lattice) - 1)]
            else:
                angle = i * 2.399963
                radius = grid_mm * 2 * math.sqrt(i + 1)
                pos[ref] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    # Chaines of composants (ex. anneau of LEDs) : start positions ordonnees along
    # of the perimeter, they priment on the treillis for the composants libres.
    chain_init = _chain_init_positions(schematic, refs, board)
    for ref, xy in chain_init.items():
        if ref not in fixed:
            pos[ref] = (float(xy[0]), float(xy[1]))

    sizes = {r: _size_of(footprints, r) for r in refs}
    payload = {
        "width": w_board, "height": h_board, "grid": grid_mm, "clearance": clearance,
        "npth_circles": [[cx, cy, r + clearance] for hole in board.get("npth") or []
                         for cx, cy, r in npth_circle_obstacles(hole, step_mm=grid_mm)],
        "refs": refs, "fixed": sorted(fixed),
        "sizes": [sizes[r] for r in refs],
        "neighbors": [sorted(idx[o] for o in neighbors[r] if o in idx) for r in refs],
        "power_neighbors": [sorted(idx[o] for o in power_neighbors[r] if o in idx) for r in refs],  # vide : the rails are of zones, not of poids
        "near_neighbors": [sorted(idx[o] for o in near_neighbors[r] if o in idx) for r in refs],
        "init": [pos[r] for r in refs],
        "chain_pins": [idx[ref] for ref in chain_init if ref in idx and ref not in fixed],
        "rots": [init_rot.get(r, 0) for r in refs],
        # outline decimated for the placeur (the DRC garde the polygon exact) : point_in_poly
        # is O(vertices) and the phase strength-directed in calls of millions. The
        # decimation of outline EXTERIEUR is conservative (polygon narrowed), goal the
        # Cutouts internes doivent stay exactes (otherwise the placeur autorise of
        # components too close of the Cutout, that the DRC signalera then).
        "outline": [list(pt) for pt in outline[::3]] + ([list(outline[-1])] if outline else []),
        "cutouts": [[list(pt) for pt in cut] for cut in cutout_polygons(board)],
        "iterations": iterations,
    }
    cb = progress_cb if progress_cb is not None else (lambda *a: None)
    out = json.loads(pcbc_rust.auto_place(json.dumps(payload), cb))
    placed = {}
    for i, ref in enumerate(refs):
        pos[ref] = tuple(out["pos"][i])
        init_rot[ref] = float(out["rots"][i])
    for ref in refs:
        if ref in fixed and ref in state.data["placement"]:
            continue
        x, y = pos[ref]
        # snap on the grid common (pads aligned, no-go DRC pad_grid_alignment)
        _g = board_grid_mm(board) or grid_mm or 0.05
        x, y = round(x / _g) * _g, round(y / _g) * _g
        fp = (footprints or {}).get(ref)
        state.place(ref, x, y, rot=init_rot.get(ref, 0), footprint=fp)
        placed[ref] = (x, y, init_rot.get(ref, 0))
    _enforce_outline(state, fixed)  # le snap grille peut sortir un coin de l'outline
    repair_near(state)  # soigne rules near no satisfaites by the strength-directed
    prefill_grid(state)  # the grid of occupation is pre-remplie by placement
    return placed


def _enforce_outline(state, fixed):
    """Garantie DRC : tous les coins de la bbox de chaque composant mobile doivent
    etre dans l'outline et hors des cutouts (inside_board, marge 0). Le snap sur la
    grille commune (round) peut avoir repousse un coin de ~grid/2 hors de l'outline :
    on essaie les 9 offsets de grille autour de la position, puis on se rapproche du
    centre du board par pas de grille jusqu'a validite (borne)."""
    from .drc import _bbox, inside_board, board_rules
    from .geometry import polygon_centroid, outline_polygon
    board = state.data["board"]
    outline = outline_polygon(board) if board.get("outline") else []
    cx, cy = polygon_centroid(outline) if outline else (
        float(board["width_mm"]) / 2, float(board["height_mm"]) / 2)
    g = board_grid_mm(board) or 0.05
    margin = float(board_rules(board).get("clearance_mm", 0.2))  # marge DRC cutouts/outline
    placed = state.data["placement"]
    for ref, entry in list(placed.items()):
        if ref in fixed or entry.get("on_edge"):
            continue
        x0, y0, x1, y1 = _bbox(entry)
        corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        if all(inside_board(state, px, py, margin=margin) for px, py in corners):
            continue
        x, y = entry["x"], entry["y"]
        rot = entry.get("rot", 0)
        fp = entry.get("footprint")
        fixed_ok = False
        for dx in (-g, 0.0, g):
            for dy in (-g, 0.0, g):
                cand = dict(entry, x=x + dx, y=y + dy)
                c = _bbox(cand)
                if all(inside_board(state, px, py, margin=margin)
                       for px, py in ((c[0], c[1]), (c[2], c[1]), (c[2], c[3]), (c[0], c[3]))):
                    state.place(ref, x + dx, y + dy, rot=rot, footprint=fp)
                    fixed_ok = True
                    break
            if fixed_ok:
                break
        if fixed_ok:
            continue
        # repli vers le centre par pas de grille
        for _ in range(2000):
            x += (cx - x) * 0.05
            y += (cy - y) * 0.05
            x, y = round(x / g) * g, round(y / g) * g
            cand = dict(entry, x=x, y=y)
            c = _bbox(cand)
            if all(inside_board(state, px, py, margin=margin)
                   for px, py in ((c[0], c[1]), (c[2], c[1]), (c[2], c[3]), (c[0], c[3]))):
                state.place(ref, x, y, rot=rot, footprint=fp)
                break


def _gcd_of_pad_offsets(footprints, extra=()):
    """GCD of offsets of pads (x/y, arrondi at 1/100 mm) of a list of footprints,
    more of possible values additionnelles (ex. widths of trace) : the grid
    itself met at common multiple components AND of sizes of trace."""
    from math import gcd
    g = 0
    for fp in footprints:
        for pad in (fp or {}).get("pads", []):
            for c in (pad.get("x", 0.0), pad.get("y", 0.0)):
                v = int(round(abs(float(c)) * 100))
                if v:
                    g = gcd(g, v)
    for v in extra:
        iv = int(round(abs(float(v)) * 100))
        if iv:
            g = gcd(g, iv)
    return g / 100.0 if g else None


def compute_grid_from_pitches(state, extra=()):
    """GOLDEN RULE : the grid of routing itself conforme at components — it is is the GCD
    of OFFSETS of pads (x/y relatifs at the center, arrondi at 1/100 mm) of all the
    components placed. Ex. offsets multiples of 0.1 -> grille 0.1 ; a 0603 (±0.95)
    with of 0.5 -> GCD 0.05. Not applies that if board.grid_mm not a not been placed
    explicitly."""
    # GCD on the OFFSETS of pads of footprints placed (a 0603 to ±0.95 mm
    # with of 0.5 mm -> 0.05 ; all in multiples of 0.1 -> 0.1)
    return _gcd_of_pad_offsets([e.get("footprint") for e in state.data["placement"].values()], extra=extra)


MAX_OCCUPANCY_CELLS = 64_000_000  # cap of the grid of occupation (auto_place/prefill)


def occupancy_grid_mm(board, grid_mm=None):
    """Grille of work of the grid of occupation : the grid requested, mais
    capped for that nx*ny remains <= MAX_OCCUPANCY_CELLS (meme esprit that the
    routing, which plafonne its grille at pitch/2). The grid DRC of pads
    (board.grid_mm) not is NOT modifiee : seul the buffer Rust of occupation is
    concerne. evite the OOM (100x55 mm a 0.001 mm = 5.5 G cellules x 4 o = 22 Go)."""
    g = float(grid_mm if grid_mm is not None else board_grid_mm(board))
    w, h = float(board["width_mm"]), float(board["height_mm"])
    while (w / g + 1) * (h / g + 1) > MAX_OCCUPANCY_CELLS:
        g *= 2.0
    return g


def prefill_grid(state, grid_mm=None):
    """Pre-remplit the grid of occupation (owner by cellule) after placement, to the
    grille common `board.grid_mm` (GOLDEN RULE, default 0,05 mm) : the tamponnage is done
    in Rust (buffer statique reused, no allocation then). Stored in the state :
    only the metadata (the grid owner remains Side Rust).
    0 = libre, 1 = out outline/Cutout/keep-out, i+2 = component i."""
    from .drc import _bbox
    from .geometry import outline_polygon, cutout_polygons, npth_circle_obstacles
    from .router_rust import pcbc_rust, HAS_RUST
    board = state.data["board"]
    from .drc import board_rules as _br2, ipc_rules as _ir2
    pgcd = compute_grid_from_pitches(state, extra=[_br2(board)["trace_width_mm"]])
    if grid_mm is not None:
        g = occupancy_grid_mm(board, grid_mm)
    elif board.get("grid_mm") is not None:
        # grille placed explicitly by the user : allowed if more fine
        # (divisor of GCD) ; a no-multiple sera blocked by the no-go pad_grid_alignment.
        # For the grid of OCCUPATION (buffer Rust), on plafonne for eviter the OOM.
        g = occupancy_grid_mm(board, float(board["grid_mm"]))
    else:
        # RULE : by default the grid = GCD of offsets of pads components
        g = pgcd or 0.05
        board["grid_mm"] = g
    refs = sorted(state.data["placement"])
    boxes = [_bbox(state.data["placement"][r]) for r in refs]
    from .drc import _pad_positions
    # pads of ALL components written in the grid (a pad of a other net is a interdit)
    # ids of nets STABLES (setdefault) : a pad of a other net remains a interdit
    net_ids = state.data.setdefault("_net_ids", {})
    all_pads = []
    pad_rects = []
    for r in refs:
        for pd in _pad_positions(r, state.data["placement"][r]):
            nid = net_ids.setdefault(pd["net"], len(net_ids) + 100)
            all_pads.append([pd["x"], pd["y"], pd["size_mm"] / 2, nid])
            pad_rects.append([pd["x"], pd["y"], pd.get("w_mm", pd["size_mm"]), pd.get("h_mm", pd["size_mm"]), nid])
    from .drc import board_rules, class_rules, ipc_rules
    from .geometry import snap_width_2n1
    _rules = board_rules(board)
    # halo around of interdits = clearance + HALF of the width MAX of the traces,
    # snappée 2N+1 x grille comme the pistes routées (ex. 0.3 -> 0.35 a grille 0.05)
    _tw_raw = max([_rules["trace_width_mm"]] +
                  [float(o["width_mm"]) for o in
                   state.data["rules"].get("net_options", {}).values() if o.get("width_mm")] +
                  [float(class_rules(state, n)["trace_width_mm"])
                   for n in state.data.get("_net_ids", {})])
    _g0 = pgcd or float(board.get("grid_mm") or 0.05)
    _tw = snap_width_2n1(_tw_raw, _g0, _tw_raw)
    # + 1 cellule de grille : couvre l'arrondi SUP du halo et les vias (pad_mm > trace)
    _clr = _rules["clearance_mm"] + _tw / 2 + _g0
    payload = {
        "width": float(board["width_mm"]), "height": float(board["height_mm"]),
        "grid": g,
        "clearance": _clr,
        "outline": [list(pt) for pt in outline_polygon(board)] if board.get("outline") else [],
        "cutouts": [[list(pt) for pt in cut] for cut in cutout_polygons(board)],
        "keep_out": [[z["x0"], z["y0"], z["x1"], z["y1"]]
                     for z in state.data["constraints"].get("keep_out", [])],
        "refs": refs,
        "boxes": [list(b) for b in boxes],
        # NPTH written directement in the grid (owner=1), like all point interdit
        "npth_circles": [[cx, cy, r + _clr] for hole in board.get("npth") or []
                         for cx, cy, r in npth_circle_obstacles(hole, step_mm=g)],
        "pad_circles": all_pads,
        "pad_rects": pad_rects,
    }
    import uuid as _uuid
    payload["board_uid"] = _uid_str(state.data)
    payload["grid_key"] = f'{payload["board_uid"]}:{state.data.get("_grid_ver", 0)}'
    from .drc import layer_order as _lo
    payload["n_layers"] = len(_lo(state))
    if HAS_RUST:
        pcbc_rust.prefill_grid(json.dumps(payload))
    state.data["_occupancy_grid"] = {"grid_mm": g, "refs": refs}
    state.data["_grid_uid"] = payload["board_uid"]
    return state.data["_occupancy_grid"]
