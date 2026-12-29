"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_copper_graphics.cpp (3 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrccoppergraphics(unittest.TestCase):
    def test_DRCCopperGraphicsTest(self):
        self._run(['line_ending_drc/line_ending_drc_fail', 'line_ending_drc/line_ending_drc_pass'], ['DRCE_CLEARANCE', 'DRCE_SHORTING_ITEMS'], {})

    def test_DRCCopperGraphicLineEndingMatrix(self):
        self._run(['line_ending_drc/line_ending_drc_fail', 'line_ending_drc/line_ending_drc_pass'], ['DRCE_CLEARANCE', 'DRCE_SHORTING_ITEMS'], {})

    def test_DRCCopperGraphicLineEndingAgainstTrack(self):
        self._run(['aBoardName', 'brd_name', 'line_ending_drc/line_ending_drc_fail', 'line_ending_drc/line_ending_drc_pass'], ['DRCE_CLEARANCE', 'DRCE_SHORTING_ITEMS'], {})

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
