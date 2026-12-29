"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_linewidth.cpp (3 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrclinewidth(unittest.TestCase):
    def test_DRCLineWidth(self):
        self._run(['test_drc_linewidth'], ['DRCE_LINE_WIDTH'], {})

    def test_DRCLegacyTextThickness(self):
        self._run(['test_drc_linewidth'], [], {})

    def test_DRCLineWidthShowMatches(self):
        self._run(['test_drc_linewidth'], [], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, err)
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
