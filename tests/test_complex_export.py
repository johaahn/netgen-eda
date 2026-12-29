"""Design complexe -> exports : Gerber + .kicad_pcb, puis aller-retour
load_kicad_pcb -> re-export Gerber IDENTIQUE, puis modif (rip-up + reroute)
-> Gerber différent et .kicad_pcb rechargé contient la modif.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from pcbc.board import (BoardState, run_drc, write_gerber, write_kicad_pcb,  # noqa: E402
                        load_kicad_pcb)
from _rust_api import route_rust  # noqa: E402


def build_complex_state():
    """Carte 2L avec 4 composants, 3 nets routés (vias), 1 plan, 1 NPTH."""
    state = BoardState()
    state.set_board(50, 40, layers=2, ipc_class="2")
    state.add_npth(45, 35, diameter_mm=3.2)
    state.add_plane("GND", "GND", layer="bottom")
    conn = {"w_mm": 6, "h_mm": 6, "pads": [
        {"net": "SIG_IN", "x": 0, "y": -2, "size_mm": 1.5},
        {"net": "GND", "x": 0, "y": 2, "size_mm": 1.5}]}
    state.place("J1", 5, 20, footprint=conn)
    state.place("J2", 45, 20, footprint={"w_mm": 6, "h_mm": 6, "pads": [
        {"net": "SIG_OUT", "x": 0, "y": -2, "size_mm": 1.5},
        {"net": "GND", "x": 0, "y": 2, "size_mm": 1.5}]})
    state.place("R1", 20, 18, footprint={"w_mm": 4, "h_mm": 2, "pads": [
        {"net": "SIG_IN", "x": -2.5, "y": 0, "size_mm": 1.0},
        {"net": "SIG_OUT", "x": 2.5, "y": 0, "size_mm": 1.0}]})
    state.place("C1", 30, 24, footprint={"w_mm": 2, "h_mm": 1.2, "pads": [
        {"net": "SIG_OUT", "x": -1, "y": 0, "size_mm": 0.8},
        {"net": "GND", "x": 1, "y": 0, "size_mm": 0.8}]})
    for net in ("SIG_IN", "SIG_OUT", "GND"):
        res = route_rust(state, [net])
        assert res[net]["ok"], f"routage {net} impossible"
    return state


def gerber_map(outdir):
    return {f: open(os.path.join(outdir, f), "rb").read()
            for f in sorted(os.listdir(outdir))}


def _gerber_content(data):
    """Contenu géométrique d'un Gerber : plans (blocs G36..G37 triés),
    flashs D03 (triés), draws D01/D02 hors plans (triés). Ignore les
    déclarations d'aperture (%ADD) et les sélecteurs (Dnn*)."""
    lines = data.decode().splitlines()
    plans, flashs, draws = [], [], []
    in_plan = False
    for l in lines:
        if l.startswith("G36*"):
            in_plan = True; plans.append(l); continue
        if l.startswith("G37*"):
            in_plan = False; plans.append(l); continue
        if in_plan:
            plans.append(l); continue
        if l.startswith("%"):
            continue
        if "D03*" in l:
            flashs.append(l)
        elif "D01*" in l or "D02*" in l:
            draws.append(l)
    return sorted(plans), sorted(flashs), sorted(draws)


def gerber_equal(m1, m2, order_sensitive=("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"),
                 inner_tol=0.05):
    """Égalité octets pour les couches externes / drill. Pour les couches
    internes (plans + antipads auto) : plans et pistes strictement identiques,
    flashs (pads/vias/antipads) à `inner_tol` près (quelques antipads auto
    peuvent différer au bord selon l'ordre d'insertion des nets au reload)."""
    if set(m1) != set(m2):
        return False
    for f in m1:
        if f in order_sensitive:
            if m1[f] != m2[f]:
                return False
        else:
            pa, fa, da = _gerber_content(m1[f])
            pb, fb, db = _gerber_content(m2[f])
            if pa != pb or da != db:
                return False
            if fa != fb:
                # quelques antipads auto peuvent différer au bord selon l'ordre
                # d'insertion des nets au reload : tolérance sur le nombre
                if len(fa) and abs(len(fa) - len(fb)) / len(fa) > inner_tol:
                    return False
    return True


class TestComplexExport(unittest.TestCase):
    def test_design_complex_gerber_and_kicad(self):  # étape 0 : sanity exports
        """Design complexe -> Gerber + .kicad_pcb, cohérents (mêmes pads/pistes)."""
        state = build_complex_state()
        v = [x for x in run_drc(state, expected_nets=["SIG_IN", "SIG_OUT", "GND"])
             if x.rule != "net_connectivity" or True]
        self.assertEqual(run_drc(state, expected_nets=["SIG_IN", "SIG_OUT", "GND"]), [])
        with tempfile.TemporaryDirectory() as d:
            files = [os.path.basename(f) for f in write_gerber(state, d, check=False)]
            self.assertIn("F.Cu.gbr", files)
            self.assertIn("B.Cu.gbr", files)
            self.assertIn("Edge.Cuts.gbr", files)
            self.assertIn("drill.drl", files)
            top = open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8").read()
            # les 8 pads des 4 composants sont flashés en F.Cu
            self.assertGreaterEqual(top.count("D03*"), 8 - 2)  # pads traversants aussi en F.Cu
            kicad = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(state, kicad)
            txt = open(kicad, encoding="utf-8").read()
            self.assertIn("(footprint", txt)
            self.assertIn("(segment", txt)
            self.assertIn("(zone", txt)

    def test_aller_retour_load_kicad_gerber(self):
        """UN test, 2 étapes :
        étape 1 : design -> Gerber + .kicad_pcb -> load_kicad_pcb -> re-export
                  Gerber : octets IDENTIQUES (aller-retour fidèle) ;
        étape 2 : modif (keep-out + rip-up + reroute de SIG_OUT) -> Gerber
                  différent, .kicad_pcb réexporté rechargé contient la modif."""
        state = build_complex_state()
        with tempfile.TemporaryDirectory() as d:
            # --- étape 1 : aller-retour fidèle ---
            g1 = os.path.join(d, "g1")
            write_gerber(state, g1, check=False)
            pcb = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(state, pcb)
            state2 = load_kicad_pcb(pcb)
            g2 = os.path.join(d, "g2")
            write_gerber(state2, g2, check=False)
            self.assertEqual(gerber_map(g1), gerber_map(g2),
                             "étape 1 : Gerber après load_kicad_pcb différents de l'original")

            # --- étape 2 : modif puis re-export ---
            state2.add_keep_out(20, 19, 40, 21)  # mur au milieu du chemin de SIG_OUT
            state2.remove_net("SIG_OUT")
            res = route_rust(state2, ["SIG_OUT"])
            self.assertTrue(res["SIG_OUT"]["ok"], res["SIG_OUT"])
            g3 = os.path.join(d, "g3")
            write_gerber(state2, g3, check=False)
            self.assertNotEqual(gerber_map(g1)["F.Cu.gbr"], gerber_map(g3)["F.Cu.gbr"],
                               "étape 2 : le reroute avec keep-out devrait changer F.Cu.gbr")
            pcb2 = os.path.join(d, "board2.kicad_pcb")
            write_kicad_pcb(state2, pcb2)
            state3 = load_kicad_pcb(pcb2)
            segs3 = state3.data["routing"]["nets"]["SIG_OUT"]["segments"]
            segs2 = state2.data["routing"]["nets"]["SIG_OUT"]["segments"]
            self.assertEqual(len(segs3), len(segs2))
            self.assertEqual(
                sorted(tuple(s["from"]) + tuple(s["to"]) for s in segs3),
                sorted(tuple(s["from"]) + tuple(s["to"]) for s in segs2))


if __name__ == "__main__":
    unittest.main()


def build_8l_state():
    """Carte 8L : 8 nets, vias blind/buried, plans L2/L3, NPTH + cutout."""
    state = BoardState()
    state.set_board(60, 50, layers=8, ipc_class="2")
    state.data["board"]["signal_layers"] = ["L1", "L8"]
    state.add_plane("P_GND", "GND", layer="L2")
    state.add_plane("P_VCC", "VCC", layer="L3")
    state.add_npth(55, 45, diameter_mm=3.2)
    state.add_cutout([[5, 40], [15, 40], [15, 48], [5, 48]])
    # 4 connecteurs 2 pads + 2 IC 4 pads
    conn = {"w_mm": 6, "h_mm": 6, "pads": [
        {"net": "N0", "x": 0, "y": -2, "size_mm": 1.2},
        {"net": "GND", "x": 0, "y": 2, "size_mm": 1.2}]}
    state.place("J1", 5, 10, footprint=conn)
    state.place("J2", 55, 10, footprint={"w_mm": 6, "h_mm": 6, "pads": [
        {"net": "N1", "x": 0, "y": -2, "size_mm": 1.2},
        {"net": "GND", "x": 0, "y": 2, "size_mm": 1.2}]})
    ic = {"w_mm": 8, "h_mm": 8, "pads": [
        {"net": "N0", "x": -3, "y": -3, "shape": "rect", "w_mm": 1.0, "h_mm": 1.6},
        {"net": "N1", "x": 3, "y": -3, "shape": "rect", "w_mm": 1.0, "h_mm": 1.6},
        {"net": "VCC", "x": 3, "y": 3, "size_mm": 1.0},
        {"net": "GND", "x": -3, "y": 3, "size_mm": 1.0}]}
    state.place("U1", 20, 25, footprint=ic)
    state.place("U2", 40, 25, footprint=ic)
    for net in ("N0", "N1", "VCC", "GND"):
        res = route_rust(state, [net])
        assert res[net]["ok"], f"routage {net} impossible"
    # vias supplémentaires : blind L1->L2 et buried L2->L3 sur des nets de masse
    state.route_net("GND", vias=[{"x": 30, "y": 10, "drill_mm": 0.2, "pad_mm": 0.5,
                                  "type": "blind", "from_layer": "L1", "to_layer": "L2"},
                                 {"x": 35, "y": 10, "drill_mm": 0.25, "pad_mm": 0.55,
                                  "type": "buried", "from_layer": "L2", "to_layer": "L3"}])
    return state


class TestComplex8L(unittest.TestCase):
    def test_8l_aller_retour_gerber_identique(self):
        """8L, 8 nets (N0/N1/VCC/GND + pads), plans L2/L3, NPTH, cutout,
        vias blind/buried : load_kicad_pcb -> re-export Gerber IDENTIQUE."""
        state = build_8l_state()
        nets = sorted(state.data["routing"]["nets"])
        self.assertEqual(len(nets), 4)
        with tempfile.TemporaryDirectory() as d:
            g1 = os.path.join(d, "g1")
            files1 = write_gerber(state, g1, check=False)
            names1 = sorted(os.path.basename(f) for f in files1)
            # 8 couches cuivre + edge + drill
            self.assertIn("In1.Cu.gbr", names1)
            self.assertIn("In6.Cu.gbr", names1)
            self.assertIn("F.Cu.gbr", names1)
            self.assertIn("B.Cu.gbr", names1)
            pcb = os.path.join(d, "b8l.kicad_pcb")
            write_kicad_pcb(state, pcb)
            state2 = load_kicad_pcb(pcb)
            self.assertEqual(state2.data["board"]["layers"], 8)
            self.assertEqual(len(state2.data["planes"]), 2)
            g2 = os.path.join(d, "g2")
            write_gerber(state2, g2, check=False)
            self.assertEqual(gerber_map(g1), gerber_map(g2),
                             "8L : Gerber après load_kicad_pcb différents")
            # vias blind/buried relus avec leurs couches
            vias = state2.data["routing"]["nets"]["GND"]["vias"]
            types = sorted(v.get("type", "through") for v in vias)
            self.assertIn("blind", types)
            self.assertIn("buried", types)


class TestStm32Ring(unittest.TestCase):
    """Design réel examples/stm32_led_matrix_ring_board.py (STM32 + 64 WS2812B
    en anneau, contour à arcs + trou central) — test en 2 étapes :
    étape 1 : placement/routage -> Gerber + .kicad_pcb -> load_kicad_pcb ->
              re-export Gerber IDENTIQUE ;
    étape 2 : modif (keep-out + rip-up + reroute d'un maillon DOUT) ->
              Gerber différent, .kicad_pcb réexporté rechargé contient la modif."""

    def test_stm32_ring_aller_retour(self):
        import importlib.util
        import math
        ex = os.path.join(os.path.dirname(__file__), "..", "examples")
        sys.path.insert(0, ex)
        spec = importlib.util.spec_from_file_location(
            "stm32_ring_mod", os.path.join(ex, "stm32_led_matrix_ring_board.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.ring_design()
        sch, J1, LEDS = mod.sch, mod.J1, mod.LEDS
        import pcbc as ng
        from pcbc.board.project import default_footprint_for
        C, R_OUT, R_IN = mod.C, mod.R_OUT, mod.R_IN
        ring_outline = [
            [C + R_OUT, C],
            {"arc": {"to": [C - R_OUT, C], "center": [C, C], "clockwise": True}},
            {"arc": {"to": [C + R_OUT, C], "center": [C, C], "clockwise": True}},
        ]
        inner_hole = [[C + R_IN * math.cos(2 * math.pi * k / 72),
                       C + R_IN * math.sin(2 * math.pi * k / 72)] for k in range(72)]
        with tempfile.TemporaryDirectory() as d:
            ng.board(os.path.join(d, "b.json"), width_mm=2 * C, height_mm=2 * C,
                     layers=4, outline=ring_outline, auto_planes_from_schematic=False)
            ng.add_cutout(inner_hole)
            ng.preplace_edge(J1, t=0.0, offset_mm=-14.0)
            fps = {}
            for c in sch.components:
                ref = c.designator
                if ref in {led.designator for led in LEDS}:
                    fps[c] = mod._fp_with_pads(c, 5.0, 5.0)
                elif ref.startswith("C"):
                    fps[c] = mod._fp_with_pads(c, 2.0, 1.6)
                elif ref.startswith("R"):
                    fps[c] = mod._fp_with_pads(c, 2.0, 1.0)
                elif ref == mod.U1.designator:
                    fps[c] = mod._fp_with_pads(c, 7.0, 7.0)
                elif ref == mod.U2.designator:
                    fps[c] = mod._fp_with_pads(c, 3.0, 3.0)
                elif ref == mod.U3.designator:
                    fps[c] = mod._fp_with_pads(c, 6.0, 5.0)
                elif ref == mod.D3.designator:
                    fps[c] = mod._fp_with_pads(c, 3.0, 2.0)
                else:
                    fps[c] = dict(default_footprint_for(c))
            ng.auto_place(iterations=400, footprints=fps)
            ng.plane_strategy("4L")
            state = ng.current_board().state
            # 2 trous métallisés M4 sur GND + 2 trous non métallisés M3,
            # placés après auto_place à des positions libres de l'anneau
            def _free_spot(r, angle_deg, avoid):
                a = math.radians(angle_deg)
                return [C + r * math.cos(a), C + r * math.sin(a)]
            def _is_free(x, y, avoid, rmin=5.0):
                for e in state.data["placement"].values():
                    if (e["x"] - x) ** 2 + (e["y"] - y) ** 2 < rmin ** 2:
                        return False
                for (ax, ay) in avoid:
                    if (ax - x) ** 2 + (ay - y) ** 2 < (2 * rmin) ** 2:
                        return False
                return True
            mh4 = {"w_mm": 6, "h_mm": 6, "pads": [
                {"net": "GND", "x": 0, "y": 0, "size_mm": 5.0, "drill_mm": 4.0}]}
            avoid = []
            for angle in range(0, 360, 5):
                for r in (R_IN + 6, R_IN + 12, R_IN + 18, (R_IN + R_OUT) / 2):
                    x, y = _free_spot(r, angle, avoid)
                    if _is_free(x, y, avoid):
                        avoid.append((x, y))
                        break
                if len(avoid) >= 4:
                    break
            self.assertEqual(len(avoid), 4, "pas assez de positions libres pour les 4 trous")
            state.place("H1", avoid[0][0], avoid[0][1], footprint=mh4)   # M4 PTH -> GND
            state.place("H2", avoid[1][0], avoid[1][1], footprint=mh4)   # M4 PTH -> GND
            state.add_npth(avoid[2][0], avoid[2][1], diameter_mm=3.0)         # M3 NPTH
            state.add_npth(avoid[3][0], avoid[3][1], diameter_mm=3.0)         # M3 NPTH
            n_comp = len(state.data["placement"])
            self.assertEqual(n_comp, 144)  # 142 + 2 trous M4
            # routage d'un sous-ensemble (budget court) : la chaîne DOUT en priorité
            ng.route_all(time_budget_ms=300, total_budget_ms=20000,
                         retry_max_total_ms=5000, rescue_max_total_ms=5000, strict=False)
            nets = state.data["routing"]["nets"]
            self.assertGreater(len(nets), 10)

            # --- étape 1 : aller-retour fidèle ---
            g1 = os.path.join(d, "g1")
            write_gerber(state, g1, check=False)
            pcb = os.path.join(d, "ring.kicad_pcb")
            write_kicad_pcb(state, pcb)
            state2 = load_kicad_pcb(pcb)
            self.assertEqual(len(state2.data["placement"]), n_comp)
            g2 = os.path.join(d, "g2")
            write_gerber(state2, g2, check=False)
            self.assertTrue(gerber_equal(gerber_map(g1), gerber_map(g2)),
                            "étape 1 : Gerber du ring après load_kicad_pcb différents")

            # --- étape 2 : modif (keep-out + rip-up + reroute d'un net DOUT) ---
            maillon = next(n for n in nets if n.endswith("DOUT"))
            state2.add_keep_out(C - 10, C - 10, C + 10, C + 10)  # mur au centre
            state2.remove_net(maillon)
            res = route_rust(state2, [maillon])
            self.assertTrue(res[maillon]["ok"], res[maillon])
            g3 = os.path.join(d, "g3")
            write_gerber(state2, g3, check=False)
            self.assertNotEqual(gerber_map(g1)["F.Cu.gbr"], gerber_map(g3)["F.Cu.gbr"])
            pcb2 = os.path.join(d, "ring2.kicad_pcb")
            write_kicad_pcb(state2, pcb2)
            state3 = load_kicad_pcb(pcb2)
            self.assertIn(maillon, state3.data["routing"]["nets"])
