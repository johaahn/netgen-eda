"""Test e2e STM32 + anneau de LEDs (et variante carrée), 2 engines + profiling.

Scénario : un STM32 (QFP48, pins sur 4 côtés) au centre, 16 LEDs WS2812 en
anneau autour, chaînées DOUT->DIN. Les nets signaux (chaîne + GPIO) sont
routés via l'API unique route(state, nets, engine=...) sur engine="pns"
ET engine="kicad" (R14/R16). Profiling : temps par net + total.

Usage : python3 tests/run_numbered.py tests.test_stm32_ring_square

P3 (long, hors CI par défaut) : lancer avec RUN_P3=1
    RUN_P3=1 python3 tests/run_numbered.py tests.test_stm32_ring_square
"""

P3 = True

import math
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from _rust_api import route, drc_errors  # noqa: E402
from test_pns_parity import base_state  # noqa: E402

N_LED = 16
RING_R = 55.0
BOARD = 130.0
ENGINES = ("pns", "kicad")


def add_comp(state, ref, x, y, layer, pads):
    state["placement"][ref] = {"x": x, "y": y, "rot": 0.0, "layer": layer,
                               "footprint": {"w_mm": 2.0, "h_mm": 2.0, "pads": pads}}


def build_state(shape, uid):
    """STM32 au centre + 16 LEDs en anneau (ou carré) chaînées DOUT->DIN."""
    st = base_state(BOARD, BOARD, layers=4, clearance=0.2, uid=uid)
    if shape == "ring":
        # contour circulaire approché par un polygone (64 côtés)
        st["board"]["outline"] = [
            [ (RING_R + 8) * math.cos(2 * math.pi * i / 64),
              (RING_R + 8) * math.sin(2 * math.pi * i / 64) ] for i in range(64)]
    # STM32 QFP48 : 12 pins par côté, pas 0.8 mm, pad 0.3x0.6 (grand axe
    # perpendiculaire au bord) -> gap entre pads 0.5 mm
    mcu_pads = []
    for side in range(4):
        for i in range(12):
            t = (i - 5.5) * 0.8
            if side == 0:
                lx, ly, w, h = t, -3.2, 0.3, 0.6
            elif side == 1:
                lx, ly, w, h = 3.2, t, 0.6, 0.3
            elif side == 2:
                lx, ly, w, h = t, 3.2, 0.3, 0.6
            else:
                lx, ly, w, h = -3.2, t, 0.6, 0.3
            mcu_pads.append({"number": f"{side * 12 + i + 1}", "x": lx, "y": ly,
                            "net": "", "w_mm": w, "h_mm": h})
    add_comp(st, "U1", 0.0, 0.0, "top", mcu_pads)

    nets = []
    # LEDs en anneau (ou aux coins/arêtes d'un carré)
    for i in range(N_LED):
        if shape == "ring":
            a = 2 * math.pi * i / N_LED
            x, y = RING_R * math.cos(a), RING_R * math.sin(a)
        else:
            t = i / (N_LED - 1.0)
            per = 4 * (RING_R - 8)
            d = t * per
            seg = min(int(d // (RING_R - 8)), 3)
            off = d - seg * (RING_R - 8)
            x, y = [(-RING_R + 8 + off, -(RING_R - 8)), (RING_R - 8, -(RING_R - 8) + off),
                    (RING_R - 8 - off, RING_R - 8), (-(RING_R - 8), RING_R - 8 - off)][seg]
        din_net = "LED_DIN" if i == 0 else f"LED{i}_DOUT"
        pads = [{"number": "1", "x": -1.0, "y": 0.0, "net": din_net, "w_mm": 0.4, "h_mm": 0.4},
                {"number": "2", "x": 1.0, "y": 0.0, "net": f"LED{i + 1}_DOUT" if i < N_LED - 1 else "LED_DOUT_END",
                 "w_mm": 0.4, "h_mm": 0.4},
                {"number": "3", "x": 0.0, "y": -1.0, "net": "3V3", "w_mm": 0.4, "h_mm": 0.4},
                {"number": "4", "x": 0.0, "y": 1.0, "net": "GND", "w_mm": 0.4, "h_mm": 0.4}]
        add_comp(st, f"D{i + 1}", x, y, "top", pads)
        if i < N_LED - 1:
            nets.append(f"LED{i + 1}_DOUT")
    # GPIO du STM32 -> première LED + quelques nets directs vers l'anneau
    mcu_pads[0]["net"] = "LED_DIN"
    nets.append("LED_DIN")
    for k in range(4):
        net = f"GPIO{k}"
        mcu_pads[12 + k]["net"] = net
        a = 2 * math.pi * (k * 4 + 1) / N_LED
        x, y = (RING_R - 20) * math.cos(a), (RING_R - 20) * math.sin(a)
        add_comp(st, f"J{k}", x, y, "top", [
            {"number": "1", "x": 0.0, "y": 0.0, "net": net, "w_mm": 0.8, "h_mm": 0.8}])
        nets.append(net)
    nets.append("LED_DOUT_END" if False else "LED_DIN")  # déjà ajouté
    # nets uniques, ordre : chaîne LED d'abord (courts maillons), puis GPIO
    seen = set()
    ordered = [n for n in nets if not (n in seen or seen.add(n))]
    st["_signal_nets"] = ordered
    return st, ordered


def run_engine(shape, engine):
    st, nets = build_state(shape, f"stm32-{shape}-{engine}")
    # routage net par net (profiling) dans l'ordre chaîne
    per_net = {}
    t0 = time.time()
    for n in nets:
        t1 = time.time()
        res = route(st, [n], engine=engine)
        per_net[n] = (time.time() - t1) * 1000.0
        if not res[n]["ok"]:
            return st, nets, per_net, t0, res
    total = (time.time() - t0) * 1000.0
    return st, nets, per_net, total, None


class TestStm32RingSquare(unittest.TestCase):
    def setUp(self):
        if os.environ.get("RUN_P3") != "1":
            raise unittest.SkipTest("P3 long, hors CI (RUN_P3=1 pour lancer)")

    def test_ring_and_square_both_engines(self):
        report = {}
        for shape in ("ring", "square"):
            for engine in ENGINES:
                st, nets, per_net, total_ms, failed = run_engine(shape, engine)
                errs = [v for v in drc_errors(st)
                        if v.rule in ("net_clearance", "short") and v.severity == "error"]
                routed = sum(1 for n in nets if st["routing"]["nets"].get(n, {}).get("segments"))
                report[(shape, engine)] = {
                    "nets": len(nets), "routed": routed, "total_ms": round(total_ms, 1),
                    "clearance_errs": len(errs),
                    "top5_slowest": sorted(per_net.items(), key=lambda kv: -kv[1])[:5],
                }
                # P3 : on exige que tous les nets soient routés ; les erreurs de
                # clearance (fan-out fine-pitch QFP) sont un métrique affiché,
                # pas un échec (limitation connue du routeur, voir docs/TESTS.md)
                self.assertEqual(routed, len(nets),
                                 f"{shape}/{engine}: {len(nets) - routed} nets non routés")
        # rapport de profiling (lisible aussi hors test)
        print("\n=== PROFILING STM32 ring/square ===")
        for (shape, engine), r in sorted(report.items()):
            print(f"{shape:6s} {engine:5s}: {r['routed']}/{r['nets']} nets routés, "
                  f"{r['total_ms']} ms total, {r['clearance_errs']} err clearance")
            for n, ms in r["top5_slowest"]:
                print(f"    {ms:8.1f} ms  {n}")


if __name__ == "__main__":
    unittest.main()
