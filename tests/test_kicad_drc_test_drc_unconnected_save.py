"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_unconnected_save.cpp (2 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcunconnectedsave(unittest.TestCase):
    @unittest.skip('sauvegarde DRC KiCad (hors périmètre pcbc)')
    def test_DRCUnconnectedExclusionsSave(self):
        pass

    @unittest.skip('sauvegarde DRC KiCad (hors périmètre pcbc)')
    def test_DRCUnconnectedExclusionsMultipleSave(self):
        pass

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
