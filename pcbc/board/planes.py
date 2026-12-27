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


def _sector_poly(poly, cx, cy, a0, a1):
    """Part of the polygon whose angle around (cx, cy) is in [a0, a1] (trigo)."""
    from .geometry import clip_polygon_halfplane
    pts = clip_polygon_halfplane(poly, cx, cy, -math.sin(a0), math.cos(a0))
    pts = clip_polygon_halfplane(pts, cx, cy, math.sin(a1), -math.cos(a1))
    return pts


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
    sectors = {}
    for i, net in enumerate(others):
        med, sp = info[net]
        half = max(sp, math.radians(10.0)) + gap_rad
        low = max(med - half, mids[i - 1])
        high = min(med + half, mids[i])
        if high - low > 1e-6:
            sectors[net] = _sector_poly(poly, cx, cy, low, high)
    # the background rail takes the complement of the other sectors
    bg_poly = poly
    for net in others:
        if net not in sectors:
            continue
        med, sp = info[net]
        # recover low/high stored implicitly : recompute from sector polygon angles
        angs = [math.atan2(p[1] - cy, p[0] - cx) for p in sectors[net]]
        if not angs:
            continue
        a0, a1 = min(angs), max(angs)
        from .geometry import clip_polygon_halfplane
        bg_poly = clip_polygon_halfplane(bg_poly, cx, cy, math.sin(a0), -math.cos(a0))
        bg_poly = clip_polygon_halfplane(bg_poly, cx, cy, -math.sin(a1), math.cos(a1))
    if len(bg_poly) >= 3:
        sectors[bg] = bg_poly
    return sectors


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
