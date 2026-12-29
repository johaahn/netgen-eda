"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_via_stack.cpp (43 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcviastack(unittest.TestCase):
    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_GoodStackNoViolations(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_StackNotTilingItsSpanReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_DuplicateHopReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_UnfilledInnerHopReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_StackTooDeepReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_LooseStackedMicroviasReportNotFilled(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_LooseStackedMicroviasReportDepth(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_CoaxialButSeparatedMicroviasAreNotOneStack(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_GeneratorStackIsNotReportedTwice(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_OverlappingButOffsetMicroviasAreOneStructure(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ClearOfTheViaBelowIsAStaggerNotAStack(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_EveryHopOfAStackMustBeFilled(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ALoneMicroviaMayBeUnfilled(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MicroviaTooDeepForItsDiameterIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AspectRatioIsSilentWithoutALimit(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AspectRatioSurvivesTheOtherChecksBeingIgnored(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AspectRatioFallsBackToTheDefaultStackup(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MicroviaStackDepthRuleIsHonoured(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_IgnoredDepthRuleIsSilent(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_IgnoredAspectRuleIsSilent(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ZeroSpanMicroviasDoNotMultiplyViolations(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AspectRatioCountsEveryDielectricSublayer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AspectRatioUsesTheFoilTheLaserEnters(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_FillFromBoardHonoursTheBoardDefault(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AViaCarriedTwiceIsReportedOnce(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_TouchingHolesFormAColumn(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MicroviaThroughCoreIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ASecondHopSharingALandingViaIsStillChecked(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AnIgnoredAspectRatioDoesNotStopTheCoreCheck(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ThroughViaTooDeepForItsDrillIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_BlindViaMeasuresItsSpanNotTheBoard(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PlatedPadHoleUsesItsNarrowDimension(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_AViaTypeConditionScopesTheLimit(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_BuriedViaCountsTheFoilItDrillsOutOf(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_UnplatedHoleIsNotChecked(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MicroviaSpanningTwoBuildUpDielectricsIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MicroviaSpanningOneDielectricIsSilent(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_NonMicroviaSpanningSeveralDielectricsIsSilent(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_MicroviaCrossingCoreAlsoReportsItsSpan(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_IgnoredSpanLeavesTheCoreCheckAlone(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_StackedColumnGoingDeepIsSilent(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_BuriedMicroviaSpanningTwoDielectricsIsReported(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_BuriedMicroviaSpanningOneDielectricIsSilent(self):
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
