"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_skew.cpp (3 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcskew(unittest.TestCase):
    def test_DRCSkew(self):
        self._run(['skew_group_matched_drc', 'skew_within_diff_pairs_drc'], ['DRCE_SKEW_OUT_OF_RANGE'], {'skew_within_diff_pairs_drc': '2', 'skew_group_matched_drc': '5'})

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_SkewMinimumNotTestedAgainstReferenceNet(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_SkewMinimumStillCatchesUnderSkewedPair(self):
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
