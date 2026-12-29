"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_solder_mask_expansion.cpp (21 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcsoldermaskexpansion(unittest.TestCase):
    def test_FootprintLevelSolderMaskExpansion(self):
        self._run(['issue22751/issue22751', 'stonehenge'], ['DRCE_SILK_MASK_CLEARANCE'], {})

    def test_SolderMaskExpansionPerformance(self):
        self._run(['stonehenge'], ['DRCE_SILK_MASK_CLEARANCE'], {})

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_SilkInsideViaMaskOpeningIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_SilkInsidePadMaskOpeningIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_SilkOutsidePadMaskOpeningIsNotReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaFollowsMatchingMaskExpansionRule(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaFollowsUnconditionedMaskExpansionRule(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaKeepsBoardMaskExpansionWhenNoRuleMatches(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaKeepsBoardMaskExpansionWithNoRules(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaMaskExpansionCannotInvertTheOpening(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_TrackAndShapeKeepBoardMaskExpansionWhenNoRuleMatches(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_TrackAndShapeKeepBoardMaskExpansionWithNoRules(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_TrackFollowsMatchingMaskExpansionRule(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_TrackLocalMaskMarginWinsOverBoardSetting(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_BoardlessItemsKeepTheirLocalMaskMargin(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MaskPolygonAddsNoExpansionOfItsOwn(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MaskPolygonGrowsByTheCallersClearance(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaMaskExpansionResolvesThroughATrackPointer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PaintedPadMaskApertureMatchesThePlot(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PaintedPadMaskApertureMatchesThePlotWhenNegative(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PaintedPadMaskApertureMatchesThePlotForCustomPads(self):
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
