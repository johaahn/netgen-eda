"""Placement automatique : force-directed déterministe depuis la netlist.

Les composants fixés (preplace / fix_component) restent en place ; les autres sont
placés par attraction vers leurs voisins de netlist + répulsion anti-recouvrement,
sur une grille, de façon déterministe (aucun aléa).
"""

import math

from .drc import _bbox, ipc_rules


def _size_of(footprints, ref):
    fp = (footprints or {}).get(ref) or {}
    return float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))


def auto_place(state, schematic, footprints=None, grid_mm=0.5, iterations=300,
               init_positions=None):
    """Place automatiquement les composants non fixés. Retourne {ref: (x, y, rot)}.

    `footprints` : {designator: {"w_mm","h_mm", ...}} ; défaut 2x2 mm.
    `init_positions` : {designator: (x, y)} positions de départ (ex. matrice 8x8).
    """
    board = state.data["board"]
    w_board, h_board = float(board["width_mm"]), float(board["height_mm"])
    clearance = ipc_rules(board.get("ipc_class", "2"))["clearance_mm"]
    fixed = set(state.data["constraints"]["fixed_components"])

    comps = [c for c in schematic.components if getattr(c, "mounted", True)]
    refs = [c.designator for c in comps]

    # voisinage : quels composants partagent un net
    neighbors = {r: set() for r in refs}
    for net in schematic.nets:
        members = {p.component.designator for p in net.pins
                   if getattr(p.component, "designator", None)}
        for r in members:
            neighbors[r].update(members)

    pos = {}
    for ref, entry in state.data["placement"].items():
        pos[ref] = (float(entry["x"]), float(entry["y"]))
    init_rot = {}
    for ref, xy in (init_positions or {}).items():
        if ref in refs:
            pos[ref] = (float(xy[0]), float(xy[1]))
            if len(xy) > 2:
                init_rot[ref] = float(xy[2])

    # init : composants non placés sur une spirale déterministe autour du centre
    missing = [r for r in refs if r not in pos]
    cx, cy = w_board / 2, h_board / 2
    for i, ref in enumerate(missing):
        angle = i * 2.399963  # spirale d'or
        radius = grid_mm * 2 * math.sqrt(i + 1)
        pos[ref] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    sizes = {r: _size_of(footprints, r) for r in refs}

    def clamp(ref, x, y):
        w, h = sizes[ref]
        return (min(max(x, w / 2), w_board - w / 2), min(max(y, h / 2), h_board - h / 2))

    movable = [r for r in refs if r not in fixed and r in pos and r not in (init_positions or {})]
    for it in range(iterations):
        temp = max(0.05, 1.0 - it / iterations)  # refroidissement
        moved = False
        for ref in movable:
            x, y = pos[ref]
            fx = fy = 0.0
            if neighbors[ref]:
                nx = sum(pos[o][0] for o in neighbors[ref] if o in pos) / len(neighbors[ref])
                ny = sum(pos[o][1] for o in neighbors[ref] if o in pos) / len(neighbors[ref])
                fx += (nx - x) * 0.15
                fy += (ny - y) * 0.15
            for other in refs:
                if other == ref or other not in pos:
                    continue
                ox, oy = pos[other]
                dx, dy = x - ox, y - oy
                dist = math.hypot(dx, dy)
                min_dist = math.hypot(*sizes[ref]) / 2 + math.hypot(*sizes[other]) / 2 + clearance
                if dist < min_dist:
                    if dist < 1e-9:
                        dx, dy, dist = grid_mm, 0.0, grid_mm
                    push = (min_dist - dist) * 1.5  # répulsion dominante
                    fx += (dx / dist) * push
                    fy += (dy / dist) * push
            nx, ny = clamp(ref, x + fx * temp * grid_mm * 2, y + fy * temp * grid_mm * 2)
            nx, ny = round(nx / grid_mm) * grid_mm, round(ny / grid_mm) * grid_mm
            if (nx, ny) != (x, y):
                pos[ref] = (nx, ny)
                moved = True
        if not moved and it > iterations // 2:
            break

    # passe de séparation déterministe : toutes les paires en conflit sont écartées
    # à chaque itération (pas de snap grille en cours de boucle, seulement à la fin)
    for _ in range(300):
        delta = {r: [0.0, 0.0] for r in refs if r in pos}
        conflicts = 0
        for i, ra in enumerate(refs):
            for rb in refs[i + 1 :]:
                if ra not in pos or rb not in pos or (ra in fixed and rb in fixed):
                    continue
                xa, ya = pos[ra]
                xb, yb = pos[rb]
                wa, ha = sizes[ra]
                wb, hb = sizes[rb]
                dx = max(0.0, max(xa - wa / 2 - (xb + wb / 2), xb - wb / 2 - (xa + wa / 2)))
                dy = max(0.0, max(ya - ha / 2 - (yb + hb / 2), yb - hb / 2 - (ya + ha / 2)))
                gap = math.hypot(dx, dy) - clearance
                if gap >= 0:
                    continue
                conflicts += 1
                d = math.hypot(xb - xa, yb - ya)
                if d < 1e-9:
                    ux, uy = 1.0, 0.0
                else:
                    ux, uy = (xb - xa) / d, (yb - ya) / d
                push = (clearance - math.hypot(dx, dy)) / 2 + grid_mm / 2
                if ra not in fixed:
                    delta[ra][0] -= ux * push
                    delta[ra][1] -= uy * push
                if rb not in fixed:
                    delta[rb][0] += ux * push
                    delta[rb][1] += uy * push
        if not conflicts:
            break
        for r, (dx, dy) in delta.items():
            pos[r] = clamp(r, pos[r][0] + dx, pos[r][1] + dy)

    # applique dans l'état (journalisé) avec les empreintes fournies
    placed = {}
    for ref in refs:
        if ref in fixed and ref in state.data["placement"]:
            continue
        x, y = pos[ref]
        fp = (footprints or {}).get(ref)
        state.place(ref, x, y, rot=init_rot.get(ref, 0), footprint=fp)
        placed[ref] = (x, y, init_rot.get(ref, 0))
    return placed
