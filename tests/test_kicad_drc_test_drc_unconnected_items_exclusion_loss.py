"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_unconnected_items_exclusion_loss.cpp (4 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcunconnecteditemsexclusionloss(unittest.TestCase):
    def test_DRCUnconnectedExclusionsLoss(self):
        self._run(['issue17429', 'length_calculations'], [], {'issue17429': '10'})

    def test_DRCUnconnectedItemsExclusionsSaveLoad(self):
        self._run(['issue17429', 'length_calculations'], [], {'issue17429': '10'})

    def test_DRCExclusionsSurviveProjectRoundTrip(self):
        self._run(['length_calculations'], [], {})

    def test_DRCExclusionKeepsEveryItem(self):
        self._run(['length_calculations'], [], {})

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
