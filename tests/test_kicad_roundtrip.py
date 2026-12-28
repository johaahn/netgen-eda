"""Aller-retour KiCad <-> pcbc : on écrit un board avec pcbc, on le relit
depuis le .kicad_pcb (load_kicad_pcb), on modifie, on réexporte, on relit,
et on valide que la modification est bien passée — et que le vrai KiCad
(kicad-cli) accepte le fichier réexporté.

Équivalent pcbc de test_001_pcb_load.py + round-trip de KiCad, dans les deux
sens.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import BoardState, run_drc, write_kicad_pcb, load_kicad_pcb  # noqa: E402


def build_state():
    state = BoardState()
    state.set_board(40, 20, layers=2, ipc_class="2")
    fp = {"w_mm": 4, "h_mm": 2, "pads": [
        {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
        {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0}]}
    state.place("R1", 10, 10, footprint=fp)
    state.place("R2", 30, 10, footprint=fp, rot=90)
    state.add_plane("GND", "GND", layer="bottom")
    state.route_net("SIG", segments=[{"from": [8, 13], "to": [28, 13],
                                        "layer": "top", "width_mm": 0.3}])
    state.route_net("GND", vias=[{"x": 12, "y": 7, "drill_mm": 0.3, "pad_mm": 0.6}])
    return state


def _placement(state):
    return {ref: (round(e["x"], 6), round(e["y"], 6), round(e.get("rot", 0), 6),
                  e.get("layer", "top")) for ref, e in state.data["placement"].items()}


def _routing(state):
    out = {}
    for name, e in state.data["routing"]["nets"].items():
        out[name] = {
            "segments": sorted((tuple(s["from"]), tuple(s["to"]), s.get("layer"),
                                round(s.get("width_mm", 0.2), 6))
                               for s in e.get("segments", [])),
            "vias": sorted((round(v["x"], 6), round(v["y"], 6),
                            round(v.get("pad_mm", 0.6), 6),
                            round(v.get("drill_mm", 0.3), 6)) for v in e.get("vias", [])),
        }
    return out


class TestKicadPcbRoundTrip(unittest.TestCase):
    """pcbc -> .kicad_pcb -> pcbc : placement/routage conservés."""

    def test_roundtrip_preserves_board(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.kicad_pcb")
            state = build_state()
            write_kicad_pcb(state, path)
            state2 = load_kicad_pcb(path)
            self.assertEqual(_placement(state2), _placement(state))
            self.assertEqual(_routing(state2), _routing(state))
            self.assertEqual(len(state2.data["planes"]), 1)
            self.assertEqual(state2.data["planes"]["zone:GND"]["net"], "GND")
            # DRC propre sur le board relu (hors connectivité : routage partiel)
            geo = [v for v in run_drc(state2) if v.rule != "net_connectivity"]
            self.assertEqual(geo, [])

    def test_modify_then_reexport_then_reload(self):
        """Le scénario demandé : on reprend le .kicad_pcb, on modifie
        (déplace R1 + rip-up/reroute de SIG), on réexporte, on relit."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(build_state(), path)
            # 1. reprendre le board KiCad dans pcbc
            state = load_kicad_pcb(path)
            # 2. modification manuelle pcbc : déplacer R1, rerouter SIG
            fp = state.data["placement"]["R1"]["footprint"]
            state.place("R1", 12, 8, footprint=fp)
            state.remove_net("SIG")
            state.route_net("SIG", segments=[{"from": [10, 8], "to": [28, 13],
                                             "layer": "top", "width_mm": 0.3}])
            # 3. réexporter pour KiCad
            out = os.path.join(d, "board_mod.kicad_pcb")
            write_kicad_pcb(state, out)
            # 4. recharger le fichier modifié : la modif est là
            state3 = load_kicad_pcb(out)
            self.assertEqual(state3.data["placement"]["R1"]["x"], 12.0)
            self.assertEqual(state3.data["placement"]["R1"]["y"], 8.0)
            segs = state3.data["routing"]["nets"]["SIG"]["segments"]
            self.assertEqual(len(segs), 1)
            self.assertEqual(segs[0]["from"], [10.0, 8.0])
            geo = [v for v in run_drc(state3) if v.rule != "net_connectivity"]
            self.assertEqual(geo, [])

    def test_roundtrip_4layers(self):
        with tempfile.TemporaryDirectory() as d:
            state = BoardState()
            state.set_board(40, 20, layers=4, ipc_class="2")
            state.data["board"]["signal_layers"] = ["L1", "L4"]
            state.add_plane("AGND", "GND", layer="L2")
            state.route_net("SIG", segments=[{"from": [5, 10], "to": [35, 10],
                                                "layer": "L1", "width_mm": 0.3}],
                            vias=[{"x": 20, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
            path = os.path.join(d, "b4l.kicad_pcb")
            write_kicad_pcb(state, path)
            state2 = load_kicad_pcb(path)
            self.assertEqual(state2.data["board"]["layers"], 4)
            seg = state2.data["routing"]["nets"]["SIG"]["segments"][0]
            self.assertEqual(seg["layer"], "L1")
            self.assertEqual(len(state2.data["routing"]["nets"]["SIG"]["vias"]), 1)
            self.assertEqual(len(state2.data["planes"]), 1)
            self.assertEqual(state2.data["planes"]["zone:GND"]["layer"], "L2")

    def test_load_rejects_non_pcb(self):
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "x.kicad_pcb")
            with open(bad, "w") as f:
                f.write('(kicad_sym (version 20231120))')
            with self.assertRaises(ValueError):
                load_kicad_pcb(bad)

    def test_kicad_cli_accepts_reexported(self):
        """Le fichier réexporté après modification doit être chargeable par le
        vrai KiCad (kicad-cli), sinon skip."""
        if not shutil.which("kicad-cli"):
            self.skipTest("kicad-cli non installé")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(build_state(), path)
            state = load_kicad_pcb(path)
            state.remove_net("SIG")
            state.route_net("SIG", segments=[{"from": [8, 13], "to": [28, 15],
                                               "layer": "top", "width_mm": 0.3}])
            out = os.path.join(d, "mod.kicad_pcb")
            write_kicad_pcb(state, out)
            svg = os.path.join(d, "svg")
            r = subprocess.run(["kicad-cli", "pcb", "export", "svg",
                              "--output", svg, out],
                             capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
