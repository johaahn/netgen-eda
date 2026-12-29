"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_unconnected_items_exclusion_loss.cpp (4 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcunconnecteditemsexclusionloss(unittest.TestCase):
    @unittest.skip('exclusions DRC KiCad (hors périmètre pcbc)')
    def test_DRCUnconnectedExclusionsLoss(self):
        pass

    @unittest.skip('exclusions DRC KiCad (hors périmètre pcbc)')
    def test_DRCUnconnectedItemsExclusionsSaveLoad(self):
        pass

    @unittest.skip('exclusions DRC KiCad (hors périmètre pcbc)')
    def test_DRCExclusionsSurviveProjectRoundTrip(self):
        pass

    @unittest.skip('exclusions DRC KiCad (hors périmètre pcbc)')
    def test_DRCExclusionKeepsEveryItem(self):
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
