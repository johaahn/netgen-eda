from .core_schematic import power_plans


def plane_region(plane):
    return plane.get("region")


def region_of(plane, board):
    """Région effective d'un plan : sa région ou la carte entière."""
    region = plane.get("region")
    if region is None:
        return (0.0, 0.0, float(board["width_mm"]), float(board["height_mm"]))
    return (region["x0"], region["y0"], region["x1"], region["y1"])


def in_region(region, x, y):
    x0, y0, x1, y1 = region
    return x0 <= x <= x1 and y0 <= y <= y1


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
