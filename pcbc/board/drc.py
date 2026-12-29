import fnmatch
import math
from dataclasses import asdict, dataclass

from .planes import in_region, plane_contains, region_of
from .impedance import stackup_of, width_for_impedance
from .geometry import (
    board_grid_mm,
    cutout_polygons,
    inside_board,
    npth_shapes,
    signed_dist_point_polygon,
    signed_dist_to_npth,
)


def layer_order(state):
    """Ordre of layers : 2L -> [top, bottom] ; 4L/6L/8L... -> [L1..Ln]."""
    board = state.data["board"]
    n = int(board.get("layers", 2))
    if n >= 4:
        return [f"L{i}" for i in range(1, n + 1)]
    return ["top", "bottom"]


def layer_index(state, name):
    """Index of a layer in layer_order. Accepte also the alias
    'top'/'bottom' (endpoints of stackup) for compat 2 layers."""
    order = layer_order(state)
    if name in order:
        return order.index(name)
    if name == "top":
        return 0
    if name == "bottom":
        return len(order) - 1
    raise KeyError(f"layer unknown: {name!r}")


def via_span(state, via):
    """(from_idx, to_idx) of layers crossed by the via."""
    order = layer_order(state)
    n = len(order)
    vtype = via.get("type", "through")
    if vtype == "through":
        return 0, n - 1
    f = via.get("from_layer", order[0])
    t = via.get("to_layer", order[-1])
    i, j = layer_index(state, f), layer_index(state, t)
    return min(i, j), max(i, j)


# Values usuelles PUBLIQUES inspired of the IPC-2221 (approximation, conducteurs
# externes no coated, level of the mer, pollution degree 2) : voltage (V) ->
# espacement min (mm). This not is NOT a reproduction of the norme copyrighted nor a
# certification IPC.
_VOLTAGE_TABLE = [
    (15, 0.13), (30, 0.25), (50, 0.40), (100, 0.50), (170, 0.60),
    (250, 0.80), (500, 1.50),
]


# Conducteurs INTERNES (embedded in the substrat FR4, values usuelles inspired of the
# table interne IPC-2221) :
# stiffness of FR4 ~20-40 kV/mm >> air, so espacements ~2x more faibles, and NOT of
# downgrade in altitude (the substrat not is not of the air).
_VOLTAGE_TABLE_INTERNAL = [
    (15, 0.06), (30, 0.13), (50, 0.20), (100, 0.25), (170, 0.30),
    (250, 0.40), (500, 0.75),
]

# Stiffness dielectric of FR4 (kV/mm) for the tenue between layers (withstand)
FR4_DIELECTRIC_STRENGTH_KV_MM = 20.0


def clearance_for_voltage(voltage_v, pressure_hpa=1013.25, internal=False):
    """Espacement mini (mm) between deux conducteurs for a difference of potentiel
    `voltage_v` (V). `internal=False` : conducteurs externes, in the air, to the
    pression `pressure_hpa` (hPa) — table IPC-2221 level of the mer + downgrade
    altitude (1013.25/p)^0.8 ; at-beyond of 500 V, IPC-9592 : 2,5 mm/kV, exposant 1.0.
    `internal=True` : conducteurs internes embedded in the FR4 — table interne
    IPC-2221 (~2x more faible), NOT of downgrade in altitude."""
    v = abs(float(voltage_v))
    if internal:
        base = _VOLTAGE_TABLE_INTERNAL[-1][1]
        for limit, mm in _VOLTAGE_TABLE_INTERNAL:
            if v <= limit:
                base = mm
                break
        else:
            base = 0.00125 * v  # 1,25 mm/kV in interne at-beyond of 500 V
        return base
    base = _VOLTAGE_TABLE[-1][1]
    for limit, mm in _VOLTAGE_TABLE:
        if v <= limit:
            base = mm
            break
    else:
        base = 0.0025 * v  # at-beyond of 500 V : 2.5 mm/kV (air)
    p = float(pressure_hpa)
    if p <= 0:
        raise ValueError("pressure_hpa doit to be > 0")
    if v > 500:
        # RULE usuelle inspired of the IPC-9592 (haute voltage) : 2,5 mm/kV in air at the level of of the mer,
        # downgrade fort in altitude (stiffness of the air ~ pression) : exposant 1.0
        return 0.0025 * v * (1013.25 / p) ** 1.0
    return base * (1013.25 / p) ** 0.8


# Degree of pollution (IEC 60664 / IPC-9592) : facteur on the creepage (area)
_POLLUTION_FACTOR = {1: 1.0, 2: 1.6, 3: 2.5}


def creepage_for_voltage(voltage_v, pollution_degree=2, pressure_hpa=1013.25):
    """Row of fuite (creepage, mm) for `voltage_v` (V) : clearance of reference
    (level of the mer, no downgraded in altitude — the area not depends not of
    the air) x facteur of Degree of pollution (1: 1.0, 2: 1.6, 3: 2.5)."""
    base = clearance_for_voltage(voltage_v, pressure_hpa=1013.25)
    return base * _POLLUTION_FACTOR.get(int(pollution_degree), 1.6)


def _net_voltage(state, name):
    opts = state.data["rules"]["net_options"].get(name) or {}
    return opts.get("voltage_v")


def width_for_current_amps(current_a, delta_t_c=10.0, internal=False, t_mm=0.035):
    """Width of trace (mm) necessary for a current `current_a` (A) with a
    elevation of temperature `delta_t_c` (°C), copper of thickness `t_mm`.
    Formule IPC-2221 : I = k * dT^0.44 * A^0.725 (A in mils², k=0.048 externe,
    0.024 interne). Layer externe (top/bottom) -> internal=False."""
    i = float(current_a)
    if i <= 0:
        raise ValueError("current_a doit to be > 0")
    k = 0.024 if internal else 0.048
    area_mil2 = (i / (k * float(delta_t_c) ** 0.44)) ** (1.0 / 0.725)
    t_mil = float(t_mm) / 0.0254
    width_mil = area_mil2 / t_mil
    return width_mil * 0.0254


def via_current_capacity_a(drill_mm, t_mm=0.035, delta_t_c=10.0):
    """Max current (A) of a via : was cylindrique of section A = pi * drill * t,
    formule IPC-2221 I = k * dT^0.44 * A^0.725 (k = 0.048, via = area externe)."""
    d = float(drill_mm)
    t = float(t_mm)
    if d <= 0 or t <= 0:
        raise ValueError("drill_mm and t_mm doivent to be > 0")
    area_mil2 = math.pi * (d / 0.0254) * (t / 0.0254)
    return 0.048 * float(delta_t_c) ** 0.44 * area_mil2 ** 0.725


def vias_needed_for_current(current_a, drill_mm, t_mm=0.035, delta_t_c=10.0):
    """Number minimal of vias in parallel for supporter `current_a` (A)."""
    cap = via_current_capacity_a(drill_mm, t_mm=t_mm, delta_t_c=delta_t_c)
    return max(1, int(math.ceil(float(current_a) / cap - 1e-12)))


def via_span_mm(state, via):
    """Portée électrique d'un via (mm) : épaisseur du stackup entre ses couches
    (via traversant = épaisseur totale du board), comme le calcul de longueur KiCad."""
    stk = state.data["board"].get("stackup") or {}
    layers = stk.get("layers") or []
    if not layers:
        return 0.0
    span = via.get("span_layers") or via.get("layers")
    if span and len(span) == 2:
        names = [l["name"] for l in layers]
        try:
            i, j = names.index(span[0]), names.index(span[1])
        except ValueError:
            return stk.get("total_mm", 0.0)
        lo, hi = min(i, j), max(i, j)
        return sum(l["thickness_mm"] for l in layers[lo:hi + 1])
    return stk.get("total_mm", 0.0)


def net_length_mm(state, net):
    """Length routed of a net (mm) : somme of segments + portée électrique des vias."""
    entry = state.data["routing"]["nets"].get(net)
    if entry is None:
        return 0.0
    total = 0.0
    for seg in entry.get("segments", []):
        a, b = _seg_of(seg)
        total += math.hypot(b[0] - a[0], b[1] - a[1])
    for via in entry.get("vias", []):
        total += via_span_mm(state, via)
    return total

# Rules geometric by class IPC (inspired of IPC-2221, values by default
# ajustables). Class 3 = haute density (specifications more tight).
IPC_CLASSES = {
    "1": {
        "clearance_mm": 0.25,
        "trace_width_mm": 0.20,
        "via_drill_mm": 0.40,
        "via_pad_mm": 0.80,
        "min_annular_ring_mm": 0.15,   # value usuelle inspired of the IPC-6012 class 1
        "max_aspect_ratio": 6.0,       # thickness / drill
    },
    "2": {
        "clearance_mm": 0.20,
        "trace_width_mm": 0.15,
        "via_drill_mm": 0.30,
        "via_pad_mm": 0.60,
        "min_annular_ring_mm": 0.10,   # value usuelle inspired of the IPC-6012 class 2
        "max_aspect_ratio": 8.0,
    },
    "3": {
        "clearance_mm": 0.10,
        "trace_width_mm": 0.10,
        "via_drill_mm": 0.20,
        "via_pad_mm": 0.40,
        "min_annular_ring_mm": 0.05,   # value usuelle inspired of the IPC-6012 class 3
        "max_aspect_ratio": 10.0,
    },
}

_EPS = 1e-9


@dataclass
class Violation:
    type: str
    message: str
    rule: str
    ref: str | None = None
    net: str | None = None
    x: float | None = None
    y: float | None = None
    severity: str = "error"

    def to_dict(self):
        return asdict(self)


def ipc_rules(ipc_class):
    key = str(ipc_class)
    if key not in IPC_CLASSES:
        raise KeyError(f"class IPC unknown: {ipc_class} (attendu: {sorted(IPC_CLASSES)})")
    return IPC_CLASSES[key]


def board_rules(board):
    """Rules of design effectives of the board : defaults of the class IPC
    replaced by the `design_rules` declared at the level of board (ex. rules of a
    fabricant / of a project amont : clearance 0.125, via 0.15/0.5...)."""
    base = dict(ipc_rules(board.get("ipc_class", "2")))
    base.update(board.get("design_rules") or {})
    return base


def net_class_of(state, net):
    return state.data["rules"]["net_class_of"].get(net, "default")


def class_rules(state, net):
    """Rules effectives of a net. Précédence (du plus général au plus spécifique) :
    rules board/IPC < classe de net < groupe de nets < options du net."""
    base = board_rules(state.data["board"])
    base.setdefault("same_net_clearance_mm", 0.0)
    base.update(state.data["rules"]["net_classes"].get(net_class_of(state, net), {}))
    for g in state.data["rules"].get("net_groups", []):
        if net not in g.get("nets", []):
            continue
        gopts = g.get("opts", {})
        if "width_mm" in gopts:
            base["trace_width_mm"] = gopts["width_mm"]
        if "clearance_mm" in gopts:
            base["clearance_mm"] = gopts["clearance_mm"]
        for key in ("via_drill_mm", "via_pad_mm", "same_net_clearance_mm"):
            if key in gopts:
                base[key] = gopts[key]
    opts = state.data["rules"].get("net_options", {}).get(net, {})
    if "width_mm" in opts:
        base["trace_width_mm"] = opts["width_mm"]
    if "clearance_mm" in opts:
        base["clearance_mm"] = opts["clearance_mm"]
    for key in ("via_drill_mm", "via_pad_mm", "same_net_clearance_mm"):
        if key in opts:
            base[key] = opts[key]
    return base


def _rule_match(pattern, net):
    return pattern is None or fnmatch.fnmatchcase(net, pattern)


def has_impedance_rule(state, net):
    """True if a RULE of impedance checked applies to this net : the width
    of trace is then imposed by Z0, NOT snapped to the grid (2N+1)."""
    for rule in state.data["rules"].get("custom_rules", []):
        if rule.get("kind") == "impedance" and _rule_match(rule.get("net_a"), net):
            return True
    return False


def clearance_between(state, net_a, net_b):
    """Clearance mini between deux nets : max of classes + rules custom applicables."""
    c = max(
        class_rules(state, net_a)["clearance_mm"],
        class_rules(state, net_b)["clearance_mm"],
    )
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind", "clearance") != "clearance":
            continue
        pa, pb = rule.get("net_a"), rule.get("net_b")
        if (_rule_match(pa, net_a) and _rule_match(pb, net_b)) or (
            _rule_match(pb, net_a) and _rule_match(pa, net_b)
        ):
            c = max(c, float(rule["min_mm"]))
    return c


def same_net_clearance(state, net):
    c = float(class_rules(state, net).get("same_net_clearance_mm", 0.0))
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") == "same_net_clearance" and _rule_match(rule.get("net_a"), net):
            c = max(c, float(rule["min_mm"]))
    return c


def _footprint_of(entry):
    fp = entry.get("footprint") or {}
    return float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))


def _bbox(entry):
    """Box englobante axis-aligned of the footprint turn of a angle quelconque :
    w' = |w·cosθ| + |h·sinθ|, h' = |w·sinθ| + |h·cosθ| (identique to the exchange w/h
    at multiples of 90°)."""
    w, h = _footprint_of(entry)
    rot = float(entry.get("rot", 0)) % 360
    if rot % 90 == 0:
        if rot % 180 != 0:
            w, h = h, w
    else:
        r = math.radians(rot)
        c, s = abs(math.cos(r)), abs(math.sin(r))
        w, h = w * c + h * s, w * s + h * c
    x, y = float(entry["x"]), float(entry["y"])
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def _box_distance(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    dx = max(0.0, max(ax0 - bx1, bx0 - ax1))
    dy = max(0.0, max(ay0 - by1, by0 - ay1))
    return math.hypot(dx, dy)


def _obb_corners(x, y, w, h, rot_deg):
    """4 corners of the box turn (OBB) of a component placed."""
    r = math.radians(rot_deg % 360)
    c, s = math.cos(r), math.sin(r)
    hw, hh = w / 2.0, h / 2.0
    return [
        (x + lx * c - ly * s, y + lx * s + ly * c)
        for lx, ly in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    ]


def _obb_overlap(ax, ay, wa, ha, ra, bx, by, wb, hb, rb):
    """True if deux OBB itself overlap (SAT on the 4 axes locaux)."""
    ca = _obb_corners(ax, ay, wa, ha, ra)
    cb = _obb_corners(bx, by, wb, hb, rb)
    for base in (ra, rb):
        r = math.radians(base % 360)
        axes = [(math.cos(r), math.sin(r)), (-math.sin(r), math.cos(r))]
        for ux, uy in axes:
            pa = [px * ux + py * uy for px, py in ca]
            pb = [px * ux + py * uy for px, py in cb]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= 0.0:
                return False
    return True


def _component_dist(entry_a, entry_b, clearance):
    """Distance between deux components placed. If the a is rotated of a angle no
    multiple of 90°, test SAT on the OBB inflated of clearance (consistent with
    the placeur Rust) : overlap -> 0.0, gap < clearance -> < clearance."""
    ra = float(entry_a.get("rot", 0)) % 90
    rb = float(entry_b.get("rot", 0)) % 90
    if ra == 0 and rb == 0:
        return _box_distance(_bbox(entry_a), _bbox(entry_b))
    wa, ha = _footprint_of(entry_a)
    wb, hb = _footprint_of(entry_b)
    xa, ya = float(entry_a["x"]), float(entry_a["y"])
    xb, yb = float(entry_b["x"]), float(entry_b["y"])
    rota = float(entry_a.get("rot", 0))
    rotb = float(entry_b.get("rot", 0))
    if _obb_overlap(xa, ya, wa, ha, rota, xb, yb, wb, hb, rotb):
        return 0.0
    if _obb_overlap(xa, ya, wa + 2 * clearance, ha + 2 * clearance, rota,
                    xb, yb, wb + 2 * clearance, hb + 2 * clearance, rotb):
        return clearance / 2.0
    return clearance


def _seg_rect_dist(x1, y1, x2, y2, cx, cy, hw, hh):
    """Distance segment -> rectangle (demi-extents hw, hh) ; 0 if intersection."""
    def point_rect(px, py):
        dx = abs(px - cx) - hw
        dy = abs(py - cy) - hh
        if dx <= 0 and dy <= 0:
            return 0.0
        return math.hypot(max(dx, 0.0), max(dy, 0.0))
    def orient(px, py, qx, qy, rx, ry):
        return (qy - py) * (rx - qx) - (qx - px) * (ry - qy)
    def on_seg(px, py, qx, qy, rx, ry):
        return (min(px, rx) - 1e-12 <= qx <= max(px, rx) + 1e-12 and
                min(py, ry) - 1e-12 <= qy <= max(py, ry) + 1e-12)
    def segs_hit(a, b):
        (x3, y3), (x4, y4) = a
        (x5, y5), (x6, y6) = b
        o1 = orient(x3, y3, x4, y4, x5, y5)
        o2 = orient(x3, y3, x4, y4, x6, y6)
        o3 = orient(x5, y5, x6, y6, x3, y3)
        o4 = orient(x5, y5, x6, y6, x4, y4)
        if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
            return True
        if abs(o1) < 1e-12 and on_seg(x3, y3, x5, y5, x4, y4): return True
        if abs(o2) < 1e-12 and on_seg(x3, y3, x6, y6, x4, y4): return True
        if abs(o3) < 1e-12 and on_seg(x5, y5, x3, y3, x6, y6): return True
        if abs(o4) < 1e-12 and on_seg(x5, y5, x4, y4, x6, y6): return True
        return False
    if point_rect(x1, y1) == 0.0 or point_rect(x2, y2) == 0.0:
        return 0.0
    corners = ((cx - hw, cy - hh), (cx + hw, cy - hh),
               (cx + hw, cy + hh), (cx - hw, cy + hh))
    for i in range(4):
        c1 = corners[i]
        c2 = corners[(i + 1) % 4]
        if segs_hit(((x1, y1), (x2, y2)), (c1, c2)):
            return 0.0
    # otherwise : more petite distance segment -> edges of rectangle
    return min(_seg_seg_dist(((x1, y1), (x2, y2)), (corners[i], corners[(i + 1) % 4]))
               for i in range(4))


def _point_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _segments_intersect(a, b):
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b

    def orient(px, py, qx, qy, rx, ry):
        return (qy - py) * (rx - qx) - (qx - px) * (ry - qy)

    o1 = orient(x1, y1, x2, y2, x3, y3)
    o2 = orient(x1, y1, x2, y2, x4, y4)
    o3 = orient(x3, y3, x4, y4, x1, y1)
    o4 = orient(x3, y3, x4, y4, x2, y2)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return True
    return False


def _poly_distance(pa, pb):
    """Distance between two polygons : 0 if they intersect/touch, otherwise the
    min edge-to-edge distance."""
    pa = [(float(x), float(y)) for x, y in pa]
    pb = [(float(x), float(y)) for x, y in pb]
    from .geometry import point_in_polygon
    if any(point_in_polygon(x, y, pb) for x, y in pa) or \
       any(point_in_polygon(x, y, pa) for x, y in pb):
        return 0.0
    best = None
    na, nb = len(pa), len(pb)
    for i in range(na):
        a = (pa[i], pa[(i + 1) % na])
        for j in range(nb):
            b = (pb[j], pb[(j + 1) % nb])
            d = _seg_seg_dist(a, b)
            if best is None or d < best:
                best = d
    return best if best is not None else 0.0


def _seg_seg_dist(a, b):
    if _segments_intersect(a, b):
        return 0.0
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    return min(
        _point_seg_dist(x1, y1, x3, y3, x4, y4),
        _point_seg_dist(x2, y2, x3, y3, x4, y4),
        _point_seg_dist(x3, y3, x1, y1, x2, y2),
        _point_seg_dist(x4, y4, x1, y1, x2, y2),
    )


def _seg_of(segment):
    frm, to = segment["from"], segment["to"]
    return (float(frm[0]), float(frm[1])), (float(to[0]), float(to[1]))


def _waived(violation, waivers):
    for w in waivers:
        if w.get("rule") != violation.rule:
            continue
        if w.get("ref") is not None and w.get("ref") != violation.ref:
            continue
        if w.get("net") is not None and w.get("net") != violation.net:
            continue
        return True
    return False


def _seg_int(a, b, c, d):
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = o(a, b, c), o(a, b, d), o(c, d, a), o(c, d, b)
    return o1 != o2 and o3 != o4


def _point_in_poly(p, poly):
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside


def _poly_hits_rect(poly, rx0, ry0, rx1, ry1):
    for p in poly:
        if rx0 <= p[0] <= rx1 and ry0 <= p[1] <= ry1:
            return True
    for c in ((rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)):
        if _point_in_poly(c, poly):
            return True
    n = len(poly)
    edges = [((rx0, ry0), (rx1, ry0)), ((rx1, ry0), (rx1, ry1)),
             ((rx1, ry1), (rx0, ry1)), ((rx0, ry1), (rx0, ry0))]
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for c, d in edges:
            if _seg_int(a, b, c, d):
                return True
    return False


def _pad_positions(ref, entry):
    """Positions absolues of pads of a component (offsets pivoted according to rot)."""
    rot = float(entry.get("rot", 0)) % 360
    cx, cy = float(entry["x"]), float(entry["y"])
    pads = []
    for pad in (entry.get("footprint") or {}).get("pads", []):
        px, py = float(pad["x"]), float(pad["y"])
        if rot == 90:
            px, py = -py, px
        elif rot == 180:
            px, py = -px, -py
        elif rot == 270:
            px, py = py, -px
        else:
            r = math.radians(rot)
            c, s = math.cos(r), math.sin(r)
            px, py = px * c - py * s, px * s + py * c
        entry_pad = {
            "ref": ref,
            "net": pad.get("net"),
            "x": cx + px,
            "y": cy + py,
            "size_mm": float(pad.get("size_mm", max(float(pad.get("w_mm", 1.0)), float(pad.get("h_mm", 1.0))))),
            "layer": entry.get("layer", "top"),
        }
        shape = pad.get("shape")
        # pads non circulaires (rect/roundrect/oval/custom) : w/h + rot transmis
        # tels quels au DRC Rust, qui oriente lui-meme l'OBB / la capsule ;
        # un pad "circle" reste un cercle de diametre size_mm.
        if shape and shape != "circle":
            entry_pad["shape"] = shape
            # rotation du pad : angle propre du pad s'il est stored (KiCad5 le
            # stocke absolu), sinon rotation du composant
            entry_pad["rot"] = float(pad.get("rot", rot)) % 360
            if "w_mm" in pad and "h_mm" in pad:
                entry_pad["w_mm"] = float(pad["w_mm"])
                entry_pad["h_mm"] = float(pad["h_mm"])
        if "drill_mm" in pad:
            entry_pad["drill_mm"] = float(pad["drill_mm"])
        if pad.get("plated") is False:
            entry_pad["plated"] = False
        if pad.get("type"):
            entry_pad["type"] = pad["type"]
        if pad.get("mask") is False:
            entry_pad["mask"] = False
        if "mask_opening_mm" in pad:
            entry_pad["mask_opening_mm"] = float(pad["mask_opening_mm"])
        pads.append(entry_pad)
    return pads


class _UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _union_touching_endpoints(uf, endpoints):
    """Connects the endpoints of segments which itself touchent (same layer)."""
    for i in range(len(endpoints)):
        na, (ax, ay), la, ha = endpoints[i]
        for j in range(i + 1, len(endpoints)):
            nb, (bx, by), lb, hb = endpoints[j]
            if la != lb:
                continue
            if math.hypot(ax - bx, ay - by) <= ha + hb + _EPS:
                uf.union(na, nb)


def _pad_plane_connected(pad, plane, board):
    """The pad (rectangle or circle) touche the region of plan : center, corners,
    edges of pad croisant the polygon, or vertex of polygon in the pad."""
    from .geometry import point_in_polygon, dist_point_segment
    from .planes import plane_contains
    if plane_contains(plane, board, pad["x"], pad["y"]):
        return True
    poly = plane.get("polygon")
    if not poly:
        return False
    poly = [(float(px), float(py)) for px, py in poly]
    if pad.get("w_mm") and pad.get("h_mm"):
        hw, hh = pad["w_mm"] / 2, pad["h_mm"] / 2
        rot = math.radians(float(pad.get("rot", 0.0)))
        c, s = math.cos(rot), math.sin(rot)
        corners = [(pad["x"] + lx * c - ly * s, pad["y"] + lx * s + ly * c)
                   for lx, ly in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
        if any(point_in_polygon(cx, cy, poly) for cx, cy in corners):
            return True
        if any(point_in_polygon(px, py, corners) for px, py in poly):
            return True
        n = len(poly)
        for k in range(n):
            px, py = poly[k]
            qx, qy = poly[(k + 1) % n]
            dx = abs(px - pad["x"]) - hw
            dy = abs(py - pad["y"]) - hh
            if dx <= 0 and dy <= 0:
                return True
            for i in range(4):
                if _segments_intersect((corners[i], corners[(i + 1) % 4]), ((px, py), (qx, qy))):
                    return True
        return False
    r = pad["size_mm"] / 2
    n = len(poly)
    for k in range(n):
        px, py = poly[k]
        if math.hypot(px - pad["x"], py - pad["y"]) <= r:
            return True
        qx, qy = poly[(k + 1) % n]
        if dist_point_segment(pad["x"], pad["y"], px, py, qx, qy) <= r:
            return True
    return False


def _check_connectivity(state, expected_nets):
    """Continuity electrical : pads of a net connected by segments/vias (union-find).

    A via connecte the deux layers ; a pad not itself connecte that at segments
    of its layer (or to a via). All pad of a net doit to be in the same
    composante connexe that the others pads of net.

    Computation in Rust (union-find) when the extension is disponible, otherwise repli Python.
    """
    rust_viol = None
    try:
        from .router_rust import HAS_RUST, pcbc_rust as _nr
        import json as _json
        if HAS_RUST:
            board = state.data["board"]
            pads = []
            for ref, entry in state.data["placement"].items():
                for pad in _pad_positions(ref, entry):
                    pads.append({"ref_": ref, "net": pad["net"] or "",
                                 "x": pad["x"], "y": pad["y"], "size": pad["size_mm"],
                                 "layer": layer_index(state, pad["layer"]),
                                 "drill": pad.get("drill_mm"),
                                 "w": pad.get("w_mm"), "h": pad.get("h_mm"),
                                 "rot": float(pad.get("rot", 0.0)),
                                 "oval": pad.get("shape") == "oval",
                                 "shape": pad.get("shape")})
            segs = []
            vias = []
            for name, entry in state.data["routing"]["nets"].items():
                for seg in entry.get("segments", []):
                    a, b = _seg_of(seg)
                    segs.append({"net": name, "layer": layer_index(state, seg.get("layer", "top")),
                                 "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                                 "w": float(seg.get("width_mm", entry.get("width_mm", 0.2)))})
                for v in entry.get("vias", []):
                    i, j = via_span(state, v)
                    vias.append({"net": name, "x": float(v["x"]), "y": float(v["y"]),
                                 "pad": float(v.get("pad_mm", 0.6)), "lo": i, "hi": j})
            planes = []
            for pname, plane in state.data.get("planes", {}).items():
                planes.append({"name": pname, "net": plane["net"],
                               "layer": layer_index(state, plane["layer"]),
                               "polygon": plane.get("polygon"),
                               "region": ([plane["region"]["x0"], plane["region"]["y0"],
                                           plane["region"]["x1"], plane["region"]["y1"]]
                                          if plane.get("region") is not None else None)})
            payload = {"pads": pads, "segs": segs, "vias": vias, "planes": planes,
                       "expected_nets": list(expected_nets or []),
                       "plane_nets": [pl["net"] for pl in state.data.get("planes", {}).values()],
                       "board_w": float(board["width_mm"]), "board_h": float(board["height_mm"])}
            rust_viol = _json.loads(_nr.drc_connectivity(_json.dumps(payload)))
    except Exception:
        rust_viol = None
    if rust_viol is not None:
        violations = [Violation(type=("unconnected" if v["rule"] == "net_connectivity" else "unrouted"),
                                message=v["message"], rule=v["rule"], net=v["net"],
                                x=v["x"], y=v["y"]) for v in rust_viol]
        # the repli Python IC-dessous handles also net_routed ; not the do that in fallback
        return violations
    violations = []
    pads_by_net = {}
    for ref, entry in state.data["placement"].items():
        for pad in _pad_positions(ref, entry):
            if pad["net"]:
                pads_by_net.setdefault(pad["net"], []).append(pad)

    nets = state.data["routing"]["nets"]
    for name in sorted(set(nets) | set(pads_by_net)):
        pads = pads_by_net.get(name, [])
        if not pads:
            continue
        entry = nets.get(name, {"segments": [], "vias": []})
        uf = _UnionFind()
        # pads of same net in the same footprint are implicitement connected
        for i in range(len(pads)):
            for j in range(i + 1, len(pads)):
                if pads[i]["ref"] == pads[j]["ref"]:
                    uf.union(f"p{i}", f"p{j}")
        # plans of same net on the same layer = a seul conducteur
        pls = [(pn, p) for pn, p in state.data.get("planes", {}).items() if p["net"] == name]
        for i in range(len(pls)):
            for j in range(i + 1, len(pls)):
                if pls[i][1]["layer"] == pls[j][1]["layer"]:
                    uf.union(("plane", pls[i][0]), ("plane", pls[j][0]))
        # a plan connecte pads of its net (good layer, pad touchant the region)
        for pname, plane in state.data.get("planes", {}).items():
            if plane["net"] != name:
                continue
            pnode = ("plane", pname)
            for k, pad in enumerate(pads):
                if (layer_index(state, pad["layer"]) == layer_index(state, plane["layer"]) or pad.get("drill_mm")) and _pad_plane_connected(pad, plane, state.data["board"]):
                    uf.union(f"p{k}", pnode)
        endpoints = []  # (node, (x, y), layer, half-width)
        for i, seg in enumerate(entry.get("segments", [])):
            a, b = _seg_of(seg)
            w = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
            layer = seg.get("layer", "top")
            uf.union(f"s{i}a", f"s{i}b")
            endpoints.append((f"s{i}a", a, layer, w / 2))
            endpoints.append((f"s{i}b", b, layer, w / 2))
        _union_touching_endpoints(uf, endpoints)
        _segs = [(i, _seg_of(seg), seg.get("layer", "top"),
                  float(seg.get("width_mm", entry.get("width_mm", 0.2))))
                 for i, seg in enumerate(entry.get("segments", []))]
        for _i in range(len(_segs)):
            for _j in range(_i + 1, len(_segs)):
                ia, ab, la, wa = _segs[_i]
                jb, bb, lb, wb = _segs[_j]
                if la != lb:
                    continue
                if _seg_seg_dist(ab, bb) <= (wa + wb) / 2 + _EPS:
                    uf.union(f"s{ia}a", f"s{jb}a")
        # the segments of net which touchent the region of a of its plans y connectent
        # (sampling the long of segment : a trace which traverse the plan itself connecte)
        for pname, plane in state.data.get("planes", {}).items():
            if plane["net"] != name:
                continue
            region = region_of(plane, state.data["board"])
            for node, (ex, ey), el, hw in endpoints:
                if el == plane["layer"] and in_region(region, ex, ey):
                    uf.union(node, ("plane", pname))
            for ia, (a, b), el, wa in _segs:
                ax, ay = a
                bx, by = b
                if el != plane["layer"]:
                    continue
                length = math.hypot(bx - ax, by - ay)
                step = max(wa / 2, 0.01)
                n = max(int(math.ceil(length / step)), 1)
                if any(in_region(region, ax + (bx - ax) * k / n, ay + (by - ay) * k / n)
                       for k in range(n + 1)):
                    uf.union(f"s{ia}a", ("plane", pname))
        for j, via in enumerate(entry.get("vias", [])):
            radius = float(via.get("pad_mm", 0.6)) / 2
            vx, vy = float(via["x"]), float(via["y"])
            vi, vj = via_span(state, via)
            # distance complete via -> segment (jonction in T in the middle of a trace)
            for ia, (a, b), el, wa in _segs:
                if not (vi <= layer_index(state, el) <= vj):
                    continue
                if _seg_seg_dist((a, b), ((vx, vy), (vx, vy))) <= radius + wa / 2 + _EPS:
                    uf.union(f"v{j}", f"s{ia}a")
            # a via on a pad of its net connecte the pad
            for k, pad in enumerate(pads):
                if math.hypot(pad["x"] - vx, pad["y"] - vy) <= pad["size_mm"] / 2 + radius + _EPS:
                    uf.union(f"p{k}", f"v{j}")
            # a via in the region of a plan of its net y connecte (2 layers)
            for pname, plane in state.data.get("planes", {}).items():
                if plane["net"] != name:
                    continue
                if plane["layer"] in layer_order(state):
                    pli = layer_index(state, plane["layer"])
                    vi, vj = via_span(state, via)
                    if not (vi <= pli <= vj):
                        continue
                if in_region(region_of(plane, state.data["board"]), vx, vy):
                    uf.union(f"v{j}", ("plane", pname))
        for k, pad in enumerate(pads):
            for i, ab, layer, w in _segs:
                if layer_index(state, layer) != layer_index(state, pad["layer"]) and not pad.get("drill_mm"):
                    continue
                if pad.get("w_mm") and pad.get("h_mm"):
                    # pad rect tourné (rotation degré) : segment ramené dans le repère du pad
                    _r = math.radians(-float(pad.get("rot", 0.0)))
                    _c, _s = math.cos(_r), math.sin(_r)
                    _tr = lambda x, y: (pad["x"] + (x - pad["x"]) * _c - (y - pad["y"]) * _s,
                                         pad["y"] + (x - pad["x"]) * _s + (y - pad["y"]) * _c)
                    _a = _tr(ab[0][0], ab[0][1]); _b = _tr(ab[1][0], ab[1][1])
                    d = _seg_rect_dist(_a[0], _a[1], _b[0], _b[1],
                                       pad["x"], pad["y"], pad["w_mm"] / 2, pad["h_mm"] / 2)
                    thresh = w / 2
                else:
                    d = _point_seg_dist(pad["x"], pad["y"], ab[0][0], ab[0][1], ab[1][0], ab[1][1])
                    thresh = pad["size_mm"] / 2 + w / 2
                if d <= thresh + _EPS:
                    uf.union(f"p{k}", f"s{i}a")
        roots = {uf.find(f"p{k}") for k in range(len(pads))}
        if len(roots) > 1:
            root0 = uf.find("p0")
            orphan = next(p for k, p in enumerate(pads) if uf.find(f"p{k}") != root0)
            violations.append(
                Violation(
                    type="unconnected",
                    message=f"net {name} : the pad of {orphan['ref']} not is not connected at remains of net",
                    rule="net_connectivity",
                    ref=orphan["ref"],
                    net=name,
                    x=orphan["x"],
                    y=orphan["y"],
                )
            )

    plane_nets = {p["net"] for p in state.data.get("planes", {}).values()}
    for name in expected_nets or []:
        if name in plane_nets:
            continue  # servi by a plan copper
        if len(pads_by_net.get(name, [])) == 1:
            continue  # net a un seul pad : rien a router
        entry = state.data["routing"]["nets"].get(name)
        if entry is None or not entry.get("segments"):
            violations.append(
                Violation(
                    type="unrouted",
                    message=f"net {name} attendu by the netlist goal unrouted",
                    rule="net_routed",
                    net=name,
                )
            )
    return violations



def sync_plane_antipads(state):
    """Garantit that each plan a a anti-pad (zone of clearance) around
    each via/pad of a other net which the traverse.

    Radius of the anti-pad = radius of drill + clearance of plan (0.5 mm by
    default). The anti-pads are stored in the plan : the DRC checks then
    really their presence and their size (RULE `plane_via_clearance`).
    """
    planes = state.data["planes"]
    nets = state.data["routing"]["nets"]
    board = state.data["board"]
    for pname, plane in planes.items():
        region = region_of(plane, board)
        pli = layer_index(state, plane["layer"]) if plane["layer"] in layer_order(state) else None
        if pli is None:
            continue
        clearance = float(plane.get("clearance_mm", 0.5))
        antipads = plane.setdefault("antipads", [])
        for name, entry in nets.items():
            if name == plane["net"]:
                continue
            for via in entry.get("vias", []):
                i, j = via_span(state, via)
                if not (i <= pli <= j):
                    continue
                x, y = float(via["x"]), float(via["y"])
                if not in_region(region, x, y):
                    continue
                r_via = float(via.get("pad_mm", 0.6)) / 2.0
                r_need = r_via + clearance
                if any(math.hypot(x - a["x"], y - a["y"]) + r_via <= a["r"] + _EPS for a in antipads):
                    continue
                antipads.append({"x": x, "y": y, "r": r_need})


def summarize_violations(violations):
    """Group the violations by RULE (count decreasing) with a example
    structured each — for analyse by a LLM or a humain before retouche."""
    from collections import Counter
    counts = Counter(v.rule for v in violations)
    examples = {}
    for v in violations:
        examples.setdefault(v.rule, v)
    return [{"rule": rule, "count": n, "severity": examples[rule].severity,
             "example": examples[rule].message, "ref": examples[rule].ref,
             "net": examples[rule].net, "x": examples[rule].x, "y": examples[rule].y}
            for rule, n in counts.most_common()]




def drc_placement_from_grid(state, clearance):
    """DRC of placement from the grid of occupation pre-remplie (Rust, grille common
    board.grid_mm) : the grid fournit the CANDIDATS (pairs of components adjacents,
    components out outline), the jugement final remains geometric exact.
    Returns a list of Violation, or None if not of grille."""
    grid = state.data.get("_occupancy_grid")
    if not grid:
        return None
    from .router_rust import pcbc_rust, HAS_RUST
    from .geometry import inside_board
    refs = grid["refs"]
    out = []
    if HAS_RUST:
        import json as _json
        pairs = _json.loads(pcbc_rust.grid_candidates())
    else:
        pairs = []
    seen = set()
    for ra, rb in pairs:
        pair = (min(ra, rb), max(ra, rb))
        if pair in seen:
            continue
        seen.add(pair)
        ea, eb = state.data["placement"][ra], state.data["placement"][rb]
        if _component_dist(ea, eb, clearance) < clearance - _EPS:
            out.append(Violation(
                type="clearance",
                message=f"clearance < {clearance} mm between {ra} and {rb} (grille)",
                rule="component_clearance", ref=rb, x=eb["x"], y=eb["y"]))
    # out outline : candidats = components whose a cellule of bbox is out board
    for ref in refs:
        entry = state.data["placement"][ref]
        if entry.get("on_edge"):
            continue
        x0, y0, x1, y1 = _bbox(entry)
        corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        if not all(inside_board(state, cx, cy) for cx, cy in corners):
            out.append(Violation(
                type="bounds", message=f"{ref} out of outline / Cutout (grille)",
                rule="board_outline", ref=ref, x=entry["x"], y=entry["y"]))
    return out


def _check_net_clearance(state, segs_by_net, board, violations):
    """net_clearance / voltage_clearance between segments of nets different, same layer.

    Computation in Rust (index spatial, O(n)) via pcbc_rust.drc_check when the extension
    is disponible ; otherwise boucle Python with index spatial maison.
    """
    clearance = board_rules(board)["clearance_mm"]
    rust_viol = None
    try:
        from .router_rust import HAS_RUST, pcbc_rust as _nr
        import json as _json
        if HAS_RUST:
            segs = []
            for n, segs_n in segs_by_net.items():
                for l, a, b, w in segs_n:
                    segs.append({"net": n, "layer": layer_index(state, l),
                                 "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1], "w": w})
            payload = {
                "base_clearance": float(clearance),
                "pressure_hpa": float(board.get("ambient_pressure_hpa", 1013.25)),
                "n_layers": len(layer_order(state)),
                "nets": {n: {"clearance": float(class_rules(state, n)["clearance_mm"]),
                             "voltage": _net_voltage(state, n)} for n in segs_by_net},
                "segs": segs,
                "voltage_table_air": [[a, b] for a, b in _VOLTAGE_TABLE],
                "voltage_table_internal": [[a, b] for a, b in _VOLTAGE_TABLE_INTERNAL],
                "custom_clearances": [[r.get("net_a") or "*", r.get("net_b") or "*",
                                       float(r["value"])]
                                      for r in state.data["rules"]["custom_rules"]
                                      if r.get("kind", "clearance") == "clearance"],
            }
            rust_viol = _json.loads(_nr.drc_check(_json.dumps(payload)))
    except Exception:
        rust_viol = None
    if rust_viol is not None:
        for v in rust_viol:
            violations.append(Violation(type="clearance", message=v["message"],
                                         rule=v["rule"], net=v["net"],
                                         x=v["x"], y=v["y"]))
        return
    # repli Python : index spatial (hash of grille) then test of distance
    from collections import defaultdict as _dd
    all_segs = [(n, l, a, b, w) for n, segs_n in segs_by_net.items() for (l, a, b, w) in segs_n]
    maxw = max((t[4] for t in all_segs), default=0.2)
    cell = max(clearance + maxw, 0.5)
    buckets = _dd(list)
    for t in all_segs:
        _n, _l, a, b, _w = t
        x0, x1 = sorted((a[0], b[0])); y0, y1 = sorted((a[1], b[1]))
        m = maxw + clearance
        for cx in range(int((x0 - m) / cell), int((x1 + m) / cell) + 1):
            for cy in range(int((y0 - m) / cell), int((y1 + m) / cell) + 1):
                buckets[(_l, cx, cy)].append(t)
    done = set()
    names = sorted(segs_by_net)
    for i, na in enumerate(names):
        for nb in names[i + 1:]:
            pair_clearance = clearance_between(state, na, nb)
            va, vb = _net_voltage(state, na), _net_voltage(state, nb)
            for layer_a, a1, b1, w1 in segs_by_net[na]:
                _cx, _cy = int(a1[0] / cell), int(a1[1] / cell)
                for _dx in (-1, 0, 1):
                    for _dy in (-1, 0, 1):
                        for _n2, _lb, a2, b2, w2 in buckets.get((layer_a, _cx + _dx, _cy + _dy), ()):
                            if _n2 != nb:
                                continue
                            _k = (id(a1), id(b1), id(a2), id(b2))
                            if _k in done:
                                continue
                            done.add(_k)
                            seg_clearance = pair_clearance
                            rule = "net_clearance"
                            if va is not None and vb is not None:
                                p_hpa = float(board.get("ambient_pressure_hpa", 1013.25))
                                _order = layer_order(state)
                                internal = layer_a not in (_order[0], _order[-1])
                                cv = clearance_for_voltage(abs(va - vb), p_hpa, internal=internal)
                                seg_clearance = max(pair_clearance, cv)
                                if cv > pair_clearance:
                                    rule = "voltage_clearance"
                            dist = _seg_seg_dist((a1, b1), (a2, b2))
                            if dist - (w1 + w2) / 2 < seg_clearance - 1e-4:
                                mx = (a1[0] + b1[0] + a2[0] + b2[0]) / 4
                                my = (a1[1] + b1[1] + a2[1] + b2[1]) / 4
                                violations.append(Violation(
                                    type="clearance",
                                    message=f"clearance between {na} ({va} V) and {nb} ({vb} V) : {dist - (w1 + w2) / 2:.3f} mm < {seg_clearance:.3f} mm required (voltage/pression)",
                                    rule=rule, net=nb, x=mx, y=my))


def _check_planes(state, violations):
    """Rules of plans : plane_outline, plane_overlap, plane_via_clearance.

    Computation in Rust when the extension is disponible, otherwise repli Python.
    """
    board = state.data["board"]
    base_clearance = float(board_rules(board)["clearance_mm"])
    rust_viol = None
    try:
        from .router_rust import HAS_RUST, pcbc_rust as _nr
        import json as _json
        if HAS_RUST:
            planes = []
            for pname, plane in state.data.get("planes", {}).items():
                planes.append({
                    "name": pname, "net": plane["net"],
                    "layer": layer_index(state, plane["layer"]),
                    "polygon": plane.get("polygon"),
                    "region": ([plane["region"]["x0"], plane["region"]["y0"],
                                plane["region"]["x1"], plane["region"]["y1"]]
                               if plane.get("region") is not None else None),
                    "clearance_mm": plane.get("clearance_mm"),
                    "antipads": [[a["x"], a["y"], a["r"]] for a in plane.get("antipads", [])],
                })
            vias = []
            for name, entry in state.data["routing"]["nets"].items():
                for v in entry.get("vias", []):
                    i, j = via_span(state, v)
                    vias.append({"net": name, "x": float(v["x"]), "y": float(v["y"]),
                                 "pad": float(v.get("pad_mm", 0.6)), "lo": i, "hi": j})
            outline = board.get("outline")
            payload = {"planes": planes, "vias": vias,
                       "board_w": float(board["width_mm"]), "board_h": float(board["height_mm"]),
                       "outline": outline, "base_clearance": base_clearance}
            rust_viol = _json.loads(_nr.drc_planes(_json.dumps(payload)))
    except Exception:
        rust_viol = None
    if rust_viol is not None:
        _tmap = {"plane_outline": "bounds", "plane_overlap": "plane_overlap",
                 "plane_via_clearance": "plane_via_clearance"}
        for v in rust_viol:
            violations.append(Violation(type=_tmap.get(v["rule"], v["rule"]), message=v["message"],
                                         rule=v["rule"], net=v["net"], x=v["x"], y=v["y"]))
        return
    # ---- repli Python (identique to the original) ----
    clearance = base_clearance
    planes = state.data.get("planes", {})
    plane_boxes = {}
    for pname, plane in planes.items():
        x0, y0, x1, y1 = region_of(plane, board)
        if plane.get("polygon"):
            # polygone : ce sont ses SOMMETS qui doivent etre dans l'outline
            # (les coins de la bbox seraient faux pour un secteur annulaire)
            if not all(inside_board(state, px, py) for px, py in plane["polygon"]):
                violations.append(
                    Violation(type="bounds",
                              message=f"plan {pname} out of outline of board",
                              rule="plane_outline", net=plane["net"]))
        elif plane.get("region") is not None and not all(
                inside_board(state, cx, cy) for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))):
            violations.append(
                Violation(type="bounds",
                          message=f"plan {pname} out of outline of board",
                          rule="plane_outline", net=plane["net"]))
        plane_boxes[pname] = (x0, y0, x1, y1, plane)
    pnames = sorted(planes)
    for i, na in enumerate(pnames):
        for nb in pnames[i + 1:]:
            pa, pb = planes[na], planes[nb]
            if pa["layer"] != pb["layer"] or pa["net"] == pb["net"]:
                continue
            _bd = _box_distance(plane_boxes[na][:4], plane_boxes[nb][:4])
            if pa.get("polygon") and pb.get("polygon") and _bd < max(
                    float(pa.get("clearance_mm", clearance)), float(pb.get("clearance_mm", clearance))):
                dist = _poly_distance(pa["polygon"], pb["polygon"])
            else:
                dist = _bd
            c = max(float(pa.get("clearance_mm", clearance)), float(pb.get("clearance_mm", clearance)))
            if dist < c - _EPS:
                violations.append(Violation(
                    type="plane_overlap",
                    message=f"plans {na} ({pa['net']}) and {nb} ({pb['net']}) itself chevauchent on {pa['layer']} : {dist:.3f} mm < {c:.3f} mm",
                    rule="plane_overlap", net=pb["net"]))
    for pname, plane in planes.items():
        pli = layer_index(state, plane["layer"]) if plane["layer"] in layer_order(state) else None
        for name, entry in state.data["routing"]["nets"].items():
            if name == plane["net"]:
                continue
            for via in entry.get("vias", []):
                i, j = via_span(state, via)
                if pli is not None and not (i <= pli <= j):
                    continue
                x, y = float(via["x"]), float(via["y"])
                if plane_contains(plane, board, x, y):
                    r_via = float(via.get("pad_mm", 0.6)) / 2.0
                    covered = any(math.hypot(x - a["x"], y - a["y"]) + r_via <= a["r"] + _EPS
                                  for a in plane.get("antipads", []))
                    if not covered:
                        violations.append(Violation(
                            type="plane_via_clearance",
                            message=f"via of {name} in the plan {pname} ({plane['net']}) without anti-pad suffisant",
                            rule="plane_via_clearance", net=name, x=x, y=y))


def _check_routing_python(state, violations):

    board = state.data["board"]
    clearance = float(board_rules(board)["clearance_mm"])
    nets = state.data["routing"]["nets"]
    placement = state.data["placement"]
    bboxes = {ref: _bbox(entry) for ref, entry in placement.items()}
    segs_by_net = {}
    for name, entry in nets.items():
        net_width = entry.get("width_mm", class_rules(state, name)["trace_width_mm"])
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", net_width))
            a, b = _seg_of(seg)
            segs_by_net.setdefault(name, []).append((seg.get("layer", "top"), a, b, w))
    names = sorted(segs_by_net)
    npth_holes = npth_shapes(board)
    cutouts = board.get("cutouts") or []

    # width of trace = multiple of the grid (no-go, like for pads)
    _g0 = board_grid_mm(board)
    if _g0 > 0:
        for _w in [float(e.get("width_mm")) for e in state.data["routing"]["nets"].values() if e.get("width_mm")]:
            _wc = _w / _g0
            if abs(_wc - round(_wc)) > 1e-6 or round(_wc) % 2 == 0:
                violations.append(Violation(
                    type="grid_alignment", severity="error",
                    message=f"width of trace {_w} mm doit to be 2N+1 x grille ({_g0} mm)",
                    rule="trace_width_grid"))
                break

    # alignment of pads on the grid common (board.grid_mm, default 0.05 mm) :
    # with of rotations in multiples of 90° and of centres snapped on the grid of
    # placement, pads not are on the grid that if their offsets of footprint the
    # are also — otherwise the router peut manquer the centres of pads
    grid = board_grid_mm(board)
    if grid > 0:
        for ref in sorted(placement):
            entry = placement[ref]
            if float(entry.get("rot", 0)) % 90 != 0:
                # rotation en degrés (ex. 45°) : the pads sont volontairement
                # hors grille, the router les atteint by moignon exact
                continue
            for pad in _pad_positions(ref, entry):
                for coord in (pad["x"], pad["y"]):
                    if abs(coord / grid - round(coord / grid)) > 1e-6:
                        violations.append(
                            Violation(
                                type="grid_alignment",
                                severity="error",
                                message=(f"pad of {ref} off grid {grid} mm "
                                         f"(coord {coord:.4f} mm) — not of footprint "
                                         f"compatible (rotation multiple of 90° attendue)"),
                                rule="pad_grid_alignment",
                                ref=ref,
                                x=pad["x"],
                                y=pad["y"],
                            )
                        )
                        break

    # PROPOSITION soumise to relecture : size of pad = multiple IMPAIR 2N+1 of the grid (like the width of
    # trace) : the pad is centered on its cellule, its halo is then exact in
    # DRC geometric (not of near-miss < clearance due to the arrondi of halo).
    # Not applies that if a grille a been EXPLICITLY placed (board.grid_mm),
    # not to the value by default 0.05 mm (placeholder before derivation GCD).
    grid_x = board.get("grid_operator")
    if grid_x:
        grid = float(grid_x)
        for ref in sorted(placement):
            if float(placement[ref].get("rot", 0)) % 90 != 0:
                continue  # rotation en degrés : pads hors grille volontaires, tailles libres
            for pad in _pad_positions(ref, placement[ref]):
                if pad.get("w_mm") and pad.get("h_mm"):
                    dims = (pad["w_mm"], pad["h_mm"])
                elif pad.get("size_mm"):
                    dims = (pad["size_mm"],)
                else:
                    continue
                for d in dims:
                    dc = float(d) / grid
                    if abs(dc - round(dc)) > 1e-6 or round(dc) % 2 == 0:
                        violations.append(
                            Violation(
                                type="grid_alignment",
                                severity="error",  # no-go : size of pad = 2N+1 x grille
                                message=(f"pad of {ref} : size {float(d):.4f} mm doit to be "
                                         f"2N+1 x grille ({grid} mm)"),
                                rule="pad_size_grid",
                                ref=ref,
                                x=pad["x"],
                                y=pad["y"],
                            )
                        )
                        break


    # Tenue dielectric BETWEEN LAYERS (substrat FR4) : if the stackup is declared,
    # the thickness of prepreg between layers doit tenir |dV| between nets of layers
    # different (stiffness FR4 ~20 kV/mm, marge x2 -> 10 kV/mm effectif)
    st = stackup_of(state)
    if st and st.get("h_mm"):
        h_mm = float(st["h_mm"])
        net_layers = {}
        for name, segs in segs_by_net.items():
            net_layers[name] = {la for la, *_ in segs}
        names_v = [n for n in names if _net_voltage(state, n) is not None]
        for i, na in enumerate(names_v):
            for nb in names_v[i + 1 :]:
                if net_layers.get(na, set()) & net_layers.get(nb, set()):
                    continue  # same layer -> already couvert by voltage_clearance
                dv = abs(float(_net_voltage(state, na)) - float(_net_voltage(state, nb)))
                h_req = (dv / 1000.0) / (FR4_DIELECTRIC_STRENGTH_KV_MM / 2.0)
                if h_mm < h_req - _EPS:
                    violations.append(
                        Violation(
                            type="dielectric_withstand",
                            message=f"between {na} and {nb} on layers different : prepreg {h_mm} mm < {h_req:.3f} mm required for {dv:.0f} V (FR4 {FR4_DIELECTRIC_STRENGTH_KV_MM} kV/mm, marge x2)",
                            rule="dielectric_withstand",
                            net=nb,
                        )
                    )

    # same-net spacing : segments of a same net too close (except endpoints communes)
    for name, segs in segs_by_net.items():
        same_c = same_net_clearance(state, name)
        if same_c <= 0:
            continue
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                la, a1, b1, w1 = segs[i]
                lb, a2, b2, w2 = segs[j]
                if la != lb:
                    continue
                if a1 == a2 or a1 == b2 or b1 == a2 or b1 == b2:
                    continue
                dist = _seg_seg_dist((a1, b1), (a2, b2))
                if dist - (w1 + w2) / 2 < same_c - _EPS:
                    violations.append(
                        Violation(
                            type="clearance",
                            message=f"same-net spacing on {name} : {dist - (w1 + w2) / 2:.3f} mm < {same_c} mm",
                            rule="same_net_clearance",
                            net=name,
                        )
                    )

    # holes no metallized (NPTH) : no copper nor component not doit the toucher
    # (clearance IPC around each hole)
    npth_holes = npth_shapes(board)
    if npth_holes:
        def _npth_violation(hi, hole, kind, ref, tx, ty, gap):
            violations.append(
                Violation(
                    type="npth_clearance",
                    message=(
                        f"{kind} {ref} to {gap:.3f} mm of hole NPTH #{hi + 1} "
                        f"in ({hole['x']}, {hole['y']}) < {clearance} mm"
                    ),
                    rule="npth_clearance",
                    ref=ref if kind in ("pad", "component") else None,
                    net=ref if kind in ("trace", "via") else None,
                    x=tx,
                    y=ty,
                )
            )

        for hi, hole in enumerate(npth_holes):
            hx, hy = float(hole["x"]), float(hole["y"])
            for ref, entry in placement.items():
                for pad in _pad_positions(ref, entry):
                    gap = signed_dist_to_npth(hole, pad["x"], pad["y"]) - pad["size_mm"] / 2.0
                    if gap < clearance - _EPS:
                        _npth_violation(hi, hole, "pad", ref, pad["x"], pad["y"], gap)
                bx0, by0, bx1, by1 = bboxes[ref]
                for cx, cy in ((bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)):
                    gap = signed_dist_to_npth(hole, cx, cy)
                    if gap < clearance - _EPS:
                        _npth_violation(hi, hole, "component", ref, cx, cy, gap)
            for name, segs in segs_by_net.items():
                for _layer, a1, b1, w in segs:
                    length = math.hypot(b1[0] - a1[0], b1[1] - a1[1])
                    steps = max(1, int(math.ceil(length / max(clearance / 2.0, 0.05))))
                    for s in range(steps + 1):
                        t = s / steps
                        px, py = a1[0] + (b1[0] - a1[0]) * t, a1[1] + (b1[1] - a1[1]) * t
                        gap = signed_dist_to_npth(hole, px, py) - w / 2.0
                        if gap < clearance - _EPS:
                            _npth_violation(hi, hole, "trace", name, px, py, gap)
                            break
            for name, entry in nets.items():
                for via in entry.get("vias", []):
                    gap = signed_dist_to_npth(hole, via["x"], via["y"]) - float(via.get("pad_mm", 0.6)) / 2.0
                    if gap < clearance - _EPS:
                        _npth_violation(hi, hole, "via", name, via["x"], via["y"], gap)

    # Cutouts internes (cutouts) : like the NPTH goal outlined, no pierced
    cutouts = cutout_polygons(board)
    if cutouts:
        for ci, cpoly in enumerate(cutouts):
            def _cut_violation(kind, ref, tx, ty, gap):
                violations.append(
                    Violation(
                        type="cutout_clearance",
                        message=(
                            f"{kind} {ref} to {gap:.3f} mm of the internal cutout #{ci + 1} "
                            f"< {clearance} mm"
                        ),
                        rule="cutout_clearance",
                        ref=ref if kind in ("pad", "component") else None,
                        net=ref if kind in ("trace", "via") else None,
                        x=tx,
                        y=ty,
                    )
                )

            for ref, entry in placement.items():
                for pad in _pad_positions(ref, entry):
                    gap = -signed_dist_point_polygon(pad["x"], pad["y"], cpoly) - pad["size_mm"] / 2.0
                    if gap < clearance - _EPS:
                        _cut_violation("pad", ref, pad["x"], pad["y"], gap)
                bx0, by0, bx1, by1 = bboxes[ref]
                for cx, cy in ((bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)):
                    gap = -signed_dist_point_polygon(cx, cy, cpoly)
                    if gap < clearance - _EPS:
                        _cut_violation("component", ref, cx, cy, gap)
            for name, segs in segs_by_net.items():
                for _layer, a1, b1, w in segs:
                    length = math.hypot(b1[0] - a1[0], b1[1] - a1[1])
                    steps = max(1, int(math.ceil(length / max(clearance / 2.0, 0.05))))
                    for s in range(steps + 1):
                        t = s / steps
                        px, py = a1[0] + (b1[0] - a1[0]) * t, a1[1] + (b1[1] - a1[1]) * t
                        gap = -signed_dist_point_polygon(px, py, cpoly) - w / 2.0
                        if gap < clearance - _EPS:
                            _cut_violation("trace", name, px, py, gap)
                            break
            for name, entry in nets.items():
                for via in entry.get("vias", []):
                    gap = -signed_dist_point_polygon(via["x"], via["y"], cpoly) - float(via.get("pad_mm", 0.6)) / 2.0
                    if gap < clearance - _EPS:
                        _cut_violation("via", name, via["x"], via["y"], gap)

    # max current by component (attribute comp.max_current_a) : somme of
    # current_a nets of its pads
    comp_limits = state.data["rules"].get("component_current") or {}
    for ref, limit in sorted(comp_limits.items()):
        entry = placement.get(ref)
        if entry is None:
            continue
        total = 0.0
        for pad in _pad_positions(ref, entry):
            n_opts = state.data["rules"]["net_options"].get(pad["net"]) or {}
            total += float(n_opts.get("current_a", 0.0) or 0.0)
        if total > float(limit) + _EPS:
            violations.append(
                Violation(
                    type="component_current",
                    message=f"{ref} : sum of currents {total:.3f} A > max {limit} A",
                    rule="component_current",
                    ref=ref,
                    x=entry["x"],
                    y=entry["y"],
                )
            )

    # silkscreen not doit not recouvrir pads (warning, IPC-7351 / rules usuelles)
    silk_boxes = []
    for s in state.data["board"].get("silk", []):
        kind = s.get("kind")
        if kind == "text":
            size = float(s.get("size", 1.0))
            txt = str(s.get("text", ""))
            x, y = float(s["x"]), float(s["y"])
            silk_boxes.append((x, y, x + max(len(txt), 1) * size * 0.6, y + size))
        elif kind == "rect":
            silk_boxes.append((float(s["x0"]), float(s["y0"]), float(s["x1"]), float(s["y1"])))
        elif kind == "line":
            w = float(s.get("width", 0.15)) / 2
            x0, y0, x1, y1 = float(s["x0"]), float(s["y0"]), float(s["x1"]), float(s["y1"])
            silk_boxes.append((min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w))
        elif kind == "logo":
            for poly in s.get("polys", []):
                if len(poly) < 3:
                    continue
                xs = [pt[0] for pt in poly]
                ys = [pt[1] for pt in poly]
                silk_boxes.append((min(xs), min(ys), max(xs), max(ys), poly))
    if silk_boxes:
        for ref, entry in sorted(placement.items()):
            for pad in _pad_positions(ref, entry):
                if pad.get("mask") is False:
                    continue
                hw = pad.get("w_mm", pad["size_mm"]) / 2
                hh = pad.get("h_mm", pad["size_mm"]) / 2
                px, py = pad["x"], pad["y"]
                for box in silk_boxes:
                    bx0, by0, bx1, by1 = box[0], box[1], box[2], box[3]
                    if not (bx0 < px + hw and bx1 > px - hw and by0 < py + hh and by1 > py - hh):
                        continue
                    if len(box) > 4 and not _poly_hits_rect(box[4], px - hw, py - hh, px + hw, py + hh):
                        continue
                    violations.append(
                        Violation(
                            type="silk_on_pad",
                            message=f"silkscreen on the pad of {ref} ({pad.get('net') or 'without net'}) in ({px:.2f},{py:.2f})",
                            rule="silk_on_pad",
                            severity="warning",
                            ref=ref,
                            x=px,
                            y=py,
                        )
                    )
                    break


def _ext_payload(state):
    board = state.data["board"]
    pads = []
    for ref, entry in state.data["placement"].items():
        for pad in _pad_positions(ref, entry):
            pads.append({"ref": ref, "net": pad["net"] or "", "x": pad["x"], "y": pad["y"],
                         "size": pad["size_mm"], "w_mm": pad.get("w_mm"), "h_mm": pad.get("h_mm"),
                         "mask": pad.get("mask")})
    return {
        "npth": board.get("npth") or [],
        "placement_boxes": [[r, *list(_bbox(e))] for r, e in state.data["placement"].items()],
        "component_current": [[r, float(l)] for r, l in (state.data["rules"].get("component_current") or {}).items()],
        "net_current": {n: float(o.get("current_a")) for n, o in state.data["rules"].get("net_options", {}).items() if o.get("current_a")},
        "silk": board.get("silk") or [],
        "pads": pads,
        "placement_pos": {r: (e["x"], e["y"]) for r, e in state.data["placement"].items()},
        "clearance": float(board_rules(board)["clearance_mm"]),
    }


def _check_routing(state, violations):
    """Rules of routing (widths, vias, ampacity, outline, cutouts, keep-out,
    same-net, dielectric) : Rust if disponible, otherwise _check_routing_python."""
    board = state.data["board"]
    rust_viol = None
    try:
        from .router_rust import HAS_RUST, pcbc_rust as _nr
        import json as _json
        if HAS_RUST:
            try:
                rust_viol = _json.loads(_nr.drc_routing(_json.dumps(_routing_payload(state))))
            except Exception:
                rust_viol = None
            if rust_viol is not None:
                try:
                    rust_viol = rust_viol + _json.loads(_nr.drc_extensions(_json.dumps(_ext_payload(state))))
                except Exception:
                    pass
    except Exception:
        rust_viol = None
    if rust_viol is not None:
        for v in rust_viol:
            violations.append(Violation(type=v.get("type", v["rule"]), message=v["message"],
                                         rule=v["rule"], net=v.get("net"), ref=v.get("ref"),
                                         x=v.get("x"), y=v.get("y"),
                                         severity=v.get("severity", "error")))
        return True
    _check_routing_python(state, violations)
    return False


def _routing_payload(state):
    """Payload JSON for drc_routing (the parameters of rules are solved here,
    in Python : tables IPC, ampacity, impedance remain the source unique)."""
    board = state.data["board"]
    order = layer_order(state)
    nl = len(order)
    nets = {}
    for name, entry in state.data["routing"]["nets"].items():
        r = class_rules(state, name)
        opts = state.data["rules"].get("net_options", {}).get(name, {})
        ca = opts.get("current_a")
        t = float(board.get("stackup", {}).get("t_mm", 0.035))
        nets[name] = {
            "trace_width_mm": float(r["trace_width_mm"]),
            "clearance_mm": float(r["clearance_mm"]),
            "same_net_clearance_mm": float(same_net_clearance(state, name)),
            "via_drill_mm": float(r["via_drill_mm"]),
            "via_pad_mm": float(r["via_pad_mm"]),
            "min_annular_ring_mm": float(r.get("min_annular_ring_mm", 0.10)),
            "max_aspect_ratio": float(r.get("max_aspect_ratio", 8.0)),
            "amp_w_ext": width_for_current_amps(ca, internal=False, t_mm=t) if ca else None,
            "amp_w_int": width_for_current_amps(ca, internal=True, t_mm=t) if ca else None,
            "current_a": ca,
            "entry_width_mm": entry.get("width_mm"),
        }
    segs = []
    vias = []
    for name, entry in state.data["routing"]["nets"].items():
        for seg in entry.get("segments", []):
            a, b = _seg_of(seg)
            li = layer_index(state, seg.get("layer", "top"))
            segs.append({"net": name, "layer": li, "internal": li != 0 and li != nl - 1,
                         "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                         "w": float(seg.get("width_mm", entry.get("width_mm", 0.2)))})
        for v in entry.get("vias", []):
            i, j = via_span(state, v)
            vias.append({"net": name, "x": float(v["x"]), "y": float(v["y"]),
                          "drill": float(v.get("drill_mm", 0.0)), "pad": float(v.get("pad_mm", 0.0)),
                          "type": v.get("type", "through"), "lo": i, "hi": j})
    pads = []
    placement = state.data["placement"]
    for ref, entry in placement.items():
        for pad in _pad_positions(ref, entry):
            pads.append({"ref": ref, "net": pad["net"] or "", "x": pad["x"], "y": pad["y"],
                          "size": pad["size_mm"], "layer": layer_index(state, pad["layer"]),
                          "w": pad.get("w_mm"), "h": pad.get("h_mm"), "drill": pad.get("drill_mm"),
                          "rot": float(pad.get("rot", entry.get("rot", 0))),
                          "oval": pad.get("shape") == "oval",
                          "shape": pad.get("shape")})
    return {
        "board": {"w": float(board["width_mm"]), "h": float(board["height_mm"]),
                  "grid": board_grid_mm(board), "thickness": float(board.get("thickness_mm", 1.6)),
                  "grid_explicit": board.get("grid_operator"),
                  "outline": board.get("outline"), "n_layers": nl,
                  "stackup_h": (board.get("stackup") or {}).get("h_mm"),
                  "thickness_t": float(board.get("stackup", {}).get("t_mm", 0.035))},
        "voltages": {n: v for n, v in ((n, _net_voltage(state, n)) for n in nets) if v is not None},
        "clearance": float(board_rules(board)["clearance_mm"]),
        "nets": nets, "segs": segs, "vias": vias, "pads": pads,
        "cutouts": board.get("cutouts") or [],
        "keep_out": [[z["x0"], z["y0"], z["x1"], z["y1"]] for z in state.data["constraints"]["keep_out"]],
        "routing_keep_out": [[z["x0"], z["y0"], z["x1"], z["y1"]] for z in state.data["constraints"].get("routing_keep_out", [])],
        "npth": board.get("npth") or [],
        "placement_boxes": [[r, *list(_bbox(e))] for r, e in state.data["placement"].items()],
        "component_current": [[ref, float(lim)] for ref, lim in (state.data["rules"].get("component_current") or {}).items()],
        "net_current": {n: float(o.get("current_a")) for n, o in state.data["rules"].get("net_options", {}).items() if o.get("current_a")},
        "silk": board.get("silk") or [],
    }


def _check_placement_misc_python(state, violations):
    board = state.data["board"]
    rules = board_rules(board)
    clearance = rules["clearance_mm"]
    comp_clearance = float(board.get("component_clearance_mm", clearance))
    width_mm = board["width_mm"]
    height_mm = board["height_mm"]
    placement = state.data["placement"]
    bboxes = {ref: _bbox(entry) for ref, entry in placement.items()}
    nets = state.data["routing"]["nets"]
    # outline of board + zones interdites
    for ref, entry in placement.items():
        x0, y0, x1, y1 = bboxes[ref]
        corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        # a connector of edge (preplace_edge, on_edge) peut chevaucher the outline ;
        # idem if all pads are in the outline (KiCad : seul the copper compte)
        _pads = _pad_positions(ref, entry)
        _pads_in = all(inside_board(state, pd["x"], pd["y"]) for pd in _pads) if _pads else \
            all(inside_board(state, cx, cy) for cx, cy in corners)
        if not entry.get("on_edge") and not _pads_in:
            violations.append(
                Violation(
                    type="bounds",
                    message=f"{ref} out of outline of board ({width_mm}x{height_mm} mm)",
                    rule="board_outline",
                    ref=ref,
                    x=entry["x"],
                    y=entry["y"],
                )
            )
        for zone in state.data["constraints"]["keep_out"]:
            zx0, zy0, zx1, zy1 = zone["x0"], zone["y0"], zone["x1"], zone["y1"]
            if _box_distance(bboxes[ref], (zx0, zy0, zx1, zy1)) == 0.0:
                violations.append(
                    Violation(
                        type="keep_out",
                        message=f"{ref} recouvre a zone interdite {zone}",
                        rule="keep_out",
                        ref=ref,
                        x=entry["x"],
                        y=entry["y"],
                    )
                )

    # RULE usuelle inspired of the IPC-6012 : annular ring of pads traversants components
    min_ar = rules.get("min_annular_ring_mm", 0.10)
    for ref, entry in placement.items():
        for pad in _pad_positions(ref, entry):
            if "drill_mm" in pad:
                ar = (pad["size_mm"] - pad["drill_mm"]) / 2.0
                if ar < min_ar - _EPS:
                    violations.append(
                        Violation(
                            type="annular_ring",
                            message=f"pad {pad.get('number')} of {ref} : annular ring {ar:.3f} mm < {min_ar} mm (IPC-6012)",
                            rule="annular_ring",
                            ref=ref,
                            x=pad["x"],
                            y=pad["y"],
                        )
                    )

    # rules `near` (placement) : distance max between deux components
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") != "near":
            continue
        ra, rb = rule.get("ref_a"), rule.get("ref_b")
        if ra not in placement or rb not in placement:
            continue
        ea, eb = placement[ra], placement[rb]
        d = math.hypot(float(ea["x"]) - float(eb["x"]), float(ea["y"]) - float(eb["y"]))
        if d > float(rule["max_mm"]) + _EPS:
            violations.append(
                Violation(
                    type="distance",
                    message=f"near: {ra} and {rb} to {d:.3f} mm > {rule['max_mm']} mm max",
                    rule="max_component_distance",
                    ref=rb,
                    x=eb["x"],
                    y=eb["y"],
                )
            )

    # no-overlap + clearance between components
    refs = sorted(placement)
    for i, ra in enumerate(refs):
        for rb in refs[i + 1 :]:
            dist = _component_dist(placement[ra], placement[rb], comp_clearance)
            if dist < comp_clearance - _EPS:
                violations.append(
                    Violation(
                        type="overlap" if dist == 0.0 else "clearance",
                        message=(
                            f"overlap of {ra} and {rb}"
                            if dist == 0.0
                            else f"clearance {dist:.3f} mm < {comp_clearance} mm between {ra} and {rb}"
                        ),
                        rule="component_clearance",
                        ref=rb,
                        x=placement[rb]["x"],
                        y=placement[rb]["y"],
                    )
                )

    # length matching : lengths equal in a group of nets
    for group in state.data["rules"].get("length_groups", []):
        lengths = {n: net_length_mm(state, n) for n in group["nets"]
                   if n in nets and net_length_mm(state, n) > 0}
        if len(lengths) >= 2:
            lo, hi = min(lengths.values()), max(lengths.values())
            if hi - lo > group["tolerance_mm"] + _EPS:
                shortest = min(lengths, key=lengths.get)
                violations.append(
                    Violation(
                        type="length_match",
                        message=f"group {group['name']} : gap {hi - lo:.3f} mm > {group['tolerance_mm']} mm between {shortest} ({lo:.3f} mm) and the longest ({hi:.3f} mm)",
                        rule="length_match",
                        net=shortest,
                    )
                )

    # differential pairs : skew intra-pair + width identique
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") != "diff_pair":
            continue
        nets_pair = rule.get("nets", [])
        if len(nets_pair) != 2:
            continue
        p, m = nets_pair
        lp, lm = net_length_mm(state, p), net_length_mm(state, m)
        tol = float(rule.get("tolerance_mm", 0.25))
        if lp > 0 and lm > 0 and abs(lp - lm) > tol + _EPS:
            violations.append(
                Violation(
                    type="diff_pair_skew",
                    message=f"pair {rule['name']} : skew {abs(lp - lm):.3f} mm > {tol} mm between {p} ({lp:.3f}) and {m} ({lm:.3f})",
                    rule="diff_pair_skew",
                    net=p,
                )
            )
        wp = nets[p].get("width_mm", class_rules(state, p)["trace_width_mm"]) if p in nets else None
        wm = nets[m].get("width_mm", class_rules(state, m)["trace_width_mm"]) if m in nets else None
        if wp is not None and wm is not None and abs(float(wp) - float(wm)) > _EPS:
            violations.append(
                Violation(
                    type="diff_pair_width",
                    message=f"pair {rule['name']} : widths different {p}={float(wp):.3f} mm, {m}={float(wm):.3f} mm",
                    rule="diff_pair_width",
                    net=p,
                )
            )

    # impedance checked : width COMPUTED vs width routed
    stackup = stackup_of(state)
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") != "impedance":
            continue
        for name, entry in nets.items():
            if not _rule_match(rule.get("net_a"), name):
                continue
            seg_widths = [float(s.get("width_mm", entry.get("width_mm", class_rules(state, name)["trace_width_mm"])))
                          for s in entry.get("segments", [])]
            if not seg_widths:
                continue
            w_required = width_for_impedance(rule["z0_ohm"], stackup["h_mm"], stackup["er"], stackup["t_mm"])
            w_actual = max(seg_widths)
            if abs(w_actual - w_required) / w_required * 100 > rule.get("tolerance_pct", 10.0) + _EPS:
                violations.append(
                    Violation(
                        type="impedance",
                        message=f"{name} : width {w_actual:.3f} mm out cible {w_required:.3f} mm for Z0={rule['z0_ohm']} ohm (> {rule.get('tolerance_pct', 10.0)} %)",
                        rule="impedance_mismatch",
                        net=name,
                    )
                )


def _check_routing_extra_python(state, violations):
    board = state.data["board"]
    # routing : width, outline, vias, clearance inter-nets
    nets = state.data["routing"]["nets"]
    segs_by_net = {}
    for name, entry in nets.items():
        net_rules = class_rules(state, name)
        net_width = entry.get("width_mm", net_rules["trace_width_mm"])
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", net_width))
            a, b = _seg_of(seg)
            if w < net_rules["trace_width_mm"] - _EPS:
                violations.append(
                    Violation(
                        type="trace_width",
                        message=f"trace of {name} : {w} mm < {net_rules['trace_width_mm']} mm (net class {net_class_of(state, name)})",
                        rule="min_trace_width",
                        net=name,
                        x=(a[0] + b[0]) / 2,
                        y=(a[1] + b[1]) / 2,
                    )
                )
            current_a = (state.data["rules"]["net_options"].get(name) or {}).get("current_a")
            if current_a is not None:
                _order = layer_order(state)
                internal = seg.get("layer", "top") not in (_order[0], _order[-1])
                _t = float(state.data["board"].get("stackup", {}).get("t_mm", 0.035))
                w_req = width_for_current_amps(current_a, internal=internal, t_mm=_t)
                if w < w_req - _EPS:
                    violations.append(
                        Violation(
                            type="trace_ampacity",
                            message=f"trace of {name} : {w} mm < {w_req:.3f} mm required for {current_a} A (IPC-2221)",
                            rule="trace_ampacity",
                            net=name,
                            x=(a[0] + b[0]) / 2,
                            y=(a[1] + b[1]) / 2,
                        )
                    )
            for px, py in (a, b):
                if not inside_board(state, px, py):
                    violations.append(
                        Violation(
                            type="bounds",
                            message=f"trace of {name} out of outline of board in ({px}, {py})",
                            rule="board_outline",
                            net=name,
                            x=px,
                            y=py,
                        )
                    )
            segs_by_net.setdefault(name, []).append((seg.get("layer", "top"), a, b, w))
        for via in entry.get("vias", []):
            vtype = via.get("type", "through")
            if vtype not in ("through", "blind", "buried", "micro"):
                violations.append(Violation(type="via_type", message=f"via of {name} : type inconnu {vtype}", rule="via_type", net=name))
            else:
                i, j = via_span(state, via)
                if vtype in ("blind", "buried") and (i == 0 and j == len(layer_order(state)) - 1):
                    violations.append(Violation(type="via_type", message=f"via {vtype} of {name} couvre all the board (devrait to be through)", rule="via_type", net=name))
                if vtype == "micro" and (j - i) > 1:
                    violations.append(Violation(type="via_type", message=f"microvia of {name} : range > 1 layer", rule="via_type", net=name))
            drill = float(via.get("drill_mm", 0.0))
            pad = float(via.get("pad_mm", 0.0))
            # RULE usuelle inspired of the IPC-6012 : annular ring mini and aspect ratio
            ar = (pad - drill) / 2.0
            if ar < net_rules.get("min_annular_ring_mm", 0.10) - _EPS:
                violations.append(
                    Violation(
                        type="annular_ring",
                        message=f"via of {name} : annular ring {ar:.3f} mm < {net_rules.get('min_annular_ring_mm', 0.10)} mm (IPC-6012 class {board.get('ipc_class', '2')})",
                        rule="annular_ring",
                        net=name,
                        x=via["x"],
                        y=via["y"],
                    )
                )
            if drill > 0:
                thickness = float(board.get("thickness_mm", 1.6))
                ratio = thickness / drill
                if ratio > float(net_rules.get("max_aspect_ratio", 8.0)) + _EPS:
                    violations.append(
                        Violation(
                            type="aspect_ratio",
                            message=f"via of {name} : aspect ratio {ratio:.1f} > {net_rules.get('max_aspect_ratio', 8.0)} (thickness {thickness} / drill {drill})",
                            rule="aspect_ratio",
                            net=name,
                            x=via["x"],
                            y=via["y"],
                        )
                    )
            if drill < net_rules["via_drill_mm"] - _EPS:
                violations.append(
                    Violation(
                        type="via_drill",
                        message=f"via of {name} : drill {drill} mm < {net_rules['via_drill_mm']} mm (net class {net_class_of(state, name)})",
                        rule="min_via_drill",
                        net=name,
                        x=via["x"],
                        y=via["y"],
                    )
                )
            if pad < net_rules["via_pad_mm"] - _EPS:
                violations.append(
                    Violation(
                        type="via_pad",
                        message=f"via of {name} : pad {pad} mm < {net_rules['via_pad_mm']} mm (net class {net_class_of(state, name)})",
                        rule="min_via_pad",
                        net=name,
                        x=via["x"],
                        y=via["y"],
                    )
                )
            current_a = (state.data["rules"]["net_options"].get(name) or {}).get("current_a")
            if current_a is not None:
                _t = float(board.get("stackup", {}).get("t_mm", 0.035))
                _cap = sum(via_current_capacity_a(float(v.get("drill_mm", 0.0)), t_mm=_t)
                           for v in entry.get("vias", []))
                if _cap < float(current_a) - _EPS:
                    violations.append(
                        Violation(
                            type="via_ampacity",
                            message=f"vias of {name} : capacitance totale {_cap:.2f} A < {current_a} A required "
                                    f"({len(entry.get('vias', []))} via(s))",
                            rule="via_ampacity",
                            net=name,
                            x=entry["vias"][0]["x"] if entry.get("vias") else None,
                            y=entry["vias"][0]["y"] if entry.get("vias") else None,
                        )
                    )

    # zones interdites at routing (components peuvent y place)
    for zone in state.data["constraints"].get("routing_keep_out", []):
        zbox = (zone["x0"], zone["y0"], zone["x1"], zone["y1"])
        for name, entry in nets.items():
            for seg in entry.get("segments", []):
                a, b = _seg_of(seg)
                if _box_distance((min(a[0], b[0]), min(a[1], b[1]),
                                   max(a[0], b[0]), max(a[1], b[1])), zbox) == 0.0:
                    violations.append(
                        Violation(
                            type="routing_keep_out",
                            message=f"trace of {name} traverse a zone without routing {zone}",
                            rule="routing_keep_out",
                            net=name,
                            x=(a[0] + b[0]) / 2,
                            y=(a[1] + b[1]) / 2,
                        )
                    )


def _placement_payload(state):
    """Payload JSON for drc_placement (geometry placement + rules various ;
    the grandeurs business IPC — impedance, lengths — are solved here)."""
    board = state.data["board"]
    rules = board_rules(board)
    placement = state.data["placement"]
    nets = state.data["routing"]["nets"]
    pads = []
    outline_ok = []
    for ref, entry in placement.items():
        _pads = _pad_positions(ref, entry)
        if entry.get("on_edge"):
            ok = True
        elif _pads:
            ok = all(inside_board(state, pd["x"], pd["y"]) for pd in _pads)
        else:
            x0, y0, x1, y1 = _bbox(entry)
            ok = all(inside_board(state, cx, cy) for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
        outline_ok.append([ref, ok])
        for pad in _pads:
            pads.append({"ref": ref, "net": pad["net"] or "", "x": pad["x"], "y": pad["y"],
                         "size": pad["size_mm"], "drill": pad.get("drill_mm"),
                         "number": pad.get("number"),
                         "type": pad.get("type")})
    near = [[r["ref_a"], r["ref_b"], float(r["max_mm"])] for r in state.data["rules"]["custom_rules"]
            if r.get("kind") == "near" and r.get("ref_a") in placement and r.get("ref_b") in placement]
    length_groups = []
    for g in state.data["rules"].get("length_groups", []):
        lengths = [[n, net_length_mm(state, n)] for n in g["nets"] if n in nets]
        length_groups.append({"name": g["name"], "tol": float(g["tolerance_mm"]), "lengths": lengths})
    diff_pairs = []
    for r in state.data["rules"]["custom_rules"]:
        if r.get("kind") != "diff_pair":
            continue
        npair = r.get("nets", [])
        if len(npair) != 2:
            continue
        p_, m_ = npair
        wp = nets[p_].get("width_mm", class_rules(state, p_)["trace_width_mm"]) if p_ in nets else None
        wm = nets[m_].get("width_mm", class_rules(state, m_)["trace_width_mm"]) if m_ in nets else None
        diff_pairs.append({"name": r["name"], "p": p_, "m": m_, "tol": float(r.get("tolerance_mm", 0.25)),
                           "lp": net_length_mm(state, p_), "lm": net_length_mm(state, m_), "wp": wp, "wm": wm})
    stackup = stackup_of(state)
    impedance = []
    for r in state.data["rules"]["custom_rules"]:
        if r.get("kind") != "impedance":
            continue
        for name, entry in nets.items():
            if not _rule_match(r.get("net_a"), name):
                continue
            seg_widths = [float(s.get("width_mm", entry.get("width_mm", class_rules(state, name)["trace_width_mm"])))
                          for s in entry.get("segments", [])]
            if not seg_widths:
                continue
            w_required = width_for_impedance(r["z0_ohm"], stackup["h_mm"], stackup["er"], stackup["t_mm"])
            impedance.append({"net": name, "w_required": w_required,
                              "tol_pct": float(r.get("tolerance_pct", 10.0)), "w_actual": max(seg_widths)})
    return {
        "w": float(board["width_mm"]), "h": float(board["height_mm"]),
        "boxes": [[ref, *list(_bbox(entry))] for ref, entry in placement.items()],
        "pos": [[ref, float(entry["x"]), float(entry["y"])] for ref, entry in placement.items()],
        "outline_ok": outline_ok,
        "rots": [[ref, float(entry.get("rot", 0))] for ref, entry in placement.items()],
        "dims": [[ref, *_footprint_of(entry)] for ref, entry in placement.items()],
        "pads": pads,
        "keep_out": [[z["x0"], z["y0"], z["x1"], z["y1"]] for z in state.data["constraints"]["keep_out"]],
        "comp_clearance": float(board.get("component_clearance_mm", rules["clearance_mm"])),
        "min_ar": float(rules.get("min_annular_ring_mm", 0.10)),
        "near": near, "length_groups": length_groups, "diff_pairs": diff_pairs, "impedance": impedance,
    }


def _check_placement_misc(state, violations):
    """Placement + rules various (outline, keep-out, annular ring, near, clearance
    components, length/diff/impedance) : Rust if disponible, otherwise Python.
    Returns True if Rust a answered."""
    try:
        from .router_rust import HAS_RUST, pcbc_rust as _nr
        import json as _json
        if HAS_RUST:
            rv = _json.loads(_nr.drc_placement(_json.dumps(_placement_payload(state))))
            for v in rv:
                violations.append(Violation(type=v.get("type", v["rule"]), message=v["message"],
                                             rule=v["rule"], net=v.get("net"), ref=v.get("ref"),
                                             x=v.get("x"), y=v.get("y"),
                                             severity=v.get("severity", "error")))
            return True
    except Exception:
        pass
    _check_placement_misc_python(state, violations)
    return False



def run_drc(state, expected_nets=None):
    """Checks geometric and of continuity, deterministic.

    Couvre : outline of board, no-overlap components, zones
    interdites, width of trace, drill/pad of via, clearance between
    traces of nets different, and continuity electrical nets routed
    (pads connected by segments/vias) — according to the class IPC declared.
    `expected_nets` : noms of nets of the netlist devant to be routed.
    The violations couvertes by a waiver (`waive`) are ignored.
    """
    board = state.data["board"]
    sync_plane_antipads(state)
    rules = board_rules(board)
    clearance = rules["clearance_mm"]
    # clearance package-to-package configurable (KiCad applies 0 on the courtyards)
    comp_clearance = float(board.get("component_clearance_mm", clearance))
    width_mm = board["width_mm"]
    height_mm = board["height_mm"]
    violations = []

    placement = state.data["placement"]
    bboxes = {ref: _bbox(entry) for ref, entry in placement.items()}
    _grid_drc = drc_placement_from_grid(state, float(board.get("component_clearance_mm", clearance)))

    _rust_place = _check_placement_misc(state, violations)
    _rust_route = _check_routing(state, violations)
    if not _rust_route:
        _check_routing_extra_python(state, violations)
    nets = state.data["routing"]["nets"]
    segs_by_net = {}
    for name, entry in nets.items():
        net_width = entry.get("width_mm", class_rules(state, name)["trace_width_mm"])
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", net_width))
            a, b = _seg_of(seg)
            segs_by_net.setdefault(name, []).append((seg.get("layer", "top"), a, b, w))
    _check_net_clearance(state, segs_by_net, board, violations)
    _check_planes(state, violations)
    violations.extend(_check_connectivity(state, expected_nets))
    # skew de paires différentielles (règle .kicad_dru "skew" ou custom diff_pair_skew)
    import re as _re
    for rule in state.data["rules"].get("custom_rules", []):
        if rule.get("kind") != "diff_pair_skew":
            continue
        tol = float(rule.get("tolerance_mm", 0.25))
        nc = rule.get("netclass")
        net_class_of = state.data["rules"].get("net_class_of", {})
        candidates = [n for n in nets
                      if n and (nc is None or not net_class_of
                                or net_class_of.get(n) == nc)]
        if rule.get("within_diff_pairs"):
            by_base = {}
            for n in candidates:
                m = _re.match(r"^(.*?)[_.]?([+-PN])$", n)
                if not m:
                    continue
                base = m.group(1)
                sfx = m.group(2) or m.group(3)
                by_base.setdefault(base, {})[sfx] = n
            pairs = []
            for base, d in by_base.items():
                if "+" in d and "-" in d:
                    pairs.append((d["+"], d["-"]))
                elif "P" in d and "N" in d:
                    pairs.append((d["P"], d["N"]))
        else:
            # skew de groupe : chaque net comparé au plus long du groupe
            lens = {n: net_length_mm(state, n) for n in candidates if net_length_mm(state, n) > 0}
            if len(lens) >= 2:
                ref = max(lens, key=lens.get)
                for n, ln in lens.items():
                    if n != ref and abs(ln - lens[ref]) > tol + _EPS:
                        violations.append(
                            Violation(
                                type="diff_pair_skew",
                                message=f"skew {abs(ln - lens[ref]):.3f} mm > {tol} mm between {n} ({ln:.3f}) and {ref} ({lens[ref]:.3f})",
                                rule="diff_pair_skew",
                                net=n,
                            )
                        )
                continue
            pairs = []
        for p, m in pairs:
            lp, lm = net_length_mm(state, p), net_length_mm(state, m)
            if lp > 0 and lm > 0 and abs(lp - lm) > tol + _EPS:
                violations.append(
                    Violation(
                        type="diff_pair_skew",
                        message=f"skew {abs(lp - lm):.3f} mm > {tol} mm between {p} ({lp:.3f}) and {m} ({lm:.3f})",
                        rule="diff_pair_skew",
                        net=p,
                    )
                )

    # largeur de piste min/max par net (règle .kicad_dru "track_width")
    for name, opt in state.data["rules"].get("net_options", {}).items():
        if name not in nets:
            continue
        wmin = opt.get("trace_width_min_mm")
        wmax = opt.get("trace_width_max_mm")
        if wmin is None and wmax is None:
            continue
        entry = nets[name]
        net_w = float(entry.get("width_mm", class_rules(state, name)["trace_width_mm"]))
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", net_w))
            if wmin is not None and w < float(wmin) - _EPS:
                violations.append(
                    Violation(
                        type="min_trace_width",
                        message=f"trace of {name} : {w:.3f} mm < min {float(wmin):.3f} mm",
                        rule="min_trace_width",
                        net=name,
                    )
                )
            if wmax is not None and w > float(wmax) + _EPS:
                violations.append(
                    Violation(
                        type="trace_width",
                        message=f"trace of {name} : {w:.3f} mm > max {float(wmax):.3f} mm",
                        rule="trace_width",
                        net=name,
                    )
                )

    # longueur cible par net (règle .kicad_dru "length" -> net_options)
    for name, opt in state.data["rules"].get("net_options", {}).items():
        if name not in nets:
            continue
        lo = opt.get("length_min_mm")
        hi = opt.get("length_max_mm")
        if lo is None and hi is None:
            continue
        ln = net_length_mm(state, name)
        if ln <= 0:
            continue
        if (lo is not None and ln < float(lo) - _EPS) or (hi is not None and ln > float(hi) + _EPS):
            violations.append(
                Violation(
                    type="length_range",
                    message=f"net {name} : length {ln:.4f} mm hors [{lo}, {hi}] mm",
                    rule="length_range",
                    net=name,
                )
            )


    if _grid_drc is not None:
        # rules of placement proviennent of the grid of occupation pre-remplie
        violations = [v for v in violations
                      if v.rule not in ("board_outline", "cutout_clearance", "component_clearance")
                      or v.ref not in placement]
        violations.extend(_grid_drc)
    waivers = state.data["drc"]["waivers"]
    return [v for v in violations if not _waived(v, waivers)]


IPC_RULES = [
    "board_outline", "plane_outline", "keep_out", "routing_keep_out",
    "component_clearance", "min_trace_width", "net_clearance", "same_net_clearance",
    "voltage_clearance", "dielectric_withstand", "trace_ampacity", "via_ampacity", "component_current",
    "min_via_drill", "min_via_pad", "via_type", "annular_ring", "aspect_ratio",
    "plane_overlap", "plane_via_clearance", "npth_clearance", "cutout_clearance",
    "length_match", "impedance_mismatch", "diff_pair_skew", "diff_pair_width", "silk_on_pad",
    "net_routed", "net_connectivity",
]


def ipc_compliance_report(state, expected_nets=None):
    """Report of Compliance : all rules DRC, violations grouped by RULE.
    `compliant` = no violation of severity 'error' -> board conforme according to OUR
    implementation of rules usuelles inspired of normes IPC (NOT a
    certification IPC officielle ; no droit to payer for say « conforme »,
    goal not not utiliser the logo/marque IPC)."""
    violations = run_drc(state, expected_nets=expected_nets)
    by_rule = {}
    for v in violations:
        by_rule.setdefault(v.rule, []).append(v.message)
    errors = [v for v in violations if v.severity == "error"]
    return {
        "compliant": not errors,
        "rules_checked": list(IPC_RULES),
        "violations_by_rule": by_rule,
        "n_errors": len(errors),
        "n_warnings": len(violations) - len(errors),
    }


def trace_report(state):
    """Report trace by trace : for each segment routed, net, layer,
    width, length (mm) and clearance min (mm) towards the copper of a OTHER net
    on the same layer (widths inferred). List sorted by net then position."""
    report = []
    segs = []  # (net, layer, a, b, width)
    for name, entry in state.data["routing"]["nets"].items():
        nw = float(entry.get("width_mm", class_rules(state, name)["trace_width_mm"]))
        for seg in entry.get("segments", []):
            a, b = _seg_of(seg)
            w = float(seg.get("width_mm", nw))
            layer = seg.get("layer", "top")
            segs.append((name, layer, a, b, w))
            report.append({
                "net": name,
                "layer": layer,
                "from": [a[0], a[1]],
                "to": [b[0], b[1]],
                "width_mm": w,
                "length_mm": math.hypot(b[0] - a[0], b[1] - a[1]),
                "clearance_min_mm": None,
            })
    for i, (name, layer, a, b, w) in enumerate(segs):
        best = None
        for j, (name2, layer2, a2, b2, w2) in enumerate(segs):
            if j == i or name2 == name or layer2 != layer:
                continue
            d = _seg_seg_dist((a, b), (a2, b2)) - (w + w2) / 2.0
            if best is None or d < best:
                best = d
        report[i]["clearance_min_mm"] = best
    report.sort(key=lambda r: (r["net"], r["from"][0], r["from"][1]))
    return report
