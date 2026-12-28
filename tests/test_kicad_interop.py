"""P0 — Interop KiCad : round-trip s-expr, fuzz du parseur, validation kicad-cli.

Équivalent pcbc de qa/tests/common/test_sexpr.cpp + sexpr_parser +
qa/tests/pcbnew/pcb_io/kicad_sexpr/test_kicad_sexpr.cpp + test_001_pcb_load.py
de KiCad upstream :

1. TestSexprRoundTrip : on génère des .kicad_pcb / .kicad_sym / .kicad_mod
   (2L/4L/6L/8L, vias borgnes, zones, NPTH, contour avec arc) puis on les
   re-lit avec le mini-parseur s-expr de pcbc et on vérifie la structure.
2. TestSexprFuzz : mutations des fichiers générés (troncature, parenthèse en
   trop, imbrication infinie...) -> parse_sexpr doit lever ValueError,
   jamais IndexError/RecursionError (équivalent fuzz_pcb_sexpr).
3. TestKicadCliValidation : si kicad-cli est installé, le .kicad_pcb généré
   doit être chargeable/exportable par le vrai KiCad (équivalent
   test_001_pcb_load.py via le module pcbnew). Sinon skip.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import BoardState, write_kicad_pcb, lib, footprint  # noqa: E402
from pcbc.board.kicad_lib import parse_sexpr, load_kicad_mod  # noqa: E402
from pcbc.board.kicad_write import write_kicad_sym, write_kicad_mod  # noqa: E402


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _find_all(node, key):
    out = []
    if isinstance(node, list):
        if node and node[0] == key:
            out.append(node)
        for child in node:
            out.extend(_find_all(child, key))
    return out


def build_board(state, layers=2):
    state.set_board(40, 20, layers=layers, ipc_class="2",
                    outline=[[5, 0], [40, 0], [40, 20], [0, 20], [0, 5],
                             {"arc": {"to": [5, 0], "center": [0, 0], "clockwise": True}}])
    state.add_npth(35, 15, diameter_mm=3.2)
    fp = {"w_mm": 4, "h_mm": 2, "pads": [
        {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
        {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0}]}
    state.place("R1", 10, 10, footprint=fp)
    state.place("R2", 30, 10, footprint=fp)
    state.add_plane("GND", "GND", layer="bottom")
    state.route_net("SIG", segments=[{"from": [8, 10], "to": [28, 10], "layer": "top", "width_mm": 0.3}])
    state.route_net("GND", vias=[{"x": 12, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
    return state


def build_board_multilayer(layers, blind=False):
    state = BoardState()
    state.set_board(40, 20, layers=layers, ipc_class="2")
    state.data["board"]["signal_layers"] = ["L1", f"L{layers}"]
    state.add_plane("AGND", "GND", layer="L2" if layers >= 4 else "bottom")
    state.route_net("SIG", segments=[{"from": [5, 10], "to": [35, 10], "layer": "L1", "width_mm": 0.3}],
                    vias=[{"x": 20, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
    if blind and layers >= 4:
        state.route_net("SIG2", vias=[{"x": 25, "y": 10, "drill_mm": 0.2, "pad_mm": 0.5,
                                       "type": "blind", "from_layer": "L1", "to_layer": "L2"}])
    return state


def build_lib_files(d):
    l = lib("mylib")
    l.add("Resistor0603", ref="R", value="Resistor",
          footprint="Resistor_SMD:R_0603_1608Metric",
          pins=[("1", "~", "passive"), ("2", "~", "passive")])
    l.add("MyConn", ref="J",
          pins=[("1", "SIG", "passive"), ("2", "GND", "power_in")],
          fp=footprint(8, 8).pad("1", x=0, y=-3, size_mm=1.6, drill_mm=1.0)
                        .pad("2", x=0, y=3, shape="rect", w_mm=2.0, h_mm=1.0))
    sym_path = os.path.join(d, "mylib.kicad_sym")
    pretty = os.path.join(d, "mylib.pretty")
    l.save(sym_path, pretty_dir=pretty)
    return sym_path, pretty


class TestSexprRoundTrip(unittest.TestCase):
    """Round-trip s-expr maison sur tous les fichiers générés (équivalent
    test_kicad_sexpr.cpp : le fichier écrit doit être re-lisible et structuré)."""

    def test_kicad_pcb_2l_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(build_board(BoardState(), layers=2), path)
            tree = parse_sexpr(_read(path))
            self.assertEqual(tree[0], "kicad_pcb")
            self.assertEqual(len(_find_all(tree, "footprint")), 2)
            self.assertEqual(len(_find_all(tree, "segment")), 1)
            self.assertEqual(len(_find_all(tree, "via")), 1)
            self.assertGreaterEqual(len(_find_all(tree, "zone")), 1)
            self.assertGreaterEqual(len(_find_all(tree, "gr_line")) + len(_find_all(tree, "gr_arc")), 5)
            # net table : entrées (net N "...") fils directs de la racine
            net_table = [c for c in tree[1:] if isinstance(c, list) and c and c[0] == "net"]
            self.assertEqual(len(net_table), 3)  # 0=none + SIG + GND

    def test_kicad_pcb_multilayer_roundtrip(self):
        for layers in (4, 6, 8):
            with self.subTest(layers=layers), tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, f"b{layers}l.kicad_pcb")
                write_kicad_pcb(build_board_multilayer(layers, blind=True), path)
                tree = parse_sexpr(_read(path))
                self.assertEqual(tree[0], "kicad_pcb")
                layers_block = _find_all(tree, "layers")[0]
                cu_names = [c[1] for c in layers_block[1:]
                            if isinstance(c, list) and len(c) > 1 and isinstance(c[1], str)
                            and c[1].endswith(".Cu")]
                self.assertIn("F.Cu", cu_names)
                self.assertIn("B.Cu", cu_names)
                self.assertEqual(len(cu_names), layers)
                self.assertGreaterEqual(len(_find_all(tree, "segment")), 1)
                self.assertGreaterEqual(len(_find_all(tree, "via")), 1)

    def test_kicad_sym_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            sym_path, pretty = build_lib_files(d)
            tree = parse_sexpr(_read(sym_path))
            self.assertEqual(tree[0], "kicad_symbol_lib")
            symbols = _find_all(tree, "symbol")
            names = [s[1] for s in symbols if len(s) > 1 and isinstance(s[1], str)]
            self.assertIn("Resistor0603", names)
            self.assertIn("MyConn", names)
            self.assertGreaterEqual(len(_find_all(tree, "pin")), 4)

    def test_kicad_mod_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            sym_path, pretty = build_lib_files(d)
            mod_path = os.path.join(pretty, "MyConn.kicad_mod")
            tree = parse_sexpr(_read(mod_path))
            self.assertEqual(tree[0], "footprint")
            self.assertEqual(tree[1], "MyConn")
            pads = _find_all(tree, "pad")
            self.assertEqual(len(pads), 2)
            # relecture via le chargeur de libs pcbc
            fp = load_kicad_mod(mod_path)
            self.assertEqual(len(fp["pads"]), 2)

    def test_deterministic_bytes(self):
        """Deux exports identiques -> octets identiques (déterminisme du s-expr)."""
        with tempfile.TemporaryDirectory() as d:
            p1 = os.path.join(d, "a.kicad_pcb")
            p2 = os.path.join(d, "b.kicad_pcb")
            write_kicad_pcb(build_board(BoardState()), p1)
            write_kicad_pcb(build_board(BoardState()), p2)
            self.assertEqual(open(p1, "rb").read(), open(p2, "rb").read())


class TestSexprFuzz(unittest.TestCase):
    """Mutations du fichier généré -> le parseur doit échouer PROPREMENT
    (ValueError), jamais par IndexError/RecursionError/segfault.
    Équivalent fuzz_pcb_sexpr / sexpr_parser de KiCad."""

    def _base_pcb(self, d):
        path = os.path.join(d, "board.kicad_pcb")
        write_kicad_pcb(build_board(BoardState()), path)
        return open(path, encoding="utf-8").read()

    def _assert_clean_failure(self, text):
        """Corrompu -> ValueError (rejet propre), ou arbre valide si la
        corruption est après la racine (le mini-parseur ne lit que la 1re
        expression). Jamais d'IndexError/RecursionError/autre crash."""
        try:
            r = parse_sexpr(text)
        except ValueError:
            return
        except Exception as e:
            self.fail(f"échec non propre ({type(e).__name__}): {e}")
        self.assertIsInstance(r, list)

    def test_troncatures(self):
        with tempfile.TemporaryDirectory() as d:
            text = self._base_pcb(d)
            for frac in (0.1, 0.25, 0.5, 0.75, 0.9, 0.99):
                with self.subTest(frac=frac):
                    self._assert_clean_failure(text[: int(len(text) * frac)])

    def test_parentheses_en_trop(self):
        with tempfile.TemporaryDirectory() as d:
            text = self._base_pcb(d)
            self._assert_clean_failure(text + " )")
            self._assert_clean_failure("( " + text)
            self._assert_clean_failure(text.replace("(kicad_pcb", "(kicad_pcb (", 1) + " )")

    def test_imbrication_infinie(self):
        self._assert_clean_failure("(" * 100000)
        self._assert_clean_failure("(a " * 50000)

    def test_quote_ouverte(self):
        with tempfile.TemporaryDirectory() as d:
            text = self._base_pcb(d)
            # une quote non fermée ne doit pas faire boucler le parseur indéfiniment
            r = parse_sexpr(text + ' (gr_text "unterminated')
            self.assertIsInstance(r, list)  # toléré : tronqué proprement à la fin

    def test_load_kicad_mod_corrompu(self):
        with tempfile.TemporaryDirectory() as d:
            sym_path, pretty = build_lib_files(d)
            mod_path = os.path.join(pretty, "MyConn.kicad_mod")
            text = _read(mod_path)
            bad = os.path.join(d, "bad.kicad_mod")
            with open(bad, "w", encoding="utf-8") as f:
                f.write(text[: len(text) // 2])
            with self.assertRaises((ValueError, IndexError, KeyError)):
                load_kicad_mod(bad)


class TestKicadCliValidation(unittest.TestCase):
    """Si kicad-cli (KiCad 7+) est installé, le .kicad_pcb généré doit être
    chargeable par le vrai KiCad (équivalent test_001_pcb_load.py)."""

    def test_kicad_cli_loads_generated_pcb(self):
        if not shutil.which("kicad-cli"):
            self.skipTest("kicad-cli non installé (KiCad 7+ requis)")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(build_board(BoardState(), layers=2), path)
            out = os.path.join(d, "svg")
            r = subprocess.run(
                ["kicad-cli", "pcb", "export", "svg", "--output", out, path],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.isdir(out) and len(os.listdir(out)) >= 1)

    def test_kicad_cli_loads_generated_sym(self):
        if not shutil.which("kicad-cli"):
            self.skipTest("kicad-cli non installé (KiCad 7+ requis)")
        with tempfile.TemporaryDirectory() as d:
            sym_path, pretty = build_lib_files(d)
            out = os.path.join(d, "symsvg")
            r = subprocess.run(
                ["kicad-cli", "sym", "export", "svg", "--output", out, sym_path],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
