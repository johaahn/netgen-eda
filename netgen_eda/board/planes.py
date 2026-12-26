from .core_schematic import power_plans


def plane_region(plane):
    return plane.get("region")


def region_of(plane, board):
    """Région effective d'un plan : sa région ou la carte entière."""
    region = plane.get("region")
    if region is None:
        return (0.0, 0.0, float(board["width_mm"]), float(board["height_mm"]))
    return (region["x0"], region["y0"], region["x1"], region["y1"])


def plane_region_polygon(plane, board):
    """Polygone de la région du plan : région explicite (rect), ou contour de la
    carte (`board.outline`) si `region=None` et forme complexe, ou bbox sinon.
    Utilisé pour le DRC `plane_outline`, le rendu et l'export Gerber."""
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
    """Test d'appartenance à la région d'un plan : polygone explicite si
    présent, sinon rectangle de région, sinon carte entière."""
    poly = plane.get("polygon")
    if poly:
        from .geometry import point_in_polygon
        return point_in_polygon(x, y, poly)
    return in_region(region_of(plane, board), x, y)


def auto_planes(state, schematic, layer="bottom"):
    """Crée les plans d'alimentation à partir d'un Schematic netgen-eda.

    Suit les rails déclarés par `set_power(voltage, plan=...)` : chaque
    (plan, net) d'alimentation/masse devient un plan cuivre sur `layer`.
    """
    created = []
    for plan_name, net_names in power_plans(schematic).items():
        for net_name in sorted(net_names):
            name = plan_name if len(net_names) == 1 else f"{plan_name}:{net_name}"
            created.append(state.add_plane(name, net_name, layer=layer))
    return created


def _split_power_regions(state, layer, power, gap=1.0):
    """Un plan par rail d'alim sur `layer`. Carte rectangulaire : régions côte à
    côte (gap entre elles). Forme complexe (board.outline) : région=None, chaque
    plan épouse le contour (une bande verticale traverserait la découpe)."""
    board = state.data["board"]
    if board.get("outline"):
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
    """Stratégie de plans selon le stackup (bonnes pratiques layer/stackup :
    chaque couche de signal est adjacente à un plan de référence ; stackup
    symétrique en cuivre) :

    - "2L" : bottom = plan GND pleine carte ; top = signaux + régions d'alim.
    - "4L" : L1/L4 = signaux ; L2 = plan GND pleine carte ; L3 = régions d'alim.
    - "6L" : L1/L3/L6 = signaux (L3 orthogonal à L1) ; L2 et L5 = plans GND
      pleine carte ; L4 = régions d'alim.
    - "8L" : L1/L3/L6/L8 = signaux ; L2 et L7 = plans GND pleine carte ;
      L4 et L5 = régions d'alim (rails répartis sur les deux couches, stackup
      symétrique).
    Les rails viennent des `set_power(plan=...)` du schéma (ou des nets déjà
    déclarés comme plans). Retourne la liste des plans créés.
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
    gnd_net = rails.pop("main", None) or next((n for p, n in rails.items() if "gnd" in n.lower()), None)
    power = [n for p, n in rails.items() if n != gnd_net]
    if stackup == "2L":
        board["layers"] = 2
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="bottom")
        _split_power_regions(state, "top", power)
        return list(state.data["planes"].values())
    if stackup == "4L":
        board["layers"] = 4
        board["signal_layers"] = ["L1", "L4"]
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="L2")
        _split_power_regions(state, "L3", power)
        return list(state.data["planes"].values())
    if stackup == "6L":
        board["layers"] = 6
        board["signal_layers"] = ["L1", "L3", "L6"]
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="L2")
            state.add_plane("AGND2", gnd_net, layer="L5")
        _split_power_regions(state, "L4", power)
        return list(state.data["planes"].values())
    if stackup == "8L":
        board["layers"] = 8
        board["signal_layers"] = ["L1", "L3", "L6", "L8"]
        if gnd_net:
            state.add_plane("AGND", gnd_net, layer="L2")
            state.add_plane("AGND2", gnd_net, layer="L7")
        half = (len(power) + 1) // 2
        _split_power_regions(state, "L4", power[:half])
        _split_power_regions(state, "L5", power[half:])
        return list(state.data["planes"].values())
    raise ValueError(f"stackup inconnu: {stackup} (2L/4L/6L/8L)")
