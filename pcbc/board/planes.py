import math

from .core_schematic import power_plans


def plane_region(plane):
    return plane.get("region")


def region_of(plane, board):
    """Region effective of a plan : its region or the board whole."""
    region = plane.get("region")
    if region is None:
        return (0.0, 0.0, float(board["width_mm"]), float(board["height_mm"]))
    return (region["x0"], region["y0"], region["x1"], region["y1"])


def plane_region_polygon(plane, board):
    """Polygon of the region of plan : region explicit (rect), or outline of the
    board (`board.outline`) if `region=None` and shape complexe, or bbox otherwise.
    Used for the DRC `plane_outline`, the rendu and the export Gerber."""
    from .geometry import outline_polygon
    if plane.get("polygon"):
        return [(float(px), float(py)) for px, py in plane["polygon"]]
    region = plane.get("region")
    if region is not None:
        x0, y0 = float(region["x0"]), float(region["y0"])
        x1, y1 = float(region["x1"]), float(region["y1"])
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if board.get("outline"):
        return outline_polygon(board)
    return [(0.0, 0.0), (float(board["width_mm"]), 0.0),
            (float(board["width_mm"]), float(board["height_mm"])), (0.0, float(board["height_mm"]))]


def in_region(region, x, y):
    x0, y0, x1, y1 = region
    return x0 <= x <= x1 and y0 <= y <= y1


def plane_contains(plane, board, x, y):
    """Test of appartenance to the region of a plan : polygon explicit if
    present, otherwise rectangle of region, otherwise board whole."""
    poly = plane.get("polygon")
    if poly:
        from .geometry import point_in_polygon
        return point_in_polygon(x, y, poly)
    return in_region(region_of(plane, board), x, y)


def auto_planes(state, schematic, layer="bottom"):
    """Creates the plans of power supply to leave of a Schematic pcbc.

    Suit the rails declared by `set_power(voltage, plan=...)` : each
    (plan, net) of power supply/ground devient a plan copper on `layer`.
    """
    created = []
    for plan_name, net_names in power_plans(schematic).items():
        for net_name in sorted(net_names):
            name = plan_name if len(net_names) == 1 else f"{plan_name}:{net_name}"
            created.append(state.add_plane(name, net_name, layer=layer))
    return created


def _med_spread(angs):
    """Median angle and max angular deviation (circular) of a list of angles."""
    if not angs:
        return 0.0, 0.0
    a0 = angs[0]
    rel = sorted(((a - a0 + math.pi) % (2 * math.pi)) - math.pi for a in angs)
    med = a0 + rel[len(rel) // 2]
    sp = max(abs(((a - med + math.pi) % (2 * math.pi)) - math.pi) for a in angs)
    return med, sp


def _sector_poly(poly, cx, cy, a0, a1, inner=None, inner_gap_mm=0.0):
    """Part of the polygon whose angle around (cx, cy) is in [a0, a1] (trigo).

    Robust for wedges of any angle (including > pi, ex. complement of a small
    sector) : intersection of the two boundary rays with the (convex) outline +
    outline vertices whose unwrapped angle falls in [a0, a1]. If `inner` is a
    convex polygon containing (cx, cy) (ex. trou central de l'anneau), the
    sector is built annulaire between `poly` and `inner` (+ marge)."""
    tau = 2 * math.pi

    def ray_hit(pgon, angle):
        dx, dy = math.cos(angle), math.sin(angle)
        best, bt = None, -1.0
        for i in range(len(pgon)):
            ax, ay = pgon[i]
            bx, by = pgon[(i + 1) % len(pgon)]
            ex, ey = bx - ax, by - ay
            den = dx * ey - dy * ex
            if abs(den) < 1e-12:
                continue
            t = ((ax - cx) * ey - (ay - cy) * ex) / den
            s = ((ax - cx) * dy - (ay - cy) * dx) / den
            if t >= -1e-9 and -1e-9 <= s <= 1.0 + 1e-9 and t > bt:
                bt = t
                best = (cx + t * dx, cy + t * dy)
        return best

    def rel_of(p):
        return (math.atan2(p[1] - cy, p[0] - cx) - a0) % tau  # in [0, 2pi)

    h0 = ray_hit(poly, a0 % tau)
    h1 = ray_hit(poly, a1 % tau)
    if h0 is None or h1 is None:
        return []
    span = a1 - a0
    verts = sorted((p for p in poly if rel_of(p) <= span + 1e-9), key=rel_of)
    out = [h0] + verts + [h1]
    if inner is not None and len(inner) >= 3:
        from .geometry import point_in_polygon
        if point_in_polygon(cx, cy, inner):
            # secteur annulaire : bord interieur = `inner` (+ marge), parcouru
            # en sens inverse entre a1 et a0
            ig = ray_hit(inner, a1 % tau)
            i0 = ray_hit(inner, a0 % tau)
            if ig is None or i0 is None:
                return out
            inner_pts = []
            for p in inner:
                rel = (math.atan2(p[1] - cy, p[0] - cx) - a0) % tau  # in [0, 2pi)
                if rel <= span + 1e-9:  # meme plage angulaire que le secteur
                    inner_pts.append((rel, p))
            inner_pts.sort(key=lambda t: -t[0])  # sens decroissant : a1 -> a0
            out = out + [ig] + [p for _r, p in inner_pts] + [i0]
    return out


def _angular_power_sectors(state, schematic, power, gap_rad=0.06):
    """Cut the outline into angular sectors (around its centroid), one per rail,
    according to the angular position of the components of each rail : the most
    localized rail gets its own sector (pads envelope + margin), the most spread
    rail (ex. VBUS distributed over the whole ring) gets the complement. Returns
    {net: polygon}, or {} if it cannot be computed."""
    from .geometry import outline_polygon, polygon_centroid
    board = state.data["board"]
    poly = outline_polygon(board)
    cx, cy = polygon_centroid(poly)
    plac = state.data.get("placement") or {}
    info = {}
    for net in power:
        angs = []
        if schematic is not None:
            for n in schematic.nets:
                if n.name != net:
                    continue
                for p in n.pins:
                    d = getattr(p.component, "designator", None)
                    # passifs (R/C, ex. capas de découplage) exclus : ils sont
                    # dispersés par le placement et faussent la zone du rail ;
                    # la zone suit les circuits/connecteurs du rail.
                    if d and (d[0] in ("R", "C")):
                        continue
                    if d in plac:
                        e = plac[d]
                        angs.append(math.atan2(float(e["y"]) - cy, float(e["x"]) - cx))
        info[net] = _med_spread(angs)
    if len(power) == 1 or any(not info[n][1] and not info[n][0] for n in power):
        return {}
    bg = max(power, key=lambda n: info[n][1])
    others = sorted((n for n in power if n != bg), key=lambda n: info[n][0])
    if not others:
        return {}
    m = len(others)
    mids = []
    for i in range(m):
        med_i = info[others[i]][0]
        med_j = info[others[(i + 1) % m]][0]
        diff = ((med_j - med_i + math.pi) % (2 * math.pi)) - math.pi
        mids.append(med_i + diff / 2)
    # cutout contenant le centroide (trou central de l'anneau) : les secteurs
    # sont construits ANNULAIRES entre l'outline et ce cutout, un plan ne doit
    # pas mordre dans un cutout (DRC plane_outline)
    from .geometry import cutout_polygons, point_in_polygon
    inner = None
    for cut in cutout_polygons(board):
        if point_in_polygon(cx, cy, cut):
            inner = cut
            break
    sectors = {}
    bounds = {}
    for i, net in enumerate(others):
        med, sp = info[net]
        half = max(sp, math.radians(20.0)) + gap_rad  # min 20 deg : le cluster 3-o'clock + ses capas tiennent dans le secteur
        if m == 1:
            # un seul rail localise : secteur centre sur sa mediane, sans borne
            # vers un voisin (sinon low == high == med et le secteur est vide)
            low, high = med - half, med + half
        else:
            low = max(med - half, mids[i - 1])
            high = min(med + half, mids[i])
        if high - low > 1e-6:
            sectors[net] = _sector_poly(poly, cx, cy, low, high, inner=inner)
            bounds[net] = (low, high)
    # the background rail takes the complement of the other sectors : wedge
    # [high+gap, low+2pi-gap] (angle > pi in general -> _sector_poly handles it)
    if bounds and len(sectors) == len(others):
        lows = [b[0] for b in bounds.values()]
        highs = [b[1] for b in bounds.values()]
        bg_poly = _sector_poly(poly, cx, cy, min(highs) + gap_rad,
                               max(lows) + 2 * math.pi - gap_rad, inner=inner)
        if len(bg_poly) >= 3:
            sectors[bg] = bg_poly
    return {n: s for n, s in sectors.items() if len(s) >= 3}


def _split_power_regions(state, layer, power, gap=1.0, schematic=None):
    """A plan by rail of alim on `layer`. Board rectangulaire : regions side to
    side (gap between they). Shape complexe (board.outline) : the outline is cut
    into angular sectors, one per rail, according to the placement (the rails are
    localized zones) ; without placement information, each plan follows the whole
    outline (a single rail per layer then)."""
    board = state.data["board"]
    if board.get("outline"):
        sectors = _angular_power_sectors(state, schematic, power) if schematic is not None else {}
        if sectors:
            for net, spoly in sectors.items():
                state.add_plane(f"PWR_{net}", net, layer=layer,
                                region={"polygon": spoly}, clearance_mm=gap)
            return
        for net in sorted(power):
            state.add_plane(f"PWR_{net}", net, layer=layer, region=None, clearance_mm=gap)
        return
    w = float(board["width_mm"])
    n = len(power)
    for i, net in enumerate(sorted(power)):
        region = {"x0": w * i / max(1, n) + gap / 2, "y0": 0,
                  "x1": w * (i + 1) / max(1, n) - gap / 2, "y1": board["height_mm"]}
        state.add_plane(f"PWR_{net}", net, layer=layer, region=region, clearance_mm=gap)


def apply_plane_strategy(state, schematic=None, stackup="4L"):
    """Strategy of plans according to the stackup (good pratiques layer/stackup :
    each layer of signal is adjacente to a plan of reference ; stackup
    symmetric in copper) :

    - "2L" : bottom = plan GND pleine board ; top = signaux + regions of alim.
    - "4L" : L1/L4 = signaux ; L2 = plan GND pleine board ; L3 = regions of alim.
    - "6L" : L1/L3/L6 = signaux (L3 orthogonal to L1) ; L2 and L5 = plans GND
      pleine board ; L4 = regions of alim.
    - "8L" : L1/L3/L6/L8 = signaux ; L2 and L7 = plans GND pleine board ;
      L4 and L5 = regions of alim (rails distributed on the deux layers, stackup
      symmetric).
    The rails viennent of `set_power(plan=...)` of schematic (or nets already
    declared like plans). Returns the list of plans created.
    """
    board = state.data["board"]
    # idempotent : on retire les plans existants sur les couches gerees par ce
    # stackup (re-execution, ou plans parasites d'une ancienne sauvegarde)
    managed = {"2L": {"bottom", "top"}, "4L": {"L2", "L3"},
               "6L": {"L2", "L4", "L5"}, "8L": {"L2", "L4", "L5", "L7"}}.get(stackup, set())
    if managed:
        for pname in [p for p, pl in state.data["planes"].items() if pl.get("layer") in managed]:
            del state.data["planes"][pname]
    rails = {}
    if schematic is not None:
        from .core_schematic import power_plans
        for plan, nets in power_plans(schematic).items():
            for n in nets:
                rails.setdefault(plan, n)
    else:
        for pname, plane in list(state.data["planes"].items()):
            rails.setdefault(pname, plane["net"])
    gnd_net = rails.pop("hand", None) or next((n for p, n in rails.items() if "gnd" in n.lower()), None)
    power = [n for p, n in rails.items() if n != gnd_net]
    if stackup == "2L":
        board["layers"] = 2
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="bottom")
        _split_power_regions(state, "top", power, schematic=schematic)
        return list(state.data["planes"].values())
    if stackup == "4L":
        board["layers"] = 4
        board["signal_layers"] = ["L1", "L4"]
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="L2")
        _split_power_regions(state, "L3", power, schematic=schematic)
        return list(state.data["planes"].values())
    if stackup == "6L":
        board["layers"] = 6
        board["signal_layers"] = ["L1", "L3", "L6"]
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="L2")
            state.add_plane("AGND2", gnd_net, layer="L5")
        _split_power_regions(state, "L4", power, schematic=schematic)
        return list(state.data["planes"].values())
    if stackup == "8L":
        board["layers"] = 8
        board["signal_layers"] = ["L1", "L3", "L6", "L8"]
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="L2")
            state.add_plane("AGND2", gnd_net, layer="L7")
        half = (len(power) + 1) // 2
        _split_power_regions(state, "L4", power[:half], schematic=schematic)
        _split_power_regions(state, "L5", power[half:], schematic=schematic)
        return list(state.data["planes"].values())
    raise ValueError(f"stackup inconnu: {stackup} (2L/4L/6L/8L)")
