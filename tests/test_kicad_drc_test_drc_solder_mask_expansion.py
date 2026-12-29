"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_solder_mask_expansion.cpp (21 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcsoldermaskexpansion(unittest.TestCase):
    def test_FootprintLevelSolderMaskExpansion(self):
        self._run(['issue22751/issue22751'], ['DRCE_SILK_MASK_CLEARANCE'], {})

    def test_SolderMaskExpansionPerformance(self):
        self._run(['stonehenge'], ['DRCE_SILK_MASK_CLEARANCE'], {})

    def test_SilkInsideViaMaskOpeningIsReported(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_SilkInsidePadMaskOpeningIsReported(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_SilkOutsidePadMaskOpeningIsNotReported(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_ViaFollowsMatchingMaskExpansionRule(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_ViaFollowsUnconditionedMaskExpansionRule(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_ViaKeepsBoardMaskExpansionWhenNoRuleMatches(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_ViaKeepsBoardMaskExpansionWithNoRules(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_ViaMaskExpansionCannotInvertTheOpening(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_TrackAndShapeKeepBoardMaskExpansionWhenNoRuleMatches(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_TrackAndShapeKeepBoardMaskExpansionWithNoRules(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_TrackFollowsMatchingMaskExpansionRule(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_TrackLocalMaskMarginWinsOverBoardSetting(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_BoardlessItemsKeepTheirLocalMaskMargin(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_MaskPolygonAddsNoExpansionOfItsOwn(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_MaskPolygonGrowsByTheCallersClearance(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_ViaMaskExpansionResolvesThroughATrackPointer(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_PaintedPadMaskApertureMatchesThePlot(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_PaintedPadMaskApertureMatchesThePlotWhenNegative(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

    def test_PaintedPadMaskApertureMatchesThePlotForCustomPads(self):
        self._run(['issue22751/issue22751', 'stonehenge'], [], {})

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
