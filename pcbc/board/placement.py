"""Placement automatique : force-directed en Rust (pcbc_rust, obligatoire).

Le Python pur a été supprimé. Build : cd rust && cargo build --release &&
cp target/release/libpcbc_rust.so pcbc_rust.so (voir rust/build.sh).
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
        "pcbc_rust (extension Rust) requise pour le placement : "
        "cd rust && cargo build --release && cp target/release/libpcbc_rust.so pcbc_rust.so"
    )


def _size_of(footprints, ref):
    fp = (footprints or {}).get(ref) or {}
    return float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))


def placement_stats(state, schematic=None):
    """Statistiques de la carte : surface (contour-aware), densité footprints, HPWL
    estimé depuis le placement, routage. Retourne un dict (affiché par `stats()`)."""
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
    """Répare les règles `near` non satisfaites après placement : pour chaque paire,
    le composant mobile est posé au point valide (dans le contour, sans collision)
    le plus proche de son partenaire, dans la limite de max_mm. Journalisé (move)."""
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
                x, y = round(x / g0) * g0, round(y / g0) * g0  # sur la grille, toujours
                cand0 = {"x": x, "y": y, "rot": placement[movable].get("rot", 0),
                         "footprint": placement[movable].get("footprint")}
                # le candidat est valide si TOUTE la boîte (coins AABB) est dans la carte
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


def auto_place(state, schematic, footprints=None, grid_mm=None, iterations=300,
               init_positions=None, progress_cb=None):
    """Place automatiquement les composants non fixés (Rust). Retourne {ref: (x, y, rot)}.

    `footprints` : {designator: {"w_mm","h_mm", ...}} ; défaut 2x2 mm.
    `init_positions` : {designator: (x, y) ou (x, y, rot)} positions de départ figées.
    Les rotations sont des multiples de 90° uniquement : les pads restent ainsi
    alignés sur la grille commune (les boîtes tournées sont gérées en collision
    OBB/SAT et chaque composant non fixé optimise son angle par pas de 90°). Si
    `board.outline` est défini (forme complexe), les composants sont maintenus
    dans le contour (hors `cutouts`) et le treillis de départ couvre la carte.
    """
    board = state.data["board"]
    if grid_mm is None:
        # grille de recherche plafonnée (meme plafond que la grille d'occupation)
        grid_mm = occupancy_grid_mm(board)
    w_board, h_board = float(board["width_mm"]), float(board["height_mm"])
    clearance = board_rules(board)["clearance_mm"]
    fixed = set(state.data["constraints"]["fixed_components"])

    comps = [c for c in schematic.components if getattr(c, "mounted", True)]
    refs = [c.designator for c in comps]
    idx = {r: i for i, r in enumerate(refs)}

    neighbors = {r: set() for r in refs}
    for net in schematic.nets:
        # Les nets d'alim/masse (set_power) ne servent PAS à l'attraction : ce sont
        # des rails = zones de plan, pas des points. Sinon tous les composants d'un
        # même rail (ex. VCC/GND omniprésents) s'attirent tous vers leur centroïde
        # global et le nuage de placement se collapse en un seul amas.
        from ..core.io import IOType
        if any(pin.io.type in (IOType.POWER, IOType.GROUND) for pin in net.pins):
            continue
        members = {p.component.designator for p in net.pins
                   if getattr(p.component, "designator", None)}
        for r in members:
            neighbors[r].update(members)

    # Les rails d'alim (set_power / plans) définissent des ZONES de placement, pas
    # des poids d'attraction : aucun power_neighbors (un rail n'est pas un point).
    # Les appairages précis viennent des règles `near` (attraction forte, poids 1.5).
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
    # Barycentre de départ : centroïde du contour si forme complexe, sinon centre de la boîte.
    cx, cy = polygon_centroid(outline) if outline else (w_board / 2, h_board / 2)
    # Init en treillis sur les points valides de la carte (évite d'empiler la spirale
    # sur le bord intérieur d'un anneau). Tous les points valides sont collectés puis
    # échantillonnés uniformément : sinon le balayage ligne par ligne tronqué ne retiendrait
    # qu'un seul côté de la carte (ex. un secteur d'anneau) ; repli en spirale dorée si besoin.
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

    sizes = {r: _size_of(footprints, r) for r in refs}
    payload = {
        "width": w_board, "height": h_board, "grid": grid_mm, "clearance": clearance,
        "npth_circles": [[cx, cy, r + clearance] for hole in board.get("npth") or []
                         for cx, cy, r in npth_circle_obstacles(hole, step_mm=grid_mm)],
        "refs": refs, "fixed": sorted(fixed),
        "sizes": [sizes[r] for r in refs],
        "neighbors": [sorted(idx[o] for o in neighbors[r] if o in idx) for r in refs],
        "power_neighbors": [sorted(idx[o] for o in power_neighbors[r] if o in idx) for r in refs],  # vide : les rails sont des zones, pas des poids
        "near_neighbors": [sorted(idx[o] for o in near_neighbors[r] if o in idx) for r in refs],
        "init": [pos[r] for r in refs],
        "rots": [init_rot.get(r, 0) for r in refs],
        # contour décimé pour le placeur (le DRC garde le polygone exact) : point_in_poly
        # est O(sommets) et la phase force-directed en appelle des millions. La
        # décimation du contour EXTERIEUR est conservative (polygone rétréci), mais les
        # découpes internes doivent rester exactes (sinon le placeur autorise des
        # composants trop proches de la découpe, que le DRC signalera ensuite).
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
        # snap sur la grille commune (pads alignés, no-go DRC pad_grid_alignment)
        _g = board_grid_mm(board) or grid_mm or 0.05
        x, y = round(x / _g) * _g, round(y / _g) * _g
        fp = (footprints or {}).get(ref)
        state.place(ref, x, y, rot=init_rot.get(ref, 0), footprint=fp)
        placed[ref] = (x, y, init_rot.get(ref, 0))
    repair_near(state)  # soigne les règles near non satisfaites par le force-directed
    prefill_grid(state)  # la grille d'occupation est pré-remplie par le placement
    return placed


def _gcd_of_pad_offsets(footprints, extra=()):
    """PGCD des offsets de pads (x/y, arrondi au 1/100 mm) d'une liste d'empreintes,
    plus d'éventuelles valeurs additionnelles (ex. largeurs de piste) : la grille
    se met au commun multiple des composants ET des tailles de piste."""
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
    """RÈGLE D'OR : la grille de routage se conforme aux composants — c'est le PGCD
    des OFFSETS de pads (x/y relatifs au centre, arrondi au 1/100 mm) de tous les
    composants placés. Ex. offsets multiples de 0.1 -> grille 0.1 ; un 0603 (±0.95)
    avec du 0.5 -> PGCD 0.05. Ne s'applique que si board.grid_mm n'a pas été posé
    explicitement."""
    # PGCD sur les OFFSETS des pads des empreintes placées (un 0603 à ±0.95 mm
    # avec du 0.5 mm -> 0.05 ; tout en multiples de 0.1 -> 0.1)
    return _gcd_of_pad_offsets([e.get("footprint") for e in state.data["placement"].values()], extra=extra)


MAX_OCCUPANCY_CELLS = 64_000_000  # plafond de la grille d'occupation (auto_place/prefill)


def occupancy_grid_mm(board, grid_mm=None):
    """Grille de travail de la grille d'occupation : la grille demandée, mais
    plafonnée pour que nx*ny reste <= MAX_OCCUPANCY_CELLS (meme esprit que le
    routage, qui plafonne sa grille au pitch/2). La grille DRC des pads
    (board.grid_mm) n'est PAS modifiee : seul le tampon Rust d'occupation est
    concerne. evite l'OOM (100x55 mm a 0.001 mm = 5.5 G cellules x 4 o = 22 Go)."""
    g = float(grid_mm if grid_mm is not None else board_grid_mm(board))
    w, h = float(board["width_mm"]), float(board["height_mm"])
    while (w / g + 1) * (h / g + 1) > MAX_OCCUPANCY_CELLS:
        g *= 2.0
    return g


def prefill_grid(state, grid_mm=None):
    """Pré-remplit la grille d'occupation (owner par cellule) après placement, à la
    grille commune `board.grid_mm` (RÈGLE D'OR, défaut 0,05 mm) : le tamponnage est fait
    en Rust (buffer statique réutilisé, aucune allocation ensuite). Stocké dans l'état :
    uniquement les métadonnées (la grille owner reste côté Rust).
    0 = libre, 1 = hors contour/découpe/keep-out, i+2 = composant i."""
    from .drc import _bbox
    from .geometry import outline_polygon, cutout_polygons, npth_circle_obstacles
    from .router_rust import pcbc_rust, HAS_RUST
    board = state.data["board"]
    from .drc import board_rules as _br2, ipc_rules as _ir2
    pgcd = compute_grid_from_pitches(state, extra=[_br2(board)["trace_width_mm"]])
    if grid_mm is not None:
        g = occupancy_grid_mm(board, grid_mm)
    elif board.get("grid_mm") is not None:
        # grille posée explicitement par l'utilisateur : autorisée si plus fine
        # (diviseur du PGCD) ; un non-multiple sera bloqué par le no-go pad_grid_alignment.
        # Pour la grille d'OCCUPATION (tampon Rust), on plafonne pour eviter l'OOM.
        g = occupancy_grid_mm(board, float(board["grid_mm"]))
    else:
        # RÈGLE : par défaut la grille = PGCD des offsets de pads des composants
        g = pgcd or 0.05
        board["grid_mm"] = g
    refs = sorted(state.data["placement"])
    boxes = [_bbox(state.data["placement"][r]) for r in refs]
    from .drc import _pad_positions
    # pads de TOUS les composants écrits dans la grille (un pad d'un autre net est un interdit)
    # ids de nets STABLES (setdefault) : un pad d'un autre net reste un interdit
    net_ids = state.data.setdefault("_net_ids", {})
    all_pads = []
    pad_rects = []
    for r in refs:
        for pd in _pad_positions(r, state.data["placement"][r]):
            nid = net_ids.setdefault(pd["net"], len(net_ids) + 2)
            all_pads.append([pd["x"], pd["y"], pd["size_mm"] / 2, nid])
            pad_rects.append([pd["x"], pd["y"], pd.get("w_mm", pd["size_mm"]), pd.get("h_mm", pd["size_mm"]), nid])
    from .drc import board_rules, ipc_rules
    _rules = board_rules(board)
    _clr = _rules["clearance_mm"] + _rules["trace_width_mm"] / 2  # marge piste autour des interdits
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
        # NPTH écrits directement dans la grille (owner=1), comme tout point interdit
        "npth_circles": [[cx, cy, r + _clr] for hole in board.get("npth") or []
                         for cx, cy, r in npth_circle_obstacles(hole, step_mm=g)],
        "pad_circles": all_pads,
        "pad_rects": pad_rects,
    }
    import uuid as _uuid
    payload["board_uid"] = _uid_str(state.data)
    payload["grid_key"] = f'{payload["board_uid"]}:{state.data.get("_grid_ver", 0)}'
    if HAS_RUST:
        pcbc_rust.prefill_grid(json.dumps(payload))
    state.data["_occupancy_grid"] = {"grid_mm": g, "refs": refs}
    state.data["_grid_uid"] = payload["board_uid"]
    return state.data["_occupancy_grid"]
