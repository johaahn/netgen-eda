"""Validation of compatibility of librarys written by ng.lib(...) with the
outils KiCad existants on the toile. Each backend is tested he is disponible,
otherwise the test is skipped proprement :

1. kicad-library-tools (officiel KiCad, GitLab) : modules kicad_sym / kicad_mod,
   path indicated by the variable of environment KICAD_LIBRARY_TOOLS ;
2. KiCadFiles (PyPI `kicadfiles`, github.com/Steffen-W/KiCadFiles) :
   KicadSymbolLib.from_file(...) / Footprint.from_file(...) with round-trip ;
3. kiutils (PyPI `kiutils`) : SymbolLib().from_file(...) / Footprint().from_file(...).

See also tests/validate_with_kicad.sh for kicad-cli (true KiCad headless).
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import lib, footprint  # noqa: E402


def build_sample_lib(d):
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
    files = l.save(sym_path, pretty_dir=pretty)
    return sym_path, files


class TestKicadCompat(unittest.TestCase):
    def test_kicad_library_tools(self):
        """kicad-library-tools (gitlab.com/kicad/libraries/kicad-library-tools)."""
        root = os.environ.get("KICAD_LIBRARY_TOOLS")
        if not root or not os.path.isdir(root):
            self.skipTest("KICAD_LIBRARY_TOOLS no informed (clone of kicad-library-tools required)")
        for sub in ("", "python"):
            p = os.path.join(root, sub)
            if os.path.exists(os.path.join(p, "kicad_sym.py")):
                sys.path.insert(0, p)
                break
        else:
            self.skipTest("kicad_sym.py introuvable in KICAD_LIBRARY_TOOLS")
        try:
            import kicad_sym  # noqa: F401
            import kicad_mod  # noqa: F401
        except ImportError:
            self.skipTest("modules kicad_sym/kicad_mod no importables")
        with tempfile.TemporaryDirectory() as d:
            sym_path, files = build_sample_lib(d)
            # parse via the module officiel (API duck-typed according to version of deposit)
            lib_obj = None
            for attr in ("KicadSymbolLib", "SymbolLib", "Lib"):
                cls = getattr(kicad_sym, attr, None)
                if cls is not None and hasattr(cls, "from_file"):
                    lib_obj = cls.from_file(sym_path)
                    break
            if lib_obj is None and hasattr(kicad_sym, "parse"):
                lib_obj = kicad_sym.parse(open(sym_path, encoding="utf-8").read())
            self.assertIsNotNone(lib_obj, "no API of parse found in kicad_sym")
            mod_path = os.path.join(d, "mylib.pretty", "MyConn.kicad_mod")
            fp_obj = None
            for attr in ("Footprint", "KicadFootprint"):
                cls = getattr(kicad_mod, attr, None)
                if cls is not None and hasattr(cls, "from_file"):
                    fp_obj = cls.from_file(mod_path)
                    break
            if fp_obj is None and hasattr(kicad_mod, "parse"):
                fp_obj = kicad_mod.parse(open(mod_path, encoding="utf-8").read())
            self.assertIsNotNone(fp_obj)

    def test_kicadfiles_roundtrip(self):
        """KiCadFiles (PyPI kicadfiles) : KicadSymbolLib.from_file + round-trip."""
        try:
            from kicadfiles import KicadSymbolLib, Footprint
        except ImportError:
            self.skipTest("pip install kicadfiles required (github.com/Steffen-W/KiCadFiles)")
        with tempfile.TemporaryDirectory() as d:
            sym_path, files = build_sample_lib(d)
            sym = KicadSymbolLib.from_file(sym_path)
            names = [getattr(s, "library_id", None) or getattr(s, "name", "")
                     for s in getattr(sym, "symbols", [])]
            self.assertIn("Resistor0603", names)
            self.assertIn("MyConn", names)
            # round-trip : save_to_file then relecture
            out = os.path.join(d, "out.kicad_sym")
            sym.save_to_file(out)
            sym2 = KicadSymbolLib.from_file(out)
            self.assertEqual(len(sym2.symbols), len(sym.symbols))
            fp = Footprint.from_file(os.path.join(d, "mylib.pretty", "MyConn.kicad_mod"))
            self.assertEqual(len(fp.pads), 2)

    def test_kiutils_roundtrip(self):
        """kiutils (PyPI kiutils) : SymbolLib/Footprint from_file + to_file."""
        try:
            from kiutils.symbol import SymbolLib
            from kiutils.footprint import Footprint
        except ImportError:
            self.skipTest("pip install kiutils required")
        with tempfile.TemporaryDirectory() as d:
            sym_path, files = build_sample_lib(d)
            sym = SymbolLib().from_file(sym_path)
            self.assertGreaterEqual(len(sym.symbols), 2)
            fp = Footprint().from_file(os.path.join(d, "mylib.pretty", "MyConn.kicad_mod"))
            self.assertEqual(len(fp.pads), 2)


if __name__ == "__main__":
    unittest.main()


class TestKicadPcbCompat(unittest.TestCase):
    """Validation exhaustive of .kicad_pcb with the librarys of web."""

    def _pcb(self, d):
        from pcbc.board import BoardState, write_kicad_pcb
        state = BoardState()
        state.set_board(40, 20, layers=2, ipc_class="2",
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
        path = os.path.join(d, "board.kicad_pcb")
        write_kicad_pcb(state, path)
        return path

    def test_kiutils_board(self):
        try:
            from kiutils.board import Board
        except ImportError:
            self.skipTest("pip install kiutils required")
        with tempfile.TemporaryDirectory() as d:
            path = self._pcb(d)
            board = Board().from_file(path)
            segs = getattr(board, "segments", None)
            vias = getattr(board, "vias", None)
            traces = getattr(board, "traceItems", None)
            if segs is None and traces is not None:  # kiutils récent : traceItems
                from kiutils.items.brditems import Segment, Via
                segs = [t for t in traces if isinstance(t, Segment)]
                vias = [t for t in traces if isinstance(t, Via)]
            gr = getattr(board, "gr_lines", None)
            if gr is None:
                gitems = getattr(board, "graphicItems", []) or []
                gr = [g for g in gitems if type(g).__name__.startswith("Gr")]
            self.assertEqual(len(board.footprints), 2)
            self.assertEqual(len(segs), 1)
            self.assertEqual(len(vias), 1)
            self.assertGreaterEqual(len(board.zones), 1)
            self.assertGreaterEqual(len(gr), 5)
            # round-trip : to_file de kiutils puis relecture avec le parseur pcbc
            # (kiutils to_file -> from_file a un bug upstream sur les segments)
            out = os.path.join(d, "out.kicad_pcb")
            board.to_file(out)
            from pcbc.board.kicad_lib import parse_sexpr
            with open(out, encoding="utf-8") as f:
                tree = parse_sexpr(f.read())
            fps = [e for e in tree if isinstance(e, list) and e and e[0] == "footprint"]
            segs2 = [e for e in tree if isinstance(e, list) and e and e[0] == "segment"]
            self.assertEqual(len(fps), 2)
            self.assertEqual(len(segs2), 1)

    def test_kicadfiles_pcb(self):
        try:
            from kicadfiles import KicadPcb
        except ImportError:
            self.skipTest("pip install kicadfiles required")
        with tempfile.TemporaryDirectory() as d:
            path = self._pcb(d)
            pcb = KicadPcb.from_file(path)
            self.assertEqual(len(pcb.footprints), 2)
            self.assertEqual(len(pcb.segments), 1)
            out = os.path.join(d, "out.kicad_pcb")
            pcb.save_to_file(out)
            pcb2 = KicadPcb.from_file(out)
            self.assertEqual(len(pcb2.footprints), 2)
