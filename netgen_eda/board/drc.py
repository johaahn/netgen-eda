import math
from dataclasses import asdict, dataclass

# Règles géométriques par classe IPC (inspirées d'IPC-2221, valeurs par défaut
# ajustables). Classe 3 = haute densité (spécifications plus serrées).
IPC_CLASSES = {
    "1": {
        "clearance_mm": 0.25,
        "trace_width_mm": 0.20,
        "via_drill_mm": 0.40,
        "via_pad_mm": 0.80,
    },
    "2": {
        "clearance_mm": 0.20,
        "trace_width_mm": 0.15,
        "via_drill_mm": 0.30,
        "via_pad_mm": 0.60,
    },
    "3": {
        "clearance_mm": 0.10,
        "trace_width_mm": 0.10,
        "via_drill_mm": 0.20,
        "via_pad_mm": 0.40,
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
        raise KeyError(f"classe IPC inconnue: {ipc_class} (attendu: {sorted(IPC_CLASSES)})")
    return IPC_CLASSES[key]


def _footprint_of(entry):
    fp = entry.get("footprint") or {}
    return float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))


def _bbox(entry):
    w, h = _footprint_of(entry)
    if float(entry.get("rot", 0)) % 180 != 0:
        w, h = h, w
    x, y = float(entry["x"]), float(entry["y"])
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def _box_distance(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    dx = max(0.0, max(ax0 - bx1, bx0 - ax1))
    dy = max(0.0, max(ay0 - by1, by0 - ay1))
    return math.hypot(dx, dy)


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


def run_drc(state):
    """Vérifications géométriques déterministes sur l'état de la carte.

    Couvre : contour de carte, non-recouvrement des composants, zones
    interdites, largeur de piste, perçage/pad de via, et clearance entre
    pistes de nets différents — selon la classe IPC déclarée.
    Les violations couvertes par une dérogation (`waive`) sont ignorées.
    """
    board = state.data["board"]
    rules = ipc_rules(board.get("ipc_class", "2"))
    clearance = rules["clearance_mm"]
    width_mm = board["width_mm"]
    height_mm = board["height_mm"]
    violations = []

    placement = state.data["placement"]
    bboxes = {ref: _bbox(entry) for ref, entry in placement.items()}

    # contour de carte + zones interdites
    for ref, entry in placement.items():
        x0, y0, x1, y1 = bboxes[ref]
        if x0 < -_EPS or y0 < -_EPS or x1 > width_mm + _EPS or y1 > height_mm + _EPS:
            violations.append(
                Violation(
                    type="bounds",
                    message=f"{ref} hors du contour de carte ({width_mm}x{height_mm} mm)",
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
                        message=f"{ref} recouvre une zone interdite {zone}",
                        rule="keep_out",
                        ref=ref,
                        x=entry["x"],
                        y=entry["y"],
                    )
                )

    # non-recouvrement + clearance entre composants
    refs = sorted(placement)
    for i, ra in enumerate(refs):
        for rb in refs[i + 1 :]:
            dist = _box_distance(bboxes[ra], bboxes[rb])
            if dist < clearance - _EPS:
                violations.append(
                    Violation(
                        type="overlap" if dist == 0.0 else "clearance",
                        message=(
                            f"recouvrement de {ra} et {rb}"
                            if dist == 0.0
                            else f"clearance {dist:.3f} mm < {clearance} mm entre {ra} et {rb}"
                        ),
                        rule="component_clearance",
                        ref=rb,
                        x=placement[rb]["x"],
                        y=placement[rb]["y"],
                    )
                )

    # routage : largeur, contour, vias, clearance inter-nets
    nets = state.data["routing"]["nets"]
    segs_by_net = {}
    for name, entry in nets.items():
        net_width = entry.get("width_mm", rules["trace_width_mm"])
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", net_width))
            a, b = _seg_of(seg)
            if w < rules["trace_width_mm"] - _EPS:
                violations.append(
                    Violation(
                        type="trace_width",
                        message=f"piste de {name} : {w} mm < {rules['trace_width_mm']} mm (classe IPC {board.get('ipc_class', '2')})",
                        rule="min_trace_width",
                        net=name,
                        x=(a[0] + b[0]) / 2,
                        y=(a[1] + b[1]) / 2,
                    )
                )
            for px, py in (a, b):
                if not (-_EPS <= px <= width_mm + _EPS and -_EPS <= py <= height_mm + _EPS):
                    violations.append(
                        Violation(
                            type="bounds",
                            message=f"piste de {name} hors du contour de carte en ({px}, {py})",
                            rule="board_outline",
                            net=name,
                            x=px,
                            y=py,
                        )
                    )
            segs_by_net.setdefault(name, []).append((seg.get("layer", "top"), a, b, w))
        for via in entry.get("vias", []):
            drill = float(via.get("drill_mm", 0.0))
            pad = float(via.get("pad_mm", 0.0))
            if drill < rules["via_drill_mm"] - _EPS:
                violations.append(
                    Violation(
                        type="via_drill",
                        message=f"via de {name} : perçage {drill} mm < {rules['via_drill_mm']} mm",
                        rule="min_via_drill",
                        net=name,
                        x=via["x"],
                        y=via["y"],
                    )
                )
            if pad < rules["via_pad_mm"] - _EPS:
                violations.append(
                    Violation(
                        type="via_pad",
                        message=f"via de {name} : pad {pad} mm < {rules['via_pad_mm']} mm",
                        rule="min_via_pad",
                        net=name,
                        x=via["x"],
                        y=via["y"],
                    )
                )

    names = sorted(segs_by_net)
    for i, na in enumerate(names):
        for nb in names[i + 1 :]:
            for layer_a, a1, b1, w1 in segs_by_net[na]:
                for layer_b, a2, b2, w2 in segs_by_net[nb]:
                    if layer_a != layer_b:
                        continue
                    dist = _seg_seg_dist((a1, b1), (a2, b2))
                    if dist - (w1 + w2) / 2 < clearance - _EPS:
                        mx = (a1[0] + b1[0] + a2[0] + b2[0]) / 4
                        my = (a1[1] + b1[1] + a2[1] + b2[1]) / 4
                        violations.append(
                            Violation(
                                type="clearance",
                                message=f"clearance entre {na} et {nb} : {dist - (w1 + w2) / 2:.3f} mm < {clearance} mm",
                                rule="net_clearance",
                                net=nb,
                                x=mx,
                                y=my,
                            )
                        )

    waivers = state.data["drc"]["waivers"]
    return [v for v in violations if not _waived(v, waivers)]
