"""Harnais bit-exact (R17) : mêmes scénarios routés par engine="kicad"
(oracle C++ vendored) et engine="pns" (port Rust, entiers nm i64), puis
comparaison EXACTE des segments/vias (epsilon 0 sur les entiers nm).

Usage : python3 tests/run_numbered.py tests.test_pns_bitexact
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from _rust_api import route  # noqa: E402
from test_pns_parity import base_state, add_comp, add_seg  # noqa: E402


def scenario_direct(uid):
    st = base_state(uid=uid)
    add_comp(st, "R1", 5, 10, "SIG", local=((-1, 0), (1, 0)))
    add_comp(st, "R2", 35, 10, "SIG", local=((-1, 0), (1, 0)))
    return st, ["SIG"]


def scenario_wall(uid):
    st = base_state(uid=uid)
    add_comp(st, "R1", 5, 10, "SIG", local=((-1, 0), (1, 0)))
    add_comp(st, "R2", 35, 10, "SIG", local=((-1, 0), (1, 0)))
    add_seg(st, "BLK", 20, 2, 20, 18, layer="top")
    add_seg(st, "BLK", 20, 2, 20, 18, layer="bottom")
    return st, ["SIG"]


def scenario_crossing(uid):
    st = base_state(40, 20, uid=uid)
    add_comp(st, "R1", 5, 10, "A", local=((-1, 0), (1, 0)))
    add_comp(st, "R2", 35, 10, "A", local=((-1, 0), (1, 0)))
    add_comp(st, "R3", 20, 4, "B", local=((0, -1), (0, 1)))
    add_comp(st, "R4", 20, 16, "B", local=((0, -1), (0, 1)))
    return st, ["B", "A"]


def scenario_ring(uid):
    """STM32 + anneau de LEDs (scénario test_stm32_ring_square, forme ring)."""
    from test_stm32_ring_square import build_state
    st, nets = build_state("ring", uid)
    return st, nets


SCENARIOS = {
    "direct": scenario_direct,
    "wall": scenario_wall,
    "crossing": scenario_crossing,
    "ring": scenario_ring,
}


def canon(res):
    """Forme canonique : {net: {segments: [[x1,y1,x2,y2,layer,w]...], vias: [...]}}
    en nm entiers (bit-exact, epsilon 0)."""
    out = {}
    for net, r in res.items():
        segs = []
        for s in r.get("segments", []):
            if isinstance(s, dict):
                segs.append([round(s["from"][0] * 1e6), round(s["from"][1] * 1e6),
                             round(s["to"][0] * 1e6), round(s["to"][1] * 1e6),
                             s["layer"], round(s["width_mm"] * 1e6)])
            else:
                segs.append([round(s[0] * 1e6), round(s[1] * 1e6), round(s[2] * 1e6),
                             round(s[3] * 1e6), s[4], round(s[5] * 1e6)])
        vias = []
        for v in r.get("vias", []):
            if isinstance(v, dict):
                vias.append([round(v["x"] * 1e6), round(v["y"] * 1e6)])
            else:
                vias.append([v[0], v[1], v[2], v[3]])
        out[net] = {"ok": r.get("ok"), "segments": segs, "vias": vias}
    return out


class TestPnsBitExact(unittest.TestCase):
    """Pour chaque scénario : route kicad (oracle) vs pns (Rust) -> identique."""

    def _run(self, name, engine):
        st, nets = SCENARIOS[name](f"bx-{name}-{engine}")
        return canon(route(st, nets, engine=engine))

    def test_T01_bitexact_direct(self):
        k = self._run("direct", "kicad")
        p = self._run("direct", "pns")
        self.assertEqual(k, p)

    def test_T02_bitexact_wall(self):
        k = self._run("wall", "kicad")
        p = self._run("wall", "pns")
        self.assertEqual(k, p)

    def test_T03_bitexact_crossing(self):
        k = self._run("crossing", "kicad")
        p = self._run("crossing", "pns")
        self.assertEqual(k, p)

    def test_T04_bitexact_ring(self):
        k = self._run("ring", "kicad")
        p = self._run("ring", "pns")
        self.assertEqual(k, p)


if __name__ == "__main__":
    unittest.main()
