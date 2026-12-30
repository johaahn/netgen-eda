"""Test sémantique « routé = connecté » : UN seul net long entre deux pads,
avec un mur entre les deux. Pour chaque engine (pns, kicad) :
  - route le net
  - ok du routeur
  - les extrémités des segments touchent-elles les pads (distance <= 0) ?
  - DRC net_connectivity sur ce net

Usage : python3 tests/run_numbered.py tests.test_net_long_semantique
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from _rust_api import route, drc_errors  # noqa: E402
from test_pns_parity import base_state, add_comp, add_seg  # noqa: E402


def scenario_net_long(uid):
    """Un net long (30 mm) avec un mur vertical au milieu : oblige le detour."""
    st = base_state(50, 24, uid=uid)
    add_comp(st, "R1", 5, 12, "SIG", local=((-1, 0), (1, 0)))
    add_comp(st, "R2", 45, 12, "SIG", local=((-1, 0), (1, 0)))
    # mur vertical bloquant le chemin direct
    add_seg(st, "BLK", 25, 2, 25, 22, layer="top")
    add_seg(st, "BLK", 25, 2, 25, 22, layer="bottom")
    return st, ["SIG"]


def pad_centers(st, net):
    """Positions absolues des pads du net (placement + offset local, rot=0)."""
    out = []
    for ref, comp in st["placement"].items():
        for pad in comp.get("footprint", {}).get("pads", []):
            if pad.get("net") == net:
                out.append((comp["x"] + pad["x"], comp["y"] + pad["y"]))
    return out


def _dist_point_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5


def touches_pads(st, net, tol_mm=1e-6):
    """Vrai si chaque pad du net est touché par un segment (distance ~0)."""
    pads = pad_centers(st, net)
    segs = st["routing"]["nets"].get(net, {}).get("segments", [])
    res = []
    for (px, py) in pads:
        d = min((_dist_point_seg(px, py, s["from"][0], s["from"][1], s["to"][0], s["to"][1])
                 for s in segs), default=float("inf"))
        res.append(d <= tol_mm)
    return all(res) if res else False, pads


class TestNetLongSemantique(unittest.TestCase):
    def test_net_long_pns_kicad(self):
        for engine in ("pns", "kicad"):
            st, nets = scenario_net_long(f"sem_{engine}")
            with self.subTest(engine=engine):
                res = route(st, nets, grid_mm=0.05, engine=engine)
                r = res[nets[0]]
                segs = st["routing"]["nets"][nets[0]]["segments"]
                connected, pads = touches_pads(st, nets[0])
                drc = [v for v in drc_errors(st) if getattr(v, "net", None) == nets[0]]
                print(f"\n[{engine}] ok={r.get('ok')} segments={len(segs)} "
                      f"pads={pads} touches_pads={connected} drc_net={len(drc)}")
                for s in segs:
                    print(f"   seg {s['from']} -> {s['to']} layer={s['layer']}")
                # sémantique : routé => connecté aux deux pads
                self.assertTrue(r.get("ok"), f"{engine}: routeur a échoué")
                self.assertTrue(connected, f"{engine}: tracé ne touche pas les pads")


if __name__ == "__main__":
    unittest.main()
